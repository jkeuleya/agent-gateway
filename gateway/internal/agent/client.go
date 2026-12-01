// Package agent drives runs on the Python agent service over the
// AgentService.Run gRPC stream (ADR 0001).
package agent

import (
	"context"
	"errors"
	"fmt"
	"io"

	"google.golang.org/grpc"

	pb "github.com/jkeuleya/agent-gateway/gateway/gen/agentgateway/v1"
)

// ErrIncomplete means the agent closed the stream without a RunCompleted.
var ErrIncomplete = errors.New("agent ended the run without completing it")

// Citation is a documentation passage the agent retrieved during a run.
type Citation struct {
	Source  string `json:"source"`
	Snippet string `json:"snippet"`
}

// Usage counts the LLM tokens a run consumed.
type Usage struct {
	InputTokens  int64 `json:"input_tokens"`
	OutputTokens int64 `json:"output_tokens"`
}

// Result is what a completed run returns besides the streamed answer.
type Result struct {
	Citations []Citation `json:"citations"`
	Usage     Usage      `json:"usage"`
}

// Client starts runs on the agent service.
type Client struct {
	stub pb.AgentServiceClient
}

// NewClient returns a Client using conn, which it does not close.
func NewClient(conn grpc.ClientConnInterface) *Client {
	return &Client{stub: pb.NewAgentServiceClient(conn)}
}

// Run asks the agent to answer question and calls onText with each chunk of
// the answer as it arrives. Cancelling ctx, or its deadline, ends the run on
// the agent too. An error from onText stops the run and is returned.
func (c *Client) Run(
	ctx context.Context, runID, question string, onText func(string) error,
) (Result, error) {
	// Cancelling on return releases the stream whatever path we leave by.
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()

	stream, err := c.stub.Run(ctx)
	if err != nil {
		return Result{}, err
	}
	start := &pb.RunRequest{Payload: &pb.RunRequest_Start{Start: &pb.StartRun{
		RunId:    runID,
		Messages: []*pb.Message{{Role: pb.Role_ROLE_USER, Content: question}},
	}}}
	if err := send(stream, start); err != nil {
		return Result{}, err
	}

	for {
		resp, err := stream.Recv()
		if errors.Is(err, io.EOF) {
			return Result{}, ErrIncomplete
		}
		if err != nil {
			return Result{}, err
		}
		switch event := resp.GetEvent().(type) {
		case *pb.RunResponse_TextDelta:
			if err := onText(event.TextDelta.GetText()); err != nil {
				return Result{}, err
			}
		case *pb.RunResponse_ToolCalls:
			if err := send(stream, rejectAll(event.ToolCalls)); err != nil {
				return Result{}, err
			}
		case *pb.RunResponse_Completed:
			return result(event.Completed), nil
		default:
			return Result{}, fmt.Errorf("unexpected agent event %T", event)
		}
	}
}

type runStream = grpc.BidiStreamingClient[pb.RunRequest, pb.RunResponse]

// send writes req. When the stream has already failed, Send only reports
// io.EOF: the real error then comes from Recv, so it is fetched from there.
func send(stream runStream, req *pb.RunRequest) error {
	err := stream.Send(req)
	if errors.Is(err, io.EOF) {
		if _, err = stream.Recv(); err == nil || errors.Is(err, io.EOF) {
			return ErrIncomplete
		}
	}
	return err
}

// rejectAll answers every call with an error, since the gateway offers no
// tools yet: the LLM sees the failure and can answer without them.
func rejectAll(calls *pb.ToolCalls) *pb.RunRequest {
	results := make([]*pb.ToolResult, 0, len(calls.GetCalls()))
	for _, call := range calls.GetCalls() {
		results = append(results, &pb.ToolResult{
			CallId:  call.GetCallId(),
			Outcome: &pb.ToolResult_Error{Error: "unknown tool: " + call.GetName()},
		})
	}
	return &pb.RunRequest{Payload: &pb.RunRequest_ToolResults{
		ToolResults: &pb.ToolResults{Results: results},
	}}
}

func result(c *pb.RunCompleted) Result {
	citations := make([]Citation, 0, len(c.GetCitations()))
	for _, cit := range c.GetCitations() {
		citations = append(citations, Citation{Source: cit.GetSource(), Snippet: cit.GetSnippet()})
	}
	return Result{
		Citations: citations,
		Usage: Usage{
			InputTokens:  c.GetUsage().GetInputTokens(),
			OutputTokens: c.GetUsage().GetOutputTokens(),
		},
	}
}
