import EsLaw.Index

/-!
# EsLaw.Faults

Semantic propositions (`Prop`) for all structural integrity obligations verified
by the Lean kernel over BOE consolidated legislation:
- `ValidRef`: active norm containing an active block with the cited designation.
- `InactiveLawRef`: cited norm is inactive (repealed, annulled, or expired).
- `InactiveLawBlockRef`: inactive norm that contains a block with the cited designation.
- `InactiveBlockRef`: active norm containing an inactive block with the cited
  designation and no active block with that designation.
- `DanglingRef`: active norm whose complete partition contains no block with
  the cited designation.
- `DuplicateDesig`: active norm containing two distinct positions with active
  blocks sharing the same designation.

The four reference-resolution outcomes (`ValidRef`, `InactiveLawRef`,
`InactiveBlockRef`, `DanglingRef`) are proved pairwise mutually exclusive.
-/

namespace EsLaw

/-- A reference to `desig` resolves to an active block inside an active norm. -/
def ValidRef (p : LawPartition) (desig : DesigCode) : Prop :=
  p.status.isActive = true ∧
  ∃ b, p.HasBlock b ∧ blockDesig b = desig ∧ blockStatus b = .active

/-- A reference targets a norm whose status is no longer active. -/
def InactiveLawRef (p : LawPartition) : Prop :=
  p.status.isActive = false

/-- A reference targets a designation that existed in an inactive norm. -/
def InactiveLawBlockRef (p : LawPartition) (desig : DesigCode) : Prop :=
  p.status.isActive = false ∧
  ∃ b, p.HasBlock b ∧ blockDesig b = desig

/--
A reference to `desig` in an active norm hits a repealed/inactive block and
no active block with the same designation exists anywhere in the partition.
-/
def InactiveBlockRef (p : LawPartition) (desig : DesigCode) : Prop :=
  p.status.isActive = true ∧
  (∃ b, p.HasBlock b ∧ blockDesig b = desig ∧ blockStatus b = .inactive) ∧
  (∀ chunk ∈ p.chunks, ∀ b ∈ chunk, blockDesig b = desig → blockStatus b = .inactive)

/--
A reference to `desig` in an active norm has no matching block anywhere in the
norm's complete partition.
-/
def DanglingRef (p : LawPartition) (desig : DesigCode) : Prop :=
  p.status.isActive = true ∧
  ∀ chunk ∈ p.chunks, ∀ b ∈ chunk, blockDesig b ≠ desig

/--
An active norm contains two distinct partition positions `(c1, i1) ≠ (c2, i2)`
holding active blocks with the same designation `desig`.
-/
def DuplicateDesig (p : LawPartition) (desig : DesigCode) : Prop :=
  p.status.isActive = true ∧
  ∃ c1 i1 c2 i2 b1 b2,
    (c1 ≠ c2 ∨ i1 ≠ i2) ∧
    p.getBlock? c1 i1 = some b1 ∧
    p.getBlock? c2 i2 = some b2 ∧
    blockDesig b1 = desig ∧ blockStatus b1 = .active ∧
    blockDesig b2 = desig ∧ blockStatus b2 = .active

theorem not_valid_and_inactiveLaw {p : LawPartition} {d : DesigCode} :
    ¬ (ValidRef p d ∧ InactiveLawRef p) := by
  rintro ⟨⟨h1, _⟩, h2⟩
  unfold InactiveLawRef at h2
  rw [h1] at h2
  cases h2

theorem not_valid_and_inactiveBlock {p : LawPartition} {d : DesigCode} :
    ¬ (ValidRef p d ∧ InactiveBlockRef p d) := by
  rintro ⟨⟨_, b, ⟨c, hc, hb⟩, hbd, hba⟩, ⟨_, _, hno⟩⟩
  have hbi := hno c hc b hb hbd
  rw [hba] at hbi
  cases hbi

theorem not_valid_and_dangling {p : LawPartition} {d : DesigCode} :
    ¬ (ValidRef p d ∧ DanglingRef p d) := by
  rintro ⟨⟨_, b, ⟨c, hc, hb⟩, hbd, _⟩, ⟨_, hnone⟩⟩
  exact hnone c hc b hb hbd

theorem not_inactiveBlock_and_dangling {p : LawPartition} {d : DesigCode} :
    ¬ (InactiveBlockRef p d ∧ DanglingRef p d) := by
  rintro ⟨⟨_, ⟨b, ⟨c, hc, hb⟩, hbd, _⟩, _⟩, ⟨_, hnone⟩⟩
  exact hnone c hc b hb hbd

theorem not_inactiveBlock_and_inactiveLaw {p : LawPartition} {d : DesigCode} :
    ¬ (InactiveBlockRef p d ∧ InactiveLawRef p) := by
  rintro ⟨⟨h1, _⟩, h2⟩
  unfold InactiveLawRef at h2
  rw [h1] at h2
  cases h2

theorem not_dangling_and_inactiveLaw {p : LawPartition} {d : DesigCode} :
    ¬ (DanglingRef p d ∧ InactiveLawRef p) := by
  rintro ⟨⟨h1, _⟩, h2⟩
  unfold InactiveLawRef at h2
  rw [h1] at h2
  cases h2

end EsLaw
