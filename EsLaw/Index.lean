import EsLaw.Basic

/-!
# EsLaw.Index

Chunked complete-partition representation of each consolidated norm.
Each norm stores its entire set of structural blocks partitioned into small
`List BlockEntry` chunks so that:
- Source definitions remain shallow and never overflow the elaborator stack.
- Witness lookups `(chunkIdx, blockIdx)` traverse only `chunkIdx + blockIdx`
  list cells in the Lean kernel.
- Negative proofs (`DanglingRef`, `InactiveBlockRef`) scan only the target
  norm's complete partition, never a global index.
-/

namespace EsLaw

/-- Direct list indexing without typeclass dispatch overhead in kernel reduction. -/
def listGet? {α : Type} : List α → Nat → Option α
  | [], _ => none
  | x :: _, 0 => some x
  | _ :: xs, n + 1 => listGet? xs n

theorem listGet?_mem {α : Type} : ∀ {l : List α} {i : Nat} {x : α},
    listGet? l i = some x → x ∈ l
  | [], _, _, h => by cases h
  | _ :: _, 0, _, h => by
    cases h
    exact List.Mem.head _
  | _ :: xs, n + 1, _, h =>
    List.Mem.tail _ (listGet?_mem (l := xs) (i := n) h)

/-- Complete structural partition of a single consolidated norm. -/
structure LawPartition where
  lawId : LawId
  status : LawStatus
  chunks : List (List BlockEntry)

namespace LawPartition

/-- Look up the block at `(chunkIdx, blockIdx)` within a norm's chunked partition. -/
def getBlock? (p : LawPartition) (chunkIdx blockIdx : Nat) : Option BlockEntry :=
  match listGet? p.chunks chunkIdx with
  | some chunk => listGet? chunk blockIdx
  | none => none

/-- Membership of a packed `BlockEntry` anywhere in the norm's complete partition. -/
def HasBlock (p : LawPartition) (b : BlockEntry) : Prop :=
  ∃ chunk ∈ p.chunks, b ∈ chunk

theorem getBlock?_mem {p : LawPartition} {c i : Nat} {b : BlockEntry}
    (h : p.getBlock? c i = some b) : p.HasBlock b := by
  unfold getBlock? at h
  cases hc : listGet? p.chunks c with
  | none => rw [hc] at h; cases h
  | some chunk =>
    rw [hc] at h
    exact ⟨chunk, listGet?_mem hc, listGet?_mem h⟩

/-- Total number of blocks stored in this partition. -/
def blockCount (p : LawPartition) : Nat :=
  p.chunks.foldl (fun acc c => acc + c.length) 0

end LawPartition

end EsLaw
