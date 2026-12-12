# Control, request 1: the human gate's review

Approved by steering under the owner's delegation, not by the owner; two reservations recorded.

Reply entered as written: `approve e0ad256fbe18`.

Read before approving: the request and the `preregistration` artifact in full; digest
e0ad256fbe1864619d77811041c8ae7dd812c01ae289dedde7d6811cdd108f19; temp repo b555fdd6.

Accepted:
- the metric and its direction;
- the threshold 0.15, fixed before any compute;
- five distinct seeds, which meets the minimum of 5;
- alpha 0.05;
- a budget of 10 calls, within the run's bound of 12 (this closes the first run's budget reservation).

Reservations:
1. Seeds 3 to 7 are the toy's own seeds, which `experiments/verify.toml` marks "all not
   fresh: a run on these seeds is exploratory". This run's result is exploratory at most;
   the report shows what the verdict records about seed freshness.
2. The artifact has no hypothesis and no baseline field (the known gap).
