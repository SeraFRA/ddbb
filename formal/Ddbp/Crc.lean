/-
Ddbp.Crc — CRC-32 as in motore.c (poly 0xEDB88320, init 0xFFFFFFFF,
xorout 0xFFFFFFFF; the C code uses a table, this model uses the bitwise
definition: same function, and the differential gate checks parity on
real archives).
-/
import Ddbp.Bytes

namespace Ddbp

def crcStep (s : UInt32) (b : UInt8) : UInt32 :=
  let s' := s ^^^ (UInt32.ofNat b.toNat)
  Nat.rec s' (fun _ ih =>
    if (ih &&& 1) == 1 then (ih >>> 1) ^^^ 0xEDB88320 else (ih >>> 1)) 8

def crc32 (l : List UInt8) : UInt32 :=
  (l.foldl (fun s b => crcStep s b) 0xFFFFFFFF) ^^^ 0xFFFFFFFF

/-! ### Test vector: the standard CRC-32 check value ("123456789" -> 0xCBF43926).
This is the Lean mirror of the C gate [PACK] H6 (sha256 vectors): evidence
that the model's hash is the real CRC-32, not a fantasy hash. -/

example : crc32 [0x31, 0x32, 0x33, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39] = 0xCBF43926 := by
  native_decide

theorem crc32_check_vector : crc32 [0x31, 0x32, 0x33, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39] = 0xCBF43926 := by
  native_decide

end Ddbp
