"""scripts/check_proofs.py: one test per pass rule (docs/proof-verification-spec.md, section
3), each with a mutant in tests/mutants.toml that must fail it.

The checkers (lake, dafny, TLC) are stood in by a fake runner that answers as each tool
does, so these tests run where the provers aren't installed (the CI test jobs, Windows
included). CI's `proofs` job runs the real checkers on this repository's proofs.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import check_proofs as cp
import pytest

from paths import REPO_ROOT

LEAN = """namespace T

def double (n : Nat) : Nat := n + n

-- P-t-1
theorem double_even (n : Nat) : double n % 2 = 0 := by
  unfold double
  omega

end T
"""

DAFNY = """function Twice(x: int): int { x + x }

// P-t-2
lemma TwiceEven(x: int)
  ensures Twice(x) % 2 == 0
{
}
"""

TLA = """---- MODULE Counter ----
EXTENDS Naturals
VARIABLE x
Init == x = 0
Next == x' = IF x < 3 THEN x + 1 ELSE 0
\\* P-t-3
Bounded == x <= 3
====
"""

BUG = """\\* bug for: Counter.Bounded
---- MODULE Counter_Bounded_1 ----
EXTENDS Naturals
VARIABLE x
Init == x = 0
Next == x' = IF x < 4 THEN x + 1 ELSE 0
Bounded == x <= 3
====
"""

CFG = "INIT Init\nNEXT Next\nINVARIANT Bounded\n"

ROWS = (
    "| P-t-1 | double is even | proofs/lean/Proofs/A.lean | lean | code/thing.py::double"
    " | tests/test_thing.py::test_double |",
    "| P-t-2 | twice is even | proofs/dafny/D.dfy | dafny | code/thing.py::twice"
    " | tests/test_thing.py::test_twice |",
    "| P-t-3 | the counter stays at most 3 | proofs/tla/Counter.tla | tla | code/thing.py | — |",
)
PROPERTIES = (
    "# Properties\n\n| Id | Reads | File | Tool | Covers | Follows |\n|---|---|---|---|---|---|\n"
    + "\n".join(ROWS)
    + "\n"
)


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _project(root: Path) -> Path:
    """A project whose three properties all check, with each tool's files."""
    _write(root, "proofs/PROPERTIES.md", PROPERTIES)
    _write(root, "proofs/lean/lakefile.toml", 'name = "proofs"\n[[lean_lib]]\nname = "Proofs"\n')
    _write(root, "proofs/lean/Proofs/A.lean", LEAN)
    _write(root, "proofs/dafny/D.dfy", DAFNY)
    _write(root, "proofs/tla/Counter.tla", TLA)
    _write(root, "proofs/tla/Counter.cfg", CFG)
    _write(root, "proofs/tla/bugs/Counter_Bounded_1.tla", BUG)
    _write(root, "proofs/tla/bugs/Counter_Bounded_1.cfg", CFG)
    _write(
        root,
        "code/thing.py",
        "def double(n):\n    return n + n\n\n\ndef twice(x):\n    return 2 * x\n",
    )
    _write(
        root,
        "tests/test_thing.py",
        "def test_double():\n    pass\n\n\ndef test_twice():\n    pass\n",
    )
    return root


