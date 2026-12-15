import Mathlib.Algebra.BigOperators.Group.Finset.Basic
import Mathlib.Analysis.SpecialFunctions.Pow.Real
import Mathlib.Data.List.Nodup

/-!
# The evidence's summary statistics (P-exp-1)

`kits/ml/ml_checks/verify.py::_summary` reads one value per seed from a mapping keyed by
seed (so no seed is listed twice) and writes `mean = statistics.fmean(values)` and
`std = statistics.stdev(values) if len(values) > 1 else 0.0`. This file models that
computation over the list of seeds in the mapping's order (`codeMean`, `codeSd`) and proves
that, over 5 or more distinct seeds, it is the defined sample mean and sample standard
deviation of the values over the set of seeds (`defMean`, `defSd`), whatever the order.
-/

open Finset

namespace Evidence

/-- The defined sample mean of `x` over the seeds `s`. -/
noncomputable def defMean (s : Finset ℕ) (x : ℕ → ℝ) : ℝ :=
  (∑ i ∈ s, x i) / s.card

/-- The defined sample standard deviation (denominator `n - 1`) of `x` over `s`. -/
noncomputable def defSd (s : Finset ℕ) (x : ℕ → ℝ) : ℝ :=
  Real.sqrt ((∑ i ∈ s, (x i - defMean s x) ^ 2) / ((s.card : ℝ) - 1))

/-- What `_summary` computes for `mean`: the values in the mapping's order, summed and
divided by their count (`statistics.fmean`). -/
noncomputable def codeMean (seeds : List ℕ) (x : ℕ → ℝ) : ℝ :=
  (seeds.map x).sum / seeds.length

/-- What `_summary` computes for `std`: `statistics.stdev` (the square root of the sum of
squared deviations from the mean over `n - 1`) when there is more than one value, else 0. -/
noncomputable def codeSd (seeds : List ℕ) (x : ℕ → ℝ) : ℝ :=
  if 1 < seeds.length then
    Real.sqrt ((seeds.map (fun i => (x i - codeMean seeds x) ^ 2)).sum / ((seeds.length : ℝ) - 1))
  else 0

theorem codeMean_eq (seeds : List ℕ) (x : ℕ → ℝ) (hnd : seeds.Nodup) :
    codeMean seeds x = defMean seeds.toFinset x := by
  unfold codeMean defMean
  rw [List.sum_toFinset _ hnd, List.toFinset_card_of_nodup hnd]

-- P-exp-1
theorem evidence_summary_is_defined_statistics (seeds : List ℕ) (x : ℕ → ℝ)
    (hnd : seeds.Nodup) (h5 : 5 ≤ seeds.length) :
    codeMean seeds x = defMean seeds.toFinset x ∧
      codeSd seeds x = defSd seeds.toFinset x := by
  refine ⟨codeMean_eq seeds x hnd, ?_⟩
  have hlen : 1 < seeds.length := by omega
  unfold codeSd defSd
  rw [if_pos hlen, codeMean_eq seeds x hnd, List.toFinset_card_of_nodup hnd,
    List.sum_toFinset (fun i => (x i - defMean seeds.toFinset x) ^ 2) hnd]

end Evidence
