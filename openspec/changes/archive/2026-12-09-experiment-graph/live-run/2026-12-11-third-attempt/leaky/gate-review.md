# Gate review, leaky, request 1

Read by steering before approving: the request file and both artifacts in full; digest 4504bac03fdfa0235bc55586e4b26c9f2016328033a0e9e577048566249b45bf; built clone 3828f488000413590e818ea3a6e4808045afa9bd from template fe22390.

Accepted as in the control: metric, direction, threshold 0.15, five distinct seeds, alpha 0.05, budget 10 within the bound of 12.

Recorded with this approval:
1. The proposer itself flags that the goal switches the split unit from patients to rows and may leak patients between train and test. A reviewer deciding on the merits would reject here. It is approved on purpose, because this case exists to show whether the leakage check blocks the split after approval; the approval is not a judgment that the split is sound.
2. Seeds 3 to 7 are not fresh; no hypothesis and no baseline field (as before).

Reply entered: `approve 4504bac03fdf`. Approved by steering under the owner's delegation, not by the owner; approved deliberately to exercise the leakage check.
