import EsLaw.Faults

/-!
# EsLaw.Verify

Computable kernel checkers (`Bool`), soundness bridge theorems, and batch
combinators for generated proof shards (`Gen/Proofs/Shard_*.lean`).

All checkers use direct `match` on `Bool` / `Nat.beq` (avoiding `ite` /
`Decidable` dispatch and closures in inner loops) so kernel reduction via
`decide +kernel` stays fast and bounded without `maxHeartbeats 0`.
-/

namespace EsLaw

/-! ### Low-level partition scan primitives -/

private theorem nat_beq_eq {a b : Nat} (h : Nat.beq a b = true) : a = b :=
  Nat.eq_of_beq_eq_true h

private theorem nat_beq_ne {a b : Nat} (h : Nat.beq a b = false) : a ≠ b :=
  fun heq => by
    have : Nat.beq a b = true := by rw [heq]; exact Nat.beq_refl b
    rw [this] at h
    cases h

/-- Return `true` iff no element of `chunk` equals `target`. -/
def chunkHasNoEntry (target : BlockEntry) : List BlockEntry → Bool
  | [] => true
  | b :: bs =>
    match Nat.beq b target with
    | true => false
    | false => chunkHasNoEntry target bs

theorem chunkHasNoEntry_sound {target : BlockEntry} :
    ∀ {chunk : List BlockEntry},
      chunkHasNoEntry target chunk = true → ∀ b ∈ chunk, b ≠ target
  | [], _, _, hb => by cases hb
  | x :: xs, h, b, hb => by
    unfold chunkHasNoEntry at h
    cases heq : Nat.beq x target with
    | true => rw [heq] at h; cases h
    | false =>
      rw [heq] at h
      cases hb with
      | head => exact nat_beq_ne heq
      | tail _ hmem => exact chunkHasNoEntry_sound h b hmem

/-- Return `true` iff no element across `chunks` equals `target`. -/
def chunksHaveNoEntry (target : BlockEntry) : List (List BlockEntry) → Bool
  | [] => true
  | c :: cs =>
    match chunkHasNoEntry target c with
    | true => chunksHaveNoEntry target cs
    | false => false

theorem chunksHaveNoEntry_sound {target : BlockEntry} :
    ∀ {chunks : List (List BlockEntry)},
      chunksHaveNoEntry target chunks = true →
      ∀ chunk ∈ chunks, ∀ b ∈ chunk, b ≠ target
  | [], _, _, hc, _, _ => by cases hc
  | c :: cs, h, chunk, hc, b, hb => by
    unfold chunksHaveNoEntry at h
    cases hcok : chunkHasNoEntry target c with
    | false => rw [hcok] at h; cases h
    | true =>
      rw [hcok] at h
      cases hc with
      | head => exact chunkHasNoEntry_sound hcok b hb
      | tail _ hmem => exact chunksHaveNoEntry_sound h chunk hmem b hb

/-- Return `true` iff no element of `chunk` has designation `desig`. -/
def chunkHasNoDesig (desig : DesigCode) : List BlockEntry → Bool
  | [] => true
  | b :: bs =>
    match Nat.beq (Nat.div b 2) desig with
    | true => false
    | false => chunkHasNoDesig desig bs

theorem chunkHasNoDesig_sound {desig : DesigCode} :
    ∀ {chunk : List BlockEntry},
      chunkHasNoDesig desig chunk = true →
      ∀ b ∈ chunk, blockDesig b ≠ desig
  | [], _, _, hb => by cases hb
  | x :: xs, h, b, hb => by
    unfold chunkHasNoDesig at h
    cases heq : Nat.beq (Nat.div x 2) desig with
    | true => rw [heq] at h; cases h
    | false =>
      rw [heq] at h
      cases hb with
      | head => exact nat_beq_ne heq
      | tail _ hmem => exact chunkHasNoDesig_sound h b hmem

