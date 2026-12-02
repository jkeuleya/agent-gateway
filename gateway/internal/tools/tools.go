// Package tools holds the tools the gateway runs on the LLM's behalf
// (ADR 0001): the agent decides which tools to call, the gateway runs them.
package tools

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"slices"
	"strings"
	"sync"
	"time"
)

// Tool is one tool offered to the LLM. Run must return when ctx is done.
type Tool struct {
	Name        string
	Description string
	Schema      string // JSON Schema of the arguments, as sent to the LLM
	Run         func(ctx context.Context, args json.RawMessage) (any, error)
}

// Call is the LLM's request to run a tool.
type Call struct {
	ID        string
	Name      string
	Arguments string // JSON object
}

// Result answers one Call: Output (JSON) on success, Error otherwise.
type Result struct {
	CallID string
	Output string
	Error  string
}

// Set is the tools of one gateway, with the time limit each call gets.
type Set struct {
	tools   map[string]Tool
	timeout time.Duration
	log     *slog.Logger
}

// NewSet returns a Set of tools, each call limited to timeout.
func NewSet(timeout time.Duration, log *slog.Logger, tools ...Tool) *Set {
	byName := make(map[string]Tool, len(tools))
	for _, t := range tools {
		byName[t.Name] = t
	}
	return &Set{tools: byName, timeout: timeout, log: log}
}

// Definitions returns the tools, sorted by name.
func (s *Set) Definitions() []Tool {
	defs := make([]Tool, 0, len(s.tools))
	for _, t := range s.tools {
		defs = append(defs, t)
	}
	slices.SortFunc(defs, func(a, b Tool) int { return strings.Compare(a.Name, b.Name) })
	return defs
}

// Run runs the calls in parallel and returns their results in call order.
// A failed call becomes an error result for the LLM, never a failed run.
func (s *Set) Run(ctx context.Context, runID string, calls []Call) []Result {
	results := make([]Result, len(calls))
	var wg sync.WaitGroup
	for i, call := range calls {
		wg.Go(func() { results[i] = s.run(ctx, runID, call) })
	}
	wg.Wait()
	return results
}

func (s *Set) run(ctx context.Context, runID string, call Call) Result {
	start := time.Now()
	output, err := s.call(ctx, call)
	log := s.log.With("run_id", runID, "tool", call.Name, "duration", time.Since(start))
	if err != nil {
		log.Warn("tool failed", "error", err)
		return Result{CallID: call.ID, Error: err.Error()}
	}
	log.Info("tool succeeded")
	return Result{CallID: call.ID, Output: output}
}

func (s *Set) call(ctx context.Context, call Call) (output string, err error) {
	tool, ok := s.tools[call.Name]
	if !ok {
		return "", fmt.Errorf("unknown tool: %s", call.Name)
	}
	ctx, cancel := context.WithTimeout(ctx, s.timeout)
	defer cancel()
	// A bug in one tool must not take the whole gateway down.
	defer func() {
		if r := recover(); r != nil {
			s.log.Error("tool panicked", "tool", call.Name, "panic", r)
			err = errors.New("the tool crashed")
		}
	}()

	value, err := tool.Run(ctx, json.RawMessage(call.Arguments))
	if errors.Is(ctx.Err(), context.DeadlineExceeded) {
		return "", fmt.Errorf("timed out after %s", s.timeout)
	}
	if err != nil {
		return "", err
	}
	out, err := json.Marshal(value)
	return string(out), err
}

// decode reads a call's arguments into v, refusing unknown fields so that
// a misspelled argument is reported to the LLM instead of ignored.
func decode(args json.RawMessage, v any) error {
	dec := json.NewDecoder(bytes.NewReader(args))
	dec.DisallowUnknownFields()
	if err := dec.Decode(v); err != nil {
		return fmt.Errorf("invalid arguments: %w", err)
	}
	return nil
}