class Fake:
    """Answers as lake, dafny and TLC do when the proofs check; `answers` overrides one
    command (keyed by `lake build`, `axioms`, `dafny verify`, a TLC spec's file name)."""

    def __init__(self, root: Path, missing: tuple[str, ...] = ()) -> None:
        self.root = root
        self.missing = missing
        self.answers: dict[str, cp.Ran] = {}
        self.calls: list[list[str]] = []
        jar = root / "tla2tools.jar"
        jar.write_bytes(b"")
        self.tools = cp.Tools(run=self.run, which=self.which, tla2tools=str(jar))

    def which(self, name: str) -> str | None:
        return None if name in self.missing else f"/fake/{name}"

    def run(self, cmd: list[str], cwd: Path, timeout: float) -> cp.Ran:
        self.calls.append(cmd)
        tool = Path(cmd[0]).name
        if tool == "lake" and cmd[1:] == ["build"]:
            return self.answers.get("lake build", cp.Ran(0, "Build completed successfully."))
        if tool == "lake" and cmd[-1] == "--version":
            return cp.Ran(0, "Lean (version 4.20.0, x86_64-unknown-linux-gnu)")
        if tool == "lake":
            if "axioms" in self.answers:
                return self.answers["axioms"]
            probe = (cwd / cmd[-1]).read_text(encoding="utf-8")
            names = [ln.split()[-1] for ln in probe.splitlines() if ln.startswith("#print")]
            return cp.Ran(0, "\n".join(f"'{n}' depends on axioms: [propext]" for n in names))
        if tool == "dafny" and cmd[1] == "verify":
            return self.answers.get(
                "dafny verify",
                cp.Ran(0, "\nDafny program verifier finished with 1 verified, 0 errors\n"),
            )
        if tool == "dafny":
            return cp.Ran(0, "4.11.0+fcb2042d6d043a2634f0854338c08feeaaaf4ae2")
        if tool == "java" and "-version" in cmd:
            return cp.Ran(0, "TLC2 Version 2.18 of Day Month 20?? (rev: 1.7.4)")
        spec = cmd[-1]
        if spec in self.answers:
            return self.answers[spec]
        if spec.startswith("Counter_Bounded"):
            return cp.Ran(12, "Error: Invariant Bounded is violated.\nError: The behavior ...")
        return cp.Ran(0, f"Model checking completed. No error has been found.\n{spec}")


def _check(root: Path, fake: Fake, **kw: object) -> cp.Verdict:
    return cp.check(root, tools=fake.tools, **kw)  # type: ignore[arg-type]


def _rules(v: cp.Verdict) -> set[str]:
    return {p.rule for p in v.problems}


def test_a_project_whose_proofs_all_check_is_proved(tmp_path: Path) -> None:
    root = _project(tmp_path)
    fake = Fake(root)
    v = _check(root, fake)
    assert v.verdict == cp.PROVED, v.text()
    assert v.problems == []
    ran = {Path(c[0]).name + " " + c[-1] for c in fake.calls}
    assert {"lake build", "dafny proofs/dafny/D.dfy"} <= ran
    assert any(c[-1] == "Counter.tla" for c in fake.calls)
    assert any(c[-1] == "Counter_Bounded_1.tla" for c in fake.calls)
    assert [p["id"] for p in v.properties] == ["P-t-1", "P-t-2", "P-t-3"]


@pytest.mark.scenario("Rule 1: every checker with files exits 0, and a missing one fails")
def test_rule_1_a_checker_that_fails_or_is_missing_fails_the_verdict(tmp_path: Path) -> None:
    """Rule 1. Each tool's failure, and each tool missing, makes the verdict failed."""
    root = _project(tmp_path)
    for key, answer in (
        ("lake build", cp.Ran(1, "error: A.lean:6:0: unsolved goals")),
        ("dafny verify", cp.Ran(4, "D.dfy(4,0): Error: a postcondition could not be proved")),
        ("dafny verify", cp.Ran(0, "Dafny program verifier finished with 1 verified, 1 errors")),
        ("Counter.tla", cp.Ran(13, "Error: TLC threw an unexpected exception.")),
    ):
        fake = Fake(root)
        fake.answers[key] = answer
        v = _check(root, fake)
        assert v.verdict == cp.FAILED, (key, v.text())
        assert "1" in _rules(v), (key, v.text())
    for tool in ("lake", "dafny", "java"):
        v = _check(root, Fake(root, missing=(tool,)))
        assert v.verdict == cp.FAILED, tool
        assert any(p.rule == "missing tool" and tool in p.what for p in v.problems), v.text()


