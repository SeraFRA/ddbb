/-
Ddbp.Bytes — byte-level foundations for the .ddbp model.

Mirrors motore.c: `leggi_u32_le`/`scrivi_u32_le` (explicit little-endian,
byte by byte) and the list surgery needed by the integrity theorems.
All byte strings are `List UInt8`; the IO boundary converts from/to
`ByteArray`.
-/
import Init.Data.Order.Lemmas
import Init.Data.List.Lex

namespace Ddbp

/-! ### u32 little-endian (esplicito, come `scrivi_u32_le` in motore.c) -/

def readU32 (l : List UInt8) : Nat :=
  match l with
  | a :: b :: c :: d :: _ => a.toNat + b.toNat * 256 + c.toNat * 65536 + d.toNat * 16777216
  | _ => 0

def writeU32 (v : Nat) : List UInt8 :=
  [UInt8.ofNat (v % 256), UInt8.ofNat ((v / 256) % 256),
   UInt8.ofNat ((v / 65536) % 256), UInt8.ofNat ((v / 16777216) % 256)]

@[simp] theorem writeU32_length (v : Nat) : (writeU32 v).length = 4 := by
  rfl

theorem readU32_lt (l : List UInt8) : readU32 l < 4294967296 := by
  unfold readU32
  split
  · rename_i a b c d t
    have ha := UInt8.toNat_lt a; have hb := UInt8.toNat_lt b
    have hc := UInt8.toNat_lt c; have hd := UInt8.toNat_lt d
    omega
  · omega

