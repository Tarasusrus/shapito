package docs

import (
	"bytes"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"slices"
	"strings"
)

const passportCheck = "passport"

type ArchivistFinding struct {
	Path string `json:"path"`
	ID   string `json:"id,omitempty"`
	Note string `json:"note"`
}

type ArchivistOptions struct {
	Work    string
	Pending bool
	Verify  bool
}

type workingDocument struct {
	pass passport
	body []byte
	raw  []byte
}

// Reconcile checks the worktree against this project's journal while holding
// its ordinary document lock. Verification makes no changes.
func (p *Project) Reconcile(options ArchivistOptions) ([]ArchivistFinding, error) {
	if options.Pending && options.Verify {
		return nil, errors.New("archivist: choose either -pending or -verify")
	}
	list, byID := p.docs()
	paths := map[string]workingDocument{}
	byPath := map[string]*Doc{}
	for _, doc := range list {
		if !doc.archived {
			byPath[doc.Path] = doc
		}
	}
	latest := map[string]event{}
	previousPaths := map[string]event{}
	contents := map[string]event{}
	conflicted := map[string]bool{}
	for _, e := range p.events {
		if e.Type == "checked" && e.Check == passportCheck {
			latest[e.ID] = e
		}
		if e.Type == "checked" && e.Check == "passport-path" {
			previousPaths[e.Path] = e
		}
		if d := byID[e.ID]; d != nil && e.Rev == d.Rev && (e.Type == "created" || e.Type == "revised") {
			if prev, ok := contents[e.ID]; ok &&
				(prev.Content != e.Content || !slices.Equal(prev.Pass.From, e.Pass.From)) {
				conflicted[e.ID] = true
			}
			contents[e.ID] = e
		}
	}
	selected := selectedDocuments(byID, options.Work)
	locations := map[string][]string{}
	var pathsToRead []string
	if !options.Pending {
		var err error
		pathsToRead, err = p.archivistPaths()
		if err != nil {
			return nil, err
		}
	}
	var assets map[int64]map[string]string
	if !options.Pending {
		assets = p.missingAssets(list)
	}
	var findings []ArchivistFinding
	pathNotes := map[string]ArchivistFinding{}
	for _, path := range pathsToRead {
		if path == "" || path == ".sdd" || strings.HasPrefix(path, ".sdd/") || byPath[path] != nil {
			continue
		}
		if !inlinePassport(path) {
			if id, file := p.matchAsset(path, assets); id != "" {
				locations[id] = append(locations[id], path)
				paths[path] = file
			}
			continue
		}
		doc, err := p.readWorkingDocument(path)
		if err != nil || doc.pass.ID == "" {
			if managedPath(path, options.Work) {
				pathNotes[path] = ArchivistFinding{path, "", "managed document has no registered passport"}
			}
			continue
		}
		if other := byID[doc.pass.ID]; other != nil && !other.archived {
			locations[doc.pass.ID] = append(locations[doc.pass.ID], path)
			paths[path] = doc
		} else if options.Work == "" || doc.pass.WorkID == options.Work || managedPath(path, options.Work) {
			pathNotes[path] = ArchivistFinding{path, doc.pass.ID, "passport is absent from this journal"}
		}
	}

	// First reconcile paths and publish working revisions. Check dependencies
	// only after every change in this pass is visible in the journal.
	notes := map[string][]string{}
	for _, doc := range list {
		if doc.archived || !selected[doc.ID] || options.Pending && currentPassportCheck(latest[doc.ID], doc) {
			continue
		}
		path := doc.Path
		working, err := p.readWorkingDocument(path)
		matches := locations[doc.ID]
		if errors.Is(err, os.ErrNotExist) && len(matches) == 1 && !options.Verify &&
			inlinePassport(path) == inlinePassport(matches[0]) &&
			(!inlinePassport(path) || sameIdentity(doc, paths[matches[0]])) {
			path = matches[0]
			if err := p.append(event{Type: "moved", Actor: ToolActor, ID: doc.ID, WorkID: doc.WorkID,
				Rev: doc.Rev, Content: doc.content, Path: path}); err != nil {
				return nil, err
			}
			doc.Path = path
			working, err = paths[path], nil
			matches = nil
		}
		if errors.Is(err, os.ErrNotExist) && len(matches) == 1 && options.Verify {
			notes[doc.ID] = append(notes[doc.ID], "registered file was moved to "+matches[0])
		}
		for _, duplicate := range matches {
			if selected[doc.ID] {
				pathNotes[duplicate] = ArchivistFinding{duplicate, doc.ID, "duplicate or unresolved passport location"}
			}
		}
		if err != nil {
			notes[doc.ID] = append(notes[doc.ID], fmt.Sprintf("cannot read registered file: %v", err))
			continue
		}
		issues, err := p.reconcileDocument(doc, working, conflicted[doc.ID], options.Verify || options.Pending)
		if err != nil {
			return nil, err
		}
		notes[doc.ID] = append(notes[doc.ID], issues...)
	}

	current, currentByID := p.docs()
	originalScope := selected
	if options.Work != "" && !options.Pending && !options.Verify {
		selected = selectedDocuments(currentByID, options.Work)
	}
	for _, doc := range current {
		if doc.archived || !selected[doc.ID] || options.Pending && currentPassportCheck(latest[doc.ID], doc) {
			continue
		}
		problems := append(notes[doc.ID], p.stale(doc)...)
		if !originalScope[doc.ID] {
			// An edit added this input. Check its working bytes before
			// treating the newly referenced revision as current.
			working, err := p.readWorkingDocument(doc.Path)
			if err != nil {
				problems = append(problems, fmt.Sprintf("cannot read registered file: %v", err))
			} else {
				issues, err := p.reconcileDocument(doc, working, conflicted[doc.ID], true)
				if err != nil {
					return nil, err
				}
				problems = append(problems, issues...)
			}
		}
		if _, err := p.text(doc.content); err != nil {
			problems = append(problems, fmt.Sprintf("recorded revision is unreadable: %v", err))
		}
		for _, note := range problems {
			if selected[doc.ID] {
				findings = append(findings, ArchivistFinding{doc.Path, doc.ID, note})
			}
		}
		prev := latest[doc.ID]
		if options.Verify || currentPassportCheck(prev, doc) && slices.Equal(prev.Notes, problems) {
			continue
		}
		ok := len(problems) == 0
		if err := p.append(event{Type: "checked", Check: passportCheck, Actor: ToolActor,
			ID: doc.ID, WorkID: doc.WorkID, Rev: doc.Rev, Content: doc.content, OK: &ok, Notes: problems}); err != nil {
			return nil, err
		}
	}
	for _, path := range pathsToRead {
		if note, exists := pathNotes[path]; exists {
			findings = append(findings, note)
			prev := previousPaths[path]
			if !options.Verify && (prev.ID != note.ID || !slices.Equal(prev.Notes, []string{note.Note})) {
				ok := false
				if err := p.append(event{Type: "checked", Check: "passport-path", Actor: ToolActor,
					ID: note.ID, Path: path, WorkID: options.Work, OK: &ok, Notes: []string{note.Note}}); err != nil {
					return nil, err
				}
			}
		}
	}
	if !options.Verify && !options.Pending {
		paths := make([]string, 0, len(previousPaths))
		for path := range previousPaths {
			paths = append(paths, path)
		}
		slices.Sort(paths)
		for _, path := range paths {
			prev := previousPaths[path]
			if _, stillOpen := pathNotes[path]; stillOpen || prev.OK == nil || *prev.OK ||
				options.Work != "" && prev.WorkID != options.Work && !selected[prev.ID] {
				continue
			}
			ok := true
			if err := p.append(event{Type: "checked", Check: "passport-path", Actor: ToolActor,
				ID: prev.ID, Path: path, WorkID: prev.WorkID, OK: &ok}); err != nil {
				return nil, err
			}
		}
	}
	return findings, nil
}

