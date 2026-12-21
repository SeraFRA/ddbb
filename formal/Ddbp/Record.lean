/-
Ddbp.Record — the PDB2 record layout (24-byte header + key + value),
mirroring `valida_entry` in motore.c:

  [0..4)   flags (u32)
  [4..8)   key length (u32)
  [8..12)  value length (u32)
  [12..16) ttl (u32, 0 = forever)
  [16..20) birth tick with the dead bit folded in (bit 31)
  [20..24) CRC-32 over bytes 0..19 + key + value
  [24..)   key bytes, then value bytes

Fields are `Nat` (always < 2^32 when read from bytes, by readU32_lt);
the C uint32 wraparound in `(uint32_t)(adesso - nato)` is mirrored
explicitly by `wrappedSub`.
-/
import Ddbp.Crc

namespace Ddbp

structure Record where
  flags : Nat
  key : List UInt8
  value : List UInt8
  ttl : Nat
  nato : Nat
  dead : Bool
  deriving DecidableEq

/-- C's `(uint32_t)(adesso - nato)`: wraparound subtraction mod 2^32. -/
def wrappedSub (adesso nato : Nat) : Nat := (adesso + 4294967296 - nato) % 4294967296

def recordHead20 (r : Record) : List UInt8 :=
  writeU32 r.flags ++ writeU32 r.key.length ++ writeU32 r.value.length ++
  writeU32 r.ttl ++ writeU32 (r.nato + if r.dead then 2147483648 else 0)

def recordCrc (r : Record) : Nat := (crc32 (recordHead20 r ++ r.key ++ r.value)).toNat

def encodeRecord (r : Record) : List UInt8 :=
  recordHead20 r ++ writeU32 (recordCrc r) ++ r.key ++ r.value

/-! ### Flat right-associated form of `encodeRecord r ++ rest`, and the
tail chain used by the roundtrip proofs. -/

def recTailC (r : Record) (rest : List UInt8) : List UInt8 :=
  writeU32 (recordCrc r) ++ (r.key ++ (r.value ++ rest))

def recTailN (r : Record) (rest : List UInt8) : List UInt8 :=
  writeU32 (r.nato + if r.dead then 2147483648 else 0) ++ recTailC r rest

def recTailT (r : Record) (rest : List UInt8) : List UInt8 :=
  writeU32 r.ttl ++ recTailN r rest

def recTailV (r : Record) (rest : List UInt8) : List UInt8 :=
  writeU32 r.value.length ++ recTailT r rest

def recTailK (r : Record) (rest : List UInt8) : List UInt8 :=
  writeU32 r.key.length ++ recTailV r rest

def recTail (r : Record) (rest : List UInt8) : List UInt8 :=
  writeU32 r.flags ++ recTailK r rest

theorem encodeRecord_flat (r : Record) (rest : List UInt8) :
    encodeRecord r ++ rest = recTail r rest := by
  unfold encodeRecord recTail recTailK recTailV recTailT recTailN recTailC recordHead20 recordCrc
  simp only [List.append_assoc]

theorem recTail_length (r : Record) (rest : List UInt8) :
    (recTail r rest).length = 24 + r.key.length + r.value.length + rest.length := by
  unfold recTail recTailK recTailV recTailT recTailN recTailC
  simp only [List.length_append, writeU32_length]
  omega

theorem encodeRecord_length (r : Record) :
    (encodeRecord r).length = 24 + r.key.length + r.value.length := by
  rw [← List.append_nil (encodeRecord r), encodeRecord_flat, recTail_length]
  simp

theorem recordCrc_lt (r : Record) : recordCrc r < 4294967296 := by
  unfold recordCrc
  exact UInt32.toNat_lt _

/-! ### drop/read lemmas on the tail chain -/

theorem drop4_writeU32 {v : Nat} {rest : List UInt8} : (writeU32 v ++ rest).drop 4 = rest := by
  unfold writeU32; rfl

theorem drop4_recTail (r : Record) (rest : List UInt8) :
    (recTail r rest).drop 4 = recTailK r rest := by
  unfold recTail; rw [drop4_writeU32]

theorem drop8_recTail (r : Record) (rest : List UInt8) :
    (recTail r rest).drop 8 = recTailV r rest := by
  unfold recTail recTailK
  rw [drop_append_of_ge (by simp : (writeU32 r.flags).length ≤ 8)]
  simp only [writeU32_length]
  rw [drop4_writeU32]

theorem drop12_recTail (r : Record) (rest : List UInt8) :
    (recTail r rest).drop 12 = recTailT r rest := by
  unfold recTail recTailK recTailV
  rw [drop_append_of_ge (by simp : (writeU32 r.flags).length ≤ 12)]
  simp only [writeU32_length]
  rw [drop_append_of_ge (by simp : (writeU32 r.key.length).length ≤ 8)]
  simp only [writeU32_length]
  rw [drop4_writeU32]

