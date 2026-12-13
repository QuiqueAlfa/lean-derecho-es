/-!
# EsLaw.Basic

Core compact numeric types for Spanish consolidated legislation verification.
No `String` or legal text is stored in the Lean kernel; all law identifiers,
structural designations, and block entries are packed into `Nat` values that
fit within Lean's 63-bit unboxed scalar range on 64-bit platforms.
-/

namespace EsLaw

/-- Dense numeric identifier assigned deterministically to each BOE law. -/
abbrev LawId := Nat

/--
Bit-packed structural designation code (48 bits total, unboxed on 64-bit Lean).

Bit layout (LSB to MSB), shared identically with the Python generator:
- bits  0..3  (4 bits,  0..15):    `kind`   (`UnitKind.toNat`)
- bits  4..19 (16 bits, 0..65535): `num`    (0 = unico/unnumbered, 1..65535 = main number)
- bits 20..27 (8 bits,  0..255):   `suffix` (0 = none, 1 = bis, 2 = ter, 3 = quater, ...)
- bits 28..39 (12 bits, 0..4095):  `sub`    (0 = none, 1..4095 = apartado / subnumber)
- bits 40..47 (8 bits,  0..255):   `letter` (0 = none, 1..26 = a..z, 27 = n-tilde, ...)

Placing `kind` and `num` in the lowest bits keeps ordinary articles
(`suffix = sub = letter = 0`) as small integers in generated source files.
-/
abbrev DesigCode := Nat

/--
Compact block entry stored inside a law partition (49 bits total):
- `entry = desig * 2`     for an active block
- `entry = desig * 2 + 1` for an inactive (repealed/annulled/suppressed) block
-/
abbrev BlockEntry := Nat

/-- Structural unit kind of a legal block in BOE consolidated XML. -/
inductive UnitKind where
  | other
  | article
  | addDisp
  | transDisp
  | repDisp
  | finalDisp
  | annex
  | rule
  | title
  | chapter
  | section
  | book
  | preamble
  deriving DecidableEq, Repr, BEq

namespace UnitKind

def toNat : UnitKind → Nat
  | .other     => 0
  | .article   => 1
  | .addDisp   => 2
  | .transDisp => 3
  | .repDisp   => 4
  | .finalDisp => 5
  | .annex     => 6
  | .rule      => 7
  | .title     => 8
  | .chapter   => 9
  | .section   => 10
  | .book      => 11
  | .preamble  => 12

def fromNat : Nat → UnitKind
  | 1  => .article
  | 2  => .addDisp
  | 3  => .transDisp
  | 4  => .repDisp
  | 5  => .finalDisp
  | 6  => .annex
  | 7  => .rule
  | 8  => .title
  | 9  => .chapter
  | 10 => .section
  | 11 => .book
  | 12 => .preamble
  | _  => .other

theorem toNat_lt (k : UnitKind) : k.toNat < 16 := by
  cases k <;> decide

theorem fromNat_toNat (k : UnitKind) : fromNat k.toNat = k := by
  cases k <;> rfl

end UnitKind

/-- Field multipliers corresponding to bit shifts 4, 20, 28, and 40. -/
abbrev desigNumScale : Nat := 16
abbrev desigSuffixScale : Nat := 1048576
abbrev desigSubScale : Nat := 268435456
abbrev desigLetterScale : Nat := 1099511627776

/-- Deterministic encoder for `DesigCode`. -/
def encodeDesig (kind num suffix sub letter : Nat) : DesigCode :=
  kind
    + num * desigNumScale
    + suffix * desigSuffixScale
    + sub * desigSubScale
    + letter * desigLetterScale

def desigKind (d : DesigCode) : Nat := d % 16
def desigNum (d : DesigCode) : Nat := (d / desigNumScale) % 65536
def desigSuffix (d : DesigCode) : Nat := (d / desigSuffixScale) % 256
def desigSub (d : DesigCode) : Nat := (d / desigSubScale) % 4096
def desigLetter (d : DesigCode) : Nat := (d / desigLetterScale) % 256

theorem desigKind_encode {k n s u l : Nat}
    (hk : k < 16) : desigKind (encodeDesig k n s u l) = k := by
  unfold desigKind encodeDesig desigNumScale desigSuffixScale desigSubScale desigLetterScale
  omega

theorem desigNum_encode {k n s u l : Nat}
    (hk : k < 16) (hn : n < 65536) : desigNum (encodeDesig k n s u l) = n := by
  unfold desigNum encodeDesig desigNumScale desigSuffixScale desigSubScale desigLetterScale
  omega

theorem desigSuffix_encode {k n s u l : Nat}
    (hk : k < 16) (hn : n < 65536) (hs : s < 256) :
    desigSuffix (encodeDesig k n s u l) = s := by
  unfold desigSuffix encodeDesig desigNumScale desigSuffixScale desigSubScale desigLetterScale
  omega

theorem desigSub_encode {k n s u l : Nat}
    (hk : k < 16) (hn : n < 65536) (hs : s < 256) (hu : u < 4096) :
    desigSub (encodeDesig k n s u l) = u := by
  unfold desigSub encodeDesig desigNumScale desigSuffixScale desigSubScale desigLetterScale
  omega

theorem desigLetter_encode {k n s u l : Nat}
    (hk : k < 16) (hn : n < 65536) (hs : s < 256) (hu : u < 4096) (hl : l < 256) :
    desigLetter (encodeDesig k n s u l) = l := by
  unfold desigLetter encodeDesig desigNumScale desigSuffixScale desigSubScale desigLetterScale
  omega

