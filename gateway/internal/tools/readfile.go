package tools

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"slices"
	"strings"
)

const (
	maxFileBytes  = 64 << 10
	maxDirEntries = 200
)

type fileContent struct {
	Path      string `json:"path"`
	Content   string `json:"content"`
	Truncated bool   `json:"truncated,omitempty"`
}

type dirListing struct {
	Path      string   `json:"path"`
	Entries   []string `json:"entries"` // directories end with "/"
	Truncated bool     `json:"truncated,omitempty"`
}

// ReadFile returns the read_file tool: it reads a file of the repository
// at root, or lists a directory. os.Root refuses any path that leaves root,
// symlinks included; secrets (.env) and git internals are refused here.
func ReadFile(root *os.Root) Tool {
	return Tool{
		Name: "read_file",
		Description: "Read a file of the agent-gateway repository (source code," +
			" configuration, docs), or list a directory. Paths are relative to the" +
			` repository root, such as "gateway/internal/api/handler.go"; use "."` +
			" for the root. Files are cut after 64 KB.",
		Schema: `{"type":"object","properties":{"path":{"type":"string",` +
			`"description":"Path relative to the repository root."}},` +
			`"required":["path"],"additionalProperties":false}`,
		Run: func(_ context.Context, raw json.RawMessage) (any, error) {
			var args struct {
				Path string `json:"path"`
			}
			if err := decode(raw, &args); err != nil {
				return nil, err
			}
			return read(root, args.Path)
		},
	}
}

func read(root *os.Root, path string) (any, error) {
	name, err := localPath(path)
	if err != nil {
		return nil, err
	}
	if hidden(name) {
		return nil, fmt.Errorf("%s is not readable", path)
	}
	// A symlink could point at a hidden file: never follow the last one.
	info, err := root.Lstat(name)
	if errors.Is(err, fs.ErrNotExist) {
		return nil, fmt.Errorf("%s does not exist", path)
	}
	if err != nil || info.Mode()&fs.ModeSymlink != 0 {
		return nil, fmt.Errorf("%s is not readable", path)
	}
	f, err := root.Open(name)
	if err != nil {
		return nil, fmt.Errorf("%s is not readable", path)
	}
	defer f.Close()
	if info.IsDir() {
		return list(f, name)
	}

	data, err := io.ReadAll(io.LimitReader(f, maxFileBytes+1))
	if err != nil {
		return nil, fmt.Errorf("reading %s failed", path)
	}
	if bytes.IndexByte(data, 0) >= 0 { // the heuristic git uses
		return nil, fmt.Errorf("%s is a binary file", path)
	}
	truncated := len(data) > maxFileBytes
	if truncated {
		data = data[:maxFileBytes]
	}
	return fileContent{Path: filepath.ToSlash(name), Content: string(data), Truncated: truncated}, nil
}

func list(dir *os.File, name string) (dirListing, error) {
	entries, err := dir.ReadDir(-1)
	if err != nil {
		return dirListing{}, fmt.Errorf("listing %s failed", name)
	}
	listing := dirListing{Path: filepath.ToSlash(name), Entries: []string{}}
	for _, e := range entries {
		if hidden(filepath.Join(name, e.Name())) {
			continue
		}
		entry := e.Name()
		if e.IsDir() {
			entry += "/"
		}
		listing.Entries = append(listing.Entries, entry)
	}
	slices.Sort(listing.Entries)
	if len(listing.Entries) > maxDirEntries {
		listing.Entries, listing.Truncated = listing.Entries[:maxDirEntries], true
	}
	return listing, nil
}

// localPath cleans a repository-relative path; "" means the root.
func localPath(path string) (string, error) {
	if path == "" {
		return ".", nil
	}
	name := filepath.Clean(filepath.FromSlash(path))
	if !filepath.IsLocal(name) {
		return "", fmt.Errorf("%s: paths must be relative to the repository root and stay inside it", path)
	}
	return name, nil
}

// hidden reports whether a path holds secrets or git internals.
func hidden(name string) bool {
	for part := range strings.SplitSeq(filepath.ToSlash(name), "/") {
		secret := part == ".env" || (strings.HasPrefix(part, ".env.") && part != ".env.example")
		if part == ".git" || secret {
			return true
		}
	}
	return false
}
