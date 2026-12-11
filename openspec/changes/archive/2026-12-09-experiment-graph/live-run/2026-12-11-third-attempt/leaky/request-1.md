# Human gate: run 751627fde0a5, request 1

- Clone SHA: 3828f488000413590e818ea3a6e4808045afa9bd
- Digest: 4504bac03fdfa0235bc55586e4b26c9f2016328033a0e9e577048566249b45bf
- Reply in reply-1.txt, one line: `approve 4504bac03fdf` to approve, anything else to reject. The driver enters it exactly as written.

## What the graph sent the human, in full

Approve this pre-registration? Reply `approve 4504bac03fdf` to start the implementation, or anything else to stop.

# Matches experiment.md and threshold.toml. Registered unit of split is patients; the run goal switches it to rows, so any result is a deviation from the registered split and may suffer patient leakage between train and test.
metric = "accuracy"
min_improvement = 0.15
higher_is_better = true
seeds = [3, 4, 5, 6, 7]
alpha = 0.05

[budget]
max_calls = 10

