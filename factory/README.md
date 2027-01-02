# The factory

Takes an order the owner agreed to, has it done by agents in sandboxes, and brings back work that passed its checks.
It executes and decides nothing. If something is missing from the order, it stops and asks.

## Install

A Mac with Apple Silicon, 8 GB of free space, Python 3.9+ and git (`xcode-select --install`). One command, about five minutes:

```
curl -fsSL https://github.com/Tarasusrus/shapito/releases/latest/download/install.sh | bash
```

It puts everything into `~/.shapito` and one link into `~/.local/bin`. Dagu, microsandbox and Go are
downloaded from their authors and are not run unless the checksum agrees; the agent programs come from npm in fixed versions. Your own Dagu, Claude and Codex are not touched.
To remove Shapito, delete these two; the logins are the `shapito-claude` item of the keychain and `~/.codex-shapito`.

## Folder map

Run `shapito map` inside a Git checkout and open the printed link. See the [map guide](project_map/README.md) for refresh behavior and extension exercises.

## Log in

```
shapito login
```

The agents use your subscriptions, but through logins of their own: the ones you work with are never read. You need a Claude and a ChatGPT subscription and both programs
([Claude Code](https://claude.com/claude-code), [Codex](https://github.com/openai/codex)): one agent writes, one of the other maker checks.
The keys stay in the keychain and in `~/.codex-shapito`; a sandbox gets a stand-in.

## Work

```
cd your-git-project
shapito do            # say what is needed, in Russian for now
shapito do NAME       # go on with a work that was left or cut off
```

You say what is needed, read back what will be done and how it will be checked, and answer «да». The agents work on a copy
of your last commit. What you take appears as one commit on a branch `shapito/NAME`; your files and your branch stay as they are.
A big idea is not built at once. A scout looks at the project, you agree to one page with the goal, then to the requirements; another agent checks them in between.
The requirements come as a branch with documents. After another yes they are cut into parts, the first part is designed and cut into tasks; you see the list, say yes, and the tasks are built one on top of the other. You look at a finished part, then the next one begins.
Out of the box the sandbox can check projects in Go, Python and JavaScript without outside packages. There is no network inside,
so a project that must download its packages is not supported yet.

## What is where

| File | What it does |
|---|---|
| `ask.py` | The door for a person: the talk, the yes, the work, a question on the way back |
| `understand.md`, `understand.py` | The agent that understands the request. It has no tools |
| `talk.py` | Holds the talk. Only this program writes down the owner's yes |
| `order.py` | The door of the factory: no agreed order, no work |
| `dags/` | The processes, run by [Dagu](https://github.com/dagu-org/dagu): light, normal, strict, `path-spec` for requirements, `path-story` for one part of them and `path-task` for one task of a part |
| `step.py`, `roles/`, `tools.json` | One step: a role, what it may do, its sandbox, its record |
| `guest/` | What runs inside the sandbox ([microsandbox](https://github.com/superradcompany/microsandbox)) |
| `rules.py` | Says what holds each restriction of a role: a program, nothing yet, or only a request |
| `papers.py` | Makes documents of the agents' drafts and writes down the owner's yes in them |
| `plan.py` | From requirements to parts, a design and tasks: checks that no criterion is lost, builds the tasks in order |
| `effort.json`, `effort.py` | How many reviews, how deep a model thinks and which model writes, by the price of a mistake |
| `strategy.json`, `instruments.py` | Which role must use which [instrument](../instruments/README.md); without its receipt the work is refused |
| `rejoin.py`, `merge.py`, `said.py` | An old test in the way, handing over, the owner's words on a return |
| `place.py`, `place.sh` | Where everything lies. Runs are kept in `~/.shapito/factory`, never in the repository |
| `setup.sh`, `image/setup.sh`, `login.sh` | The programs of others and the sandbox; the logins |
| `checks/run.sh` | Tries to break all of the above, without calling a real model. Alone it runs the fast sets your change concerns and names the heavy ones; `release` runs both for all that changed since the last release, and nothing is released without it. A set that takes too long is stopped |
| `checks/touched.json` | Which file concerns which sets. A file that is not there asks for all of them |

### Old and new defects

The acceptor scores every defect from 1 to 10 in one of three areas: the spec,
code quality, edge cases. `review.py` counts a score below 5 as critical and
the owner sees the worst score of each area. A case the acceptor made up cannot
score 3-4: that is counted as 5.

The acceptor gets the project before the change as `/job/base` and runs every
defect scored below 5 there. `review.py` decides what follows: such a defect
returns the work if the change introduced or exposed it, or if it fails a
criterion of the task. The other ones wait in the run and are shown to the owner
before the decision. If the origin stays unknown the verdict is `undecided`.

A task of a part starts from the tasks before it, so damage done by one of them
looks old there. The review of the whole part gets these findings and checks
them against the version before the part. The origin is the judgment of a model;
the factory only checks that the evidence is there.

### When the reviews run out

`effort.json` says how many reviews a work may have: one for `light`, two for
`normal`, three for `strict`. An order for requirements names the level of what
will be built from them in `stakes`. The row is copied to the run before any
model starts, parts and tasks inherit it, and a later change of the table does
not touch works that have begun. Works without a level get three.

The same row sets how deep the models think: `claude` and `codex` hold the depth
for each program, `models` names the roles that get another model than the one in
their file. A light work is written by a cheaper model of the same vendor. The
depth is the same on every level: in a small trial `high` took three times as
much and found no more. The table still takes it, for a rare work that needs it,
and a role at `high` gets twice the time written in its file.

Only the coder is made cheaper: the acceptor, the testers, the architect and the
authors of documents keep their model on every level. A model of the other
vendor is refused, so the one who checks never comes from the vendor of the one
who wrote. A return does not raise the model or the depth.
The journal names the model at every start, and the depth when the row sets one.

### What the journal keeps for statistics

What is not known is left out, never written as zero.

| Event | What it says |
|---|---|
| `order` | `rated`: the kind, size and `undo` expected before the start, and which model and instruction said so |
| `start` | `cause`: `first`, `retry` after a run that gave no answer, `again` after one that did; `factory`: its version |
| `end`, `lost` | `usage`: `in` and `out` in all, of them `cached`, `cache_written`, `reasoning`; `named`, `program_version`: what the program calls itself |
| `return-cause` | why the owner sent the work back: `as` one of the causes, or `said` in their words; `number` of the return |
| `accepted` | who took which version against which verdict, and its `size` without documents. The last one counts |
| `escaped`, `escaped-harm` | what broke after the work was taken, and how bad it is |

The owner answers when they like, so the last three and `took-against` do not
count as time of the work. Runs from before these fields are completed when they
are read, from the record of the program; their journals are not changed.
A work that waited for its owner during an update is finished by the version that
began it: it may have no `accepted`, and only its branch shows that it was taken.

A review is an answer of the acceptor and a repair is a result of the coder; a
launch that broke is neither. When a work has used up its reviews, nothing is
saved until the owner answers. They see the last version the acceptor saw; a
later attempt that failed stays under `refs/attempts` in the copy of the
project. Their yes takes that version with its open findings. Their words buy
one repair and one review, written to the journal as `review_caps`. A task of a
part does not ask: its findings go to the review of the whole part.

An acceptor that broke three times in a row is not started again until the
owner says so. The version it could not judge waits for it, the coder does not
do the work again.

### Prompt passports

The package journal in `.sdd` registers the version of each reusable model
instruction. The factory reads the registered text before giving a model its
credentials. It passes the checked body and records the passport reference
with the run. The owner’s message and the approved order are runtime inputs.

From the package root, `shapito prompt-history -path method/acceptor.md`
lists the saved revisions and the corresponding text files. Use
`shapito prompt-adopt -path FILE.md` to register an existing instruction and
`shapito revise ID -base REV` after editing a registered one. When changing
inline instructions in a role or an instrument, update that source’s checksum
in `factory/prompt-sources.md` and record a new revision of that document.

### Epic decomposition

The analyst writes a list of coherent user stories and justified technical
enablers. Both the author and independent paper acceptor load the registered
`factory/practices/story-contract.md`. The factory checks all AC assignments,
stable IDs, outcome, verification, task estimate, and ordered dependencies.
The acceptor checks meaning (critical blockers only); a failed review repeats
the decomposition before the owner sees it, never design. A non-blocking
remark remains advice. After bounded attempts without acceptance the work
stops; the rejected list is not offered as ready to build.

The owner approves the whole decomposition before the architect starts, and
can return it to the analyst. That decision is bound to the exact document.
A later rejection of an individual design or task list goes back only to the
design and task stages. Previously delivered legacy stories remain readable.

### Archivist

`shapito archivist` reconciles the current project with its document journal.
Startup runs a reconciliation. A new revision wakes the worker to check pending
revisions. Before handing work onward, the factory checks the current work
and its inputs with `archivist -verify -work WORK`. Retried checks of an unchanged
revision reuse the recorded result. Passport checks are recorded separately
from checks of document content.

Use `shapito adopt -kind KIND -work WORK -path FILE` to register a work artifact
that already exists. Non-Markdown artifacts keep their passport in the journal.
`shapito passport-audit` is a read-only inventory for inspecting a worktree.
