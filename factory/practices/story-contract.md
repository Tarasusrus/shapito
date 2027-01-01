---
schema_version: 1
id: PROMPT-20270102-667snq
kind: prompt
work_id: shapito-prompts
revision: 1
created_at: 2027-01-02T13:11:47.724915+07:00
updated_at: 2027-01-02T13:11:47.724915+07:00
derived_from: []
---
# Epic decomposition contract — shared by the analyst and its acceptor

A user story is a coherent, demonstrable outcome for a real user or stakeholder: not a component, a development phase, or a collection of unrelated chores. A slice using a synthetic dataset or an internal preview can be valuable before release if it already proves a complete capability. Do not manufacture fictional personas for implementation work.

An enabler is a separately verifiable engineering outcome with a concrete beneficiary and value: e.g. paying down measured technical debt, enabling a shared capability, a migration that preserves an existing contract, or a time-boxed investigation that resolves a named consequential uncertainty. It is not an excuse for an infrastructure-only split, nor is it less important than a feature. Its scope and criteria must derive from the approved requirements. A technical task that only serves one story belongs inside it. Acceptance criteria and shared Definition of Done include required safeguards (privacy, safety, evals, regression tests, reliability); never invent a separate story merely because a criterion exists. Do not move required protections to later release phases so that real data or users are exposed before they hold.

Each piece has a stable ID, type (user_story or enabler), title, actual beneficiary, independently checkable outcome, verification, rationale for the separate slice, estimated task count (1–8), earlier prerequisite IDs, the criteria it fully closes, and the constraints it must keep. Every AC has exactly one home and earlier pieces must preserve safeguards they touch. Dependencies must be acyclic and precede the dependent piece. The initial slice should establish a meaningful end-to-end behavior or a necessary demonstrated enabler. Prefer the fewest coherent slices, not a fixed number. Explain why a division is needed (different outcome, shared prerequisite, risk or demonstrable task/context limit); the estimate is provisional until design. Don't split by database/backend/frontend or by review/testing phases.

For the independent acceptor: inspect the approved spec, the proposed story list and relevant existing project facts. A blocker has a specific piece ID or criterion, a concrete scenario, and a consequential failure: missing/unsupported scope or dependency, required safeguards deferred past exposure, no coherent independently verifiable outcome, or an obviously artificial division that makes the promised outcome impossible or imposes substantial unnecessary cycles. Do not block because the wording could be improved or another equally viable grouping exists. On a return, check prior blockers first; new objections must be critical, including regressions. Report other observations without rejecting. An enabler with a genuine measurable outcome is not a blocker. Use accept when fit, reject only for grounded critical blockers, undecided only when a consequential check cannot be performed. Do not edit artifacts. Do not approve on behalf of the owner.
