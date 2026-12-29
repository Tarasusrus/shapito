package main

import (
	"bytes"
	"encoding/json"
	"go/ast"
	"go/parser"
	"go/scanner"
	"go/token"
	"io"
	"strconv"
	"strings"
)

type locatedGoPath struct {
	Path string
	Line int
}

type goSourceFacts struct {
	ID        string
	Status    string
	Package   string
	Imports   []locatedGoPath
	Launches  []locatedGoPath
	CodeLines []int
}

// workerObject enforces the field count limit and rejects duplicate keys.
func workerObject(dec *json.Decoder, maxFields int) map[string]json.RawMessage {
	if start, err := dec.Token(); err != nil || start != json.Delim('{') {
		return nil
	}
	fields := make(map[string]json.RawMessage, maxFields)
	for dec.More() {
		key, err := dec.Token()
		name, ok := key.(string)
		if err != nil || !ok || fields[name] != nil || len(fields) == maxFields {
			return nil
		}
		var value json.RawMessage
		if dec.Decode(&value) != nil {
			return nil
		}
		fields[name] = value
	}
	if _, err := dec.Token(); err != nil || len(fields) == 0 {
		return nil
	}
	if _, err := dec.Token(); err != io.EOF {
		return nil
	}
	return fields
}

func runGoWorker(input io.Reader, output io.Writer) bool {
	batch := workerObject(json.NewDecoder(input), 3)
	var version int
	var files, auxiliary []json.RawMessage
	if json.Unmarshal(batch["Version"], &version) != nil || version != 1 ||
		json.Unmarshal(batch["Files"], &files) != nil || files == nil {
		return false
	}
	if len(batch) != 2 {
		if len(batch) != 3 || json.Unmarshal(batch["Auxiliary"], &auxiliary) != nil || auxiliary == nil {
			return false
		}
	}
	seen := make(map[string]bool, len(files)+len(auxiliary))
	results := make([]any, 0, len(files)+len(auxiliary))
	for index, item := range append(files, auxiliary...) {
		fieldCount := 2
		if index >= len(files) {
			fieldCount = 3
		}
		fields := workerObject(json.NewDecoder(bytes.NewReader(item)), fieldCount)
		if len(fields) != fieldCount {
			return false
		}
		var id string
		var source []byte
		// Decode a JSON string only. Unmarshal also accepts numeric arrays for []byte.
		encoded := fields["Source"]
		if json.Unmarshal(fields["ID"], &id) != nil || id == "" || seen[id] ||
			len(encoded) == 0 || encoded[0] != '"' || json.Unmarshal(encoded, &source) != nil {
			return false
		}
		seen[id] = true
		if fieldCount == 2 {
			results = append(results, parseGoSource(id, source))
			continue
		}
		var kind string
		if json.Unmarshal(fields["Kind"], &kind) != nil {
			return false
		}
		switch kind {
		case "module", "workspace", "shell":
			results = append(results, parseAuxiliary(id, kind, source))
		default:
			return false
		}
	}
	return json.NewEncoder(output).Encode(results) == nil
}

func parseGoSource(id string, source []byte) goSourceFacts {
	facts := goSourceFacts{ID: id, Status: "invalid", Imports: []locatedGoPath{},
		Launches: []locatedGoPath{}, CodeLines: []int{}}
	positions := token.NewFileSet()
	file, err := parser.ParseFile(positions, "input.go", source, 0)
	if err != nil {
		return facts
	}
	facts.Status = "ok"
	facts.Package = file.Name.Name
	line := func(pos token.Pos) int { return positions.PositionFor(pos, false).Line }
	execNames := make(map[string]bool)
	for _, spec := range file.Imports {
		name, _ := strconv.Unquote(spec.Path.Value)
		facts.Imports = append(facts.Imports, locatedGoPath{name, line(spec.Path.Pos())})
		if name == "os/exec" {
			alias := "exec"
			if spec.Name != nil {
				alias = spec.Name.Name
			}
			execNames[alias] = true
		}
	}
	ast.Inspect(file, func(node ast.Node) bool {
		if call, ok := node.(*ast.CallExpr); ok {
			if operand := goLaunchOperand(call, execNames); operand != nil {
				name, _ := strconv.Unquote(operand.Value)
				facts.Launches = append(facts.Launches, locatedGoPath{name, line(operand.Pos())})
			}
		}
		return true
	})
	facts.CodeLines = goCodeLines(source)
	return facts
}

func goString(expr ast.Expr) (*ast.BasicLit, string) {
	lit, ok := ast.Unparen(expr).(*ast.BasicLit)
	if !ok || lit.Kind != token.STRING {
		return nil, ""
	}
	value, _ := strconv.Unquote(lit.Value)
	return lit, value
}

func goLaunchOperand(call *ast.CallExpr, execNames map[string]bool) *ast.BasicLit {
	selector, ok := ast.Unparen(call.Fun).(*ast.SelectorExpr)
	if !ok {
		return nil
	}
	pkg, ok := selector.X.(*ast.Ident)
	if !ok || pkg.Obj != nil || !execNames[pkg.Name] {
		return nil
	}
	args := call.Args
	switch selector.Sel.Name {
	case "Command":
	case "CommandContext":
		if len(args) == 0 {
			return nil
		}
		args = args[1:]
	default:
		return nil
	}
	if len(args) == 0 {
		return nil
	}
	operand, name := goString(args[0])
	switch name {
	case "python", "python2", "python3", "sh", "bash", "dash", "ash", "ksh", "zsh", "fish":
		if len(args) < 2 {
			return nil
		}
		// A script operand can be relative to the command's working directory.
		operand, name = goString(args[1])
	default:
		if !strings.Contains(name, "/") {
			return nil
		}
	}
	if name == "" || strings.HasPrefix(name, "-") {
		return nil
	}
	return operand
}

func goCodeLines(source []byte) []int {
	file := token.NewFileSet().AddFile("input.go", -1, len(source))
	var lexer scanner.Scanner
	lexer.Init(file, source, nil, 0)
	lines := []int{}
	last := 0
	for {
		pos, kind, text := lexer.Scan()
		if kind == token.EOF {
			return lines
		}
		if kind == token.SEMICOLON && text == "\n" {
			continue
		}
		start := file.PositionFor(pos, false).Line
		for offset, part := range strings.Split(text, "\n") {
			line := start + offset
			if line > last && (offset == 0 || strings.TrimSpace(part) != "") {
				lines = append(lines, line)
				last = line
			}
		}
	}
}
