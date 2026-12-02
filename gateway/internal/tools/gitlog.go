package tools

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os/exec"
	"strconv"
	"strings"
)

const (
	defaultCommits = 10
	maxCommits     = 50
)

type commit struct {
	Commit  string `json:"commit"`
	Date    string `json:"date"`
	Subject string `json:"subject"`
}

// GitLog returns the git_log tool: the latest commits of the repository at
// repoDir, optionally only those touching a path. It needs git installed.
func GitLog(repoDir string) Tool {
	return Tool{
		Name: "git_log",
		Description: "List the latest commits of the agent-gateway repository," +
			" newest first, optionally only those touching a path (such as" +
			` "gateway" or "README.md"). Each commit has its short hash, date` +
			" and subject.",
		Schema: `{"type":"object","properties":{` +
			`"path":{"type":"string","description":"Only commits touching this path, relative to the repository root."},` +
			`"limit":{"type":"integer","minimum":1,"maximum":50,"description":"How many commits, 10 by default."}},` +
			`"additionalProperties":false}`,
		Run: func(ctx context.Context, raw json.RawMessage) (any, error) {
			var args struct {
				Path  string `json:"path"`
				Limit int    `json:"limit"`
			}
			if err := decode(raw, &args); err != nil {
				return nil, err
			}
			return gitLog(ctx, repoDir, args.Path, args.Limit)
		},
	}
}

func gitLog(ctx context.Context, repoDir, path string, limit int) ([]commit, error) {
	if limit == 0 {
		limit = defaultCommits
	}
	if limit < 1 || limit > maxCommits {
		return nil, fmt.Errorf("limit must be between 1 and %d", maxCommits)
	}
	// --literal-pathspecs: the path is a plain path, never git pathspec magic.
	args := []string{"--literal-pathspecs", "-C", repoDir, "log",
		"--max-count=" + strconv.Itoa(limit), "--date=short", "--format=%h%x1f%ad%x1f%s"}
	if path != "" {
		name, err := localPath(path)
		if err != nil {
			return nil, err
		}
		args = append(args, "--", name)
	}

	out, err := exec.CommandContext(ctx, "git", args...).Output()
	if err != nil {
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}
		if exitErr, ok := errors.AsType[*exec.ExitError](err); ok {
			return nil, fmt.Errorf("git log failed: %s", firstLine(exitErr.Stderr))
		}
		return nil, errors.New("git log failed")
	}

	commits := []commit{}
	for line := range strings.Lines(string(out)) {
		fields := strings.SplitN(strings.TrimSuffix(line, "\n"), "\x1f", 3)
		if len(fields) == 3 {
			commits = append(commits, commit{Commit: fields[0], Date: fields[1], Subject: fields[2]})
		}
	}
	return commits, nil
}

func firstLine(b []byte) string {
	line, _, _ := strings.Cut(strings.TrimSpace(string(b)), "\n")
	return line
}