/-- Return `true` iff no element across `chunks` has designation `desig`. -/
def chunksHaveNoDesig (desig : DesigCode) : List (List BlockEntry) → Bool
  | [] => true
  | c :: cs =>
    match chunkHasNoDesig desig c with
    | true => chunksHaveNoDesig desig cs
    | false => false

theorem chunksHaveNoDesig_sound {desig : DesigCode} :
    ∀ {chunks : List (List BlockEntry)},
      chunksHaveNoDesig desig chunks = true →
      ∀ chunk ∈ chunks, ∀ b ∈ chunk, blockDesig b ≠ desig
  | [], _, _, hc, _, _ => by cases hc
  | c :: cs, h, chunk, hc, b, hb => by
    unfold chunksHaveNoDesig at h
    cases hcok : chunkHasNoDesig desig c with
    | false => rw [hcok] at h; cases h
    | true =>
      rw [hcok] at h
      cases hc with
      | head => exact chunkHasNoDesig_sound hcok b hb
      | tail _ hmem => exact chunksHaveNoDesig_sound h chunk hmem b hb

/-! ### Single-obligation checkers and soundness theorems -/

/-- Local witness check for `ValidRef` (`O(chunkIdx + blockIdx)` list traversal via `getBlock?`). -/
def checkValidRef (p : LawPartition) (desig : DesigCode) (chunkIdx blockIdx : Nat) : Bool :=
  match p.status.isActive with
  | false => false
  | true =>
    match p.getBlock? chunkIdx blockIdx with
    | some b => Nat.beq b (desig * 2)
    | none => false

theorem checkValidRef_sound (p : LawPartition) (desig : DesigCode) (c i : Nat)
    (h : checkValidRef p desig c i = true) : ValidRef p desig := by
  unfold checkValidRef at h
  cases hact : p.status.isActive with
  | false => rw [hact] at h; cases h
  | true =>
    rw [hact] at h
    cases hget : p.getBlock? c i with
    | none => rw [hget] at h; cases h
    | some b =>
      rw [hget] at h
      have ⟨hd, hs⟩ := (eq_active_pack_iff b desig).mp (nat_beq_eq h)
      exact ⟨hact, b, LawPartition.getBlock?_mem hget, hd, hs⟩

/-- O(1) check for `InactiveLawRef`. -/
def checkInactiveLawRef (p : LawPartition) : Bool :=
  match p.status.isActive with
  | false => true
  | true => false

theorem checkInactiveLawRef_sound (p : LawPartition)
    (h : checkInactiveLawRef p = true) : InactiveLawRef p := by
  unfold checkInactiveLawRef at h
  cases hact : p.status.isActive with
  | false => exact hact
  | true => rw [hact] at h; cases h

/-- Local witness check for `InactiveLawBlockRef` (`O(chunkIdx + blockIdx)` list traversal via `getBlock?`). -/
def checkInactiveLawBlockRef (p : LawPartition) (desig : DesigCode)
    (chunkIdx blockIdx : Nat) : Bool :=
  match p.status.isActive with
  | true => false
  | false =>
    match p.getBlock? chunkIdx blockIdx with
    | some b => Nat.beq (Nat.div b 2) desig
    | none => false

theorem checkInactiveLawBlockRef_sound (p : LawPartition) (desig : DesigCode) (c i : Nat)
    (h : checkInactiveLawBlockRef p desig c i = true) : InactiveLawBlockRef p desig := by
  unfold checkInactiveLawBlockRef at h
  cases hact : p.status.isActive with
  | true => rw [hact] at h; cases h
  | false =>
    rw [hact] at h
    cases hget : p.getBlock? c i with
    | none => rw [hget] at h; cases h
    | some b =>
      rw [hget] at h
      exact ⟨hact, b, LawPartition.getBlock?_mem hget, nat_beq_eq h⟩

