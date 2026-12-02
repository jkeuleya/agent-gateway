package tools

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

// gitRepo creates a repository with three dated commits.
func gitRepo(t *testing.T) string {
	t.Helper()
	if _, err := exec.LookPath("git"); err != nil {
		t.Skip("git is not installed")
	}
	dir := t.TempDir()
	git := func(env []string, args ...string) {
		cmd := exec.Command("git", append([]string{"-C", dir,
			"-c", "user.name=Test", "-c", "user.email=test@example.com"}, args...)...)
		cmd.Env = append(os.Environ(), env...)
		if out, err := cmd.CombinedOutput(); err != nil {
			t.Fatalf("git %v: %v\n%s", args, err, out)
		}
	}
	git(nil, "init", "-q")
	for i, c := range []struct{ file, date, subject string }{
		{"README.md", "2026-11-01T10:00:00", "docs: add readme"},
		{"gateway/main.go", "2026-11-02T10:00:00", "feat(gateway): add main"},
		{"README.md", "2026-11-03T10:00:00", "docs: explain setup"},
	} {
		path := filepath.Join(dir, c.file)
		if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, []byte(strings.Repeat("x", i+1)), 0o644); err != nil {
			t.Fatal(err)
		}
		date := []string{"GIT_AUTHOR_DATE=" + c.date, "GIT_COMMITTER_DATE=" + c.date}
		git(date, "add", ".")
		git(date, "commit", "-q", "-m", c.subject)
	}
	return dir
}

func gitLogSubjects(t *testing.T, dir, args string) ([]string, error) {
	t.Helper()
	value, err := GitLog(dir).Run(t.Context(), json.RawMessage(args))
	if err != nil {
		return nil, err
	}
	var subjects []string
	for _, c := range value.([]commit) {
		if len(c.Commit) < 7 || !strings.HasPrefix(c.Date, "2026-11-0") {
			t.Errorf("commit %+v: want a short hash and a date", c)
		}
		subjects = append(subjects, c.Date+" "+c.Subject)
	}
	return subjects, nil
}

func TestGitLogListsNewestFirst(t *testing.T) {
	dir := gitRepo(t)
	for args, want := range map[string][]string{
		`{}`: {"2026-11-03 docs: explain setup", "2026-11-02 feat(gateway): add main",
			"2026-11-01 docs: add readme"},
		`{"limit": 1}`:         {"2026-11-03 docs: explain setup"},
		`{"path": "gateway"}`:  {"2026-11-02 feat(gateway): add main"},
		`{"path": "missing/"}`: nil,
	} {
		got, err := gitLogSubjects(t, dir, args)
		if err != nil {
			t.Fatalf("%s: %v", args, err)
		}
		if !reflect.DeepEqual(got, want) {
			t.Errorf("%s: got %q, want %q", args, got, want)
		}
	}
}

func TestGitLogRefusesBadArguments(t *testing.T) {
	dir := gitRepo(t)
	for _, args := range []string{
		`{"limit": 0.5}`,
		`{"limit": 51}`,
		`{"limit": -1}`,
		`{"path": "../elsewhere"}`,
		`{"path": "/etc"}`,
		`{"author": "me"}`,
	} {
		if _, err := gitLogSubjects(t, dir, args); err == nil {
			t.Errorf("%s: want an error", args)
		}
	}
}

func TestGitLogOutsideARepositoryFails(t *testing.T) {
	gitRepo(t) // skips without git
	_, err := GitLog(t.TempDir()).Run(t.Context(), json.RawMessage(`{}`))
	if err == nil || !strings.Contains(err.Error(), "git log failed") {
		t.Errorf("err = %v, want a git log failure", err)
	}
}
