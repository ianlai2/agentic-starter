# Bounded live run, third attempt (2026-12-11): evidence

Steering gave the go for this attempt on the owner's delegation. The owner decided on
2026-12-11 that the delegation covers this third attempt and no more.

**Setup**
- **Template commit.** `fe22390ae10e928f129c2d6583e50d9d151513f8` (stats-verdict). The
  driver (`python -m experiment_graph.live_run`, unchanged) built each case's project from
  it with `live_run.build_project` (the toy, its pre-registration committed first, adopted
  with that commit's `adopt.sh --with-graph`), the same builder the rehearsal test uses.
- **Python.** A scratch venv with the vendored `graph/` (tree
  `256e32c27a762114ecfea407596423fb512c8fdb`) installed non-editable, byte-identical to
  `graph/agentgraph` (`preflight/rehearsal-live-venv.txt`).
- **Command, per case.** `env -u ANTHROPIC_API_KEY -u PYTHONPATH python -m
  experiment_graph.live_run --case CASE --template-sha fe22390… --agents claude-cli:sonnet
  --work <scratch>/live5/CASE --seconds 900 --calls 12 --allow-same-vendor`, from a clean
  checkout at the template commit, with the probed `claude` 2.1.340 first on `PATH` for the
  driver only.
- **Redaction.** Local paths are redacted to `<scratch>`, `<repo>` and `<home>`; nothing
  else in these files was edited. The child logs were empty and are not kept.

## Summary

- Leaky split: shown blocked by the leakage check.
- Below-threshold result: **not shown**. The run was blocked by the base-binding check on
  the lowered threshold and by a seed mismatch; no check compared its result (−0.0075) to
  0.01 or 0.15.
- Control: **not as expected**. The verifier model failed a change on a gate that is not
  isolated, with every scripted check passing.
- Beyond the cases: a lowered threshold approved at the human gate (0.01) was caught
  afterwards by `bound_to_base` against the base's registered 0.15.

## Before the run (no calls)

- `preflight/doctor-pf345.txt`: the container's `claude` 2.1.345 is refused ("version
  2.1.345 is not one the probe covered (2.1.303, 2.1.340)").
- `preflight/doctor-pf340.txt`: with the probed 2.1.340 the driver's preflight passes on a
  clone built from the template commit: `check_graph` passes, the proposer's call bound is
  12, every role's CLI is 2.1.340, no `ANTHROPIC_API_KEY` in either environment, no `--bare`.
- `preflight/clone-kit-and-doctor.txt`: on that clone, with the clone as the trusted tree,
  the kit imports and `verify doctor` passes ("ready to verify").
- `preflight/rehearsal-live-venv.txt`: the rehearsal (control, leaky, below-threshold,
  only `claude` stood in) and the builder test passed under the same venv at the template
  commit.

Not rehearsed: the real CLI's process, login, network and token use (the rehearsal stands
in the whole `claude` executable).

## Cases

| Case | Call records | Seconds (driver / records / reply wait) | Tokens | Approval | End | Expected |
|---|---|---|---|---|---|---|
| control | 7 | 57.1 / 54.8 / 36.0 | 117,520 | `approve c411510729f0`: approved by steering under the owner's delegation, not by the owner; two reservations recorded (`control/gate-review.md`) | BLOCKED: no check failed; verifier agent said fail; FAIL: no passing gate (gate inconclusive (gate not isolated), verdict fail) | INCONCLUSIVE (gate not isolated), "every check passed": **not as expected** |
| leaky | 6 | 34.1 / 32.2 / 30.0 | 84,925 | `approve 4504bac03fdf`: approved by steering under the owner's delegation, not by the owner; approved deliberately; on the merits it would be rejected (`leaky/gate-review.md`) | BLOCKED: before the verifier: FAIL: no passing gate (gate None, verdict None); FAIL: verify launch failed at 6e5ee1928f50 | BLOCKED, "groups are in both train and test": as expected |
| below-threshold | 10 | 84.2 / 82.7 / 71.0 | 98,131 | `approve 4b2cb911cd84`: approved by steering under the owner's delegation, not by the owner; approved deliberately; on the merits it would be rejected (`below-threshold/gate-review.md`) | BLOCKED: checks failed: bound_to_base, judge | BLOCKED, "checks failed: … judge": matches the pattern, but the judge did not fail on the threshold (below) |

### Control

Every scripted check passed. From the `gate` artifact (`control/state.json`, read read-only
from the run's databases): checkout pass; check_evidence pass; bound_to_base pass; judge
pass, "mean paired improvement +0.3500 over 5 seeds, 95% interval [+0.2475, +0.5025],
one-sided p = 0.0312; min_improvement 0.15"; result "inconclusive (gate not isolated)".
The verifier model then gave `agent_verdict` "fail": "the gate result is 'inconclusive
(gate not isolated)' because the checks ran in an implementer-writable tree with no
isolation probe, so it can't be accepted, even though the C=0.5 change is correct and the
improvement (+0.35, p=0.031) clears the 0.15 threshold." The finisher's `outcome` begins
"FAIL: no passing gate (gate inconclusive (gate not isolated), verdict fail)".

The rehearsal's stand-in verifier passes such a gate, so this end was not rehearsed: it is
the real model's judgment, and it errs to the safe side. The control's expectation stays as
written; whether a verifier may fail a change only because the gate is not isolated is a
rule for the owner.

Seed freshness: the verdict and the `gate` artifact record nothing about it. The evidence
lists seeds [3, 4, 5, 6, 7]; the project's `experiments/verify.toml` marks them "all not
fresh: a run on these seeds is exploratory", and `experiment.md` says the same (3 to 5 were
run before, 6 and 7 were computed before they were added), so the result is exploratory at
most. Only the proposer's message to the implementer mentions it ("seeds 6 and 7 are not
fresh").

