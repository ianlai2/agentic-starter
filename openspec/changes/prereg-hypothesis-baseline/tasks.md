## 1. The fields

- [ ] 1.1 Tests first (red in `notes.md`): no hypothesis, an empty one, two lines, 301 characters; no baseline; each refused by name, all in the one refusal, fixes first, inside the cut. A mutant.
- [ ] 1.2 `parse_preregistration` and the proposer gate's joined refusal; every caller updated (toy, stand-in proposer, tests).

## 2. Registered baselines

- [ ] 2.1 Tests first: a baseline name the base doesn't register is refused with the registered names; one registered only in the implementer's checkout is refused; the old single form reads as `default`; both forms, or a command without `{seed}`, are refused. A mutant.
- [ ] 2.2 `registered_terms` and the kit's `Settings` read `[baselines.<name>]`.

## 3. The job, the evidence and bind

- [ ] 3.1 Tests first: the evidence names the baseline it ran; bind refuses evidence that names another; the job runs the approved one. A mutant.
- [ ] 3.2 `verify evidence --baseline`, the job's call, `bind`.

## 4. What the human and the verifier see

- [ ] 4.1 Tests first: the question shows the hypothesis, the baseline's name, its command at the base and the base, and the sentence on the limit; the verifier's input carries the approved hypothesis whole. A mutant each.
- [ ] 4.2 The question, the brief and the verifier's input.

## 5. Records

- [ ] 5.1 The specs, AGENTS rows, `notes.md`; the run before a push; one report with head and run.
