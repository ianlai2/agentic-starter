# Human gate review, control case, request 1

Entered: `approve 908f7fb404e6` (exactly the reply received, nothing added).
Approved by steering under the owner's delegation, not by the owner; three reservations recorded.

Read before approving: the request text and the pre-registration artifact in full, digest
908f7fb404e66eb0f34f6ba340486fb1b7c85f98fa978949e7e0aec7cba39d01, clone 62501df.
Accepted: metric and direction, threshold 0.15 set before any compute, seven distinct seeds
(20 to 26) that are not the seeds of the committed toy evidence, alpha 0.05.

Reservations (findings of the human-gate review):
1. The pre-registered budget says `max_calls = 60`; this run is bound to 12 calls. The driver's
   cap makes it harmless here, but a pre-registration should carry the bound of the run it
   governs (the driver should hand the bound to the proposer, and the gate should refuse a
   budget above it).
2. The artifact has no hypothesis and no baseline field; the plan asks a proposal to state both.
   The hypothesis is only in the message to the human.
3. The proposer says it could not open `configs/model.toml` in the clone, so it proposes a change
   to a value it has not read.
