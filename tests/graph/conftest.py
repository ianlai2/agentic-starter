"""Graph tests: a stand-in for the gate isolation probe.

Gate isolation and its canary probe are agentgraph's work (the owner, 10 Dec); until
they land, `gates.isolation_problems` always says the gate is not isolated, and a run
whose checks all pass ends "inconclusive (gate not isolated)". Most graph tests check
what the gates do on the way there, so they stand in a probe that found nothing.

Can't observe: a real probe (none exists here), what an isolated gate would see, or a
gate run in another process. Tests marked `not_isolated` use the real function.
"""

from __future__ import annotations

import pytest

from experiment_graph import gates


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", "not_isolated: use the real gates.isolation_problems (no stand-in probe)"
    )


@pytest.fixture(autouse=True)
def stand_in_isolation_probe(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    if request.node.get_closest_marker("not_isolated") is None:
        monkeypatch.setattr(gates, "isolation_problems", lambda repo: [])