func (p *Project) reconcileDocument(doc *Doc, file workingDocument, conflict, verify bool) ([]string, error) {
	if file.pass.ID != "" && file.pass.ID != doc.ID {
		if _, err := p.Doc(file.pass.ID); err == nil {
			return []string{"file contains the passport of another document"}, nil
		}
	}
	from := file.pass.From
	if file.pass.Schema == 0 && file.pass.ID == "" {
		from = doc.From // a deleted header has no author-supplied inputs
	}
	changed := conflict || digest(file.body) != doc.content || !slices.Equal(from, doc.From)
	if changed && (doc.WorkID == "project" || doc.Kind == "prompt" || verify) {
		if conflict {
			return []string{"this revision has conflicting recorded content"}, nil
		}
		return []string{"working text or inputs differ from the registered revision"}, nil
	}
	if changed {
		if err := p.refsExist(from); err != nil {
			return []string{err.Error()}, nil
		}
		if unchanged, err := p.stillCurrent(doc.Path, file.raw); err != nil || !unchanged {
			return []string{"file changed during the scan; repeat after saving"}, nil
		}
		_, err := p.reviseBody(doc, file.body, from, ToolActor, nil)
		return nil, err
	}
	if inlinePassport(doc.Path) && !bytes.Equal(file.raw, doc.passport.render(file.body)) {
		if verify {
			return []string{"passport fields differ from the journal"}, nil
		}
		if unchanged, err := p.stillCurrent(doc.Path, file.raw); err != nil || !unchanged {
			return []string{"file changed during the scan; repeat after saving"}, nil
		}
		return nil, writeFile(filepath.Join(p.root, doc.Path), doc.passport.render(file.body))
	}
	return nil, nil
}

func (p *Project) stillCurrent(path string, raw []byte) (bool, error) {
	current, err := p.readWorkingDocument(path)
	return bytes.Equal(current.raw, raw), err
}

