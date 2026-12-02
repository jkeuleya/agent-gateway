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
	"github.com/jkeuleya/agent-gateway/gateway/internal/tools"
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

// Client starts runs on the agent service and runs the tools it asks for.
type Client struct {
	stub  pb.AgentServiceClient
	tools *tools.Set
}

// NewClient returns a Client using conn, which it does not close, offering
// the agent the given tools.
func NewClient(conn grpc.ClientConnInterface, tools *tools.Set) *Client {
	return &Client{stub: pb.NewAgentServiceClient(conn), tools: tools}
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
		Tools:    c.definitions(),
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
			if err := send(stream, c.runTools(ctx, runID, event.ToolCalls)); err != nil {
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

func (c *Client) definitions() []*pb.ToolDefinition {
	var defs []*pb.ToolDefinition
	for _, t := range c.tools.Definitions() {
		defs = append(defs, &pb.ToolDefinition{
			Name: t.Name, Description: t.Description, InputSchemaJson: t.Schema,
		})
	}
	return defs
}

// runTools runs one batch of tool calls, in parallel, and wraps the results.
func (c *Client) runTools(ctx context.Context, runID string, batch *pb.ToolCalls) *pb.RunRequest {
	calls := make([]tools.Call, 0, len(batch.GetCalls()))
	for _, call := range batch.GetCalls() {
		calls = append(calls, tools.Call{
			ID: call.GetCallId(), Name: call.GetName(), Arguments: call.GetArgumentsJson(),
		})
	}
	results := make([]*pb.ToolResult, 0, len(calls))
	for _, r := range c.tools.Run(ctx, runID, calls) {
		result := &pb.ToolResult{CallId: r.CallID}
		if r.Error != "" {
			result.Outcome = &pb.ToolResult_Error{Error: r.Error}
		} else {
			result.Outcome = &pb.ToolResult_OutputJson{OutputJson: r.Output}
		}
		results = append(results, result)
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
