package main

import (
	"bytes"

	"golang.org/x/mod/modfile"
	"golang.org/x/mod/module"
	"mvdan.cc/sh/v3/syntax"
)

type workerRequirement struct {
	Path    string
	Version string
}

type workerReplacement struct {
	Path        string
	Version     string
	Destination string
	Local       bool
}

type auxiliaryFacts struct {
	ID           string
	Status       string
	Module       string
	Requirements []workerRequirement
	Replacements []workerReplacement
	Uses         []string
}

func parseAuxiliary(id, kind string, source []byte) auxiliaryFacts {
	facts := auxiliaryFacts{ID: id, Status: "invalid", Requirements: []workerRequirement{},
		Replacements: []workerReplacement{}, Uses: []string{}}
	var replacements []*modfile.Replace
	switch kind {
	case "module":
		file, err := modfile.Parse("go.mod", source, nil)
		if err != nil || file.Module == nil || module.CheckImportPath(file.Module.Mod.Path) != nil {
			return facts
		}
		facts.Module = file.Module.Mod.Path
		for _, requirement := range file.Require {
			facts.Requirements = append(facts.Requirements,
				workerRequirement{requirement.Mod.Path, requirement.Mod.Version})
		}
		replacements = file.Replace
	case "workspace":
		file, err := modfile.ParseWork("go.work", source, nil)
		if err != nil {
			return facts
		}
		for _, use := range file.Use {
			facts.Uses = append(facts.Uses, use.Path)
		}
		replacements = file.Replace
	case "shell":
		if _, err := syntax.NewParser(syntax.Variant(syntax.LangBash)).Parse(bytes.NewReader(source), "input.sh"); err != nil {
			return facts
		}
	}
	for _, replacement := range replacements {
		facts.Replacements = append(facts.Replacements, workerReplacement{
			replacement.Old.Path, replacement.Old.Version, replacement.New.Path,
			replacement.New.Version == "",
		})
	}
	facts.Status = "ok"
	return facts
}
