package docs

import (
	"os"
	"path/filepath"
	"testing"
)

func TestPromptPassportIsRequiredAndMatchesTheRegisteredRevision(t *testing.T) {
	root := t.TempDir()
	if err := Init(root); err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(root, "acceptor.md")
	write := func(body []byte) {
		t.Helper()
		if err := os.WriteFile(path, body, 0o644); err != nil {
			t.Fatal(err)
		}
	}
	write([]byte("first instruction\n"))
	if _, err := ReadPrompt(root, "acceptor.md"); err == nil {
		t.Fatal("unregistered prompt was loaded")
	}
	project, err := Open(root)
	if err != nil {
		t.Fatal(err)
	}
	defer project.Close()
	doc, err := project.AdoptPrompt("acceptor.md", "author")
	if err != nil {
		t.Fatal(err)
	}
	first, err := ReadPrompt(root, "acceptor.md")
	if err != nil || first.ID != doc.ID || first.Revision != 1 || first.Body != "first instruction\n" {
		t.Fatalf("first prompt = %+v, error = %v", first, err)
	}
	write([]byte("first instruction\n"))
	if _, err := ReadPrompt(root, "acceptor.md"); err == nil {
		t.Fatal("prompt missing its header was loaded")
	}
	write(doc.render([]byte("second instruction\n")))
	if _, err := ReadPrompt(root, "acceptor.md"); err == nil {
		t.Fatal("unrecorded rewrite was loaded")
	}
	if _, err := project.Revise(doc.ID, 1, "", "author"); err != nil {
		t.Fatal(err)
	}
	second, err := ReadPrompt(root, "acceptor.md")
	if err != nil || second.Revision != 2 || second.Body != "second instruction\n" {
		t.Fatalf("second prompt = %+v, error = %v", second, err)
	}
	write(doc.render([]byte("first instruction\n")))
	if _, err := ReadPrompt(root, "acceptor.md"); err == nil {
		t.Fatal("stale passport and text were loaded")
	}
	history, err := PromptHistory(root, "acceptor.md")
	if err != nil || len(history) != 2 || history[0].Revision != 1 || history[1].Revision != 2 {
		t.Fatalf("prompt history = %+v, error = %v", history, err)
	}
}

func TestPromptDoesNotUseJournalOutsideThePackage(t *testing.T) {
	parent := t.TempDir()
	if err := Init(parent); err != nil {
		t.Fatal(err)
	}
	child := filepath.Join(parent, "package")
	if err := os.Mkdir(child, 0o755); err != nil {
		t.Fatal(err)
	}
	if _, err := ReadPrompt(child, "acceptor.md"); !os.IsNotExist(err) {
		t.Fatalf("wanted a missing package journal, got %v", err)
	}
}
