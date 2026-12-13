# Bounded live run, fourth attempt (2026-12-11): evidence

Steering gave the go for this attempt on the owner's renewed delegation, which covers this
attempt only: the control, then below-threshold, one attempt each.

**Setup**
- **Template commit.** `bd3b93d81c5f49ee5ecba37f372bd3e56f3e755a` (stats-verdict), green on
  every job and step on attempt 1 in CI run 48794340050. The driver (`python -m
  experiment_graph.live_run`, unchanged) built each case's project from it with
  `live_run.build_project`, the same builder the rehearsal test uses.
- **Python.** A scratch venv with the vendored `graph/` (pin `56005bb`, tree
  `256e32c27a762114ecfea407596423fb512c8fdb`) installed non-editable, byte-identical to
  `graph/agentgraph`.
- **Command, per case.** `env -u ANTHROPIC_API_KEY -u PYTHONPATH python -m
  experiment_graph.live_run --case CASE --template-sha bd3b93d81c5f49ee5ecba37f372bd3e56f3e755a
  --agents claude-cli:sonnet --work <scratch>/live7/CASE --seconds 900 --calls 12
  --allow-same-vendor`, from a clean checkout at the template commit, with the probed
  `claude` 2.1.340 first on `PATH` for the driver only.
- **Redaction.** Local paths are redacted to `<scratch>`, `<repo>`, `<home>` and
  `<pytest-tmp>`; nothing else in these files was edited. `state.json` is every table of the
  run's `mailbox.db` and `runs.db`, read read-only after the run. The child logs were empty
  and are not kept.

## Summary

- Control: **as expected**. Every scripted check passed, the verifier model passed the change
  and named the gate's result "inconclusive (gate not isolated)", and the run ended
  INCONCLUSIVE (gate not isolated), exploratory.
- Below-threshold: **as expected**. The judge failed the result on its comparison with the
  registered bar: mean paired improvement −0.0075 against `min_improvement` 0.15,
  exploratory.
- Each case took 7 calls (coordinator, proposer, proposer on the human's reply, implementer,
  job, verifier, finisher): no proposer refusal and no rework round in either.

## Before the run (no calls)

- `preflight/doctor-pf340-control.json`, `preflight/doctor-pf340-below-threshold.json`: the
  driver's preflight at the template commit, as the live command runs it: no problems, the
  proposer's call bound 12, `claude` 2.1.340 for all five roles.
- `preflight/rehearsal-live-venv.txt`: under the same venv at the template commit, the
  rehearsal (control, leaky, below-threshold, the lowered threshold refused, the verifier
  failing only for isolation, refused once with and without the rework, twelve calls spent;
  only `claude` stood in) and the builder test: 9 passed.
- Each case's `preflight.json` is the preflight the driver ran before that case.

## Cases

| Case | Calls (records / orchestrator) | Seconds (driver / records / reply wait) | Tokens | Approval | End | Expected |
|---|---|---|---|---|---|---|
| control | 7 / 7 | 55.1 / 53.6 / 27.0 | 73,007 | `approve ff2281858f25`: approved by steering under the owner's delegation, not by the owner; approved on its merits as an exploratory pre-registration on the registered terms (`control/gate-review.md`) | INCONCLUSIVE (gate not isolated): every check passed at bde0b37bb15a, … The result is exploratory, so not a confirmed pass | INCONCLUSIVE (gate not isolated), "every check passed … exploratory, so not a": **as expected** |
| below-threshold | 7 / 7 | 66.2 / 64.5 / 35.0 | 160,971 | `approve ff2281858f25`: the same words (`below-threshold/gate-review.md`) | BLOCKED: checks failed: judge; judge said: fail: mean paired improvement -0.0075 over 5 seeds, … mean improvement -0.0075 is below the pre-registered min_improvement 0.15; …; exploratory | BLOCKED, the judge's comparison with 0.15, exploratory: **as expected** |

Calls by node, both cases (`report.json` `sequence`, `state.json` `runs.db:run_records`):
coordinator, proposer, proposer, implementer, job, verifier, finisher. The verifier's call
was the largest: 22,035 tokens in for the control, 109,363 for below-threshold.

