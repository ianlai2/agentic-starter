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
