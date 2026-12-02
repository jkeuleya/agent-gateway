package tools

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"log/slog"
	"sync"
	"testing"
	"time"
)

func newSet(timeout time.Duration, tools ...Tool) *Set {
	return NewSet(timeout, slog.New(slog.NewTextHandler(io.Discard, nil)), tools...)
}

func returning(name string, run func(context.Context) (any, error)) Tool {
	return Tool{Name: name, Run: func(ctx context.Context, _ json.RawMessage) (any, error) {
		return run(ctx)
	}}
}

func TestRunRunsCallsInParallel(t *testing.T) {
	// Each call waits until both have started: run one after the other,
	// they would wait forever and time out instead.
	var started sync.WaitGroup
	started.Add(2)
	bothStarted := make(chan struct{})
	go func() { started.Wait(); close(bothStarted) }()
	wait := returning("wait", func(ctx context.Context) (any, error) {
		started.Done()
		select {
		case <-bothStarted:
			return "ok", nil
		case <-ctx.Done():
			return nil, ctx.Err()
		}
	})

	results := newSet(time.Second, wait).Run(t.Context(), "run-1",
		[]Call{{ID: "a", Name: "wait"}, {ID: "b", Name: "wait"}})

	want := []Result{{CallID: "a", Output: `"ok"`}, {CallID: "b", Output: `"ok"`}}
	if len(results) != 2 || results[0] != want[0] || results[1] != want[1] {
		t.Errorf("results = %+v, want %+v", results, want)
	}
}

func TestRunTurnsFailuresIntoErrorResults(t *testing.T) {
	set := newSet(20*time.Millisecond,
		returning("fails", func(context.Context) (any, error) { return nil, errors.New("disk on fire") }),
		returning("slow", func(ctx context.Context) (any, error) { <-ctx.Done(); return nil, ctx.Err() }),
		returning("panics", func(context.Context) (any, error) { panic("bug") }),
	)

	results := set.Run(t.Context(), "run-1", []Call{
		{ID: "1", Name: "fails"},
		{ID: "2", Name: "slow"},
		{ID: "3", Name: "panics"},
		{ID: "4", Name: "missing"},
	})

	want := []Result{
		{CallID: "1", Error: "disk on fire"},
		{CallID: "2", Error: "timed out after 20ms"},
		{CallID: "3", Error: "the tool crashed"},
		{CallID: "4", Error: "unknown tool: missing"},
	}
	for i := range want {
		if results[i] != want[i] {
			t.Errorf("result %d = %+v, want %+v", i, results[i], want[i])
		}
	}
}

func TestDefinitionsAreSortedByName(t *testing.T) {
	noop := func(context.Context) (any, error) { return nil, nil }
	defs := newSet(time.Second, returning("b", noop), returning("a", noop)).Definitions()
	if len(defs) != 2 || defs[0].Name != "a" || defs[1].Name != "b" {
		t.Errorf("definitions = %v", defs)
	}
}

func TestDecodeRefusesUnknownFields(t *testing.T) {
	var args struct {
		Path string `json:"path"`
	}
	if err := decode(json.RawMessage(`{"pth": "x"}`), &args); err == nil {
		t.Error("want an error for a misspelled argument")
	}
}

func TestSchemasAreValidJSON(t *testing.T) {
	for _, tool := range []Tool{ReadFile(nil), GitLog("")} {
		if !json.Valid([]byte(tool.Schema)) {
			t.Errorf("%s: schema is not valid JSON", tool.Name)
		}
	}
}
