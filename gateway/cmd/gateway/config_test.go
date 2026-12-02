package main

import (
	"testing"
	"time"
)

func TestLoadConfigDefaults(t *testing.T) {
	t.Setenv("GATEWAY_ADDRESS", "")
	t.Setenv("AGENT_ADDRESS", "")
	t.Setenv("RUN_TIMEOUT", "")
	t.Setenv("REPO_DIR", "")
	t.Setenv("TOOL_TIMEOUT", "")

	cfg, err := loadConfig()
	if err != nil {
		t.Fatal(err)
	}
	want := config{
		address:      "127.0.0.1:8080",
		agentAddress: "127.0.0.1:50051",
		runTimeout:   time.Minute,
		repoDir:      "..",
		toolTimeout:  5 * time.Second,
	}
	if cfg != want {
		t.Errorf("config = %+v, want %+v", cfg, want)
	}
}

func TestLoadConfigRejectsBadTimeouts(t *testing.T) {
	for _, key := range []string{"RUN_TIMEOUT", "TOOL_TIMEOUT"} {
		for _, v := range []string{"soon", "0s", "-5s"} {
			t.Setenv(key, v)
			if _, err := loadConfig(); err == nil {
				t.Errorf("%s=%q: want an error", key, v)
			}
		}
		t.Setenv(key, "")
	}
}
