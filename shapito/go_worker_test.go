package main

import (
	"bytes"
	"reflect"
	"strings"
	"testing"
)

func TestGoWorkerRejectsDuplicateOrTrailingProtocolFields(t *testing.T) {
	for _, batch := range []string{
		`{"Version":1,"Version":1,"Files":[]}`,
		`{"Version":1,"Files":[]} {}`,
		`{"Version":1,"Files":[{"ID":"a","Source":[0]}]}`,
	} {
		var output bytes.Buffer
		if runGoWorker(strings.NewReader(batch), &output) || output.Len() != 0 {
			t.Fatalf("accepted malformed batch %s", batch)
		}
	}
}

func TestGoSourceFactsUsePhysicalLinesAndIgnoreShadowedExec(t *testing.T) {
	facts := parseGoSource("a", []byte("package demo\n//line unrelated.go:100\n"+
		"import runner \"os/exec\"\n"+
		"func run() { runner.Command(\"/local/script\") }\n"+
		"func shadow(runner interface{ Command(string) }) { runner.Command(\"/wrong\") }\n"))
	if !reflect.DeepEqual(facts.Imports, []locatedGoPath{{"os/exec", 3}}) ||
		!reflect.DeepEqual(facts.Launches, []locatedGoPath{{"/local/script", 4}}) ||
		!reflect.DeepEqual(facts.CodeLines, []int{1, 3, 4, 5}) {
		t.Fatalf("unexpected source facts %+v", facts)
	}
}