func currentPassportCheck(e event, doc *Doc) bool {
	return e.Rev == doc.Rev && e.Content == doc.content
}

func sameIdentity(doc *Doc, working workingDocument) bool {
	return working.pass.ID == doc.ID && working.pass.Created == doc.Created &&
		working.pass.Kind == doc.Kind && working.pass.WorkID == doc.WorkID
}

func (p *Project) missingAssets(list []*Doc) map[int64]map[string]string {
	assets := map[int64]map[string]string{}
	for _, doc := range list {
		if doc.archived || inlinePassport(doc.Path) {
			continue
		}
		if _, err := os.Lstat(filepath.Join(p.root, doc.Path)); !errors.Is(err, os.ErrNotExist) {
			continue
		}
		body, err := p.text(doc.content)
		if err != nil {
			continue
		}
		size := int64(len(body))
		if assets[size] == nil {
			assets[size] = map[string]string{}
		}
		id := doc.ID
		if _, exists := assets[size][doc.content]; exists {
			id = "" // two known files shared these bytes
		}
		assets[size][doc.content] = id
	}
	return assets
}

func (p *Project) matchAsset(path string, assets map[int64]map[string]string) (string, workingDocument) {
	if len(assets) == 0 {
		return "", workingDocument{}
	}
	full, err := localFile(p.root, path)
	if err != nil {
		return "", workingDocument{}
	}
	info, err := os.Stat(full)
	if err != nil || assets[info.Size()] == nil {
		return "", workingDocument{}
	}
	file, err := p.readWorkingDocument(path)
	if err != nil {
		return "", workingDocument{}
	}
	return assets[info.Size()][digest(file.body)], file
}

func selectedDocuments(byID map[string]*Doc, work string) map[string]bool {
	selected := map[string]bool{}
	var add func(*Doc)
	add = func(d *Doc) {
		if d == nil || selected[d.ID] {
			return
		}
		selected[d.ID] = true
		for _, ref := range d.From {
			id, _, _ := parseRef(ref)
			add(byID[id])
		}
	}
	for _, d := range byID {
		if work == "" || d.WorkID == work {
			add(d)
		}
	}
	return selected
}

func managedPath(path, work string) bool {
	for _, root := range []string{"docs/shapito/", "shapito-docs/"} {
		rel, ok := strings.CutPrefix(path, root)
		if !ok {
			continue
		}
		folder, _, ok := strings.Cut(rel, "/")
		return ok && (work == "" || folder == work)
	}
	return false
}

func (p *Project) archivistPaths() ([]string, error) {
	if _, err := os.Lstat(filepath.Join(p.root, ".git")); err == nil {
		raw, err := gitOutput(p.root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
		if err != nil {
			return nil, err
		}
		paths := strings.Split(strings.TrimSuffix(string(raw), "\x00"), "\x00")
		slices.Sort(paths)
		return slices.Compact(paths), nil
	}
	var paths []string
	err := filepath.WalkDir(p.root, func(path string, d fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if d.IsDir() && (d.Name() == ".sdd" || d.Name() == ".git") {
			return fs.SkipDir
		}
		if d.Type().IsRegular() {
			rel, err := filepath.Rel(p.root, path)
			if err != nil {
				return err
			}
			paths = append(paths, rel)
		}
		return nil
	})
	return paths, err
}

func (p *Project) readWorkingDocument(path string) (workingDocument, error) {
	var doc workingDocument
	full, err := localFile(p.root, path)
	if err != nil {
		return doc, err
	}
	doc.raw, err = os.ReadFile(full)
	if err != nil {
		return doc, err
	}
	if !inlinePassport(path) {
		doc.body = doc.raw
		return doc, nil
	}
	doc.pass, doc.body, err = parse(doc.raw)
	if err != nil && !bytes.HasPrefix(doc.raw, []byte("---")) {
		doc.body, err = doc.raw, nil
	}
	return doc, err
}

func inlinePassport(path string) bool {
	return strings.EqualFold(filepath.Ext(path), ".md")
}

// Adopt registers an existing artifact. The passport of a non-Markdown
// artifact lives in the journal and its original bytes stay in place.
func (p *Project) Adopt(kind, work, path string, from []string, actor string) (*Doc, error) {
	if kind == "prompt" {
		return nil, errors.New("use prompt-adopt to register a model instruction")
	}
	full, err := localFile(p.root, path)
	if err != nil {
		return nil, err
	}
	body, err := os.ReadFile(full)
	if err != nil {
		return nil, err
	}
	if inlinePassport(path) && bytes.HasPrefix(body, []byte("---")) {
		return nil, fmt.Errorf("%s already has front matter", path)
	}
	if inlinePassport(path) {
		body = bytes.ReplaceAll(body, []byte("\r\n"), []byte("\n"))
	}
	return p.create(kind, work, path, from, actor, body, true)
}
