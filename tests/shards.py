"""Which CI shard runs each test: the test job's matrix crosses `os` with `shard` and sets
TEST_SHARD (see .github/workflows/ci.yml), so the shards run in parallel on each system and no
leg runs into its limit as the suite grows.

A test file goes to the shard FILES names (the slowest files, measured on Windows), the
mutants are dealt between the two mutants shards, the longest runs first, and every other test
goes to `rest`: so each test is in exactly one shard. tests/test_tooling.py lists what each
shard runs and fails when, on a system, their union is not the whole suite.
"""

from __future__ import annotations

from typing import Any

SHARDS = ("graph", "live", "rest", "mutants-1", "mutants-2")
FILES = {
    "tests/graph/test_experiment_graph.py": "graph",
    "tests/graph/test_live_run.py": "live",
}
MUTANTS_FILE = "tests/test_mutants.py"
MUTANT_SHARDS = ("mutants-1", "mutants-2")
# Windows minutes per test file, from run 48767725175's log (the stats branch, the most tests):
# a mutant reruns its test, so a mutant whose test is in a slow file is a long run.
FILE_MINUTES = {
    "tests/graph/test_experiment_graph.py": 14.5,
    "tests/graph/test_live_run.py": 9.0,
    "tests/test_adopt.py": 1.7,
    "tests/graph/test_reward_integrity.py": 1.5,
    "tests/graph/test_isolation.py": 1.4,
    "tests/kit/test_verify.py": 1.3,
    "tests/test_toy_experiment.py": 1.3,
    "tests/graph/test_gate_reads.py": 0.9,
    "tests/graph/test_run_ends.py": 0.9,
    "tests/graph/test_routing.py": 0.9,
    "tests/graph/test_ledger.py": 0.9,
    "tests/graph/test_gate_inputs.py": 0.3,
    "tests/graph/test_ablate.py": 0.2,
    "tests/graph/test_bind.py": 0.1,
}


def _path(nodeid: str) -> str:
    return nodeid.split("::", 1)[0].replace("\\", "/")


def _mutant_minutes(item: Any) -> float | None:
    """The measured minutes of the file whose test a mutant reruns; None if not a mutant."""
    params = getattr(getattr(item, "callspec", None), "params", {})
    mutant = params.get("mutant") if isinstance(params, dict) else None
    if not isinstance(mutant, dict):
        return None
    return FILE_MINUTES.get(_path(str(mutant.get("test", ""))), 0.0)


def select(items: list[Any], shard: str) -> list[Any]:
    """The items `shard` runs, in the order it runs them."""
    if shard not in SHARDS:
        raise ValueError(f"TEST_SHARD {shard!r} is not a shard: {', '.join(SHARDS)}")
    mutants = [i for i in items if _mutant_minutes(i) is not None]
    longest_first = sorted(mutants, key=lambda i: -(_mutant_minutes(i) or 0.0))  # stable
    dealt = {id(i): MUTANT_SHARDS[n % len(MUTANT_SHARDS)] for n, i in enumerate(longest_first)}

    def shard_of(item: Any) -> str:
        if id(item) in dealt:
            return dealt[id(item)]
        path = _path(item.nodeid)
        return MUTANT_SHARDS[0] if path == MUTANTS_FILE else FILES.get(path, "rest")

    if shard in MUTANT_SHARDS:
        rest = [i for i in items if id(i) not in dealt and shard_of(i) == shard]
        return [i for i in longest_first if dealt[id(i)] == shard] + rest
    return [i for i in items if shard_of(i) == shard]


MUTANT_TEST = "tests/test_mutants.py::test_mutant_is_caught["


def mutant_times(reports: list[Any]) -> list[str]:
    """Each mutant's time in a run, slowest first, from pytest's own reports (set-up, call
    and tear-down added up), and a first line naming the slowest (steering's item 2c): the
    mutant shards are the longest jobs, so their output says where the time goes. No mutant
    ran: no lines."""
    took: dict[str, float] = {}
    for r in reports:
        node = str(getattr(r, "nodeid", ""))
        if node.startswith(MUTANT_TEST) and node.endswith("]"):
            name = node[len(MUTANT_TEST) : -1]
            took[name] = took.get(name, 0.0) + float(getattr(r, "duration", 0.0) or 0.0)
    if not took:
        return []
    order = sorted(took.items(), key=lambda kv: -kv[1])
    name, most = order[0]
    total = sum(took.values())
    head = f"slowest mutant: {name} ({most:.1f} s); {len(took)} mutants, {total:.1f} s in all"
    return [head, *(f"{s:6.1f} s  {n}" for n, s in order)]
