package docs

import (
	"bufio"
	"bytes"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
)

type AuditReport struct {
	ScannedAt string          `json:"scanned_at"`
	Worktrees []WorktreeAudit `json:"worktrees"`
}

type WorktreeAudit struct {
	Root    string         `json:"root"`
	Error   string         `json:"error,omitempty"`
	Journal string         `json:"journal_error,omitempty"`
	Counts  map[string]int `json:"counts"`
	Files   []FileAudit    `json:"files"`
}

type FileAudit struct {
	Path     string `json:"path"`
	Format   string `json:"format"`
	Status   string `json:"status"`
	ID       string `json:"id,omitempty"`
	Revision int    `json:"revision,omitempty"`
}

// Audit scans the Git inventory in each selected worktree without changing it.
func Audit(dir string, all bool) (AuditReport, error) {
	result := AuditReport{ScannedAt: now()}
	raw, err := gitOutput(dir, "rev-parse", "--show-toplevel")
	if err != nil {
		return result, err
	}
	root := strings.TrimSuffix(string(raw), "\n")
	roots := []string{root}
	if all {
		raw, err := gitOutput(root, "worktree", "list", "--porcelain", "-z")
		if err != nil {
			return result, err
		}
		roots = nil
		for _, entry := range bytes.Split(raw, []byte{0}) {
			if path, ok := bytes.CutPrefix(entry, []byte("worktree ")); ok {
				roots = append(roots, string(path))
			}
		}
	}
	for _, root := range roots {
		result.Worktrees = append(result.Worktrees, auditWorktree(root))
	}
	return result, nil
}

func gitOutput(dir string, args ...string) ([]byte, error) {
	cmd := exec.Command("git", args...)
	cmd.Dir = dir
	out, err := cmd.Output()
	if failure, ok := err.(*exec.ExitError); ok {
		return nil, fmt.Errorf("git %s: %s", args[0], bytes.TrimSpace(failure.Stderr))
	}
	return out, err
}

func auditWorktree(root string) WorktreeAudit {
	result := WorktreeAudit{Root: root, Counts: map[string]int{}, Files: []FileAudit{}}
	root, err := filepath.EvalSymlinks(root)
	if err != nil {
		result.Error = err.Error()
		return result
	}
	raw, err := gitOutput(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
	if err != nil {
		result.Error = err.Error()
		return result
	}
	project := &Project{root: root}
	byPath := map[string]*Doc{}
	if err := project.load(false); err == nil {
		for _, doc := range project.Docs() {
			byPath[doc.Path] = doc
		}
	} else {
		result.Journal = err.Error()
	}

	paths := strings.Split(strings.TrimSuffix(string(raw), "\x00"), "\x00")
	for path := range byPath {
		paths = append(paths, path)
	}
	slices.Sort(paths)
	for _, path := range slices.Compact(paths) {
		if path == "" {
			continue
		}
		row := auditFile(root, path, byPath[path], result.Journal != "")
		result.Counts[row.Status]++
		result.Files = append(result.Files, row)
	}
	return result
}

func auditFile(root, path string, doc *Doc, journalUnavailable bool) FileAudit {
	row := FileAudit{Path: path, Format: "other"}
	if strings.EqualFold(filepath.Ext(path), ".md") {
		row.Format = "markdown"
	}
	if doc != nil {
		row.ID, row.Revision = doc.ID, doc.Rev
	}
	row.Status = auditStatus(root, path, doc, journalUnavailable, &row)
	return row
}

func auditStatus(root, path string, doc *Doc, journalUnavailable bool, row *FileAudit) string {
	if !filepath.IsLocal(path) {
		return "unreadable"
	}
	if path == ".sdd" || strings.HasPrefix(path, ".sdd/") {
		return "registry_file"
	}
	full := filepath.Join(root, path)
	resolved, err := filepath.EvalSymlinks(full)
	if os.IsNotExist(err) {
		return "file_missing"
	}
	if err != nil {
		return "unreadable"
	}
	if resolved != full {
		return "symlink"
	}
	info, err := os.Stat(full)
	if err != nil {
		return "unreadable"
	}
	if !info.Mode().IsRegular() {
		return "non_regular"
	}
	file, err := os.Open(full)
	if err != nil {
		return "unreadable"
	}
	defer file.Close()
	if doc != nil && !inlinePassport(path) {
		raw, err := io.ReadAll(file)
		if err != nil {
			return "unreadable"
		}
		if digest(raw) != doc.content {
			return "out_of_sync"
		}
		return "registered"
	}

	reader := bufio.NewReader(file)
	prefix, _ := reader.Peek(5)
	if !bytes.HasPrefix(prefix, []byte("---\n")) && !bytes.HasPrefix(prefix, []byte("---\r\n")) {
		return "missing"
	}
	// Unregistered files may be large. Only their front matter is needed.
	if doc == nil {
		header, err := io.ReadAll(io.LimitReader(reader, 64<<10))
		if err != nil {
			return "unreadable"
		}
		header = bytes.ReplaceAll(header, []byte("\r\n"), []byte("\n"))
		front, _, _ := bytes.Cut(header[4:], []byte("\n---\n"))
		if !bytes.HasPrefix(front, []byte("schema_version:")) &&
			!bytes.Contains(front, []byte("\nschema_version:")) {
			return "missing"
		}
		pass, _, err := parse(header)
		if err != nil || pass.Schema != 1 || pass.ID == "" || pass.Rev < 1 {
			return "invalid"
		}
		row.ID, row.Revision = pass.ID, pass.Rev
		if journalUnavailable {
			return "unverified"
		}
		return "unregistered"
	}

	raw, err := io.ReadAll(reader)
	if err != nil {
		return "unreadable"
	}
	got, body, err := parse(raw)
	if err != nil || got.ID == "" || got.Schema != 1 || got.Rev < 1 {
		return "invalid"
	}
	if !bytes.Equal(got.render(nil), doc.passport.render(nil)) || digest(body) != doc.content {
		return "out_of_sync"
	}
	return "registered"
}

// WriteAudit updates the report atomically, so readers see a complete scan.
func WriteAudit(path string, data []byte) error {
	return writeFile(path, data)
}
