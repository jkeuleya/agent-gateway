// Package api is the gateway's public HTTP API.
package api

import (
	"context"
	"crypto/rand"
	"encoding/json"
	"errors"
	"log/slog"
	"net/http"
	"strings"
	"time"
	"unicode/utf8"

	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"

	"github.com/jkeuleya/agent-gateway/gateway/internal/agent"
)

const (
	maxBodyBytes     = 64 << 10
	maxQuestionRunes = 4000
)

// Runner runs one question on the agent; *agent.Client implements it.
type Runner interface {
	Run(ctx context.Context, runID, question string, onText func(string) error) (agent.Result, error)
}

// New returns the API routes:
//
//	POST /v1/ask   {"question": "..."} -> SSE stream of text, done or error events
//	GET  /healthz  liveness check
//
// Each run is cut off after runTimeout.
func New(runner Runner, runTimeout time.Duration, log *slog.Logger) http.Handler {
	h := &handler{runner: runner, runTimeout: runTimeout, log: log}
	mux := http.NewServeMux()
	mux.HandleFunc("POST /v1/ask", h.ask)
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusNoContent)
	})
	return mux
}

type handler struct {
	runner     Runner
	runTimeout time.Duration
	log        *slog.Logger
}

type askRequest struct {
	Question string `json:"question"`
}

type textEvent struct {
	Text string `json:"text"`
}

type errorEvent struct {
	Error string `json:"error"`
}

func (h *handler) ask(w http.ResponseWriter, r *http.Request) {
	question, problem := readQuestion(w, r)
	if problem != "" {
		http.Error(w, problem, http.StatusBadRequest)
		return
	}

	runID := rand.Text()
	log := h.log.With("run_id", runID)
	w.Header().Set("X-Run-Id", runID)
	events, err := startSSE(w)
	if err != nil {
		log.Error("cannot stream the response", "error", err)
		return
	}

	// The client leaving cancels r.Context(), which also ends the agent run.
	ctx, cancel := context.WithTimeout(r.Context(), h.runTimeout)
	defer cancel()

	log.Info("run started", "question_chars", utf8.RuneCountInString(question))
	began := time.Now()
	result, err := h.runner.Run(ctx, runID, question, func(text string) error {
		return events.send("text", textEvent{Text: text})
	})
	duration := time.Since(began).Round(time.Millisecond)

	switch {
	case r.Context().Err() != nil:
		log.Info("run abandoned: client disconnected", "duration", duration)
	case err != nil:
		log.Warn("run failed", "duration", duration, "error", err)
		_ = events.send("error", errorEvent{Error: publicMessage(err)})
	default:
		log.Info("run completed",
			"duration", duration,
			"citations", len(result.Citations),
			"input_tokens", result.Usage.InputTokens,
			"output_tokens", result.Usage.OutputTokens,
		)
		_ = events.send("done", result)
	}
}

// readQuestion decodes the body. It returns a message for the client when
// the request is invalid.
func readQuestion(w http.ResponseWriter, r *http.Request) (string, string) {
	var req askRequest
	if err := json.NewDecoder(http.MaxBytesReader(w, r.Body, maxBodyBytes)).Decode(&req); err != nil {
		return "", "body must be JSON: {\"question\": \"...\"}"
	}
	question := strings.TrimSpace(req.Question)
	switch {
	case question == "":
		return "", "question must not be empty"
	case utf8.RuneCountInString(question) > maxQuestionRunes:
		return "", "question is too long"
	}
	return question, ""
}

// publicMessage tells the client what went wrong without leaking internals;
// the full error goes to the logs.
func publicMessage(err error) string {
	switch {
	case errors.Is(err, context.DeadlineExceeded), status.Code(err) == codes.DeadlineExceeded:
		return "the agent did not answer in time"
	case status.Code(err) == codes.Unavailable:
		return "the agent is unavailable"
	default:
		return "the run failed"
	}
}
