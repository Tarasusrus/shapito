package main

import (
	"reflect"
	"testing"
)

func TestGoLaunchKeepsExplicitInterpreterNamedExecutable(t *testing.T) {
	facts := parseGoSource("a", []byte(`package app
import "os/exec"
func run() { exec.Command("./tools/python3", "./data/config.json").Run() }
func shell() { exec.CommandContext(ctx, "/project/tools/sh").Run() }
`))
	want := []locatedGoPath{{"./tools/python3", 3}, {"/project/tools/sh", 4}}
	if !reflect.DeepEqual(facts.Launches, want) {
		t.Fatalf("launches = %+v, want %+v", facts.Launches, want)
	}
}
