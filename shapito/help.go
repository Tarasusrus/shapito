package main

import (
	"fmt"
	"slices"
)

const kindsLine = "  -kind KIND           context, research, goal, spec, design, plan, report or prompt\n"

const adoptKindsLine = "  -kind KIND           context, research, goal, spec, design, plan or report\n"

const workLine = "  -work WORK           the work it belongs to: lowercase latin letters, digits and dashes\n"

const fromLine = "  -from ID@REV,...     revisions of the documents it is derived from\n"

const asLine = "  -as NAME             who does it, \"agent\" if not said\n"

const decideLines = "  ID                   the document\n" +
	"  -rev REV             its current revision\n" +
	"  -as NAME             who decides, required; not the author of the revision\n"

// commandHelp is what each command says about itself: how it is called, what it does, its own parameters.
var commandHelp = map[string]string{
	"init": `shapito init

Makes the current folder a Shapito project.

No parameters.`,

	"new": `shapito new -kind KIND -work WORK -path FILE.md [-from ID@REV,...] [-as NAME]

Creates a new document with a passport and registers it in the journal.

Parameters:
` + kindsLine + workLine +
		"  -path FILE.md        the Markdown file to create inside the project\n" +
		fromLine + asLine,

	"adopt": `shapito adopt -kind KIND -work WORK -path FILE [-from ID@REV,...] [-as NAME]

Registers a file that already exists as a document. For an instruction for a model use prompt-adopt.

Parameters:
` + adoptKindsLine + workLine +
		"  -path FILE           the existing file inside the project\n" +
		fromLine + asLine,

	"revise": `shapito revise ID -base REV [-change ID] [-as NAME]

Records the edited file of a document as its new revision.

Parameters:
  ID                   the document
  -base REV            the revision the edit started from
  -change ID           the approved change document; needed for an accepted shared document
` + asLine,

	"check": `shapito check [ID]

Checks the recorded revisions of documents and restores the service fields of their passports.
A sound document that needs no separate approval is accepted at once.

Parameters:
  ID                   the document to check, all documents if not said`,

	"approve": `shapito approve ID -rev REV -as NAME [-reason TEXT]

Approves the current revision of a document.

Parameters:
` + decideLines +
		"  -reason TEXT         why, kept in the journal",

	"reject": `shapito reject ID -rev REV -reason TEXT -as NAME

Rejects the current revision of a document.

Parameters:
` + decideLines +
		"  -reason TEXT         why, required",

	"status": `shapito status

Lists the documents with their state, revision, work and path.

No parameters.`,

	"prompt-adopt": `shapito prompt-adopt -path FILE.md [-as NAME]

Registers an existing instruction for a model as a prompt document.

Parameters:
  -path FILE.md        the Markdown file inside the project, without a passport
` + asLine,

	"prompt-read": `shapito prompt-read -path FILE.md

Prints a registered prompt as JSON if the file matches its recorded revision.

Parameters:
  -path FILE.md        the registered prompt, from the root of the project; run it there`,

	"prompt-history": `shapito prompt-history -path FILE.md

Prints the saved revisions of a registered prompt as JSON.

Parameters:
  -path FILE.md        the registered prompt, from the root of the project; run it there`,

	"passport-audit": `shapito passport-audit [-all-worktrees] [-out REPORT.json]

Reports which files of the Git project have passports, without changing them.

Parameters:
  -all-worktrees       look at every worktree of the repository
  -out REPORT.json     write the report to this file instead of printing it`,

	"archivist": `shapito archivist [-work WORK] [-pending | -verify]

Reconciles the documents of the project with its journal: records edited files as new revisions
(not prompts and shared documents), follows moved ones, restores passports. Prints what does not match. To only look, use -verify.

Parameters:
  -work WORK           only this work and its inputs
  -pending             only revisions that are not checked yet
  -verify              change nothing, fail if something does not match`,

	"ready": `shapito ready WORK

Says whether the documents of a work are ready for part two.

Parameters:
  WORK                 the work`,

	"do": `shapito do [NAME]

Say what is needed in the folder of a git project and the agents do it, or go on with a work.

Parameters:
  NAME                 the work to go on with, as shapito do printed it: name and number; a new work if not said`,

	"map": `shapito map

Opens the local folder map for the current Git checkout.

No parameters.`,

	"login": `shapito login [again]

Sets up logins of its own for the agents.

Parameters:
  again                log in anew even if the logins are already there`,

	"help": `shapito help [COMMAND]

Prints the list of commands, or what one command does and its parameters.

Parameters:
  COMMAND              the command to tell about`,
}

func printCommandHelp(cmd string) error {
	text, ok := commandHelp[cmd]
	if !ok {
		return fmt.Errorf("unknown command %q\n%s", cmd, usage)
	}
	_, err := fmt.Println(text)
	return err
}

// asksHelp is for the commands whose arguments do not go through the flag package.
func asksHelp(args []string) bool {
	return slices.ContainsFunc(args, func(a string) bool {
		return a == "-h" || a == "--help" || a == "-help" || a == "--h"
	})
}