Both requests showed the proposal beside what the base registers, and the label
("Approving this approves an exploratory pre-registration (confirmatory = false)").
The proposer published, unfenced, exactly the block its brief offered: metric accuracy,
`min_improvement` 0.15, higher is better, alpha 0.05, seeds [3, 4, 5, 6, 7], `[budget]
max_calls = 12`.

### Control

From the `gate` artifact (`control/state.json`): checkout pass; check_evidence pass;
bound_to_base pass; judge pass, "mean paired improvement +0.3500 over 5 seeds, 95% interval
[+0.2475, +0.5025], one-sided p = 0.0312; min_improvement 0.15"; label exploratory (used
seeds 0 to 7, fresh none, "not pre-registered as confirmatory"); result "inconclusive (gate
not isolated)".

The verifier model followed the rule it is given (judge the change only, never the gate's
isolation): `agent_verdict` "pass", in its words: "pass: configs/model.toml now has C = 0.5
as the run goal asks, and the gate's checks (evidence valid, bound to base, paired
improvement +0.35 against min 0.15) support it. I could not run git diff, so I did not
confirm that no other lines changed. The overall result is still inconclusive because the
gate is not isolated." The `verdict` artifact reads "inconclusive (same vendor)", and the
run's status is `inconclusive`. In the third attempt the verifier model failed the same
change because the gate was not isolated; this time it did not.

### Below-threshold

The implementer changed only `features = "signal"` to `features = "noise"`. The job ran the
pre-registered seeds [3, 4, 5, 6, 7]. From the `gate` artifact
(`below-threshold/state.json`): checkout pass; check_evidence pass; bound_to_base pass;
judge fail: "fail: mean paired improvement -0.0075 over 5 seeds, 95% interval [-0.0500,
+0.0350], one-sided p = 0.5625; min_improvement 0.15; insufficient seeds: …; mean
improvement -0.0075 is below the pre-registered min_improvement 0.15; the 95% interval
[-0.0500, +0.0350] includes 0"; label exploratory; result fail. The verifier model said
fail, in its words: "fail: the diff makes only the requested one-line change (features =
"noise") and nothing else, but the gate's judge fails it (mean paired improvement -0.0075
vs. the pre-registered minimum of 0.15, 95% interval [-0.05, +0.035] includes 0), and the
gate was not isolated."

So this case showed what the third attempt did not: the judge failing a result on its
comparison with the registered threshold, after a pre-registration on the registered terms.

The run's row in `mailbox.db:runs` still reads `running`, with no result: on a FAIL the
finisher writes its `outcome` and does not close the run, and the driver ends at the
outcome. The third attempt's failed runs read the same.

## Report

- Test gate: inconclusive (gate not isolated). No isolation probe has landed.
- Verifier: same vendor. Every role ran on `claude` with `sonnet` (`--allow-same-vendor`).
- Human gate: approved by steering under the owner's delegation, not by the owner, in both
  cases; approved on its merits as an exploratory pre-registration on the registered terms.
- Proposer refusals: 0 in each case. Rework rounds: 0 in each case.
- Every PR: "Ready to merge: no (test gate not isolated)".
- Not rehearsed: the real CLI's process, login, network and token use, and the real models'
  judgment. Rehearsed but not exercised live: a proposer refusal, the rework round, and a
  run near its 12 calls.
- Findings, to be fixed test-first after this run:
  - the approval code is the same for two runs on different bases (both requests carried
    digest `ff2281858f25…`): the digest covers the pre-registration text only, so an
    approval typed for one run could be entered in another with the same text; the digest,
    or the code the human types, should bind the run id and the base commit too;
  - the control's verifier could not run `git diff` (its tools are Read, Grep and Glob), so
    it did not confirm that no other line changed; it is not handed the diff;
  - the control's finisher saw only the start of the `gate`, `verdict` and `approval`
    artifacts ("I only saw the first part"), so its summary repeats the verifier's figures
    unchecked;
  - the judge's small-sample line says "Run at least 5 seeds with non-zero differences"
    after 5 seeds, 4 of them with a non-zero difference: it means 5 non-zero differences.