@pytest.mark.parametrize(
    ("rel", "find", "replace", "what"),
    [
        ("proofs/lean/Proofs/A.lean", "  unfold double\n  omega", "  sorry", "`sorry`"),
        ("proofs/lean/Proofs/A.lean", "  unfold double\n  omega", "  admit", "`admit`"),
        ("proofs/lean/Proofs/A.lean", "  omega", "  native_decide", "`native_decide`"),
        (
            "proofs/lean/Proofs/A.lean",
            "namespace T\n",
            "namespace T\naxiom cheat : False\n",
            "axiom cheat",
        ),
        ("proofs/dafny/D.dfy", "{\n}", "{\n  assume Twice(x) % 2 == 0;\n}", "`assume`"),
        ("proofs/dafny/D.dfy", "lemma TwiceEven", "lemma {:axiom} TwiceEven", "{:axiom}"),
        (
            "proofs/dafny/D.dfy",
            "lemma TwiceEven",
            "lemma {:verify false} TwiceEven",
            "{:verify false}",
        ),
        ("proofs/dafny/D.dfy", "function Twice", "function {:extern} Twice", "{:extern}"),
        ("proofs/dafny/D.dfy", "\n{\n}\n", "\n", "has no body"),
        ("proofs/tla/Counter.cfg", "INVARIANT Bounded\n", "", "never checked"),
    ],
)
@pytest.mark.scenario("Rule 2: no escape hatch, outside comments and strings")
def test_rule_2_an_escape_hatch_fails_the_verdict(
    tmp_path: Path, rel: str, find: str, replace: str, what: str
) -> None:
    """Rule 2. Each escape hatch, in a project that otherwise checks (the fake checkers
    still say yes), is found by the scan."""
    root = _project(tmp_path)
    path = root / rel
    text = path.read_text(encoding="utf-8")
    assert text.count(find) == 1
    path.write_text(text.replace(find, replace), encoding="utf-8")
    v = _check(root, Fake(root))
    assert v.verdict == cp.FAILED, v.text()
    assert any(p.rule == "2" and what in p.what for p in v.problems), v.text()


def test_rule_2_reads_no_comment_or_string_and_allows_a_listed_axiom(tmp_path: Path) -> None:
    root = _project(tmp_path)
    lean = root / "proofs/lean/Proofs/A.lean"
    text = lean.read_text(encoding="utf-8").replace(
        "namespace T\n",
        'namespace T\n-- no sorry here\n/- nor admit /- nested sorry -/ -/\ndef s := "sorry"\n'
        "axiom choice' : True\n",
    )
    lean.write_text(text, encoding="utf-8")
    dfy = root / "proofs/dafny/D.dfy"
    dfy.write_text("// assume nothing\n/* {:axiom} */\n" + DAFNY, encoding="utf-8")
    _write(root, "proofs/axioms-allowlist.txt", "# reviewed\nchoice'\n")
    v = _check(root, Fake(root))
    assert v.verdict == cp.PROVED, v.text()


def test_rule_2_a_sorry_the_build_or_axioms_report_fails(tmp_path: Path) -> None:
    """Rule 2 through Lean's own reports: the build's "declaration uses 'sorry'" warning
    (lake build still exits 0) and `#print axioms` naming sorryAx or another axiom."""
    root = _project(tmp_path)
    fake = Fake(root)
    fake.answers["lake build"] = cp.Ran(0, "warning: A.lean:5:8: declaration uses 'sorry'")
    v = _check(root, fake)
    assert v.verdict == cp.FAILED
    assert any("declaration that uses 'sorry'" in p.what for p in v.problems), v.text()
    for axioms in ("[propext, sorryAx]", "[Classical.choice, T.cheat]"):
        fake = Fake(root)
        fake.answers["axioms"] = cp.Ran(0, f"'T.double_even' depends on axioms: {axioms}")
        v = _check(root, fake)
        assert v.verdict == cp.FAILED, axioms
        assert any(p.rule == "2" and "rests on axioms" in p.what for p in v.problems), v.text()


