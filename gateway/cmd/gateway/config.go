package main

import (
	"fmt"
	"os"
	"time"
)

type config struct {
	address      string        // where the HTTP API listens
	agentAddress string        // the Python agent's gRPC address
	runTimeout   time.Duration // longest a single run may take
	repoDir      string        // repository the tools read
	toolTimeout  time.Duration // longest a single tool call may take
}

// loadConfig reads the environment, with defaults for local development.
func loadConfig() (config, error) {
	cfg := config{
		address:      env("GATEWAY_ADDRESS", "127.0.0.1:8080"),
		agentAddress: env("AGENT_ADDRESS", "127.0.0.1:50051"),
		// The gateway runs from gateway/, so the repository is its parent.
		repoDir: env("REPO_DIR", ".."),
	}
	var err error
	if cfg.runTimeout, err = duration("RUN_TIMEOUT", "60s"); err != nil {
		return config{}, err
	}
	if cfg.toolTimeout, err = duration("TOOL_TIMEOUT", "5s"); err != nil {
		return config{}, err
	}
	return cfg, nil
}

func duration(key, fallback string) (time.Duration, error) {
	d, err := time.ParseDuration(env(key, fallback))
	if err != nil || d <= 0 {
		return 0, fmt.Errorf("%s must be a positive duration such as %s", key, fallback)
	}
	return d, nil
}

func env(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}
