package main

import (
	"testing"
	"time"
)

func TestLoadConfigDefaults(t *testing.T) {
	t.Setenv("GATEWAY_ADDRESS", "")
	t.Setenv("AGENT_ADDRESS", "")
	t.Setenv("RUN_TIMEOUT", "")

	cfg, err := loadConfig()
	if err != nil {
		t.Fatal(err)
	}
	want := config{address: "127.0.0.1:8080", agentAddress: "127.0.0.1:50051", runTimeout: time.Minute}
	if cfg != want {
		t.Errorf("config = %+v, want %+v", cfg, want)
	}
}

func TestLoadConfigRejectsBadTimeout(t *testing.T) {
	for _, v := range []string{"soon", "0s", "-5s"} {
		t.Setenv("RUN_TIMEOUT", v)
		if _, err := loadConfig(); err == nil {
			t.Errorf("RUN_TIMEOUT=%q: want an error", v)
		}
	}
}
