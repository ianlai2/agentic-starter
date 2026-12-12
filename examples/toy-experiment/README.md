# Toy experiment

A small, complete experiment for trying the verify lifecycle by hand: patients with
several visits each, a model that predicts the patient's outcome from one visit, and a
majority-class baseline. Runs in seconds on a laptop; needs `numpy`, `pandas` and
`scikit-learn`.

## Try it

Copy this folder into an empty git repository, commit the pre-registration on its
own first, then the rest, and adopt the template with the ML kit. `check-evidence`
and the judge refuse results from code committed together with the pre-registration.

```bash
git init -b main my-toy && cd my-toy
cp ../examples/toy-experiment/experiment.md ../examples/toy-experiment/threshold.toml .
git add -A && git commit -m "pre-register the toy experiment"
cp -r ../examples/toy-experiment/. .
git add -A && git commit -m "toy experiment sources"
bash /path/to/agentic-starter/scripts/adopt.sh --with-graph .
git add -A && git commit -m "adopt agentic-starter"
```

Then follow the `verify-experiment` skill:

```bash
python -m ml_checks.verify doctor
python -m ml_checks.verify launch
python -m ml_checks.verify drive
python -m ml_checks.verify evidence
git add experiments/runs && git commit -m "evidence"
python -m ml_checks.verify check-evidence experiments/runs/<code_sha>/evidence.json
python judge.py experiments/runs/<code_sha>/evidence.json
```

`<code_sha>` is the commit the runs were made from; `evidence` prints the path.

## Files

- `experiment.md`: the pre-registration. `threshold.toml` is its machine-readable bar.
- `train.py`: candidate (`--seed`, `--out`), baseline (`--baseline`) and `--smoke`.
- `judge.py`: passes only if the mean paired improvement meets `min_improvement`, its
  interval excludes 0 and p ≤ `alpha` (`ml_checks.stats`); too few seeds is inconclusive.
- `make_data.py`: regenerates `data/patients.csv`.
- `experiments/verify.toml`: settings for `verify`, and `protected`, the files that score
  the candidate.
- `configs/model.toml`: the candidate's settings, the only thing it tunes: the model's,
  and its inputs (how rows are split, which columns it sees).
  `configs/eval.toml`: how it is scored (the test size), protected.

Through the experiment graph, the gate reads `protected` from `experiments/verify.toml` at
the approved base: a handoff that changes `train.py`, `configs/eval.toml`, `data/` or
`make_data.py`, or adds a module next to `train.py`, is refused, so an implementer can't
make only the candidate score higher. The candidate is its settings in
`configs/model.toml`, which stay writable.

## See the checks catch a mistake

Change a setting under `[inputs]` in `configs/model.toml` (or add the flag of the same
name to the `eval` command in `experiments/verify.toml`), commit, and rerun:

- `split = "rows"` (`--split rows`) splits visits instead of patients. `drive` stops: the same patients
  are in both train and test.
- `features = "noise"` (`--features noise`) trains on noise only. Every `verify` step passes, because the run
  is valid and recorded, but `judge.py` fails: the improvement is below the bar.
