/-
Ddbp.Rejection — theorem (b): what the integrity chain [PA3] proves about
modified archives.

Honest decomposition (this is the cryptographic content of the spike):

  * flips in the magic (bytes 0..3) or format version (4..7) are rejected
    UNCONDITIONALLY — those fields are checked before any hash;
  * flips in the seal (bytes 68..99) are rejected UNCONDITIONALLY — the
    seal is compared against the digest of the unchanged first 68 bytes;
  * flips in bytes 8..67 (engine version, tick, counts, payload sha) or in
    the payload are rejected UNLESS they yield an explicit SHA-256
    collision — the theorems below produce the collision witness;
  * a file shorter than 100 bytes is rejected unconditionally.

So "any flipped byte is refused" holds up to SHA-256 collision-resistance,
which is exactly what a checksum chain (no secret key — NOT a MAC) can
promise. The differential gate measures that no collision occurs on the
tested corpus.
-/
import Ddbp.Pack

namespace Ddbp

theorem verifyArchive_short {a : List UInt8} (h : a.length < 100) :
    verifyArchive a = .error "troppo corto" := by
  unfold verifyArchive
  rw [ite_eq_left h]

/-! ### Unconditional rejections -/

theorem flip_magic_rejected {a : List UInt8} {i : Nat} {b : UInt8} {m : Archive}
    (hverify : verifyArchive a = .ok m) (hi : i < 4) (hb : flipByte a i b ≠ a) :
    verifyArchive (flipByte a i b) = .error "magia" := by
  have f := verifyArchive_ok_facts hverify
  have hlen := f.1
  have hmagic := f.2.1
  have hver := f.2.2.1
  have hseal := f.2.2.2.1
  have hsize := f.2.2.2.2.1
  have hpsha := f.2.2.2.2.2.1
  have ht := f.2.2.2.2.2.2.1
  have hd := f.2.2.2.2.2.2.2.1
  have hp := f.2.2.2.2.2.2.2.2
  unfold verifyArchive
  rw [flipByte_length]
  rw [ite_eq_right (by omega : ¬ a.length < 100)]
  have htake := take_flipByte_ne_of_lt hi (by omega : 4 ≤ a.length) hb
  rw [hmagic] at htake
  rw [ite_eq_left htake]

