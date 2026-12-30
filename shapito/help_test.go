package main

import (
	"io"
	"os"
	"strings"
	"testing"
)

// printed runs the program in dir and returns what it wrote to standard output.
func printed(t *testing.T, dir string, args ...string) (string, error) {
	t.Helper()
	r, w, err := os.Pipe()
	if err != nil {
		t.Fatal(err)
	}
	old := os.Stdout
	os.Stdout = w
	defer func() { os.Stdout = old }()
	failed := run(args, dir)
	w.Close()
	b, err := io.ReadAll(r)
	if err != nil {
		t.Fatal(err)
	}
	return string(b), failed
}

func wantHelp(t *testing.T, dir string) {
	t.Helper()
	for _, arg := range []string{"--help", "-h", "help"} {
		out, err := printed(t, dir, arg)
		if err != nil {
			t.Fatalf("%s: %v", arg, err)
		}
		for _, cmd := range []string{"init", "new", "adopt", "revise", "check", "approve", "reject", "status",
			"prompt-adopt", "prompt-read", "prompt-history", "passport-audit", "archivist", "ready", "do", "map", "login", "help"} {
			if !strings.Contains(out, "shapito "+cmd) {
				t.Fatalf("%s: %q is not listed in\n%s", arg, cmd, out)
			}
		}
	}
}

// Catches help that looks for a project, or creates one, before it answers.
func TestHelpOutsideProjectLeavesFolderEmpty(t *testing.T) {
	dir := t.TempDir()
	wantHelp(t, dir)
	entries, err := os.ReadDir(dir)
	if err != nil {
		t.Fatal(err)
	}
	if len(entries) != 0 {
		t.Fatalf("help created %v", entries)
	}
}

// Catches help that works only where there is no project, or writes to its journal.
func TestHelpInsideProject(t *testing.T) {
	e := setup(t)
	journal := e.read(".sdd/journal.jsonl")
	wantHelp(t, e.dir)
	if e.read(".sdd/journal.jsonl") != journal {
		t.Fatal("help changed the journal")
	}
}

// Catches help that swallows a missing or unknown command and reports success.
func TestNoCommandAndUnknownCommandStillFail(t *testing.T) {
	e := setup(t)
	e.fails("command expected")
	e.fails("unknown command", "nonsense")
	e.fails("unknown command", "helpme")
}
