// adopt.sh's merge decision (P-tpl-1).
//
// adopt.sh writes into a project that already has files. Each place it writes decides,
// from what it finds at the path, what to do there:
//   CopyIfAbsent   copy_if_absent / copy_file_if_absent / copy_dir_if_absent
//   ProtectSkills  protect_user_skills, run before `openspec init`, which then rewrites
//                  every OpenSpec-named skill path
//   Materialize    materialize_claude_skills, which replaces a skill entry with a copy
//                  when links don't work here or the entry is a broken stub
// `Decide` is that decision; tests/test_proof_models.py runs each function of adopt.sh on
// each kind of entry and checks it acts as `Decide` says (the table in adopt_decisions.json,
// which the proofs CI job regenerates from `Main` below).

datatype Found =
  | Absent          // nothing at the path (no file, no link)
  | Link            // a symbolic link: it holds no data of its own
  | OpenSpecSkill   // a skill folder OpenSpec made (its SKILL.md says author: openspec)
  | BackupName      // a path named *.bak or *.bak.N: a backup adopt.sh made
  | UserData        // anything else: a file or folder the user made

datatype Step = CopyIfAbsent | ProtectSkills | Materialize

datatype Action =
  | Write       // write the template's copy at the path
  | Leave       // do nothing
  | MoveAside   // rename the path to <path>.bak (or .bak.N), then the path is free
  | RemoveLink  // delete the link (not what it points to)

function Decide(step: Step, found: Found): Action {
  match step
  case CopyIfAbsent => if found == Absent then Write else Leave
  case ProtectSkills => if found == UserData then MoveAside else Leave
  case Materialize =>
    match found
    case Link => RemoveLink
    case UserData => MoveAside
    case _ => Leave
}

// Whether something writes at the path once the step has acted: the copy itself, or
// `openspec init` rewriting an OpenSpec-named path after ProtectSkills, or the copy
// Materialize makes after clearing the path.
predicate WrittenAfter(step: Step, found: Found, a: Action) {
  match step
  case CopyIfAbsent => a == Write
  case ProtectSkills => found != BackupName && found != Absent
  case Materialize => a == RemoveLink || a == MoveAside
}

// P-tpl-1
lemma NeverOverwritesUserDataWithoutBackup(step: Step, found: Found)
  requires found == UserData
  ensures Decide(step, found) != Write && Decide(step, found) != RemoveLink
  ensures WrittenAfter(step, found, Decide(step, found)) ==> Decide(step, found) == MoveAside
{
}

function StepName(s: Step): string {
  match s
  case CopyIfAbsent => "CopyIfAbsent"
  case ProtectSkills => "ProtectSkills"
  case Materialize => "Materialize"
}

function FoundName(f: Found): string {
  match f
  case Absent => "Absent"
  case Link => "Link"
  case OpenSpecSkill => "OpenSpecSkill"
  case BackupName => "BackupName"
  case UserData => "UserData"
}

function ActionName(a: Action): string {
  match a
  case Write => "Write"
  case Leave => "Leave"
  case MoveAside => "MoveAside"
  case RemoveLink => "RemoveLink"
}

// Prints the decision table as JSON, one row per step and kind of entry.
method Main() {
  var steps := [CopyIfAbsent, ProtectSkills, Materialize];
  var founds := [Absent, Link, OpenSpecSkill, BackupName, UserData];
  print "[\n";
  var i := 0;
  while i < |steps| {
    var j := 0;
    while j < |founds| {
      var last := i == |steps| - 1 && j == |founds| - 1;
      print "  {\"step\": \"", StepName(steps[i]), "\", \"found\": \"", FoundName(founds[j]),
        "\", \"action\": \"", ActionName(Decide(steps[i], founds[j])), "\"}", if last then "\n" else ",\n";
      j := j + 1;
    }
    i := i + 1;
  }
  print "]\n";
}