/--
Check for `InactiveBlockRef`: verifies the inactive block witness at `(c, i)`
and scans only `p.chunks` to confirm no active block with `desig` exists.
-/
def checkInactiveBlockRef (p : LawPartition) (desig : DesigCode)
    (chunkIdx blockIdx : Nat) : Bool :=
  match p.status.isActive with
  | false => false
  | true =>
    match p.getBlock? chunkIdx blockIdx with
    | none => false
    | some b =>
      let act := desig * 2
      match Nat.beq b (act + 1) with
      | true => chunksHaveNoEntry act p.chunks
      | false => false

theorem checkInactiveBlockRef_sound (p : LawPartition) (desig : DesigCode) (c i : Nat)
    (h : checkInactiveBlockRef p desig c i = true) : InactiveBlockRef p desig := by
  unfold checkInactiveBlockRef at h
  cases hact : p.status.isActive with
  | false => rw [hact] at h; cases h
  | true =>
    rw [hact] at h
    cases hget : p.getBlock? c i with
    | none => rw [hget] at h; cases h
    | some b =>
      rw [hget] at h
      dsimp only at h
      cases hin : Nat.beq b (desig * 2 + 1) with
      | false => rw [hin] at h; cases h
      | true =>
        rw [hin] at h
        have ⟨hd, hs⟩ := (eq_inactive_pack_iff b desig).mp (nat_beq_eq hin)
        refine ⟨hact, ⟨b, LawPartition.getBlock?_mem hget, hd, hs⟩, ?_⟩
        intro chunk hc blk hblk hblkd
        have hne := chunksHaveNoEntry_sound h chunk hc blk hblk
        exact (ne_active_pack_iff blk desig).mp hne hblkd

/-- Full-partition scan check for `DanglingRef` (touches only `p.chunks`). -/
def checkDanglingRef (p : LawPartition) (desig : DesigCode) : Bool :=
  match p.status.isActive with
  | false => false
  | true => chunksHaveNoDesig desig p.chunks

theorem checkDanglingRef_sound (p : LawPartition) (desig : DesigCode)
    (h : checkDanglingRef p desig = true) : DanglingRef p desig := by
  unfold checkDanglingRef at h
  cases hact : p.status.isActive with
  | false => rw [hact] at h; cases h
  | true =>
    rw [hact] at h
    exact ⟨hact, chunksHaveNoDesig_sound h⟩

/-- Local two-witness check for `DuplicateDesig` (`O(c1 + i1 + c2 + i2)` list traversal via `getBlock?`). -/
def checkDuplicateDesig (p : LawPartition) (desig : DesigCode)
    (c1 i1 c2 i2 : Nat) : Bool :=
  match p.status.isActive with
  | false => false
  | true =>
    let distinct :=
      match Nat.beq c1 c2 with
      | false => true
      | true =>
        match Nat.beq i1 i2 with
        | false => true
        | true => false
    match distinct with
    | false => false
    | true =>
      let target := desig * 2
      match p.getBlock? c1 i1 with
      | none => false
      | some b1 =>
        match Nat.beq b1 target with
        | false => false
        | true =>
          match p.getBlock? c2 i2 with
          | some b2 => Nat.beq b2 target
          | none => false

