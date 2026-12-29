package main

import (
	"reflect"
	"testing"
)

func TestGoLaunchKeepsBareScriptOperandForFixedDirectory(t *testing.T) {
	facts := parseGoSource("a", []byte(`package main
import "os/exec"
func main() {
	cmd := exec.Command("python3", "helper.py")
	cmd.Dir = "/project/tools"
	cmd.Run()
	exec.CommandContext(ctx, "sh", "helper").Run()
	exec.Command("helper.py").Run()
	exec.Command("python3", "-c", "opaque").Run()
	exec.Command("python3", script).Run()
	exec.Command("python3", "").Run()
}
`))
	want := []locatedGoPath{{"helper.py", 4}, {"helper", 7}}
	if !reflect.DeepEqual(facts.Launches, want) {
		t.Fatalf("launches = %+v, want %+v", facts.Launches, want)
	}
}