@pytest.mark.scenario("Rule 3: TLC stopped at a limit or the time limit is a FAIL")
def test_rule_3_tlc_that_does_not_finish_fails(tmp_path: Path) -> None:
    """Rule 3. TLC stopped at --tlc-timeout, or out of memory, is a failure under rule 3,
    never a pass, even with output that looks clean so far."""
    root = _project(tmp_path)
    fake = Fake(root)
    fake.answers["Counter.tla"] = cp.Ran(-1, "Progress(9): 1000 states generated", timed_out=True)
    v = _check(root, fake, tlc_timeout=5)
    assert v.verdict == cp.FAILED
    assert any(p.rule == "3" and "time limit" in p.what for p in v.problems), v.text()
    fake = Fake(root)
    fake.answers["Counter.tla"] = cp.Ran(75, "java.lang.OutOfMemoryError: Java heap space")
    v = _check(root, fake)
    assert v.verdict == cp.FAILED
    assert any(p.rule == "3" for p in v.problems), v.text()


@pytest.mark.parametrize(
    ("rel", "find", "replace", "what"),
    [
        ("proofs/PROPERTIES.md", "proofs/dafny/D.dfy |", "proofs/dafny/E.dfy |", "doesn't exist"),
        ("proofs/PROPERTIES.md", "| P-t-2 |", "| P-t-9 |", "P-t-2 has no row"),
        ("proofs/PROPERTIES.md", "code/thing.py::twice", "code/thing.py::thrice", "no thrice"),
        ("proofs/PROPERTIES.md", "code/thing.py |", "code/gone.py |", "doesn't exist"),
        (
            "proofs/PROPERTIES.md",
            "test_thing.py::test_twice",
            "test_thing.py::test_gone",
            "not a test that exists",
        ),
        ("proofs/PROPERTIES.md", "| P-t-1 | double", "| P-t-2 | double", "P-t-2 has 2 rows"),
        ("proofs/lean/Proofs/A.lean", "-- P-t-1\n", "", "holds no property"),
        ("proofs/dafny/D.dfy", "// P-t-2\n", "// P-t-1\n", "more than one statement"),
        (
            "proofs/dafny/D.dfy",
            "// P-t-2\nlemma",
            "// P-t-2\n\nghost const k := 1\nlemma",
            "not on the line before",
        ),
    ],
)
@pytest.mark.scenario("Rule 4: PROPERTIES.md and the proof files map both ways")
def test_rule_4_properties_and_files_must_map_both_ways(
    tmp_path: Path, rel: str, find: str, replace: str, what: str
) -> None:
    root = _project(tmp_path)
    path = root / rel
    text = path.read_text(encoding="utf-8")
    assert text.count(find) == 1
    path.write_text(text.replace(find, replace), encoding="utf-8")
    v = _check(root, Fake(root))
    assert v.verdict == cp.FAILED, v.text()
    assert any(p.rule == "4" and what in p.what for p in v.problems), v.text()


def test_rule_4_no_proofs_at_all_proves_nothing(tmp_path: Path) -> None:
    v = _check(tmp_path, Fake(tmp_path))
    assert v.verdict == cp.FAILED
    assert any("nothing is proved" in p.what for p in v.problems)


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "GIT_CONFIG_NOSYSTEM": "1"},
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def _committed(root: Path) -> str:
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    return _git(root, "rev-parse", "HEAD")


def _edit(root: Path, rel: str, find: str, replace: str) -> None:
    path = root / rel
    text = path.read_text(encoding="utf-8")
    assert text.count(find) == 1, (rel, find)
    path.write_text(text.replace(find, replace), encoding="utf-8")


