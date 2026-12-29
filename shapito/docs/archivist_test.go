package docs

import (
	"bytes"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestArchivistReconcilesWorkingDocuments(t *testing.T) {
	p := newArchiveProject(t)
	work := adoptForArchive(t, p, "report.md", "work", []byte("original\n"), nil)
	shared := adoptForArchive(t, p, "shared.md", "project", []byte("shared\n"), nil)
	saveForArchive(t, p, work.Path, []byte("original\n"))
	if notes, err := p.Reconcile(ArchivistOptions{}); len(notes) != 0 || err != nil {
		t.Fatalf("repair: %v (%v)", notes, err)
	}
	got, _ := os.ReadFile(filepath.Join(p.root, work.Path))
	if !bytes.Equal(got, work.render([]byte("original\n"))) {
		t.Fatal("lost passport was not restored")
	}
	saveForArchive(t, p, work.Path, work.render([]byte("updated\n")))
	saveForArchive(t, p, shared.Path, shared.render([]byte("draft\n")))
	notes, err := p.Reconcile(ArchivistOptions{})
	if err != nil || len(notes) != 1 || notes[0].ID != shared.ID {
		t.Fatalf("want one shared-document finding: %v (%v)", notes, err)
	}
	revised, _ := p.Doc(work.ID)
	draft, _ := p.Doc(shared.ID)
	if revised.Rev != 2 || revised.accepted() || draft.Rev != 1 {
		t.Fatalf("wrong states: revision %d accepted %v and shared revision %d",
			revised.Rev, revised.accepted(), draft.Rev)
	}
	events := len(p.events)
	if _, err := p.Reconcile(ArchivistOptions{}); err != nil || len(p.events) != events {
		t.Fatalf("unchanged sweep appended events: %d to %d (%v)", events, len(p.events), err)
	}
}

func TestArchivistRecognizesMovesAndReportsDuplicatesAndStaleInputs(t *testing.T) {
	p := newArchiveProject(t)
	input := adoptForArchive(t, p, "input.md", "work", []byte("input\n"), nil)
	use := adoptForArchive(t, p, "use.md", "work", []byte("depends\n"), []string{input.ID + "@1"})
	if err := os.Rename(filepath.Join(p.root, input.Path), filepath.Join(p.root, "moved.md")); err != nil {
		t.Fatal(err)
	}
	if notes, err := p.Reconcile(ArchivistOptions{Work: "work"}); err != nil || len(notes) != 0 {
		t.Fatalf("move: %v (%v)", notes, err)
	}
	moved, _ := p.Doc(input.ID)
	if moved.Path != "moved.md" || moved.Rev != 1 {
		t.Fatalf("wrong move: %s@%d", moved.Path, moved.Rev)
	}
	if notes, err := p.Check(moved); err != nil || len(notes) != 0 {
		t.Fatalf("check after move: %v (%v)", notes, err)
	}
	saveForArchive(t, p, "copy.md", moved.render([]byte("input\n")))
	saveForArchive(t, p, moved.Path, moved.render([]byte("updated\n")))
	notes, err := p.Reconcile(ArchivistOptions{Work: "work"})
	if err != nil || len(notes) != 2 || notes[0].ID != use.ID ||
		!strings.Contains(notes[0].Note, "outdated") || notes[1].Path != "copy.md" {
		t.Fatalf("want stale input and duplicate: %v (%v)", notes, err)
	}
}

func TestArchivistFollowsAssetWithPassportInJournal(t *testing.T) {
	p := newArchiveProject(t)
	body := []byte{0x89, 0x50, 0x4e, 0x47}
	asset := adoptForArchive(t, p, "asset.png", "work", body, nil)
	if err := os.Rename(filepath.Join(p.root, asset.Path), filepath.Join(p.root, "moved.png")); err != nil {
		t.Fatal(err)
	}
	if notes, err := p.Reconcile(ArchivistOptions{}); err != nil || len(notes) != 0 {
		t.Fatalf("asset move: %v (%v)", notes, err)
	}
	moved, _ := p.Doc(asset.ID)
	raw, err := os.ReadFile(filepath.Join(p.root, moved.Path))
	if err != nil || !bytes.Equal(raw, body) || moved.Path != "moved.png" || moved.Rev != 1 {
		t.Fatalf("wrong moved asset: %s@%d: %v", moved.Path, moved.Rev, err)
	}
}

func TestArchivistDoesNotChangePassportStorageOnMove(t *testing.T) {
	p := newArchiveProject(t)
	body := []byte("asset body\n")
	asset := adoptForArchive(t, p, "asset.txt", "work", body, nil)
	if err := os.Remove(filepath.Join(p.root, asset.Path)); err != nil {
		t.Fatal(err)
	}
	destination := "asset.md"
	candidate := asset.passport.render(body)
	saveForArchive(t, p, destination, candidate)
	findings, err := p.Reconcile(ArchivistOptions{})
	if err != nil || len(findings) == 0 {
		t.Fatalf("want unresolved move: %v (%v)", findings, err)
	}
	registered, _ := p.Doc(asset.ID)
	got, err := os.ReadFile(filepath.Join(p.root, destination))
	if err != nil || registered.Path != asset.Path || !bytes.Equal(got, candidate) {
		t.Fatalf("move changed storage: %s (%v)", registered.Path, err)
	}
}

func TestArchivistChecksNewInputsInTheSameScopedPass(t *testing.T) {
	p := newArchiveProject(t)
	report := adoptForArchive(t, p, "report.md", "work", []byte("report\n"), nil)
	input := adoptForArchive(t, p, "input.md", "other", []byte("baseline\n"), nil)
	updated := report.passport
	updated.From = []string{input.ID + "@1"}
	saveForArchive(t, p, report.Path, updated.render([]byte("updated report\n")))
	saveForArchive(t, p, input.Path, input.render([]byte("unrecorded edit\n")))
	findings, err := p.Reconcile(ArchivistOptions{Work: "work"})
	if err != nil || len(findings) != 1 || findings[0].ID != input.ID ||
		!strings.Contains(findings[0].Note, "differ from the registered revision") {
		t.Fatalf("want a finding for the new input's unrecorded edit: %v (%v)", findings, err)
	}
}

func newArchiveProject(t *testing.T) *Project {
	t.Helper()
	root := t.TempDir()
	if err := Init(root); err != nil {
		t.Fatal(err)
	}
	p, err := Open(root)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(p.Close)
	return p
}

func adoptForArchive(t *testing.T, p *Project, path, work string, body []byte, from []string) *Doc {
	t.Helper()
	saveForArchive(t, p, path, body)
	doc, err := p.Adopt("report", work, path, from, "author")
	if err != nil {
		t.Fatal(err)
	}
	return doc
}

func saveForArchive(t *testing.T, p *Project, path string, body []byte) {
	t.Helper()
	if err := writeFile(filepath.Join(p.root, path), body); err != nil {
		t.Fatal(err)
	}
}
