package tools

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// repo builds a small repository tree and returns read_file over it.
func repo(t *testing.T) Tool {
	t.Helper()
	dir := t.TempDir()
	files := map[string]string{
		"README.md":         "# demo\n",
		"gateway/main.go":   "package main\n",
		".env":              "ANTHROPIC_API_KEY=secret\n",
		".env.local":        "SECRET=1\n",
		".env.example":      "ANTHROPIC_API_KEY=\n",
		".git/config":       "[core]\n",
		"big.txt":           strings.Repeat("a", maxFileBytes+10),
		"image.png":         "\x89PNG\x00\x01",
		"../outside/secret": "outside the repo\n",
	}
	for name, content := range files {
		path := filepath.Join(dir, "repo", name)
		if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, []byte(content), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	for link, target := range map[string]string{
		"escape":   "../outside/secret",
		"env-link": ".env",
	} {
		if err := os.Symlink(target, filepath.Join(dir, "repo", link)); err != nil {
			t.Fatal(err)
		}
	}
	root, err := os.OpenRoot(filepath.Join(dir, "repo"))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = root.Close() })
	return ReadFile(root)
}

func readFile(t *testing.T, tool Tool, path string) (string, error) {
	t.Helper()
	args, _ := json.Marshal(map[string]string{"path": path})
	value, err := tool.Run(t.Context(), args)
	if err != nil {
		return "", err
	}
	out, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return string(out), nil
}

func TestReadFileReadsAFile(t *testing.T) {
	tool := repo(t)
	for _, path := range []string{"gateway/main.go", "./gateway/../gateway/main.go"} {
		got, err := readFile(t, tool, path)
		if err != nil {
			t.Fatal(err)
		}
		if want := `{"path":"gateway/main.go","content":"package main\n"}`; got != want {
			t.Errorf("%s: got %s, want %s", path, got, want)
		}
	}
}

func TestReadFileListsADirectoryWithoutSecrets(t *testing.T) {
	got, err := readFile(t, repo(t), ".")
	if err != nil {
		t.Fatal(err)
	}
	want := `{"path":".","entries":[".env.example","README.md","big.txt","env-link","escape","gateway/","image.png"]}`
	if got != want {
		t.Errorf("got %s\nwant %s", got, want)
	}
}

func TestReadFileCutsLongFiles(t *testing.T) {
	got, err := readFile(t, repo(t), "big.txt")
	if err != nil {
		t.Fatal(err)
	}
	var file fileContent
	if err := json.Unmarshal([]byte(got), &file); err != nil {
		t.Fatal(err)
	}
	if !file.Truncated || len(file.Content) != maxFileBytes {
		t.Errorf("truncated=%v, %d bytes, want true and %d", file.Truncated, len(file.Content), maxFileBytes)
	}
}

func TestReadFileRefusesUnsafePaths(t *testing.T) {
	tool := repo(t)
	for path, want := range map[string]string{
		"../outside/secret": "stay inside it",
		"/etc/passwd":       "stay inside it",
		".env":              "not readable",
		".env.local":        "not readable",
		"gateway/../.env":   "not readable",
		".git/config":       "not readable",
		"escape":            "not readable", // symlink leaving the repository
		"env-link":          "not readable", // symlink to a secret
		"image.png":         "binary file",
		"missing.go":        "does not exist",
	} {
		if _, err := readFile(t, tool, path); err == nil || !strings.Contains(err.Error(), want) {
			t.Errorf("%s: err = %v, want it to mention %q", path, err, want)
		}
	}
}
