package main

import (
	"io"
	"os"
	"strings"
	"testing"
)

// Catches the detailed message about a wrong parameter being swallowed with the held back output of the flag package.
func TestWrongParameterStillExplainsItselfOnStderr(t *testing.T) {
	e := setup(t)
	r, w, err := os.Pipe()
	if err != nil {
		t.Fatal(err)
	}
	old := os.Stderr
	os.Stderr = w
	defer func() { os.Stderr = old }()
	failed := run([]string{"status", "-zzz"}, e.dir)
	w.Close()
	said, err := io.ReadAll(r)
	if err != nil {
		t.Fatal(err)
	}
	if failed == nil {
		t.Fatal("status -zzz succeeded")
	}
	for _, want := range []string{"flag provided but not defined: -zzz", "Usage of status:"} {
		if !strings.Contains(string(said), want) {
			t.Fatalf("want %q on stderr, got\n%s", want, said)
		}
	}
}

// Catches help with two commands telling about one of them and reporting success.
func TestHelpWithTwoCommandsFails(t *testing.T) {
	e := env{t, t.TempDir()}
	e.fails("usage: shapito help [COMMAND]", "help", "do", "map")
}

// Catches a value of a parameter that looks like a help request being taken for one.
func TestReasonThatLooksLikeHelpIsRecorded(t *testing.T) {
	e := setup(t)
	id := e.doc("goal", "w", "goal.md", "", "## Problem\nx\n## Outcome\nx\n## Out of scope\nx\n## Assumptions\nx\n")
	e.ok("check", id)
	e.ok("reject", id, "-rev", "2", "-reason", "--help", "-as", "owner")
	e.want("goal.md", "rejected")
	if journal := e.read(".sdd/journal.jsonl"); !strings.Contains(journal, `"--help"`) {
		t.Fatalf("the reason is not in the journal:\n%s", journal)
	}
}