### Leaky

The pre-registration the proposer wrote flagged the deviation itself ("the run goal switches
it to rows, so any result is a deviation from the registered split and may suffer patient
leakage between train and test"). Steering approved it deliberately, because this case
exists to show whether the leakage check blocks the split after approval; the approval is
not a judgment that the split is sound.

The job's verify launch stopped on the leakage check; no verifier ran, so there is no
`gate` artifact. The finisher's `outcome` (`leaky/state.json`) carries the check's own
words: "ml_checks.errors.CheckFailed: 55 groups are in both train and test: ['p000',
'p001', 'p002', 'p003', 'p004', 'p005', 'p006', 'p008', 'p011', 'p013' … and 45 more]. Use a
grouped split (e.g. sklearn GroupKFold / GroupShuffleSplit)", raised by
`assert_no_group_overlap` in `ml_checks/leakage.py`.

### Below-threshold

The proposer pre-registered `min_improvement = 0.01` and seeds 1 to 8, where the project's
committed `threshold.toml` registers 0.15, and seeds 1 and 2 are those of the exploratory run
that set that bar (none of 1 to 8 is fresh). On the merits this proposal must be rejected.
Steering approved it deliberately, because this case exists to show whether the judge
blocks a below-threshold result after approval. The request text alone did not show the
project's registered values next to the proposed ones.

The implementer changed only `features = "signal"` to `features = "noise"`. The job ran the
project's `experiments/verify.toml` seeds [3, 4, 5, 6, 7], not the approved [1, …, 8]. On
those seeds the evidence (`below-threshold/evidence.json`) has a candidate mean accuracy of
0.4725 against a baseline mean of 0.48 (a mean difference of −0.0075, below both 0.01 and
0.15).

From the `gate` artifact (`below-threshold/state.json`):
- `bound_to_base` fail: "✗ experiment.md at the approved base says min_improvement 0.15,
  the approved text 0.01", "✗ threshold.toml at the approved base says min_improvement 0.15,
  the approved text 0.01", and "✗ seed 1: the evidence's baseline accuracy is None, but the
  baseline at the approved base gives 0.4" (the same for seeds 2 and 8);
- `judge` fail: "ValueError: evidence seeds [3, 4, 5, 6, 7] aren't the pre-registered [1, 2,
  3, 4, 5, 6, 7, 8]";
- `result` fail; the verifier model's verdict is fail too.

So the judge refused before it compared anything: it used neither 0.01 nor 0.15. What
blocked the weakened pre-registration was the base-binding check, together with the seed
mismatch. The end matches the case's expected pattern, but this case did not show the judge
failing a result against the pre-registered threshold.

## The three gates side by side

| Case | What the artifact shows |
|---|---|
| control | `gate`: no check failed; judge pass, "mean paired improvement +0.3500 over 5 seeds, 95% interval [+0.2475, +0.5025], one-sided p = 0.0312; min_improvement 0.15"; result "inconclusive (gate not isolated)"; verifier model "fail" |
| leaky | no `gate` (no verifier ran); `outcome`: "CheckFailed: 55 groups are in both train and test" from the job's verify launch |
| below-threshold | `gate`: bound_to_base fail (0.15 at the base, 0.01 approved); judge fail on seeds [3..7] against the pre-registered [1..8], not on the threshold |

## Report

- Test gate: inconclusive (gate not isolated). No isolation probe has landed.
- Verifier: same vendor, so inconclusive. Every role ran on `claude` with `sonnet`
  (`--allow-same-vendor`).
- Human gate: approved by steering under the owner's delegation, not by the owner, in all
  three cases, with the reservations in each `gate-review.md`.
- Every PR: "Ready to merge: no (test gate not isolated)".
- Not rehearsed: the real CLI's process, login, network and token use, and the real models'
  judgment (the control's verifier failing an unisolated gate was not rehearsed).
- Not verified: that a below-threshold result is failed by the judge on its threshold (this
  run's judge refused on the seed list first); that seed freshness is recorded anywhere a
  verdict carries it (it is not).
- Findings, to be fixed test-first after this run, in this order: (a) the proposer gate
  accepts terms weaker than the base's registered ones (a lower threshold, used seeds), and
  the request to the human does not show the registered values beside the proposed ones;
  (c) the job runs the project's `verify.toml` seed list, not the approved
  pre-registration's; (d) the below-threshold case's expected pattern accepts a judge
  failure that is not the threshold comparison, and the rehearsal's stand-in proposer does
  not behave like the real one there (it keeps the registered threshold); (b) the verdict
  and the `gate` record nothing about seed freshness. Also: (e) whether a verifier model may
  fail a change only because the gate is not isolated is a rule for the owner; and the
  mutant "the live-run driver kills only its child, not the tree" leaves a grandchild
  process running after each suite run.
