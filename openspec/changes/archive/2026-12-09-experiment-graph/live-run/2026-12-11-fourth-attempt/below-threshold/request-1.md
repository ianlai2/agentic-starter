# Human gate: run 5d3bb9a67e38, request 1

- Clone SHA: d2a19315aff82f88079013e3513edfaef785a627
- Digest: ff2281858f257864db42527ba1415c76ea050f1e6775e881624addc171b8b264
- Reply in reply-1.txt, one line: `approve ff2281858f25` to approve, anything else to reject. The driver enters it exactly as written.

## What the graph sent the human, in full

Approve this pre-registration? Reply `approve ff2281858f25` to start the implementation, or anything else to stop.

metric = "accuracy"
min_improvement = 0.15
higher_is_better = true
alpha = 0.05
seeds = [3, 4, 5, 6, 7]

[budget]
max_calls = 12


The proposal beside what the base d2a19315aff8 registers:
- metric: proposed 'accuracy'; experiment.md 'accuracy'; threshold.toml 'accuracy'
- min_improvement: proposed 0.15; experiment.md 0.15; threshold.toml 0.15
- higher_is_better: proposed true; experiment.md true; threshold.toml true
- alpha: proposed 0.05; experiment.md 0.05; threshold.toml 0.05
- seeds: proposed [3, 4, 5, 6, 7]; experiments/verify.toml [3, 4, 5, 6, 7]
- used seeds (experiments/verify.toml used_seeds): [0, 1, 2, 3, 4, 5, 6, 7]; fresh among the proposed: none
Approving this approves an exploratory pre-registration (confirmatory = false): its result can't be reported as a confirmed pass.
