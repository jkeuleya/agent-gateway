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
}

// loadConfig reads the environment, with defaults for local development.
func loadConfig() (config, error) {
	cfg := config{
		address:      env("GATEWAY_ADDRESS", "127.0.0.1:8080"),
		agentAddress: env("AGENT_ADDRESS", "127.0.0.1:50051"),
	}
	timeout, err := time.ParseDuration(env("RUN_TIMEOUT", "60s"))
	if err != nil || timeout <= 0 {
		return config{}, fmt.Errorf("RUN_TIMEOUT must be a positive duration such as 60s")
	}
	cfg.runTimeout = timeout
	return cfg, nil
}

func env(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}
