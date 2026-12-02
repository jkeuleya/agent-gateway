// Command gateway serves the public HTTP API and forwards each question to
// the Python agent service over gRPC.
//
// Environment: GATEWAY_ADDRESS (default 127.0.0.1:8080), AGENT_ADDRESS
// (default 127.0.0.1:50051), RUN_TIMEOUT (default 60s), REPO_DIR (the
// repository the tools read, default ..) and TOOL_TIMEOUT (default 5s).
package main

import (
	"context"
	"errors"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials/insecure"

	"github.com/jkeuleya/agent-gateway/gateway/internal/agent"
	"github.com/jkeuleya/agent-gateway/gateway/internal/api"
	"github.com/jkeuleya/agent-gateway/gateway/internal/tools"
)

func main() {
	log := slog.New(slog.NewTextHandler(os.Stderr, nil))
	if err := run(log); err != nil {
		log.Error("gateway stopped", "error", err)
		os.Exit(1)
	}
}

func run(log *slog.Logger) error {
	cfg, err := loadConfig()
	if err != nil {
		return err
	}

	repo, err := os.OpenRoot(cfg.repoDir)
	if err != nil {
		return err
	}
	defer repo.Close()
	toolSet := tools.NewSet(cfg.toolTimeout, log, tools.ReadFile(repo), tools.GitLog(cfg.repoDir))

	// Connects lazily: the gateway starts even if the agent is not up yet.
	// Plaintext is fine on localhost; across machines this needs TLS.
	conn, err := grpc.NewClient(cfg.agentAddress,
		grpc.WithTransportCredentials(insecure.NewCredentials()))
	if err != nil {
		return err
	}
	defer conn.Close()

	server := &http.Server{
		Addr:              cfg.address,
		Handler:           api.New(agent.NewClient(conn, toolSet), cfg.runTimeout, log),
		ReadHeaderTimeout: 5 * time.Second,
		IdleTimeout:       time.Minute,
		// No WriteTimeout: answers stream for as long as RUN_TIMEOUT allows,
		// and the handler enforces that limit itself.
	}

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	failed := make(chan error, 1)
	go func() { failed <- server.ListenAndServe() }()
	log.Info("gateway listening",
		"address", cfg.address, "agent", cfg.agentAddress, "run_timeout", cfg.runTimeout,
		"repo", repo.Name(), "tool_timeout", cfg.toolTimeout)

	select {
	case err := <-failed:
		return err
	case <-ctx.Done():
	}

	// Stop accepting requests and let running answers finish.
	log.Info("shutting down")
	shutdownCtx, cancel := context.WithTimeout(context.Background(), cfg.runTimeout)
	defer cancel()
	if err := server.Shutdown(shutdownCtx); err != nil && !errors.Is(err, http.ErrServerClosed) {
		return err
	}
	return nil
}
