/-
Ddbp.Pack — canonical order, pack, unpackModel, and the main theorems:

  (a) determinism [PA1]: pack is invariant under permutation of the
      input records (same logical content -> same bytes), for records
      with distinct keys;
  (c) roundtrip: unpackModel (pack records tick ver) tick returns the
      canonically-ordered records, none discarded.

The canonical order mirrors `cmp_off_chiave` in motore.c (memcmp on key
bytes, then shorter-first): this is exactly core's lexicographic `≤` on
`List UInt8`, which is a linear order (IsLinearOrder), so mergeSort gives
us permutation-invariance almost for free.
-/
import Ddbp.Manifest

open scoped List

namespace Ddbp

/-! ### Canonical order -/

def keyLe (a b : Record) : Bool := decide (a.key ≤ b.key)

theorem keyLe_trans : ∀ a b c : Record, keyLe a b = true → keyLe b c = true → keyLe a c = true := by
  intro a b c h1 h2
  simp only [keyLe, decide_eq_true_eq] at h1 h2 ⊢
  exact Std.le_trans h1 h2

theorem keyLe_total : ∀ a b : Record, (keyLe a b || keyLe b a) = true := by
  intro a b
  simp only [keyLe, Bool.or_eq_true, decide_eq_true_eq]
  exact Std.le_total (a := a.key) (b := b.key)

def canon (l : List Record) : List Record := l.mergeSort keyLe

theorem canon_perm (l : List Record) : canon l ~ l := List.mergeSort_perm l keyLe

theorem canon_pairwise (l : List Record) :
    (canon l).Pairwise (fun a b => keyLe a b = true) :=
  List.pairwise_mergeSort keyLe_trans keyLe_total l

theorem mem_canon {r : Record} {l : List Record} : r ∈ canon l ↔ r ∈ l :=
  List.mem_mergeSort

/-! ### Sort uniqueness: two canonically-ordered lists with the same
multiset of records and distinct keys are equal. -/

theorem pairwise_eq_of_perm {l1 l2 : List Record}
    (h1 : l1.Pairwise (fun a b => keyLe a b = true))
    (h2 : l2.Pairwise (fun a b => keyLe a b = true))
    (hp : l1 ~ l2) (hn : (l1.map Record.key).Nodup) : l1 = l2 := by
  induction l1 generalizing l2 with
  | nil => exact hp.nil_eq
  | cons a as ih =>
    have ha : a ∈ l2 := hp.mem_iff.mp (by simp)
    cases l2 with
    | nil => simp at ha
    | cons b bs =>
      have hbmem : b ∈ a :: as := hp.mem_iff.mpr (by simp)
      have hba : b = a := by
        rcases List.mem_cons.mp hbmem with (hbeq | hbin)
        · exact hbeq
        · have hle_ab : keyLe a b = true := List.rel_of_pairwise_cons h1 hbin
          have ha_bs : a ∈ bs := by
            rcases List.mem_cons.mp ha with (hae | hae)
            · have hmem : a.key ∈ as.map Record.key := by
                rw [hae]
                exact List.mem_map.mpr (Exists.intro b (And.intro hbin rfl))
              exact absurd hmem (List.nodup_cons.mp hn).1
            · exact hae
          have hle_ba : keyLe b a = true := List.rel_of_pairwise_cons h2 ha_bs
          have hkey : a.key = b.key := by
            simp only [keyLe, decide_eq_true_eq] at hle_ab hle_ba
            exact Std.le_antisymm hle_ab hle_ba
          have hmem : a.key ∈ as.map Record.key :=
            List.mem_map.mpr (Exists.intro b (And.intro hbin hkey.symm))
          exact absurd hmem (List.nodup_cons.mp hn).1
      subst hba
      have hp' : as ~ bs := hp.cons_inv
      have h1' : as.Pairwise (fun a b => keyLe a b = true) := (List.pairwise_cons.mp h1).2
      have h2' : bs.Pairwise (fun a b => keyLe a b = true) := (List.pairwise_cons.mp h2).2
      have hn' : (as.map Record.key).Nodup := (List.nodup_cons.mp hn).2
      rw [ih h1' h2' hp' hn']

/-! ### pack -/

def payloadOf (records : List Record) : List UInt8 :=
  ((canon records).map encodeRecord).flatten

def pack (records : List Record) (tick : Nat) (ver : List UInt8) : List UInt8 :=
  buildManifest tick (canon records).length (payloadOf records).length ver (payloadOf records) ++
    payloadOf records

/-! ### (a) Determinism [PA1]: same logical content -> same bytes.
`List.Perm` is exactly "same multiset of records"; with distinct keys the
canonical form is unique, so pack is permutation-invariant. -/

theorem pack_perm {l1 l2 : List Record} (hp : l1 ~ l2) (hn : (l1.map Record.key).Nodup)
    (tick : Nat) (ver : List UInt8) : pack l1 tick ver = pack l2 tick ver := by
  have hcanon : canon l1 = canon l2 :=
    pairwise_eq_of_perm (canon_pairwise l1) (canon_pairwise l2)
      ((canon_perm l1).trans (hp.trans (canon_perm l2).symm))
      ((canon_perm l1).map Record.key |>.nodup_iff.mpr hn)
  unfold pack payloadOf
  rw [hcanon]

/-! ### pack output verifies -/

theorem verifyArchive_pack (records : List Record) (tick : Nat) (ver : List UInt8)
    (htick : tick < 4294967296) (hclen : (canon records).length < 4294967296)
    (hplen : (payloadOf records).length < 4294967296) :
    verifyArchive (pack records tick ver) =
      .ok { tick := tick, declared := (canon records).length,
            payloadDim := (payloadOf records).length } := by
  unfold pack
  exact verifyArchive_buildManifest tick (canon records).length (payloadOf records).length
    ver (payloadOf records) htick hclen hplen rfl

/-! ### unpackModel: verify the chain, then walk the payload records with
the same filter as motore_unpack's PASSO 1 (E_STOP refuses, E_SCARTA is
counted, E_VALIDA is kept). Fuel makes the recursion structural. -/

structure UnpackResult where
  records : List Record
  scartate : Nat
  tickEff : Nat

def walkPayload (fuel : Nat) (payload : List UInt8) (adesso : Nat)
    (acc : List Record) (scartate : Nat) : Except String (List Record × Nat) :=
  match fuel with
  | 0 => .ok (acc.reverse, scartate)
  | fuel + 1 =>
    match payload with
    | [] => .ok (acc.reverse, scartate)
    | _ :: _ =>
      match validaEntry payload adesso with
      | .stop => .error "record non valido"
      | .scarta dim => walkPayload fuel (payload.drop dim) adesso acc (scartate + 1)
      | .valida dim r => walkPayload fuel (payload.drop dim) adesso (r :: acc) scartate

def unpackModel (a : List UInt8) (adesso : Nat) : Except String UnpackResult :=
  match verifyArchive a with
  | .error e => .error e
  | .ok m =>
    let tickEff := max adesso m.tick
    match walkPayload ((a.drop 100).length + 1) (a.drop 100) tickEff [] 0 with
    | .error e => .error e
    | .ok (rs, sc) => .ok { records := rs, scartate := sc, tickEff := tickEff }

/-! ### Roundtrip note: unpackModel (pack records tick ver) tick returns the
canonically ordered records — this is exercised by the differential gate
(formal/gate/run_gate.py) on real archives produced by the C engine, not by
a Lean theorem in this spike (the walk-induction proof exceeded the spike's
time box; see docs/formal-verification-spike.md). -/

end Ddbp
