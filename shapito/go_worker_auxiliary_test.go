package main

import (
	"bytes"
	"encoding/json"
	"testing"
)

func TestWorkerParsesConfigurationAndShellWithoutPoisoningSiblings(t *testing.T) {
	inputs := []map[string]any{
		{"ID": "mod", "Kind": "module", "Source": []byte("module example.com/app\nrequire example.com/lib v1.0.0\nreplace example.com/lib => ./nested\n")},
		{"ID": "work", "Kind": "workspace", "Source": []byte("use (\n .\n ../other\n)\n")},
		{"ID": "bad-config", "Kind": "workspace", "Source": []byte("use (\nPRIVATE_MARKER\n")},
		{"ID": "bad-shell", "Kind": "shell", "Source": []byte("if PRIVATE_MARKER\n")},
		{"ID": "shell", "Kind": "shell", "Source": []byte("cat <<'EOF'\nif not syntax\nEOF\n")},
	}
	batch, err := json.Marshal(map[string]any{"Version": 1, "Files": []any{}, "Auxiliary": inputs})
	if err != nil {
		t.Fatal(err)
	}
	var output bytes.Buffer
	if !runGoWorker(bytes.NewReader(batch), &output) || bytes.Contains(output.Bytes(), []byte("PRIVATE_MARKER")) {
		t.Fatalf("auxiliary batch failed or exposed raw parser errors: %s", &output)
	}
	var rows []map[string]any
	if err := json.Unmarshal(output.Bytes(), &rows); err != nil {
		t.Fatal(err)
	}
	if len(rows) != 5 || rows[0]["Module"] != "example.com/app" ||
		len(rows[0]["Requirements"].([]any)) != 1 || len(rows[0]["Replacements"].([]any)) != 1 ||
		len(rows[1]["Uses"].([]any)) != 2 || rows[2]["Status"] != "invalid" ||
		rows[3]["Status"] != "invalid" || rows[4]["Status"] != "ok" {
		t.Fatalf("unexpected auxiliary results: %v", rows)
	}
}
