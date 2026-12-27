# The factory

Takes an order the owner agreed to, has it done by agents in sandboxes, and brings back work that passed its checks.
It executes and decides nothing. If something is missing from the order, it stops and asks.

**State: being moved in.** It came from a private draft and runs only where its parts were put by hand. It works on a copy
of a small folder, not yet on your project. What must be true in the end: [requirements](../docs/factory-install/spec.md) (in Russian).

| File | What it does |
|---|---|
| `ask.sh` | The door for a person: the talk, the yes, the work, a question on the way back |
| `understand.md`, `understand.py` | The agent that understands the request. It has no tools |
| `talk.py` | Holds the talk. Only this program writes down the owner's yes |
| `order.py` | The door of the factory: no agreed order, no work |
| `dags/` | The processes, run by [Dagu](https://github.com/dagu-org/dagu): light, normal, strict |
| `step.py`, `roles/`, `tools.json` | One step: a role, what it may do, its sandbox, its record |
| `guest/` | What runs inside the sandbox ([microsandbox](https://github.com/superradcompany/microsandbox)) |
| `rules.py` | Says what holds each restriction of a role: a program, nothing yet, or only a request |
| `rejoin.py`, `merge.py`, `said.py` | An old test in the way, handing over, the owner's words on a return |
| `place.py`, `place.sh` | Where everything lies. Runs are kept in `~/.shapito/factory`, never in the repository |
| `checks/run.sh` | Tries to break all of the above, without calling a real model. `quick` skips the sandboxes |
