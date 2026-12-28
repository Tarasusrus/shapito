# Instruments

Programs an agent has to use so that what it hands over is better than what it would write from memory: static analysis of the code, C4 and sequence diagrams, whatever comes next.

There are none here yet, only the place for them.

**One instrument is one folder** with an `instrument.json` and the files it needs:

```json
{"what": "Checks that the diagrams of the design can be drawn. Give the design to it when it is written.",
 "run": "python3 @HERE@/run.py",
 "must": "pass"}
```

- `what`: read by the agent: what it is for and when to use it
- `run`: a shell command, run in the project; `@HERE@` is this folder inside the sandbox
- `must`: `pass`, or `any` if it only has to be run and its words read

The folder name is the name of the instrument: small letters, digits, `-`. An instrument knows nothing about roles or paths.

**Who must use it** is said in one place, `factory/strategy.json`: path → role → instruments; `*` is every path.

```json
{"*": {"author-design": ["diagrams"]}, "strict": {"coder": ["analysis"]}}
```

**What holds it.** The agent gets a tool that runs the named instruments and nothing else, so an architect needs no shell for it. Each run gives a receipt. No receipt for the files as they were handed over, or an instrument that did not pass: the work is refused, whatever the agent says.

**What an instrument must respect**

- There is no network in the sandbox. What cannot lie in the folder goes into `factory/image/setup.sh`.
- The same files give the same result. An instrument that writes files is run again until it changes nothing, otherwise its receipt does not count.
- Five minutes at most; the agent sees the last 6000 characters.
