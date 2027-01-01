# Epic decomposition: targeted pilot (2027-01-01)

Issue #8. The goal is to distinguish genuinely independent product or engineering outcomes from layers, ordinary implementation tasks, and acceptance conditions forced into separate stories. The factory verifies shape, coverage and ordered dependencies; a separate reviewer checks meaning; the owner still decides before design. Rejection returns to the analyst, and only critical blockers can block the gate.

## Deterministic regression

- `python3 factory/checks/test_story_contract.py`: 20 cases, including AC coverage, duplicate IDs, missing/forward/cyclic dependencies, task estimate, type and blocker/verdict consistency.
- `bash factory/checks/run.sh only process part part-hard`: deterministic scripted-agent DAG tests; the part-hard case rejects a component-only decomposition, returns the specific objection to the analyst, accepts a separately verifiable enabler, and exercises owner return and approval. These prove routing, not model judgment.
- `factory/checks/plans/stories-fragmented.json` and `stories-enabler.json`: the scripted fixtures. The same contract passport is present in both agent briefs.

## Live reviewer pilot

Codex gpt-6.2-sol, low reasoning, one real independent review per row (the last row is a targeted correction). The project/spec were held fixed per pair. The old/new real-product plans both covered 40 AC; their original schema did not include structured fields, so annotations were added for the evaluation. Source product materials are private and are not embedded here.

| Case | Expected | Actual | Agent seconds | Input tokens (includes cache) | Output |
|---|---|---|---:|---:|---:|
| 14 slices, inferred prerequisite IDs | reject | reject: two prerequisite gaps | 32.4 | 108,664 | 874 |
| 5 coherent slices | accept | accept, two non-blocking remarks | 42.0 | 142,860 | 1,398 |
| 14 slices, original sequential build order preserved | reject | reject: S8/S9 split one mandatory comparison rule | 49.8 | 228,242 | 1,628 |
| Synthetic migration enabler + export; incomplete verification | reject | reject: existing reader and exact rollback not verified | 21.1 | 33,741 | 497 |
| Same synthetic plan; only identified checks corrected | accept | accept, prior blockers resolved; enabler retained | 18.9 | 34,630 | 402 |

The first review of the 14-slice plan is not evidence of the original split's defect because its inferred dependencies were introduced for the eval. The second review preserves the originally declared sequence (each piece follows the preceding ones) and independently finds the defect: totals for a comparison must be based on the common verified criteria; deferring that rule to the next slice makes the initial comparison incorrect. The reviewer accepted the five-slice plan. No subscriber release or real CV data was used.

The synthetic enabler is not refused for its type. It is initially refused for two observable acceptance gaps and then accepted after correcting only those gaps. The fixture spec and both plan variants are in this folder; the fixture's existing reader returns a list of records from an unversioned JSON file.

## Overhead and limits

The original 14-slice author pass took 95.0 agent seconds and 142,814 input / 10,586 output tokens (including cache). The later five-slice author pass took 89.4 seconds and 143,393 input / 10,077 output tokens. Both were real runs from the approved spec, before adding the new schema and semantic reviewer. The new reviewer adds approximately 42 seconds in the accepted pilot, but would have blocked the earlier invalid split before design. The number of stories is not an acceptance metric by itself. These are single exploratory runs, not a statistically powered comparison or a claim about dollar cost; cache-inclusive input is not all billed input. No code-quality or end-user quality measurements are implied.
