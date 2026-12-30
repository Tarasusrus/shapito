// Shapito turns an idea into requirements that can be checked.
// This is the first version of part one: passports, journal, revision store.
package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"unicode/utf8"

	"github.com/Tarasusrus/shapito/shapito/docs"
)

const usage = usageStart + usageEnd

// help is the usage and the commands it does not name. The errors keep printing the usage as it was.
// _go-worker is left out: it is the program talking to itself, not a command for a person.
const help = usageStart + `shapito prompt-read    -path FILE.md
shapito help    [COMMAND]  print this list, also -h and --help, or what one command does, also COMMAND --help
` + usageEnd

const usageStart = `shapito init
shapito new     -kind KIND -work WORK -path FILE.md [-from ID@REV,...] [-as NAME]
shapito adopt   -kind KIND -work WORK -path FILE [-from ID@REV,...] [-as NAME]
shapito revise  ID -base REV [-change ID] [-as NAME]
shapito check   [ID]
shapito approve ID -rev REV -as NAME
shapito reject  ID -rev REV -reason TEXT -as NAME
shapito status
shapito prompt-adopt   -path FILE.md [-as NAME]
shapito prompt-history -path FILE.md
shapito passport-audit [-all-worktrees] [-out REPORT.json]
shapito archivist [-work WORK] [-pending | -verify]
shapito ready   WORK
shapito do      [NAME]     say what is needed in the folder of a git project, or go on with a work
shapito map                open the local folder map for the current Git checkout
shapito login              logins of its own for the agents
`

const usageEnd = `
kinds: context research goal spec design plan report prompt`

func main() {
	if len(os.Args) > 1 && os.Args[1] == "_go-worker" {
		if len(os.Args) != 2 || !runGoWorker(os.Stdin, os.Stdout) {
			os.Exit(2)
		}
		return
	}
	if err := runWithRevisionHook(os.Args[1:], ".", wakeArchivist); err != nil {
		fmt.Fprintln(os.Stderr, "shapito:", err)
		os.Exit(1)
	}
}

// factory hands the terminal over to a script of the factory, which is installed next to this program.
func factory(script string, args []string) error {
	exe, err := os.Executable()
	if err == nil {
		exe, err = filepath.Abs(exe)
	}
	if err == nil {
		exe, err = filepath.EvalSymlinks(exe)
	}
	if err != nil {
		return err
	}
	path := filepath.Join(filepath.Dir(filepath.Dir(exe)), "factory", script)
	if _, err := os.Stat(path); err != nil {
		return errors.New("the factory is not installed next to this program, see README")
	}
	if script == "map_server.py" {
		args = append(args, "--go-worker", exe)
	}
	by := map[string]string{".py": "python3", ".sh": "bash"}[filepath.Ext(path)]
	full, err := exec.LookPath(by)
	if err != nil {
		return err
	}
	return syscall.Exec(full, append([]string{by, path}, args...), os.Environ())
}

func run(args []string, dir string) error {
	return runWithRevisionHook(args, dir, nil)
}

