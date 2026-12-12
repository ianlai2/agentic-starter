## 1. Findings in the registry

- [x] 1.1 Tests first (red in `notes.md`): a refused run leaves a finding with its class; a second pass adds nothing; a dead run ended by the driver leaves `run dead`; a finding, signed or failing to sign, changes no run's credit (routing and ablation); deleting the table hides nothing signed. A mutant.
- [x] 1.2 `reflect.record`, `reflect.classes`, the `findings` table, `Registry.add_finding`; the finisher's gate, the driver's end and the proposer gate call it.

## 2. The brief

- [x] 2.1 Tests first: the next run's brief shows the refusal whole; at most 10, and how many more; a long or multi-line line is named, never cut; a repeated class is marked; no fence; the run's own findings aren't shown. A mutant.
- [x] 2.2 The brief's section in `proposer_brief`'s caller.

## 3. Banned patterns and reflect's proposal

- [x] 3.1 Tests first: an entry naming a test or gate that doesn't exist, or missing a field, fails governance; an unparseable file fails; the brief lists the entries read at the base and tags a finding; reflect's proposal marks repeats with the fix order and writes nothing else in the repository. A mutant.
- [x] 3.2 The lint in `scripts/governance.py`, the empty-and-unparseable meta-test, reflect's proposal.
- [x] 3.3 Codex's rows 1, 5, 6 and 7 of the review of 995264c..77fb5b5: a named test is one pytest collects; a table row named by position; reflect reads the checked findings with a key; a corrupt row costs only itself. Red first, a mutant each.

## 4. Records

- [x] 4.1 The spec, AGENTS rows, `notes.md` (the weekly run recorded as not built); the run before a push; one report with head and run.
