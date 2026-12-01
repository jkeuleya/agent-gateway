package api

import (
	"context"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"

	"github.com/jkeuleya/agent-gateway/gateway/internal/agent"
)

// fakeRunner streams texts, then returns result or err.
type fakeRunner struct {
	texts    []string
	result   agent.Result
	err      error
	question string
	deadline time.Duration // time left before the run's deadline, as seen by Run
}

func (f *fakeRunner) Run(
	ctx context.Context, _, question string, onText func(string) error,
) (agent.Result, error) {
	f.question = question
	if d, ok := ctx.Deadline(); ok {
		f.deadline = time.Until(d)
	}
	for _, t := range f.texts {
		if err := onText(t); err != nil {
			return agent.Result{}, err
		}
	}
	return f.result, f.err
}

func ask(runner Runner, body string) *httptest.ResponseRecorder {
	h := New(runner, time.Minute, slog.New(slog.NewTextHandler(io.Discard, nil)))
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, httptest.NewRequest(http.MethodPost, "/v1/ask", strings.NewReader(body)))
	return rec
}

func TestAskStreamsTextThenDone(t *testing.T) {
	runner := &fakeRunner{
		texts: []string{"Hello ", "world."},
		result: agent.Result{
			Citations: []agent.Citation{{Source: "README.md", Snippet: "# agent-gateway"}},
			Usage:     agent.Usage{InputTokens: 12, OutputTokens: 3},
		},
	}

	rec := ask(runner, `{"question": "  Hi?  "}`)

	if rec.Code != http.StatusOK || rec.Header().Get("Content-Type") != "text/event-stream" {
		t.Fatalf("status %d, content type %q", rec.Code, rec.Header().Get("Content-Type"))
	}
	if rec.Header().Get("X-Run-Id") == "" {
		t.Error("missing X-Run-Id header")
	}
	want := "event: text\ndata: {\"text\":\"Hello \"}\n\n" +
		"event: text\ndata: {\"text\":\"world.\"}\n\n" +
		"event: done\ndata: {\"citations\":[{\"source\":\"README.md\",\"snippet\":\"# agent-gateway\"}]," +
		"\"usage\":{\"input_tokens\":12,\"output_tokens\":3}}\n\n"
	if rec.Body.String() != want {
		t.Errorf("body:\n%s\nwant:\n%s", rec.Body.String(), want)
	}
	if runner.question != "Hi?" {
		t.Errorf("question = %q, want trimmed %q", runner.question, "Hi?")
	}
	if runner.deadline <= 0 || runner.deadline > time.Minute {
		t.Errorf("run deadline in %v, want within the 1m run timeout", runner.deadline)
	}
}

func TestAskReportsFailuresAsErrorEvents(t *testing.T) {
	tests := []struct {
		err  error
		want string
	}{
		{context.DeadlineExceeded, "the agent did not answer in time"},
		{status.Error(codes.DeadlineExceeded, "deadline"), "the agent did not answer in time"},
		{status.Error(codes.Unavailable, "connection refused"), "the agent is unavailable"},
		{status.Error(codes.ResourceExhausted, "turn limit"), "the run failed"},
		{agent.ErrIncomplete, "the run failed"},
	}
	for _, tt := range tests {
		rec := ask(&fakeRunner{texts: []string{"par"}, err: tt.err}, `{"question": "Hi?"}`)

		want := "event: text\ndata: {\"text\":\"par\"}\n\n" +
			"event: error\ndata: {\"error\":\"" + tt.want + "\"}\n\n"
		if rec.Body.String() != want {
			t.Errorf("%v: body %q, want %q", tt.err, rec.Body.String(), want)
		}
	}
}

func TestAskRejectsBadRequests(t *testing.T) {
	for _, body := range []string{
		`not json`,
		`{"question": "   "}`,
		`{"question": "` + strings.Repeat("a", maxQuestionRunes+1) + `"}`,
	} {
		rec := ask(&fakeRunner{}, body)
		if rec.Code != http.StatusBadRequest {
			t.Errorf("body %.20q: status %d, want 400", body, rec.Code)
		}
	}
}

func TestOnlyPostIsAllowed(t *testing.T) {
	h := New(&fakeRunner{}, time.Minute, slog.New(slog.NewTextHandler(io.Discard, nil)))
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/v1/ask", nil))
	if rec.Code != http.StatusMethodNotAllowed {
		t.Errorf("status %d, want 405", rec.Code)
	}
}

func TestHealthz(t *testing.T) {
	h := New(&fakeRunner{}, time.Minute, slog.New(slog.NewTextHandler(io.Discard, nil)))
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/healthz", nil))
	if rec.Code != http.StatusNoContent {
		t.Errorf("status %d, want 204", rec.Code)
	}
}
