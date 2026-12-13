"""Which CI shard runs each test: the test job's matrix crosses `os` with `shard` and sets
TEST_SHARD (see .github/workflows/ci.yml), so the shards run in parallel on each system and no
leg runs into its limit as the suite grows.

A test file goes to the shard FILES names (the slowest files, measured on Windows), the
tests of `GRAPH_FILE` are dealt between the two graph shards and the mutants between the four
mutants shards by measured time (a fourth since steering's word of 12 Dec: mutants-3 took 24.1
minutes on Windows in run 48999180151), and every other test goes to `rest`: so each test is in
exactly one shard. tests/test_tooling.py lists what each shard
runs and fails when, on a system, their union is not the whole suite.

A mutant shard spends its time on two things: one unchanged run of every test its mutants
rerun (the harness's baseline), and each mutant's run of its test. So the mutants are dealt by
target test, all the mutants of one test together, each group costing one run more than it has
mutants, at the seconds `mutant_seconds.json` measured for that test; the longest group goes
first, to the shard with the least so far. A test not measured yet counts at the median.
`python tests/shards.py LOG` rewrites the file from a CI log of the mutant shards.

The graph tests are dealt one by one the same way, at the call seconds `graph_seconds.json`
holds (the `--durations=30` lines of a run's graph shard log); a test the log doesn't time
wasn't among the 30 slowest, so it counts at the shortest time the log gives. Each graph
shard runs its tests in their collected order. `python tests/shards.py --graph LOG` rewrites
that file from a CI log of the graph shards.
"""

from __future__ import annotations

import json
import re
import statistics
import sys
import tomllib
from pathlib import Path
from typing import Any

SHARDS = (
    "graph-1", "graph-2", "live", "rest", "mutants-1", "mutants-2", "mutants-3", "mutants-4",
)  # fmt: skip
FILES = {"tests/graph/test_live_run.py": "live"}
GRAPH_FILE = "tests/graph/test_experiment_graph.py"
GRAPH_SHARDS = ("graph-1", "graph-2")
GRAPH_SECONDS_FILE = Path(__file__).with_name("graph_seconds.json")
MUTANTS_FILE = "tests/test_mutants.py"
MUTANT_SHARDS = ("mutants-1", "mutants-2", "mutants-3", "mutants-4")
SECONDS_FILE = Path(__file__).with_name("mutant_seconds.json")


def _path(nodeid: str) -> str:
    return nodeid.split("::", 1)[0].replace("\\", "/")


def _mutant(item: Any) -> dict[str, Any] | None:
    params = getattr(getattr(item, "callspec", None), "params", {})
    mutant = params.get("mutant") if isinstance(params, dict) else None
    return mutant if isinstance(mutant, dict) else None


def measured() -> dict[str, float]:
    """Seconds per target test, from the last measured run (`mutant_seconds.json`)."""
    return dict(json.loads(SECONDS_FILE.read_text(encoding="utf-8"))["seconds"])


def deal(targets: list[str], seconds: dict[str, float]) -> tuple[dict[str, str], list[str]]:
    """Each target test's mutants shard, and the order of the targets, longest group first:
    a group of n mutants costs n + 1 runs of its test (the baseline's one included), and goes
    to the shard with the least so far (ties: the first)."""
    fallback = statistics.median(seconds.values()) if seconds else 1.0
    count: dict[str, int] = {}
    for t in targets:
        count[t] = count.get(t, 0) + 1
    cost = {t: (n + 1) * seconds.get(t, fallback) for t, n in count.items()}
    order = sorted(cost, key=lambda t: (-cost[t], t))
    load = dict.fromkeys(MUTANT_SHARDS, 0.0)
    where: dict[str, str] = {}
    for t in order:
        where[t] = min(MUTANT_SHARDS, key=lambda s: load[s])
        load[where[t]] += cost[t]
    return where, order


def graph_measured() -> dict[str, float]:
    """Call seconds per graph test (its id in the file), from `graph_seconds.json`."""
    return dict(json.loads(GRAPH_SECONDS_FILE.read_text(encoding="utf-8"))["seconds"])


def deal_graph(tests: list[str], seconds: dict[str, float]) -> dict[str, str]:
    """Each graph test's shard: longest first (ties: the first collected) to the shard with
    the least so far (ties: the first); a test `seconds` doesn't time counts at its least."""
    fallback = min(seconds.values()) if seconds else 1.0
    took = {t: seconds.get(t, fallback) for t in tests}
    order = sorted(range(len(tests)), key=lambda n: (-took[tests[n]], n))
    load = dict.fromkeys(GRAPH_SHARDS, 0.0)
    where: dict[str, str] = {}
    for n in order:
        where[tests[n]] = min(GRAPH_SHARDS, key=lambda s: load[s])
        load[where[tests[n]]] += took[tests[n]]
    return where