theorem drop16_recTail (r : Record) (rest : List UInt8) :
    (recTail r rest).drop 16 = recTailN r rest := by
  unfold recTail recTailK recTailV recTailT
  rw [drop_append_of_ge (by simp : (writeU32 r.flags).length ≤ 16)]
  simp only [writeU32_length]
  rw [drop_append_of_ge (by simp : (writeU32 r.key.length).length ≤ 12)]
  simp only [writeU32_length]
  rw [drop_append_of_ge (by simp : (writeU32 r.value.length).length ≤ 8)]
  simp only [writeU32_length]
  rw [drop4_writeU32]

theorem drop20_recTail (r : Record) (rest : List UInt8) :
    (recTail r rest).drop 20 = recTailC r rest := by
  unfold recTail recTailK recTailV recTailT recTailN
  rw [drop_append_of_ge (by simp : (writeU32 r.flags).length ≤ 20)]
  simp only [writeU32_length]
  rw [drop_append_of_ge (by simp : (writeU32 r.key.length).length ≤ 16)]
  simp only [writeU32_length]
  rw [drop_append_of_ge (by simp : (writeU32 r.value.length).length ≤ 12)]
  simp only [writeU32_length]
  rw [drop_append_of_ge (by simp : (writeU32 r.ttl).length ≤ 8)]
  simp only [writeU32_length]
  rw [drop4_writeU32]

theorem drop24_recTail (r : Record) (rest : List UInt8) :
    (recTail r rest).drop 24 = r.key ++ (r.value ++ rest) := by
  unfold recTail recTailK recTailV recTailT recTailN recTailC
  rw [drop_append_of_ge (by simp : (writeU32 r.flags).length ≤ 24)]
  simp only [writeU32_length]
  rw [drop_append_of_ge (by simp : (writeU32 r.key.length).length ≤ 20)]
  simp only [writeU32_length]
  rw [drop_append_of_ge (by simp : (writeU32 r.value.length).length ≤ 16)]
  simp only [writeU32_length]
  rw [drop_append_of_ge (by simp : (writeU32 r.ttl).length ≤ 12)]
  simp only [writeU32_length]
  rw [drop_append_of_ge (by simp : (writeU32 (r.nato + if r.dead then 2147483648 else 0)).length ≤ 8)]
  simp only [writeU32_length]
  rw [drop4_writeU32]