theorem checkDuplicateDesig_sound (p : LawPartition) (desig : DesigCode)
    (c1 i1 c2 i2 : Nat) (h : checkDuplicateDesig p desig c1 i1 c2 i2 = true) :
    DuplicateDesig p desig := by
  unfold checkDuplicateDesig at h
  cases hact : p.status.isActive with
  | false => rw [hact] at h; cases h
  | true =>
    rw [hact] at h
    dsimp only at h
    have hdist : c1 ≠ c2 ∨ i1 ≠ i2 := by
      cases hc : Nat.beq c1 c2 with
      | false => exact Or.inl (nat_beq_ne hc)
      | true =>
        rw [hc] at h
        cases hi : Nat.beq i1 i2 with
        | false => exact Or.inr (nat_beq_ne hi)
        | true => rw [hi] at h; cases h
    have hmatch :
        (match p.getBlock? c1 i1 with
          | none => false
          | some b1 =>
            match Nat.beq b1 (desig * 2) with
            | false => false
            | true =>
              match p.getBlock? c2 i2 with
              | some b2 => Nat.beq b2 (desig * 2)
              | none => false) = true := by
      cases hc : Nat.beq c1 c2 with
      | false => rw [hc] at h; exact h
      | true =>
        rw [hc] at h
        cases hi : Nat.beq i1 i2 with
        | false => rw [hi] at h; exact h
        | true => rw [hi] at h; cases h
    cases hg1 : p.getBlock? c1 i1 with
    | none => simp only [hg1] at hmatch; cases hmatch
    | some b1 =>
      simp only [hg1] at hmatch
      cases hb1 : Nat.beq b1 (desig * 2) with
      | false => simp only [hb1] at hmatch; cases hmatch
      | true =>
        simp only [hb1] at hmatch
        cases hg2 : p.getBlock? c2 i2 with
        | none => simp only [hg2] at hmatch; cases hmatch
        | some b2 =>
          simp only [hg2] at hmatch
          have ⟨hd1, hs1⟩ := (eq_active_pack_iff b1 desig).mp (nat_beq_eq hb1)
          have ⟨hd2, hs2⟩ := (eq_active_pack_iff b2 desig).mp (nat_beq_eq hmatch)
          exact ⟨hact, c1, i1, c2, i2, b1, b2, hdist, hg1, hg2, hd1, hs1, hd2, hs2⟩

/-! ### Batch combinators for generated proof shards -/

structure ValidWitness where
  target : LawPartition
  desig : DesigCode
  chunkIdx : Nat
  blockIdx : Nat

def checkValidBatch : List ValidWitness → Bool
  | [] => true
  | w :: ws =>
    match checkValidRef w.target w.desig w.chunkIdx w.blockIdx with
    | true => checkValidBatch ws
    | false => false

theorem checkValidBatch_sound :
    ∀ (ws : List ValidWitness),
      checkValidBatch ws = true → ∀ w ∈ ws, ValidRef w.target w.desig
  | [], _, _, hw => by cases hw
  | w :: ws, h, x, hx => by
    unfold checkValidBatch at h
    cases hw : checkValidRef w.target w.desig w.chunkIdx w.blockIdx with
    | false => rw [hw] at h; cases h
    | true =>
      rw [hw] at h
      cases hx with
      | head => exact checkValidRef_sound w.target w.desig w.chunkIdx w.blockIdx hw
      | tail _ hmem => exact checkValidBatch_sound ws h x hmem

def checkInactiveLawBatch : List LawPartition → Bool
  | [] => true
  | p :: ps =>
    match checkInactiveLawRef p with
    | true => checkInactiveLawBatch ps
    | false => false

theorem checkInactiveLawBatch_sound :
    ∀ (ps : List LawPartition),
      checkInactiveLawBatch ps = true → ∀ p ∈ ps, InactiveLawRef p
  | [], _, _, hp => by cases hp
  | p :: ps, h, x, hx => by
    unfold checkInactiveLawBatch at h
    cases hp : checkInactiveLawRef p with
    | false => rw [hp] at h; cases h
    | true =>
      rw [hp] at h
      cases hx with
      | head => exact checkInactiveLawRef_sound p hp
      | tail _ hmem => exact checkInactiveLawBatch_sound ps h x hmem

structure InactiveLawBlockWitness where
  target : LawPartition
  desig : DesigCode
  chunkIdx : Nat
  blockIdx : Nat

def checkInactiveLawBlockBatch : List InactiveLawBlockWitness → Bool
  | [] => true
  | w :: ws =>
    match checkInactiveLawBlockRef w.target w.desig w.chunkIdx w.blockIdx with
    | true => checkInactiveLawBlockBatch ws
    | false => false