func runWithRevisionHook(args []string, dir string, onRevision func(string, string)) error {
	// Before anything that looks for a project: help works in any folder and touches nothing.
	if len(args) == 1 && (args[0] == "help" || args[0] == "-h" || args[0] == "--help") {
		_, err := fmt.Println(help)
		return err
	}
	if len(args) == 0 {
		return errors.New("command expected\n" + usage)
	}
	for _, a := range args {
		if !utf8.ValidString(a) {
			return fmt.Errorf("argument %q is not valid UTF-8", a)
		}
	}
	cmd, args := args[0], args[1:]
	if cmd == "help" && len(args) > 0 {
		if len(args) > 1 {
			return errors.New("usage: shapito help [COMMAND]")
		}
		if asksHelp(args) {
			return printCommandHelp(cmd)
		}
		return printCommandHelp(args[0])
	}
	// Before these commands: they hand over to a script, which would start working.
	if (cmd == "map" || cmd == "do" || cmd == "login") && asksHelp(args) {
		return printCommandHelp(cmd)
	}
	if cmd == "map" {
		if len(args) != 0 {
			return errors.New("usage: shapito map")
		}
		return factory("map_server.py", []string{dir})
	}
	arg := ""
	var first []string
	if len(args) > 0 && !strings.HasPrefix(args[0], "-") {
		arg, args = args[0], args[1:]
		first = []string{arg}
	}
	if script := map[string]string{"do": "ask.py", "login": "login.sh"}[cmd]; script != "" {
		return factory(script, append(first, args...))
	}
	fs := flag.NewFlagSet(cmd, flag.ContinueOnError)
	kind := fs.String("kind", "", "")
	work := fs.String("work", "", "")
	path := fs.String("path", "", "")
	from := fs.String("from", "", "")
	base := fs.Int("base", 0, "")
	rev := fs.Int("rev", 0, "")
	change := fs.String("change", "", "")
	reason := fs.String("reason", "", "")
	as := fs.String("as", "", "")
	allWorktrees := fs.Bool("all-worktrees", false, "")
	out := fs.String("out", "", "")
	pending := fs.Bool("pending", false, "")
	verify := fs.Bool("verify", false, "")
	// The flag package answers -h with the flags of all commands, so hold what it says until it is known why.
	var said bytes.Buffer
	fs.SetOutput(&said)
	if err := fs.Parse(args); err != nil {
		if errors.Is(err, flag.ErrHelp) {
			return printCommandHelp(cmd)
		}
		os.Stderr.Write(said.Bytes())
		return err
	}
	if fs.NArg() > 0 {
		return fmt.Errorf("unexpected argument %q", fs.Arg(0))
	}
	if cmd == "init" {
		return docs.Init(dir)
	}
	if cmd == "passport-audit" {
		report, err := docs.Audit(dir, *allWorktrees)
		if err != nil {
			return err
		}
		if *out == "" {
			enc := json.NewEncoder(os.Stdout)
			enc.SetIndent("", "  ")
			return enc.Encode(report)
		}
		raw, err := json.MarshalIndent(report, "", "  ")
		if err != nil {
			return err
		}
		return docs.WriteAudit(*out, append(raw, '\n'))
	}
	if cmd == "prompt-read" {
		prompt, err := docs.ReadPrompt(dir, *path)
		if err != nil {
			return err
		}
		return json.NewEncoder(os.Stdout).Encode(prompt)
	}
	if cmd == "prompt-history" {
		history, err := docs.PromptHistory(dir, *path)
		if err != nil {
			return err
		}
		return json.NewEncoder(os.Stdout).Encode(history)
	}
	if cmd == "archivist" {
		return runArchivist(dir, docs.ArchivistOptions{Work: *work, Pending: *pending, Verify: *verify})
	}
	actor := *as
	if actor == "" {
		actor = "agent"
		if cmd == "approve" || cmd == "reject" {
			return errors.New("say who decides: -as NAME")
		}
	}
	if actor == docs.ToolActor {
		return fmt.Errorf("the name %q belongs to the tool", docs.ToolActor)
	}
	p, err := docs.Open(dir)
	if err != nil {
		return err
	}
	defer p.Close()
	switch cmd {
	case "prompt-adopt":
		if !filepath.IsLocal(*path) {
			return errors.New("set -path to an existing Markdown file inside the project")
		}
		full := filepath.Join(dir, *path)
		full, err := filepath.Abs(full)
		if err != nil {
			return err
		}
		rel, err := filepath.Rel(p.Root(), full)
		if err != nil {
			return err
		}
		d, err := p.AdoptPrompt(rel, actor)
		if err != nil {
			return err
		}
		fmt.Printf("%s@%d %s\n", d.ID, d.Rev, d.Path)
	case "new", "adopt":
		full, err := filepath.Abs(filepath.Join(dir, *path))
		if err != nil {
			return err
		}
		rel, err := filepath.Rel(p.Root(), full)
		if err != nil {
			return err
		}
		create := p.Create
		if cmd == "adopt" {
			create = p.Adopt
		}
		d, err := create(*kind, *work, rel, docs.SplitRefs(*from), actor)
		if err != nil {
			return err
		}
		fmt.Printf("%s@1 %s\n", d.ID, d.Path)
		if cmd == "adopt" && onRevision != nil {
			onRevision(p.Root(), d.WorkID)
		}
	case "revise":
		d, err := p.Revise(arg, *base, *change, actor)
		if err != nil {
			return err
		}
		fmt.Printf("%s@%d %s\n", d.ID, d.Rev, d.Path)
		if onRevision != nil {
			onRevision(p.Root(), d.WorkID)
		}
	case "check":
		return checkAll(p, arg)
	case "approve":
		return p.Decide(arg, *rev, true, *reason, actor)
	case "reject":
		if *reason == "" {
			return errors.New("-reason is required")
		}
		return p.Decide(arg, *rev, false, *reason, actor)
	case "status":
		for _, d := range p.Docs() {
			fmt.Printf("%-9s  %s@%d  %s  %s\n", p.State(d), d.ID, d.Rev, d.WorkID, d.Path)
		}
	case "ready":
		findings, err := p.Reconcile(docs.ArchivistOptions{Work: arg, Verify: true})
		if err != nil {
			return err
		}
		if len(findings) != 0 {
			return fmt.Errorf("not ready: %s: %s", findings[0].Path, findings[0].Note)
		}
		if problems := p.Ready(arg); len(problems) > 0 {
			return errors.New("not ready:\n  " + strings.Join(problems, "\n  "))
		}
		fmt.Println("ready for part two")
	default:
		return fmt.Errorf("unknown command %q\n%s", cmd, usage)
	}
	return nil
}

