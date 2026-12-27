// recorder runs one sandbox and records its output line by line while it works.
// No record, no work: it starts nothing it cannot record and stops what it can no longer record.
// Order on stdin: {"dir", "deadline_sec", "info", "secrets", "argv"}. Exit: the child's code, 90 not started, 91 stopped for lack of a record.
package main

import (
	"bufio"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"sync"
	"sync/atomic"
	"syscall"
	"time"

	"github.com/Tarasusrus/shapito/shapito/record"
)

type order struct {
	Dir      string      `json:"dir"`
	Deadline int         `json:"deadline_sec"`
	Info     record.Info `json:"info"`
	Secrets  []string    `json:"secrets"`
	Argv     []string    `json:"argv"`
	Brief    string      `json:"brief"`
}

func refuse(err error) {
	if err != nil {
		fmt.Fprintln(os.Stderr, "not started:", err)
		os.Exit(90)
	}
}

func main() {
	var o order
	refuse(json.NewDecoder(os.Stdin).Decode(&o))
	rec, err := record.New(o.Secrets...)
	refuse(err)
	run, err := rec.Create(o.Dir, record.Start{Info: o.Info, Brief: []byte(o.Brief)})
	refuse(err)
	// Held while this process lives: a run without an end and with a free lock died with its factory.
	lock, err := os.Create(filepath.Join(o.Dir, "alive"))
	refuse(err)
	refuse(syscall.Flock(int(lock.Fd()), syscall.LOCK_EX))
	refuse(run.Begin(time.Now().Add(time.Duration(o.Deadline) * time.Second)))

	c := exec.Command(o.Argv[0], o.Argv[1:]...)
	out, err := c.StdoutPipe()
	refuse(err)
	errs, err := c.StderrPipe()
	refuse(err)
	if err := c.Start(); err != nil {
		_ = run.End("not-started", nil)
		refuse(err)
	}
	// Nobody waits for the result any more: do not let the agent work for no one.
	var orphan atomic.Bool
	parent := os.Getppid()
	go func() {
		for range time.Tick(500 * time.Millisecond) {
			if os.Getppid() != parent {
				orphan.Store(true)
				_ = c.Process.Kill()
				return
			}
		}
	}()
	var once sync.Once
	var lost error
	var wg sync.WaitGroup
	take := func(r io.Reader, from record.Source) {
		defer wg.Done()
		b := bufio.NewReader(r)
		for {
			line, err := b.ReadString('\n')
			if line != "" {
				if e := run.Output(from, trim(line)); e != nil {
					once.Do(func() { lost = e; _ = c.Process.Kill() })
				}
			}
			if err != nil {
				return
			}
		}
	}
	wg.Add(2)
	go take(out, record.Program)
	go take(errs, record.Bench) // the sandbox and the program share stderr
	wg.Wait()
	_ = c.Wait()
	code := c.ProcessState.ExitCode()
	if lost != nil {
		_ = run.End("record-failed", &code)
		fmt.Fprintln(os.Stderr, "stopped, cannot record:", lost)
		os.Exit(91)
	}
	if orphan.Load() {
		os.Exit(92) // no end in the record: the next run reports this one as lost
	}
	if err := run.End("exited", &code); err != nil {
		fmt.Fprintln(os.Stderr, "cannot record the end:", err)
		os.Exit(91)
	}
	if code < 0 {
		code = 92
	}
	os.Exit(code)
}

func trim(s string) string {
	for len(s) > 0 && (s[len(s)-1] == '\n' || s[len(s)-1] == '\r') {
		s = s[:len(s)-1]
	}
	return s
}