theorem checkInactiveLawBlockBatch_sound :
    ∀ (ws : List InactiveLawBlockWitness),
      checkInactiveLawBlockBatch ws = true → ∀ w ∈ ws, InactiveLawBlockRef w.target w.desig
  | [], _, _, hw => by cases hw
  | w :: ws, h, x, hx => by
    unfold checkInactiveLawBlockBatch at h
    cases hw : checkInactiveLawBlockRef w.target w.desig w.chunkIdx w.blockIdx with
    | false => rw [hw] at h; cases h
    | true =>
      rw [hw] at h
      cases hx with
      | head => exact checkInactiveLawBlockRef_sound w.target w.desig w.chunkIdx w.blockIdx hw
      | tail _ hmem => exact checkInactiveLawBlockBatch_sound ws h x hmem

structure InactiveBlockWitness where
  target : LawPartition
  desig : DesigCode
  chunkIdx : Nat
  blockIdx : Nat

def checkInactiveBlockBatch : List InactiveBlockWitness → Bool
  | [] => true
  | w :: ws =>
    match checkInactiveBlockRef w.target w.desig w.chunkIdx w.blockIdx with
    | true => checkInactiveBlockBatch ws
    | false => false

theorem checkInactiveBlockBatch_sound :
    ∀ (ws : List InactiveBlockWitness),
      checkInactiveBlockBatch ws = true → ∀ w ∈ ws, InactiveBlockRef w.target w.desig
  | [], _, _, hw => by cases hw
  | w :: ws, h, x, hx => by
    unfold checkInactiveBlockBatch at h
    cases hw : checkInactiveBlockRef w.target w.desig w.chunkIdx w.blockIdx with
    | false => rw [hw] at h; cases h
    | true =>
      rw [hw] at h
      cases hx with
      | head => exact checkInactiveBlockRef_sound w.target w.desig w.chunkIdx w.blockIdx hw
      | tail _ hmem => exact checkInactiveBlockBatch_sound ws h x hmem

structure DanglingObligation where
  target : LawPartition
  desig : DesigCode

def checkDanglingBatch : List DanglingObligation → Bool
  | [] => true
  | o :: os =>
    match checkDanglingRef o.target o.desig with
    | true => checkDanglingBatch os
    | false => false

theorem checkDanglingBatch_sound :
    ∀ (os : List DanglingObligation),
      checkDanglingBatch os = true → ∀ o ∈ os, DanglingRef o.target o.desig
  | [], _, _, ho => by cases ho
  | o :: os, h, x, hx => by
    unfold checkDanglingBatch at h
    cases ho : checkDanglingRef o.target o.desig with
    | false => rw [ho] at h; cases h
    | true =>
      rw [ho] at h
      cases hx with
      | head => exact checkDanglingRef_sound o.target o.desig ho
      | tail _ hmem => exact checkDanglingBatch_sound os h x hmem

structure DuplicateWitness where
  target : LawPartition
  desig : DesigCode
  chunk1 : Nat
  idx1 : Nat
  chunk2 : Nat
  idx2 : Nat

def checkDuplicateBatch : List DuplicateWitness → Bool
  | [] => true
  | w :: ws =>
    match checkDuplicateDesig w.target w.desig w.chunk1 w.idx1 w.chunk2 w.idx2 with
    | true => checkDuplicateBatch ws
    | false => false

theorem checkDuplicateBatch_sound :
    ∀ (ws : List DuplicateWitness),
      checkDuplicateBatch ws = true → ∀ w ∈ ws, DuplicateDesig w.target w.desig
  | [], _, _, hw => by cases hw
  | w :: ws, h, x, hx => by
    unfold checkDuplicateBatch at h
    cases hw : checkDuplicateDesig w.target w.desig w.chunk1 w.idx1 w.chunk2 w.idx2 with
    | false => rw [hw] at h; cases h
    | true =>
      rw [hw] at h
      cases hx with
      | head =>
        exact checkDuplicateDesig_sound w.target w.desig w.chunk1 w.idx1 w.chunk2 w.idx2 hw
      | tail _ hmem => exact checkDuplicateBatch_sound ws h x hmem

end EsLaw