func runArchivist(dir string, options docs.ArchivistOptions) error {
	root, err := filepath.Abs(dir)
	if err != nil {
		return err
	}
	for _, name := range []string{".sdd", ".sdd/journal.jsonl", ".sdd/lock"} {
		info, err := os.Lstat(filepath.Join(root, name))
		if os.IsNotExist(err) {
			if name == ".sdd/lock" {
				continue
			}
			if name == ".sdd/journal.jsonl" {
				return fmt.Errorf("cannot open archivist journal: %w", err)
			}
			return nil // an uninitialized project has no managed documents
		}
		if err != nil {
			return err
		}
		if info.Mode()&os.ModeSymlink != 0 || name == ".sdd" && !info.IsDir() ||
			name != ".sdd" && !info.Mode().IsRegular() {
			return fmt.Errorf("cannot open archivist journal: %s is not a local journal entry", name)
		}
	}
	open := docs.Open
	if options.Verify {
		open = docs.OpenForVerification
	}
	project, err := open(root)
	if err != nil {
		return err
	}
	defer project.Close()
	findings, err := project.Reconcile(options)
	if err != nil {
		return err
	}
	for _, f := range findings {
		fmt.Printf("%s: %s\n", f.Path, f.Note)
	}
	if options.Verify && len(findings) != 0 {
		return fmt.Errorf("%d unresolved passport finding(s)", len(findings))
	}
	return nil
}

func wakeArchivist(dir, work string) {
	if os.Getenv("SHAPITO_PAPERS") == "1" {
		return // factory transitions drain these checks before committing
	}
	exe, err := os.Executable()
	if err != nil {
		return
	}
	cmd := exec.Command(exe, "archivist", "-pending", "-work", work)
	cmd.Dir = dir
	cmd.SysProcAttr = &syscall.SysProcAttr{Setsid: true}
	if cmd.Start() == nil {
		_ = cmd.Process.Release()
	}
}

func checkAll(p *docs.Project, id string) error {
	list := p.Docs()
	if id != "" {
		d, err := p.Doc(id)
		if err != nil {
			return err
		}
		list = []*docs.Doc{d}
	}
	failed := 0
	for _, d := range list {
		notes, err := p.Check(d)
		if err != nil {
			return err
		}
		if len(notes) > 0 {
			failed++
		}
		for _, n := range notes {
			fmt.Printf("%s@%d: %s\n", d.ID, d.Rev, n)
		}
	}
	if failed > 0 {
		return fmt.Errorf("%d document(s) with problems", failed)
	}
	fmt.Println("ok")
	return nil
}