def select(items: list[Any], shard: str) -> list[Any]:
    """The items `shard` runs, in the order it runs them."""
    if shard not in SHARDS:
        raise ValueError(f"TEST_SHARD {shard!r} is not a shard: {', '.join(SHARDS)}")
    mutants = [i for i in items if _mutant(i) is not None]
    target = {id(i): str((_mutant(i) or {}).get("test", "")) for i in mutants}
    where, order = deal([target[id(i)] for i in mutants], measured())
    rank = {t: n for n, t in enumerate(order)}
    longest_first = sorted(mutants, key=lambda i: rank[target[id(i)]])  # stable
    dealt = {id(i): where[target[id(i)]] for i in mutants}
    graph = [i for i in items if _path(i.nodeid) == GRAPH_FILE]
    named = {id(i): i.nodeid.split("::", 1)[1] for i in graph}
    on = deal_graph([named[id(i)] for i in graph], graph_measured())
    dealt.update({id(i): on[named[id(i)]] for i in graph})

    def shard_of(item: Any) -> str:
        if id(item) in dealt:
            return dealt[id(item)]
        path = _path(item.nodeid)
        return MUTANT_SHARDS[0] if path == MUTANTS_FILE else FILES.get(path, "rest")

    if shard in MUTANT_SHARDS:
        rest = [i for i in items if id(i) not in dealt and shard_of(i) == shard]
        return [i for i in longest_first if dealt[id(i)] == shard] + rest
    return [i for i in items if shard_of(i) == shard]


# A line of `mutant_times`: its whole time, its call's, its name. Lines from before the
# call column (their time was the call's alone) are read the same way.
TIME_LINE = re.compile(r"^(?:\S+Z )?\s*([0-9.]+) s  (?:call\s+([0-9.]+) s  )?(.+)$")


def seconds_from_log(log: str, mutants: list[dict[str, Any]]) -> dict[str, float]:
    """Each target test's longest mutant call in `log` (the lines `mutant_times` prints,
    with or without the runner's timestamps); a mutant the log doesn't time is left out.
    The call, not the whole time: the shard's first mutant also carries the baseline's
    set-up, one run of every target, which `deal` counts per group already."""
    took = {
        m.group(3): float(m.group(2) or m.group(1))
        for m in map(TIME_LINE.match, log.splitlines())
        if m
    }
    out: dict[str, float] = {}
    for m in mutants:
        if m["name"] in took:
            out[m["test"]] = max(out.get(m["test"], 0.0), took[m["name"]])
    return {t: round(s, 1) for t, s in sorted(out.items())}


# A `--durations` line: its time, `call`, the test's id (`\` where Windows wrote it).
DURATION_LINE = re.compile(r"^(?:\S+Z )?([0-9.]+)s call\s+(\S.*?)\s*$")


def graph_seconds_from_log(log: str) -> dict[str, float]:
    """Each graph test's call seconds in `log` (the `--durations` lines of a graph shard),
    by its id in the file; set-up and tear-down lines and other files' tests are left out."""
    out: dict[str, float] = {}
    for m in map(DURATION_LINE.match, log.splitlines()):
        if m and "::" in m.group(2):
            path, test = m.group(2).split("::", 1)
            if path.replace("\\", "/") == GRAPH_FILE:
                out[test] = max(out.get(test, 0.0), float(m.group(1)))
    return dict(sorted(out.items()))


MUTANT_TEST = "tests/test_mutants.py::test_mutant_is_caught["


def mutant_times(reports: list[Any]) -> list[str]:
    """Each mutant's time in a run, slowest first, from pytest's own reports (set-up, call
    and tear-down added up, then the call's alone), and a first line naming the slowest
    (steering's item 2c): the mutant shards are the longest jobs, so their output says where
    the time goes. A shard's first mutant also carries the harness's set-up (its copy and
    baseline). No mutant ran: no lines."""
    took: dict[str, float] = {}
    calls: dict[str, float] = {}
    for r in reports:
        node = str(getattr(r, "nodeid", ""))
        if node.startswith(MUTANT_TEST) and node.endswith("]"):
            name = node[len(MUTANT_TEST) : -1]
            seconds = float(getattr(r, "duration", 0.0) or 0.0)
            took[name] = took.get(name, 0.0) + seconds
            if getattr(r, "when", "") == "call":
                calls[name] = calls.get(name, 0.0) + seconds
    if not took:
        return []
    order = sorted(took.items(), key=lambda kv: -kv[1])
    name, most = order[0]
    total = sum(took.values())
    head = f"slowest mutant: {name} ({most:.1f} s); {len(took)} mutants, {total:.1f} s in all"
    return [head, *(f"{s:6.1f} s  call {calls.get(n, 0.0):6.1f} s  {n}" for n, s in order)]


def _write(path: Path, seconds: dict[str, float]) -> None:
    path.write_text(
        json.dumps({**json.loads(path.read_text(encoding="utf-8")), "seconds": seconds},
                   indent=1, ensure_ascii=False) + "\n", encoding="utf-8")  # fmt: skip
    print(f"{len(seconds)} tests timed; set `run` in {path.name} by hand")


if __name__ == "__main__" and sys.argv[1:2] == ["--graph"]:  # python tests/shards.py --graph LOG
    logs = "\n".join(Path(a).read_text(encoding="utf-8-sig") for a in sys.argv[2:])
    if not (graph := graph_seconds_from_log(logs)):
        sys.exit("no graph test times in the logs: give the logs of the graph shards")
    _write(GRAPH_SECONDS_FILE, graph)
elif __name__ == "__main__":  # python tests/shards.py LOG [LOG ...] (a run's mutant shard logs)
    toml = Path(__file__).with_name("mutants.toml").read_text(encoding="utf-8")
    logs = "\n".join(Path(a).read_text(encoding="utf-8-sig") for a in sys.argv[1:])
    found = seconds_from_log(logs, tomllib.loads(toml)["mutant"])
    if not found:
        sys.exit("no mutant times in the logs: give the logs of the mutants shards")
    _write(SECONDS_FILE, found)
