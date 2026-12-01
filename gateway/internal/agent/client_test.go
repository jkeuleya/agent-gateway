package agent

import (
	"context"
	"errors"
	"net"
	"testing"
	"time"

	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/credentials/insecure"
	"google.golang.org/grpc/status"
	"google.golang.org/grpc/test/bufconn"

	pb "github.com/jkeuleya/agent-gateway/gateway/gen/agentgateway/v1"
)

type serverStream = grpc.BidiStreamingServer[pb.RunRequest, pb.RunResponse]

// fakeAgent runs script for each Run stream, after reading StartRun.
type fakeAgent struct {
	pb.UnimplementedAgentServiceServer
	script func(start *pb.StartRun, stream serverStream) error
}

func (f *fakeAgent) Run(stream serverStream) error {
	req, err := stream.Recv()
	if err != nil {
		return err
	}
	return f.script(req.GetStart(), stream)
}

// newClient serves a fake agent in memory and returns a Client for it.
func newClient(t *testing.T, script func(*pb.StartRun, serverStream) error) *Client {
	t.Helper()
	listener := bufconn.Listen(1 << 20)
	server := grpc.NewServer()
	pb.RegisterAgentServiceServer(server, &fakeAgent{script: script})
	go func() { _ = server.Serve(listener) }()
	t.Cleanup(server.Stop)

	conn, err := grpc.NewClient("passthrough:///bufnet",
		grpc.WithContextDialer(func(ctx context.Context, _ string) (net.Conn, error) {
			return listener.DialContext(ctx)
		}),
		grpc.WithTransportCredentials(insecure.NewCredentials()))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = conn.Close() })
	return NewClient(conn)
}

func text(s string) *pb.RunResponse {
	return &pb.RunResponse{Event: &pb.RunResponse_TextDelta{TextDelta: &pb.TextDelta{Text: s}}}
}

func completed(c *pb.RunCompleted) *pb.RunResponse {
	return &pb.RunResponse{Event: &pb.RunResponse_Completed{Completed: c}}
}

func collect(texts *[]string) func(string) error {
	return func(s string) error { *texts = append(*texts, s); return nil }
}

func TestRunStreamsTextAndReturnsResult(t *testing.T) {
	var gotStart *pb.StartRun
	client := newClient(t, func(start *pb.StartRun, stream serverStream) error {
		gotStart = start
		for _, r := range []*pb.RunResponse{
			text("Hello "),
			text("world."),
			completed(&pb.RunCompleted{
				Citations: []*pb.Citation{{Source: "README.md", Snippet: "# agent-gateway"}},
				Usage:     &pb.Usage{InputTokens: 12, OutputTokens: 3},
			}),
		} {
			if err := stream.Send(r); err != nil {
				return err
			}
		}
		return nil
	})

	var texts []string
	result, err := client.Run(t.Context(), "run-1", "Hi?", collect(&texts))
	if err != nil {
		t.Fatal(err)
	}

	if gotStart.GetRunId() != "run-1" || gotStart.GetMessages()[0].GetContent() != "Hi?" ||
		gotStart.GetMessages()[0].GetRole() != pb.Role_ROLE_USER {
		t.Errorf("StartRun = %v", gotStart)
	}
	if want := []string{"Hello ", "world."}; !equal(texts, want) {
		t.Errorf("texts = %q, want %q", texts, want)
	}
	want := Result{
		Citations: []Citation{{Source: "README.md", Snippet: "# agent-gateway"}},
		Usage:     Usage{InputTokens: 12, OutputTokens: 3},
	}
	if !equal(result.Citations, want.Citations) || result.Usage != want.Usage {
		t.Errorf("result = %+v, want %+v", result, want)
	}
}

func TestRunRejectsToolCallsSinceNoToolsExist(t *testing.T) {
	var gotResults []*pb.ToolResult
	client := newClient(t, func(_ *pb.StartRun, stream serverStream) error {
		calls := &pb.RunResponse{Event: &pb.RunResponse_ToolCalls{ToolCalls: &pb.ToolCalls{
			Calls: []*pb.ToolCall{{CallId: "c1", Name: "weather", ArgumentsJson: "{}"}},
		}}}
		if err := stream.Send(calls); err != nil {
			return err
		}
		req, err := stream.Recv()
		if err != nil {
			return err
		}
		gotResults = req.GetToolResults().GetResults()
		return stream.Send(completed(&pb.RunCompleted{}))
	})

	if _, err := client.Run(t.Context(), "run-1", "Weather?", collect(new([]string))); err != nil {
		t.Fatal(err)
	}
	if len(gotResults) != 1 || gotResults[0].GetCallId() != "c1" ||
		gotResults[0].GetError() != "unknown tool: weather" {
		t.Errorf("tool results = %v", gotResults)
	}
}

func TestRunReturnsAgentErrors(t *testing.T) {
	client := newClient(t, func(*pb.StartRun, serverStream) error {
		return status.Error(codes.Unavailable, "provider down")
	})

	_, err := client.Run(t.Context(), "run-1", "Hi?", collect(new([]string)))
	if status.Code(err) != codes.Unavailable {
		t.Errorf("err = %v, want Unavailable", err)
	}
}

func TestRunWithoutCompletionIsAnError(t *testing.T) {
	client := newClient(t, func(_ *pb.StartRun, stream serverStream) error {
		return stream.Send(text("partial"))
	})

	_, err := client.Run(t.Context(), "run-1", "Hi?", collect(new([]string)))
	if !errors.Is(err, ErrIncomplete) {
		t.Errorf("err = %v, want ErrIncomplete", err)
	}
}

func TestRunStopsAtTheDeadline(t *testing.T) {
	agentSawCancel := make(chan struct{})
	client := newClient(t, func(_ *pb.StartRun, stream serverStream) error {
		<-stream.Context().Done() // a slow agent
		close(agentSawCancel)
		return stream.Context().Err()
	})

	ctx, cancel := context.WithTimeout(t.Context(), 50*time.Millisecond)
	defer cancel()
	_, err := client.Run(ctx, "run-1", "Hi?", collect(new([]string)))

	if status.Code(err) != codes.DeadlineExceeded {
		t.Errorf("err = %v, want DeadlineExceeded", err)
	}
	select {
	case <-agentSawCancel:
	case <-time.After(time.Second):
		t.Error("the agent was not told the run was cancelled")
	}
}

func TestRunStopsWhenOnTextFails(t *testing.T) {
	client := newClient(t, func(_ *pb.StartRun, stream serverStream) error {
		if err := stream.Send(text("a")); err != nil {
			return err
		}
		<-stream.Context().Done()
		return nil
	})
	clientGone := errors.New("client gone")

	_, err := client.Run(t.Context(), "run-1", "Hi?", func(string) error { return clientGone })
	if !errors.Is(err, clientGone) {
		t.Errorf("err = %v, want %v", err, clientGone)
	}
}

func equal[T comparable](a, b []T) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if a[i] != b[i] {
			return false
		}
	}
	return true
}
