package docs

import (
	"bytes"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"unicode/utf8"
)

// Prompt holds the checked body and the reference that identifies it.
type Prompt struct {
	ID       string `json:"id"`
	Revision int    `json:"revision"`
	Body     string `json:"body"`
}

// AdoptPrompt registers an existing instruction as its first recorded revision.
func (p *Project) AdoptPrompt(path, actor string) (*Doc, error) {
	full, err := promptPath(p.root, path)
	if err != nil {
		return nil, err
	}
	body, err := os.ReadFile(full)
	if err != nil {
		return nil, err
	}
	if bytes.HasPrefix(body, []byte("---")) || !utf8.Valid(body) || len(bytes.TrimSpace(body)) == 0 {
		return nil, fmt.Errorf("%s: expected a nonempty UTF-8 prompt without a passport", path)
	}
	return p.create("prompt", "shapito-prompts", path, nil, actor, body, true)
}

func promptPath(root, path string) (string, error) {
	if filepath.Ext(path) != ".md" {
		return "", fmt.Errorf("%s: prompt must be a Markdown file in the package", path)
	}
	return localFile(root, path)
}

func localFile(root, path string) (string, error) {
	if !filepath.IsLocal(path) {
		return "", fmt.Errorf("%s: expected a path inside the project", path)
	}
	root, err := filepath.EvalSymlinks(root)
	if err != nil {
		return "", err
	}
	full := filepath.Join(root, path)
	resolved, err := filepath.EvalSymlinks(full)
	if err != nil {
		return "", err
	}
	if resolved != full {
		return "", fmt.Errorf("%s: prompt path uses a symbolic link", path)
	}
	info, err := os.Stat(full)
	if err != nil {
		return "", err
	}
	if !info.Mode().IsRegular() {
		return "", fmt.Errorf("%s: prompt is not a regular file", path)
	}
	return full, nil
}

func promptDoc(root, path string) (*Project, *Doc, error) {
	root, err := filepath.Abs(root)
	if err != nil {
		return nil, nil, err
	}
	root, err = filepath.EvalSymlinks(root)
	if err != nil {
		return nil, nil, err
	}
	p := &Project{root: root}
	if err := p.load(false); err != nil {
		return nil, nil, err
	}
	for _, d := range p.Docs() {
		if d.Kind == "prompt" && d.Path == filepath.ToSlash(filepath.Clean(path)) {
			return p, d, nil
		}
	}
	return nil, nil, fmt.Errorf("%s: no prompt passport registered in %s", path, p.journal())
}

// ReadPrompt reads the exact package journal without repairing files or searching
// parent folders. It returns the bytes it checked, without passport metadata.
func ReadPrompt(root, path string) (Prompt, error) {
	p, d, err := promptDoc(root, path)
	if err != nil {
		return Prompt{}, err
	}
	full, err := promptPath(p.root, path)
	if err != nil {
		return Prompt{}, err
	}
	raw, err := os.ReadFile(full)
	if err != nil {
		return Prompt{}, err
	}
	registered, err := p.text(d.content)
	if err != nil {
		return Prompt{}, err
	}
	if !bytes.Equal(raw, d.passport.render(registered)) {
		return Prompt{}, fmt.Errorf("%s: passport or text differs from registered %s@%d", path, d.ID, d.Rev)
	}
	if strings.TrimSpace(string(registered)) == "" {
		return Prompt{}, fmt.Errorf("%s: registered prompt is empty", path)
	}
	return Prompt{ID: d.ID, Revision: d.Rev, Body: string(registered)}, nil
}

// PromptRevision identifies a saved text in the passport's revision store.
type PromptRevision struct {
	ID       string `json:"id"`
	Revision int    `json:"revision"`
	Time     string `json:"time"`
	Object   string `json:"object"`
}

func PromptHistory(root, path string) ([]PromptRevision, error) {
	p, d, err := promptDoc(root, path)
	if err != nil {
		return nil, err
	}
	var result []PromptRevision
	for _, e := range p.events {
		if e.ID == d.ID && (e.Type == "created" || e.Type == "revised") {
			result = append(result, PromptRevision{e.ID, e.Rev, e.Time, p.object(e.Content)})
		}
	}
	return result, nil
}
