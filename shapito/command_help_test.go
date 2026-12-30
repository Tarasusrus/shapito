package main

import (
	"os"
	"regexp"
	"slices"
	"strings"
	"testing"
)

var flagRe = regexp.MustCompile(`(?:^|[\s\[|(])--?([a-z][a-z-]*)`)

// Catches a command whose help is missing, runs the command instead, or lists parameters of other commands.
func TestEveryCommandHasItsOwnHelp(t *testing.T) {
	commands := map[string]string{ // command: its parameters
		"init": "", "new": "as from kind path work", "adopt": "as from kind path work",
		"revise": "as base change", "check": "", "approve": "as reason rev", "reject": "as reason rev",
		"status": "", "prompt-adopt": "as path", "prompt-read": "path", "prompt-history": "path",
		"passport-audit": "all-worktrees out", "archivist": "pending verify work", "ready": "",
		"do": "", "map": "", "login": "", "help": "",
	}
	dir := t.TempDir()
	for cmd, params := range commands {
		for _, args := range [][]string{{cmd, "--help"}, {cmd, "-h"}, {"help", cmd}, {cmd, "x", "--help"}} {
			if cmd == "help" && len(args) == 3 {
				continue
			}
			out, err := printed(t, dir, args...)
			if err != nil {
				t.Errorf("%v: %v", args, err)
				continue
			}
			if first, rest, _ := strings.Cut(out, "\n"); !strings.HasPrefix(first+" ", "shapito "+cmd+" ") || strings.TrimSpace(rest) == "" {
				t.Errorf("%v: want usage and description of %s, got\n%s", args, cmd, out)
			}
			var got []string
			for _, m := range flagRe.FindAllStringSubmatch(out, -1) {
				got = append(got, m[1])
			}
			slices.Sort(got)
			if got = slices.Compact(got); strings.Join(got, " ") != params {
				t.Errorf("%v: parameters %q, want %q", args, got, params)
			}
		}
	}
	if entries, err := os.ReadDir(dir); err != nil || len(entries) != 0 {
		t.Fatalf("help created %v %v", entries, err)
	}
}

// Catches help for a command that does not exist being reported as success.
func TestHelpForUnknownCommandFails(t *testing.T) {
	e := env{t, t.TempDir()}
	for _, args := range [][]string{{"help", "nonsense"}, {"nonsense", "--help"}, {"nonsense", "-h"}} {
		e.fails("unknown command", args...)
	}
}
