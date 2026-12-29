package docs

import (
	"bytes"
	"os"
	"os/exec"
	"path/filepath"
	"testing"
)

func TestAuditChecksEachWorktreesFilesAgainstItsOwnJournal(t *testing.T) {
	scratch := t.TempDir()
	root := filepath.Join(scratch, "main")
	if err := os.Mkdir(root, 0o755); err != nil {
		t.Fatal(err)
	}
	write := func(path, text string) {
		t.Helper()
		if err := os.WriteFile(path, []byte(text), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	git := func(args ...string) {
		t.Helper()
		cmd := exec.Command("git", append([]string{"-C", root, "-c", "user.name=Owner", "-c", "user.email=o@example.invalid",
			"-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false"}, args...)...)
		if out, err := cmd.CombinedOutput(); err != nil {
			t.Fatalf("git %v: %v: %s", args, err, out)
		}
	}
	git("init", "-q")
	if err := Init(root); err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(root, "acceptor.md")
	write(path, "Registered instruction.\n")
	p, err := Open(root)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := p.AdoptPrompt("acceptor.md", "author"); err != nil {
		p.Close()
		t.Fatal(err)
	}
	p.Close()
	if err := os.Remove(filepath.Join(root, ".sdd", "lock")); err != nil {
		t.Fatal(err)
	}
	write(filepath.Join(root, ".gitignore"), "ignored.txt\n")
	write(filepath.Join(root, "source.go"), "package example\n")
	git("add", ".")
	git("commit", "-qm", "initial")
	other := filepath.Join(scratch, "other")
	git("worktree", "add", "-q", "--detach", other, "HEAD")
	before, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	write(filepath.Join(other, "acceptor.md"), string(before)+"Unregistered edit.\n")
	write(filepath.Join(other, "new.md"), "---\ntitle: ordinary front matter\n---\n")
	write(filepath.Join(other, "ignored.txt"), "ignored\n")
	if err := os.Symlink(path, filepath.Join(other, "link.md")); err != nil {
		t.Fatal(err)
	}
	result, err := Audit(root, true)
	if err != nil {
		t.Fatal(err)
	}
	if len(result.Worktrees) != 2 {
		t.Fatalf("worktrees: %+v", result.Worktrees)
	}
	for i, want := range []map[string]string{
		{"acceptor.md": "registered", "source.go": "missing"},
		{"acceptor.md": "out_of_sync", "source.go": "missing", "new.md": "missing", "link.md": "symlink"},
	} {
		tree := result.Worktrees[i]
		got := map[string]string{}
		for _, file := range tree.Files {
			got[file.Path] = file.Status
		}
		for path, status := range want {
			if got[path] != status {
				t.Errorf("%s: got %q, want %q", path, got[path], status)
			}
		}
		if got["ignored.txt"] != "" {
			t.Error("ignored file was scanned")
		}
		if _, err := os.Stat(filepath.Join(tree.Root, ".sdd", "lock")); !os.IsNotExist(err) {
			t.Errorf("audit created a lock: %v", err)
		}
	}
	after, err := os.ReadFile(path)
	if err != nil || !bytes.Equal(before, after) {
		t.Fatalf("audit changed original document: %v", err)
	}
}