theorem drop24_add_recTail (r : Record) (rest : List UInt8) :
    (recTail r rest).drop (24 + r.key.length) = r.value ++ rest := by
  rw [drop_add']
  rw [drop24_recTail]
  rw [drop_append_of_le (by omega : r.key.length ≤ r.key.length)]
  simp

theorem readU32_recTail (r : Record) (rest : List UInt8) (hf : r.flags < 4294967296) :
    readU32 (recTail r rest) = r.flags := by
  unfold recTail; rw [readU32_writeU32_append hf]

theorem readU32_recTailK (r : Record) (rest : List UInt8) (hk : r.key.length < 4294967296) :
    readU32 (recTailK r rest) = r.key.length := by
  unfold recTailK; rw [readU32_writeU32_append hk]

theorem readU32_recTailV (r : Record) (rest : List UInt8) (hv : r.value.length < 4294967296) :
    readU32 (recTailV r rest) = r.value.length := by
  unfold recTailV; rw [readU32_writeU32_append hv]

theorem readU32_recTailT (r : Record) (rest : List UInt8) (ht : r.ttl < 4294967296) :
    readU32 (recTailT r rest) = r.ttl := by
  unfold recTailT; rw [readU32_writeU32_append ht]

theorem readU32_recTailN (r : Record) (rest : List UInt8) (hn : r.nato < 2147483648) :
    readU32 (recTailN r rest) = r.nato + (if r.dead then 2147483648 else 0) := by
  unfold recTailN
  rw [readU32_writeU32_append (by
    by_cases h : r.dead <;> simp [h] <;> omega)]

theorem readU32_recTailC (r : Record) (rest : List UInt8) :
    readU32 (recTailC r rest) = recordCrc r := by
  unfold recTailC; rw [readU32_writeU32_append (recordCrc_lt r)]

/-! ### take lemmas on the tail chain -/

theorem take20_recTail (r : Record) (rest : List UInt8) :
    (recTail r rest).take 20 = recordHead20 r := by
  unfold recTail recTailK recTailV recTailT recTailN recordHead20
  rw [take_append_of_ge (by simp : (writeU32 r.flags).length ≤ 20)]
  simp only [writeU32_length]
  rw [take_append_of_ge (by simp : (writeU32 r.key.length).length ≤ 16)]
  simp only [writeU32_length]
  rw [take_append_of_ge (by simp : (writeU32 r.value.length).length ≤ 12)]
  simp only [writeU32_length]
  rw [take_append_of_ge (by simp : (writeU32 r.ttl).length ≤ 8)]
  simp only [writeU32_length]
  rw [take_append_of_ge (by simp : (writeU32 (r.nato + if r.dead then 2147483648 else 0)).length ≤ 4)]
  simp only [writeU32_length, Nat.sub_self, List.take_zero, List.append_nil]
  simp only [List.append_assoc]

theorem takeKey_recTail (r : Record) (rest : List UInt8) :
    ((recTail r rest).drop 24).take r.key.length = r.key := by
  rw [drop24_recTail]
  rw [take_append_of_le (by omega : r.key.length ≤ r.key.length)]
  exact take_len r.key

theorem takeValue_recTail (r : Record) (rest : List UInt8) :
    ((recTail r rest).drop (24 + r.key.length)).take r.value.length = r.value := by
  rw [drop24_add_recTail]
  rw [take_append_of_le (by omega : r.value.length ≤ r.value.length)]
  exact take_len r.value

theorem takePayload_recTail (r : Record) (rest : List UInt8) :
    ((recTail r rest).drop 24).take (r.key.length + r.value.length) = r.key ++ r.value := by
  rw [drop24_recTail]
  rw [take_append_of_ge (by omega : r.key.length ≤ r.key.length + r.value.length)]
  simp only [Nat.add_sub_cancel_left]
  rw [take_append_of_le (by omega : r.value.length ≤ r.value.length)]
  rw [take_len]

theorem crcInput_recTail (r : Record) (rest : List UInt8) :
    (recTail r rest).take 20 ++ ((recTail r rest).drop 24).take (r.key.length + r.value.length) =
    recordHead20 r ++ r.key ++ r.value := by
  rw [take20_recTail, takePayload_recTail]
  simp only [List.append_assoc]

/-! ### validaEntry: the mirror of `valida_entry` in motore.c -/

inductive Esito where
  | stop
  | scarta (dim : Nat)
  | valida (dim : Nat) (r : Record)

def validaEntry (e : List UInt8) (adesso : Nat) : Esito :=
  if e.length < 24 then .stop
  else
    let kl := readU32 (e.drop 4)
    let vl := readU32 (e.drop 8)
    let corpo := e.length - 24
    if kl > corpo ∨ vl > corpo - kl then .stop
    else
      let stored := readU32 (e.drop 20)
      let computed := (crc32 ((e.take 20) ++ (e.drop 24).take (kl + vl))).toNat
      if computed ≠ stored then .stop
      else
        let ttl := readU32 (e.drop 12)
        let natoRaw := readU32 (e.drop 16)
        if natoRaw ≥ 2147483648 then .scarta (24 + kl + vl)
        else if ttl ≠ 0 ∧ wrappedSub adesso (natoRaw % 2147483648) ≥ ttl then .scarta (24 + kl + vl)
        else .valida (24 + kl + vl)
          { flags := readU32 e
            key := (e.drop 24).take kl
            value := (e.drop (24 + kl)).take vl
            ttl := ttl
            nato := natoRaw % 2147483648
            dead := false }

/-! ### Roundtrip: validaEntry (encodeRecord r ++ rest) = valida r -/

theorem validaEntry_encodeRecord (r : Record) (rest : List UInt8) (adesso : Nat)
    (hf : r.flags < 4294967296) (hk : r.key.length < 4294967296) (hv : r.value.length < 4294967296)
    (ht : r.ttl < 4294967296) (hn : r.nato < 2147483648)
    (hdead : r.dead = false) (hscad : ¬ (r.ttl ≠ 0 ∧ wrappedSub adesso r.nato ≥ r.ttl)) :
    validaEntry (encodeRecord r ++ rest) adesso =
      .valida (24 + r.key.length + r.value.length) r := by
  rw [encodeRecord_flat r rest]
  unfold validaEntry
  have hlen : ¬ (recTail r rest).length < 24 := by
    rw [recTail_length]; omega
  rw [ite_eq_right hlen]
  try dsimp only
  rw [drop4_recTail, readU32_recTailK r rest hk]
  rw [drop8_recTail, readU32_recTailV r rest hv]
  rw [recTail_length]
  have hstop : ¬ (r.key.length > 24 + r.key.length + r.value.length + rest.length - 24 ∨
      r.value.length > 24 + r.key.length + r.value.length + rest.length - 24 - r.key.length) := by
    omega
  rw [ite_eq_right hstop]
  try dsimp only
  rw [drop20_recTail, readU32_recTailC r rest]
  rw [crcInput_recTail r rest]
  have hcrc : ¬ (crc32 (recordHead20 r ++ r.key ++ r.value)).toNat ≠ recordCrc r := by
    unfold recordCrc; simp
  rw [ite_eq_right hcrc]
  try dsimp only
  rw [drop12_recTail, readU32_recTailT r rest ht]
  rw [drop16_recTail, readU32_recTailN r rest hn]
  simp [hdead]
  have hndead : ¬ r.nato ≥ 2147483648 := by omega
  rw [ite_eq_right hndead]
  try dsimp only
  have hnato : r.nato % 2147483648 = r.nato := by omega
  have hscad' : ¬ (r.ttl ≠ 0 ∧ wrappedSub adesso (r.nato % 2147483648) ≥ r.ttl) := by
    rw [hnato]; exact hscad
  rw [ite_eq_right hscad']
  try dsimp only
  rw [readU32_recTail r rest hf]
  rw [takeKey_recTail, takeValue_recTail]
  rw [hnato, ← hdead]

end Ddbp
