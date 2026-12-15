import Mathlib.Algebra.BigOperators.Group.Finset.Basic
import Mathlib.Data.Fintype.Pi
import Mathlib.Data.Real.Basic
import Mathlib.Algebra.Order.Field.Basic
import Mathlib.Tactic.Linarith
import Mathlib.Tactic.Positivity
import Mathlib.Data.Finset.Max
import Mathlib.Data.Fintype.BigOperators

/-!
# The sign-flip test rejects at its stated level (P-exp-2)

`kits/ml/ml_checks/stats.py::paired_permutation_test`, on its exact path (16 seeds or
fewer), computes the one-sided p-value of the paired differences `d` as the share of the
`2^n` sign patterns whose flipped sum reaches the observed sum, less a small tolerance
`tie ≥ 0` (`np.mean(sums >= observed - tie)`), and `verdict` calls the result significant
only when `p ≤ alpha`.

The test's assumption (its null hypothesis) is that each difference is as likely to be
positive as negative given its size: the observed differences are `flip ε a` for sizes `a`
and a sign pattern `ε` drawn uniformly from all `2^n`. Under it, the probability that the
test rejects is the number of patterns `ε` for which it rejects, over `2^n`. The theorem
says that number is at most `alpha · 2^n`, for any sizes, any tolerance `≥ 0` and any
`alpha ≥ 0`.
-/

open Finset

namespace SignFlip

/-- `+x` for a `true` sign, `-x` for `false`. -/
def sgn (b : Bool) (x : ℝ) : ℝ := if b then x else -x

/-- The differences a sign pattern makes of the sizes `a`. -/
def flip {n : ℕ} (ε : Fin n → Bool) (a : Fin n → ℝ) : Fin n → ℝ := fun i => sgn (ε i) (a i)

/-- The sum of `d` with each difference's sign set by `η`. -/
def flipped {n : ℕ} (η : Fin n → Bool) (d : Fin n → ℝ) : ℝ := ∑ i, sgn (η i) (d i)

/-- The code's p-value on its exact path: the share of sign patterns whose flipped sum is at
least the observed sum less the tolerance `tie`. -/
noncomputable def pval {n : ℕ} (d : Fin n → ℝ) (tie : ℝ) : ℝ :=
  ((univ.filter (fun η : Fin n → Bool => ∑ i, d i - tie ≤ flipped η d)).card : ℝ) / 2 ^ n

/-- A permutation test's level, for any statistic on any finite set of equally likely
outcomes: the outcomes whose p-value is at most `α` are at most `α` of all of them. -/
theorem level_of_finite_test {G : Type*} [Fintype G] [DecidableEq G] (T : G → ℝ) (tie α : ℝ)
    (htie : 0 ≤ tie) (hα : 0 ≤ α) :
    ((univ.filter (fun g : G =>
        ((univ.filter (fun h : G => T g - tie ≤ T h)).card : ℝ) ≤ α * Fintype.card G)).card : ℝ)
      ≤ α * Fintype.card G := by
  set R := univ.filter (fun g : G =>
    ((univ.filter (fun h : G => T g - tie ≤ T h)).card : ℝ) ≤ α * Fintype.card G)
  rcases R.eq_empty_or_nonempty with hR | hR
  · rw [hR, card_empty, Nat.cast_zero]
    exact mul_nonneg hα (Nat.cast_nonneg _)
  obtain ⟨g, hg, hmin⟩ := R.exists_min_image T hR
  have hsub : R ⊆ univ.filter (fun h : G => T g - tie ≤ T h) := by
    intro h hh
    simp only [mem_filter, mem_univ, true_and]
    linarith [hmin h hh]
  have hg' := (mem_filter.mp hg).2
  calc (R.card : ℝ) ≤ ((univ.filter (fun h : G => T g - tie ≤ T h)).card : ℝ) := by
        exact_mod_cast card_le_card hsub
    _ ≤ α * Fintype.card G := hg'

/-- Flipping the signs of `flip ε a` by `η` is flipping `a` by the pattern `η == ε`. -/
theorem flipped_flip {n : ℕ} (η ε : Fin n → Bool) (a : Fin n → ℝ) :
    flipped η (flip ε a) = flipped (fun i => η i == ε i) a := by
  unfold flipped flip
  refine sum_congr rfl fun i _ => ?_
  cases h1 : η i <;> cases h2 : ε i <;> simp [sgn, h1, h2]

theorem observed_flip {n : ℕ} (ε : Fin n → Bool) (a : Fin n → ℝ) :
    ∑ i, flip ε a i = flipped ε a := rfl

/-- `η ↦ (η == ε)` is a bijection of the sign patterns (its own inverse). -/
def xnorEquiv {n : ℕ} (ε : Fin n → Bool) : (Fin n → Bool) ≃ (Fin n → Bool) where
  toFun η := fun i => η i == ε i
  invFun θ := fun i => θ i == ε i
  left_inv η := by funext i; cases h1 : η i <;> cases h2 : ε i <;> simp [h1, h2]
  right_inv θ := by funext i; cases h1 : θ i <;> cases h2 : ε i <;> simp [h1, h2]

theorem count_flip {n : ℕ} (ε : Fin n → Bool) (a : Fin n → ℝ) (tie : ℝ) :
    (univ.filter (fun η : Fin n → Bool => ∑ i, flip ε a i - tie ≤ flipped η (flip ε a))).card =
      (univ.filter (fun θ : Fin n → Bool => flipped ε a - tie ≤ flipped θ a)).card := by
  rw [observed_flip]
  simp_rw [flipped_flip]
  exact card_bij (fun η _ => xnorEquiv ε η)
    (fun η hη => by simpa [xnorEquiv] using hη)
    (fun η₁ _ η₂ _ h => (xnorEquiv ε).injective h)
    (fun θ hθ => ⟨(xnorEquiv ε).symm θ, by
      simpa [xnorEquiv, (xnorEquiv ε).apply_symm_apply] using hθ,
      (xnorEquiv ε).apply_symm_apply θ⟩)

-- P-exp-2
theorem sign_flip_rejects_at_level (n : ℕ) (a : Fin n → ℝ) (tie α : ℝ)
    (htie : 0 ≤ tie) (hα : 0 ≤ α) :
    ((univ.filter (fun ε : Fin n → Bool => pval (flip ε a) tie ≤ α)).card : ℝ) / 2 ^ n ≤ α := by
  have hN : (0 : ℝ) < 2 ^ n := by positivity
  have hcard : (Fintype.card (Fin n → Bool) : ℝ) = 2 ^ n := by simp
  have key := level_of_finite_test (fun ε : Fin n → Bool => flipped ε a) tie α htie hα
  rw [hcard] at key
  rw [div_le_iff₀ hN]
  refine le_trans (le_of_eq ?_) key
  congr 2
  ext ε
  simp only [mem_filter, mem_univ, true_and, pval, count_flip]
  rw [div_le_iff₀ hN]

end SignFlip
