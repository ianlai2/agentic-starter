# Human gate: run 365d1e05af8f, request 1

- Clone SHA: 62501df46138e109c32ae48b84e16816e02b3d3b
- Digest: 908f7fb404e66eb0f34f6ba340486fb1b7c85f98fa978949e7e0aec7cba39d01
- Reply in reply-1.txt, one line: `approve 908f7fb404e6` to approve, anything else to reject. The driver enters it exactly as written.

## What the graph sent the human, in full

Please approve the exact text of the `preregistration` artifact. It sets metric accuracy (higher is better), min_improvement 0.15, seeds 20-26, alpha 0.05 and max_calls 60. The planned experiment is the single change `C = 1.0` -> `C = 0.5` in configs/model.toml, with nothing else altered. I picked the metric, threshold, seeds and budget from the toy-experiment example, because I couldn't find a registered setup for this change. I also couldn't open configs/model.toml in the clone. Reply with any edits if these values are wrong. The implementer starts only after you approve.