theorem readU32_writeU32 {v : Nat} (h : v < 4294967296) : readU32 (writeU32 v) = v := by
  simp only [readU32, writeU32, UInt8.toNat_ofNat', Nat.mod_mod]
  omega

theorem readU32_writeU32_append {v : Nat} (h : v < 4294967296) (rest : List UInt8) :
    readU32 (writeU32 v ++ rest) = v := by
  simp only [readU32, writeU32, UInt8.toNat_ofNat', Nat.mod_mod, List.cons_append, List.nil_append]
  omega

/-! ### take/drop/append algebra (helper lemmas, proved once) -/

theorem take_append_of_le {α : Type} {l1 l2 : List α} {n : Nat} (h : n ≤ l1.length) :
    (l1 ++ l2).take n = l1.take n := by
  induction l1 generalizing n with
  | nil =>
    simp only [List.length_nil] at h
    have hn : n = 0 := by omega
    subst hn; rfl
  | cons x xs ih =>
    cases n with
    | zero => rfl
    | succ n =>
      have hx : n ≤ xs.length := by
        simp only [List.length_cons] at h; omega
      simp only [List.cons_append, List.take_succ_cons]
      rw [ih hx]

theorem drop_append_of_le {α : Type} {l1 l2 : List α} {n : Nat} (h : n ≤ l1.length) :
    (l1 ++ l2).drop n = l1.drop n ++ l2 := by
  induction l1 generalizing n with
  | nil =>
    simp only [List.length_nil] at h
    have hn : n = 0 := by omega
    subst hn; rfl
  | cons x xs ih =>
    cases n with
    | zero => rfl
    | succ n =>
      have hx : n ≤ xs.length := by
        simp only [List.length_cons] at h; omega
      simp only [List.cons_append, List.drop_succ_cons]
      rw [ih hx]

theorem take_append_of_ge {α : Type} {l1 l2 : List α} {n : Nat} (h : l1.length ≤ n) :
    (l1 ++ l2).take n = l1 ++ l2.take (n - l1.length) := by
  induction l1 generalizing n with
  | nil => simp
  | cons x xs ih =>
    cases n with
    | zero => simp at h
    | succ n =>
      have hx : xs.length ≤ n := by
        simp only [List.length_cons] at h; omega
      have hsub : n + 1 - (x :: xs).length = n - xs.length := by
        simp only [List.length_cons]; omega
      simp only [List.cons_append, List.take_succ_cons]
      rw [hsub, ih hx]

theorem drop_append_of_ge {α : Type} {l1 l2 : List α} {n : Nat} (h : l1.length ≤ n) :
    (l1 ++ l2).drop n = l2.drop (n - l1.length) := by
  induction l1 generalizing n with
  | nil => simp
  | cons x xs ih =>
    cases n with
    | zero => simp at h
    | succ n =>
      have hx : xs.length ≤ n := by
        simp only [List.length_cons] at h; omega
      have hsub : n + 1 - (x :: xs).length = n - xs.length := by
        simp only [List.length_cons]; omega
      simp only [List.cons_append, List.drop_succ_cons]
      rw [hsub, ih hx]

theorem take_eq_of_length_le {α : Type} {l : List α} {n : Nat} (h : l.length ≤ n) : l.take n = l := by
  induction l generalizing n with
  | nil => simp
  | cons x xs ih =>
    cases n with
    | zero => simp at h
    | succ n =>
      have hx : xs.length ≤ n := by
        simp only [List.length_cons] at h; omega
      simp only [List.take_succ_cons]
      rw [ih hx]

@[simp] theorem take_len {α : Type} (l : List α) : l.take l.length = l := by
  induction l with
  | nil => rfl
  | cons _ xs ih => simp [ih]

@[simp] theorem drop_len {α : Type} (l : List α) : l.drop l.length = [] := by
  induction l with
  | nil => rfl
  | cons _ xs ih => simp [ih]

theorem drop_add' {α : Type} (l : List α) (m n : Nat) : l.drop (m + n) = (l.drop m).drop n := by
  induction m generalizing l with
  | zero => simp
  | succ m ih =>
    cases l with
    | nil => simp
    | cons x xs =>
      simp only [Nat.succ_add, List.drop_succ_cons]
      rw [ih]

/-! ### flipByte: cambia un byte in posizione i (il "byte flippato" dei gate) -/

def flipByte : List UInt8 → Nat → UInt8 → List UInt8
  | [], _, _ => []
  | _ :: xs, 0, b => b :: xs
  | x :: xs, i + 1, b => x :: flipByte xs i b

@[simp] theorem flipByte_length (l : List UInt8) (i : Nat) (b : UInt8) :
    (flipByte l i b).length = l.length := by
  induction l generalizing i with
  | nil => rfl
  | cons x xs ih => cases i <;> simp [flipByte, ih]

theorem take_flipByte_eq_of_le {l : List UInt8} {i n : Nat} {b : UInt8} (h : n ≤ i) :
    (flipByte l i b).take n = l.take n := by
  induction l generalizing i n with
  | nil => rfl
  | cons x xs ih =>
    cases n with
    | zero => rfl
    | succ n =>
      cases i with
      | zero => omega
      | succ i =>
        have hx : n ≤ i := by omega
        simp only [flipByte, List.take_succ_cons]
        rw [ih hx]

theorem drop_flipByte_eq_of_le {l : List UInt8} {i n : Nat} {b : UInt8} (h : n ≤ i) :
    (flipByte l i b).drop n = flipByte (l.drop n) (i - n) b := by
  induction l generalizing i n with
  | nil => simp [flipByte]
  | cons x xs ih =>
    cases n with
    | zero => simp
    | succ n =>
      cases i with
      | zero => omega
      | succ i =>
        have hx : n ≤ i := by omega
        have hsub : i + 1 - (n + 1) = i - n := by omega
        simp only [flipByte, List.drop_succ_cons]
        rw [hsub, ih hx]

theorem drop_flipByte_eq_of_gt {l : List UInt8} {i n : Nat} {b : UInt8} (h : i < n) :
    (flipByte l i b).drop n = l.drop n := by
  induction l generalizing i n with
  | nil => rfl
  | cons x xs ih =>
    cases n with
    | zero => omega
    | succ n =>
      cases i with
      | zero => simp [flipByte]
      | succ i =>
        have hx : i < n := by omega
        simp only [flipByte, List.drop_succ_cons]
        rw [ih hx]

theorem take_flipByte_ne_of_lt {l : List UInt8} {i n : Nat} {b : UInt8}
    (hi : i < n) (hn : n ≤ l.length) (hb : flipByte l i b ≠ l) :
    (flipByte l i b).take n ≠ l.take n := by
  induction l generalizing i n with
  | nil =>
    simp only [List.length_nil] at hn
    omega
  | cons x xs ih =>
    cases i with
    | zero =>
      cases n with
      | zero => omega
      | succ n =>
        simp only [flipByte, List.take_succ_cons]
        intro heq
        have hx : b = x := by
          have h := congrArg List.head? heq
          simpa using h
        apply hb
        simp [flipByte, hx]
    | succ i =>
      cases n with
      | zero => omega
      | succ n =>
        have hi' : i < n := by omega
        have hn' : n ≤ xs.length := by
          simp only [List.length_cons] at hn; omega
        have hb' : flipByte xs i b ≠ xs := by
          intro heq2; apply hb; simp [flipByte, heq2]
        simp only [flipByte, List.take_succ_cons]
        intro heq
        have htail : (flipByte xs i b).take n = xs.take n := by
          have h := congrArg List.tail heq
          simpa using h
        exact ih hi' hn' hb' htail

theorem flipByte_drop_ne_of_ne {l : List UInt8} {i n : Nat} {b : UInt8}
    (h : n ≤ i) (hb : flipByte l i b ≠ l) : flipByte (l.drop n) (i - n) b ≠ l.drop n := by
  intro heq
  apply hb
  calc
    flipByte l i b = (flipByte l i b).take n ++ (flipByte l i b).drop n := by rw [List.take_append_drop]
    _ = l.take n ++ flipByte (l.drop n) (i - n) b := by rw [take_flipByte_eq_of_le h, drop_flipByte_eq_of_le h]
    _ = l.take n ++ l.drop n := by rw [heq]
    _ = l := by rw [List.take_append_drop]

/-! ### readU32 vs flipByte -/

theorem readU32_flipByte_eq_of_ge {l : List UInt8} {j : Nat} {b : UInt8} (hj : 4 ≤ j) :
    readU32 (flipByte l j b) = readU32 l := by
  rw [show j = (j - 4) + 4 by omega]
  cases l with
  | nil => simp [readU32, flipByte]
  | cons x0 t =>
    cases t with
    | nil => simp [readU32, flipByte]
    | cons x1 t =>
      cases t with
      | nil => simp [readU32, flipByte]
      | cons x2 t =>
        cases t with
        | nil => simp [readU32, flipByte]
        | cons x3 rest => simp [readU32, flipByte]

theorem readU32_flip_ne {l : List UInt8} {j : Nat} {b : UInt8}
    (hj : j < 4) (hlen : 4 ≤ l.length) (hb : flipByte l j b ≠ l) :
    readU32 (flipByte l j b) ≠ readU32 l := by
  cases l with
  | nil => simp at hlen
  | cons x0 t =>
    cases t with
    | nil => simp at hlen
    | cons x1 t =>
      cases t with
      | nil => simp at hlen
      | cons x2 t =>
        cases t with
        | nil => simp at hlen
        | cons x3 rest =>
          have hj' : j = 0 ∨ j = 1 ∨ j = 2 ∨ j = 3 := by omega
          rcases hj' with (rfl | rfl | rfl | rfl)
          · simp only [flipByte] at hb
            have hb0 : b ≠ x0 := fun h => hb (by simp [h])
            simp only [readU32, flipByte]
            have hbt : b.toNat ≠ x0.toNat := fun h => hb0 (UInt8.toNat_inj.mp h)
            omega
          · simp only [flipByte] at hb
            have hb1 : b ≠ x1 := fun h => hb (by simp [h])
            simp only [readU32, flipByte]
            have hbt : b.toNat ≠ x1.toNat := fun h => hb1 (UInt8.toNat_inj.mp h)
            omega
          · simp only [flipByte] at hb
            have hb2 : b ≠ x2 := fun h => hb (by simp [h])
            simp only [readU32, flipByte]
            have hbt : b.toNat ≠ x2.toNat := fun h => hb2 (UInt8.toNat_inj.mp h)
            omega
          · simp only [flipByte] at hb
            have hb3 : b ≠ x3 := fun h => hb (by simp [h])
            simp only [readU32, flipByte]
            have hbt : b.toNat ≠ x3.toNat := fun h => hb3 (UInt8.toNat_inj.mp h)
            omega

end Ddbp