theorem flip_version_rejected {a : List UInt8} {i : Nat} {b : UInt8} {m : Archive}
    (hverify : verifyArchive a = .ok m) (hi4 : 4 ≤ i) (hi8 : i < 8)
    (hb : flipByte a i b ≠ a) :
    verifyArchive (flipByte a i b) = .error "versione formato" := by
  have f := verifyArchive_ok_facts hverify
  have hlen := f.1
  have hmagic := f.2.1
  have hver := f.2.2.1
  have hseal := f.2.2.2.1
  have hsize := f.2.2.2.2.1
  have hpsha := f.2.2.2.2.2.1
  have ht := f.2.2.2.2.2.2.1
  have hd := f.2.2.2.2.2.2.2.1
  have hp := f.2.2.2.2.2.2.2.2
  unfold verifyArchive
  rw [flipByte_length]
  rw [ite_eq_right (by omega : ¬ a.length < 100)]
  rw [take_flipByte_eq_of_le hi4, hmagic]
  rw [ite_eq_right (by simp [magicDDBP])]
  rw [drop_flipByte_eq_of_le hi4]
  have hver' := readU32_flip_ne (l := a.drop 4) (j := i - 4) (b := b)
    (by omega : i - 4 < 4) (by rw [List.length_drop]; omega)
    (flipByte_drop_ne_of_ne hi4 hb)
  rw [hver] at hver'
  rw [ite_eq_left hver']

theorem flip_seal_rejected {a : List UInt8} {i : Nat} {b : UInt8} {m : Archive}
    (hverify : verifyArchive a = .ok m) (hi68 : 68 ≤ i) (hi100 : i < 100)
    (hb : flipByte a i b ≠ a) :
    verifyArchive (flipByte a i b) = .error "sigillo manifesto" := by
  have f := verifyArchive_ok_facts hverify
  have hlen := f.1
  have hmagic := f.2.1
  have hver := f.2.2.1
  have hseal := f.2.2.2.1
  have hsize := f.2.2.2.2.1
  have hpsha := f.2.2.2.2.2.1
  have ht := f.2.2.2.2.2.2.1
  have hd := f.2.2.2.2.2.2.2.1
  have hp := f.2.2.2.2.2.2.2.2
  unfold verifyArchive
  rw [flipByte_length]
  rw [ite_eq_right (by omega : ¬ a.length < 100)]
  rw [take_flipByte_eq_of_le (by omega : 4 ≤ i), hmagic]
  rw [ite_eq_right (by simp [magicDDBP])]
  rw [drop_flipByte_eq_of_le (by omega : 4 ≤ i)]
  rw [readU32_flipByte_eq_of_ge (by omega : 4 ≤ i - 4), hver]
  rw [ite_eq_right (by omega)]
  rw [take_flipByte_eq_of_le hi68]
  rw [drop_flipByte_eq_of_le hi68]
  have hsealbytes : (flipByte (a.drop 68) (i - 68) b).take 32 ≠ (a.drop 68).take 32 :=
    take_flipByte_ne_of_lt (by omega : i - 68 < 32)
      (by rw [List.length_drop]; omega) (flipByte_drop_ne_of_ne hi68 hb)
  rw [hseal]
  rw [ite_eq_left (Ne.symm hsealbytes)]

/-! ### Collision-conditional rejections: if a flipped archive still
verifies, we exhibit an explicit SHA-256 collision. -/

theorem flip_manifest_collision {a : List UInt8} {i : Nat} {b : UInt8} {m m' : Archive}
    (hverify : verifyArchive a = .ok m)
    (hverify' : verifyArchive (flipByte a i b) = .ok m')
    (_hi8 : 8 ≤ i) (hi68 : i < 68) (hb : flipByte a i b ≠ a) :
    sha256 (a.take 68) = sha256 ((flipByte a i b).take 68) ∧
      a.take 68 ≠ (flipByte a i b).take 68 := by
  have f := verifyArchive_ok_facts hverify
  have hlen := f.1
  have hmagic := f.2.1
  have hver := f.2.2.1
  have hseal := f.2.2.2.1
  have hsize := f.2.2.2.2.1
  have hpsha := f.2.2.2.2.2.1
  have ht := f.2.2.2.2.2.2.1
  have hd := f.2.2.2.2.2.2.2.1
  have hp := f.2.2.2.2.2.2.2.2
  have f' := verifyArchive_ok_facts hverify'
  have hlen' := f'.1
  have hmagic' := f'.2.1
  have hver' := f'.2.2.1
  have hseal' := f'.2.2.2.1
  have hsize' := f'.2.2.2.2.1
  have hpsha' := f'.2.2.2.2.2.1
  have ht' := f'.2.2.2.2.2.2.1
  have hd' := f'.2.2.2.2.2.2.2.1
  have hp' := f'.2.2.2.2.2.2.2.2
  rw [drop_flipByte_eq_of_gt hi68] at hseal'
  have hcoll : sha256 (a.take 68) = sha256 ((flipByte a i b).take 68) := by
    rw [hseal, hseal']
  have hne : a.take 68 ≠ (flipByte a i b).take 68 :=
    (take_flipByte_ne_of_lt hi68 (by omega : 68 ≤ a.length) hb).symm
  exact And.intro hcoll hne

theorem flip_payload_collision {a : List UInt8} {i : Nat} {b : UInt8} {m m' : Archive}
    (hverify : verifyArchive a = .ok m)
    (hverify' : verifyArchive (flipByte a i b) = .ok m')
    (hi100 : 100 ≤ i) (hb : flipByte a i b ≠ a) :
    sha256 (a.drop 100) = sha256 ((flipByte a i b).drop 100) ∧
      a.drop 100 ≠ (flipByte a i b).drop 100 := by
  have f := verifyArchive_ok_facts hverify
  have hlen := f.1
  have hmagic := f.2.1
  have hver := f.2.2.1
  have hseal := f.2.2.2.1
  have hsize := f.2.2.2.2.1
  have hpsha := f.2.2.2.2.2.1
  have ht := f.2.2.2.2.2.2.1
  have hd := f.2.2.2.2.2.2.2.1
  have hp := f.2.2.2.2.2.2.2.2
  have f' := verifyArchive_ok_facts hverify'
  have hlen' := f'.1
  have hmagic' := f'.2.1
  have hver' := f'.2.2.1
  have hseal' := f'.2.2.2.1
  have hsize' := f'.2.2.2.2.1
  have hpsha' := f'.2.2.2.2.2.1
  have ht' := f'.2.2.2.2.2.2.1
  have hd' := f'.2.2.2.2.2.2.2.1
  have hp' := f'.2.2.2.2.2.2.2.2
  have hfield : ((flipByte a i b).drop 36).take 32 = (a.drop 36).take 32 := by
    rw [drop_flipByte_eq_of_le (by omega : 36 ≤ i)]
    rw [take_flipByte_eq_of_le (by omega : 32 ≤ i - 36)]
  rw [hfield] at hpsha'
  have hcoll : sha256 (a.drop 100) = sha256 ((flipByte a i b).drop 100) := by
    rw [hpsha, hpsha']
  have hne : a.drop 100 ≠ (flipByte a i b).drop 100 := by
    rw [drop_flipByte_eq_of_le hi100]
    exact (flipByte_drop_ne_of_ne hi100 hb).symm
  exact And.intro hcoll hne

end Ddbp