@pytest.mark.scenario("Rule 5: a changed statement needs the owner's accept of its fingerprint")
def test_rule_5_a_changed_statement_needs_the_owners_accept(tmp_path: Path) -> None:
    """Rule 5. A statement change since the base is unreviewed until `## Spec review`
    accepts its fingerprint; a stale accept counts for nothing; a new proof of the same
    statement needs no accept; a change to a definition the statement uses does."""
    root = _project(tmp_path)
    base = _committed(root)
    assert _check(root, Fake(root), base=base).changed == {}
    _edit(root, "proofs/lean/Proofs/A.lean", "  unfold double\n  omega", "  simp [double]; omega")
    v = _check(root, Fake(root), base=base)
    assert v.changed == {} and v.verdict == cp.PROVED, "a new proof is no statement change"
    _edit(root, "proofs/dafny/D.dfy", "ensures Twice(x) % 2 == 0", "ensures Twice(x) % 2 >= 0")
    v = _check(root, Fake(root), base=base)
    assert v.verdict == cp.UNREVIEWED, v.text()
    assert v.changed is not None and list(v.changed) == ["P-t-2"]
    fp = v.changed["P-t-2"]
    body = f"## Spec review\n\n- Statements changed: P-t-2\n- Accepted: P-t-2 {fp}\n"
    assert _check(root, Fake(root), base=base, body=body).verdict == cp.PROVED
    elsewhere = f"## Summary\n\n- Accepted: P-t-2 {fp}\n\n## Spec review\n\n- Accepted: none\n"
    assert _check(root, Fake(root), base=base, body=elsewhere).verdict == cp.UNREVIEWED
    _edit(root, "proofs/dafny/D.dfy", "{ x + x }", "{ x + x + 2 }")
    v = _check(root, Fake(root), base=base, body=body)
    assert v.verdict == cp.UNREVIEWED, "the accepted fingerprint is stale"
    assert v.changed is not None and v.changed["P-t-2"] != fp
    _edit(root, "proofs/lean/Proofs/A.lean", "n + n", "2 * n")
    v = _check(root, Fake(root), base=base)
    assert v.changed is not None and "P-t-1" in v.changed, "a used definition changed"
    _edit(root, "proofs/PROPERTIES.md", "the counter stays at most 3", "the counter is small")
    _write(root, "proofs/axioms-allowlist.txt", "choice'\n")
    v = _check(root, Fake(root), base=base)
    assert v.changed is not None and {"P-t-3", "axioms"} <= set(v.changed), v.changed


def test_rule_5_review_only_runs_no_checker(tmp_path: Path) -> None:
    root = _project(tmp_path)
    base = _committed(root)
    _edit(root, "proofs/tla/Counter.tla", "x <= 3", "x <= 4")
    fake = Fake(root, missing=("lake", "dafny", "java"))
    v = _check(root, fake, base=base, review_only=True)
    assert fake.calls == []
    assert v.verdict == cp.UNREVIEWED and v.changed is not None and "P-t-3" in v.changed


@pytest.mark.scenario("Each TLA+ invariant has a seeded bug TLC rejects")
def test_each_invariant_needs_a_seeded_bug_tlc_rejects(tmp_path: Path) -> None:
    """Seeded bugs. An invariant with no bug spec, a bug TLC accepts, and a bug TLC rejects
    for another reason each fail."""
    root = _project(tmp_path)
    fake = Fake(root)
    fake.answers["Counter_Bounded_1.tla"] = cp.Ran(0, cp.TLC_DONE)
    v = _check(root, fake)
    assert v.verdict == cp.FAILED
    assert any(p.rule == "seeded" and "must report Bounded" in p.what for p in v.problems)
    fake = Fake(root)
    fake.answers["Counter_Bounded_1.tla"] = cp.Ran(11, "Error: Deadlock reached.")
    assert _check(root, fake).verdict == cp.FAILED
    (root / "proofs/tla/bugs/Counter_Bounded_1.tla").unlink()
    v = _check(root, Fake(root))
    assert v.verdict == cp.FAILED
    assert any(p.rule == "seeded" and "no seeded bug" in p.what for p in v.problems), v.text()