theorem encodeDesig_injective {k1 n1 s1 u1 l1 k2 n2 s2 u2 l2 : Nat}
    (hk1 : k1 < 16) (hn1 : n1 < 65536) (hs1 : s1 < 256) (hu1 : u1 < 4096) (hl1 : l1 < 256)
    (hk2 : k2 < 16) (hn2 : n2 < 65536) (hs2 : s2 < 256) (hu2 : u2 < 4096) (hl2 : l2 < 256)
    (h : encodeDesig k1 n1 s1 u1 l1 = encodeDesig k2 n2 s2 u2 l2) :
    k1 = k2 ∧ n1 = n2 ∧ s1 = s2 ∧ u1 = u2 ∧ l1 = l2 := by
  refine ⟨?_, ?_, ?_, ?_, ?_⟩
  · rw [← desigKind_encode (n := n1) (s := s1) (u := u1) (l := l1) hk1, h,
        desigKind_encode hk2]
  · rw [← desigNum_encode (s := s1) (u := u1) (l := l1) hk1 hn1, h,
        desigNum_encode hk2 hn2]
  · rw [← desigSuffix_encode (u := u1) (l := l1) hk1 hn1 hs1, h,
        desigSuffix_encode hk2 hn2 hs2]
  · rw [← desigSub_encode (l := l1) hk1 hn1 hs1 hu1, h,
        desigSub_encode hk2 hn2 hs2 hu2]
  · rw [← desigLetter_encode hk1 hn1 hs1 hu1 hl1, h,
        desigLetter_encode hk2 hn2 hs2 hu2 hl2]

/-- Legal lifecycle status of a consolidated norm as reported by BOE metadata. -/
inductive LawStatus where
  | active
  | repealed
  | annulled
  | expired
  deriving DecidableEq, Repr, BEq

namespace LawStatus

def isActive : LawStatus → Bool
  | .active => true
  | _       => false

end LawStatus

/-- Lifecycle status of an individual structural block inside a norm. -/
inductive BlockStatus where
  | active
  | inactive
  deriving DecidableEq, Repr, BEq

namespace BlockStatus

def isActive : BlockStatus → Bool
  | .active   => true
  | .inactive => false

end BlockStatus

/-- Pack a designation code and block status into a single compact `BlockEntry`. -/
def packBlock (desig : DesigCode) : BlockStatus → BlockEntry
  | .active   => desig * 2
  | .inactive => desig * 2 + 1

/-- Extract the designation code from a packed `BlockEntry`. -/
def blockDesig (b : BlockEntry) : DesigCode := b / 2

/-- Extract the status from a packed `BlockEntry`. -/
def blockStatus (b : BlockEntry) : BlockStatus :=
  if b % 2 == 0 then .active else .inactive

/-- Return `true` iff a packed `BlockEntry` is active. -/
def blockIsActive (b : BlockEntry) : Bool := (b % 2) == 0

theorem blockDesig_packBlock (d : DesigCode) (s : BlockStatus) :
    blockDesig (packBlock d s) = d := by
  cases s <;> unfold blockDesig packBlock <;> dsimp only [BlockEntry, DesigCode] at * <;> omega

theorem blockStatus_packBlock (d : DesigCode) (s : BlockStatus) :
    blockStatus (packBlock d s) = s := by
  cases s <;> unfold blockStatus packBlock <;> simp

theorem eq_active_pack_iff (b : BlockEntry) (d : DesigCode) :
    b = d * 2 ↔ blockDesig b = d ∧ blockStatus b = .active := by
  unfold blockDesig blockStatus
  constructor
  · intro h
    subst h
    simp
  · rintro ⟨hd, hs⟩
    have hmod : b % 2 = 0 := by
      cases h : (b % 2 == 0)
      · simp [h] at hs
      · exact beq_iff_eq.mp h
    dsimp only [BlockEntry, DesigCode] at *
    omega

theorem eq_inactive_pack_iff (b : BlockEntry) (d : DesigCode) :
    b = d * 2 + 1 ↔ blockDesig b = d ∧ blockStatus b = .inactive := by
  unfold blockDesig blockStatus
  constructor
  · intro h
    subst h
    simp
    dsimp only [BlockEntry, DesigCode] at *
    omega
  · rintro ⟨hd, hs⟩
    have hmod : b % 2 ≠ 0 := by
      cases h : (b % 2 == 0)
      · exact fun h0 => by simp [h0] at h
      · simp [h] at hs
    dsimp only [BlockEntry, DesigCode] at *
    omega

theorem ne_active_pack_iff (b : BlockEntry) (d : DesigCode) :
    b ≠ d * 2 ↔ (blockDesig b = d → blockStatus b = .inactive) := by
  constructor
  · intro hne hd
    cases hs : blockStatus b
    · exfalso
      exact hne ((eq_active_pack_iff b d).mpr ⟨hd, hs⟩)
    · rfl
  · intro h heq
    have ⟨hd, hs⟩ := (eq_active_pack_iff b d).mp heq
    have hi := h hd
    rw [hs] at hi
    cases hi

theorem ne_both_packs_iff (b : BlockEntry) (d : DesigCode) :
    (b ≠ d * 2 ∧ b ≠ d * 2 + 1) ↔ blockDesig b ≠ d := by
  unfold blockDesig
  dsimp only [BlockEntry, DesigCode] at *
  omega

end EsLaw