@pytest.mark.scenario("Rule 6: the proofs are added to CI's gates, not put in their place")
def test_rule_6_ci_runs_the_proofs_beside_the_tests() -> None:
    """Rule 6. check_proofs doesn't run the tests: CI's own jobs do, and a "yes" needs
    every job green (governance.ci_jobs reads them from the workflow). This holds the
    workflow to having both the test jobs and the proofs job, and the proofs job to running
    check_proofs on the repository with its pinned tools."""
    import yaml

    import governance

    jobs = governance.ci_jobs(REPO_ROOT)
    assert "proofs" in jobs, jobs
    assert {"test (ubuntu-latest, rest)", "test (windows-latest, rest)"} <= set(jobs), jobs
    ci = yaml.safe_load((REPO_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    runs = "\n".join(str(step.get("run", "")) for step in ci["jobs"]["proofs"]["steps"])
    assert "python scripts/check_proofs.py" in runs
    for pinned in ("sha256sum -c", "tla2tools.jar", "dafny-4.11.0", "lake exe cache get"):
        assert pinned in runs, pinned


def test_the_repositorys_own_proofs_map_and_scan_clean() -> None:
    """This repository's proofs: rules 2 and 4 hold (the checkers themselves run in CI's
    proofs job), and each property is the one PROPERTIES.md names."""
    rows, problems = cp.read_properties(REPO_ROOT)
    stmts, more = cp.statements(REPO_ROOT)
    problems += more + cp.scan(REPO_ROOT, rows) + cp.check_map(REPO_ROOT, rows, stmts)
    assert problems == []
    assert {r.id for r in rows} == {"P-exp-1", "P-exp-2", "P-tpl-1"}
    assert {s.id: s.full_name for s in stmts} == {
        "P-exp-1": "Evidence.evidence_summary_is_defined_statistics",
        "P-exp-2": "SignFlip.sign_flip_rejects_at_level",
        "P-tpl-1": "NeverOverwritesUserDataWithoutBackup",
    }


def test_the_command_line_prints_the_verdict_and_exits_by_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cp.main(["--root", str(tmp_path), "--json"]) == 1
    out = capsys.readouterr().out
    assert '"verdict": "failed"' in out
    with pytest.raises(SystemExit):
        cp.main(["--root", str(tmp_path), "--review-only"])


@pytest.mark.scenario("The proof gate checks proofs kept outside proofs/")
def test_any_layout_checks_and_scans_what_it_finds_and_never_says_proved(tmp_path: Path) -> None:
    """--any-layout (the global hook's check where there is no proofs/PROPERTIES.md): every
    Lean project, Dafny file and TLA+ spec with a .cfg found is checked and scanned; folders
    like .lake and node_modules are not read; a pass is "checked", never proved."""
    root = tmp_path
    _write(root, "math/lakefile.toml", 'name = "m"\n')
    _write(root, "math/M/A.lean", LEAN)
    _write(root, "core/D.dfy", DAFNY)
    _write(root, "spec/Counter.tla", TLA)
    _write(root, "spec/Counter.cfg", CFG)
    _write(root, "spec/NoCfg.tla", TLA)
    _write(root, "node_modules/x/Bad.dfy", "lemma B() ensures false { assume false; }\n")
    _write(root, "math/.lake/packages/dep/Dep.lean", "theorem t : False := sorry\n")
    fake = Fake(root)
    v = cp.check_any_layout(root, tools=fake.tools)
    assert v.verdict == cp.CHECKED and v.problems == [], v.text()
    found = cp.find_proofs(root)
    assert found.lean == [root / "math"]
    assert found.dafny == [root / "core" / "D.dfy"]
    assert found.tla == [root / "spec" / "Counter.tla"]
    ran = [(Path(c[0]).name, c[-1]) for c in fake.calls]
    assert ("lake", "build") in ran and ("dafny", "core/D.dfy") in ran
    assert ("java", "Counter.tla") in ran and ("java", "NoCfg.tla") not in ran

    _write(root, "core/D.dfy", DAFNY.replace("{\n}", "{ assume false; }"))
    _write(root, "math/M/A.lean", LEAN.replace("omega", "sorry"))
    hatches = cp.check_any_layout(root, tools=fake.tools)
    assert hatches.verdict == cp.FAILED
    assert {(p.rule, p.where) for p in hatches.problems} >= {
        ("2", "core/D.dfy:6"),
        ("2", "math/M/A.lean:8"),
    }

    for tool in ("lake", "dafny", "java"):
        missing = cp.check_any_layout(root, tools=Fake(root, missing=(tool,)).tools)
        assert missing.verdict == cp.FAILED
        assert "missing tool" in {p.rule for p in missing.problems}, tool

    empty = tmp_path / "empty"
    empty.mkdir()
    nothing = cp.check_any_layout(empty, tools=Fake(empty).tools)
    assert nothing.verdict == cp.CHECKED and "no proof files found" in nothing.notes
    assert cp.main(["--any-layout", "--root", str(empty)]) == 0
