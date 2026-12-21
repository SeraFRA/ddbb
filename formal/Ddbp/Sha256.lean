/-
Ddbp.Sha256 — SHA-256 per FIPS 180-4 on `List UInt8`.

The C engine has its own sha256 (motore.c, checked against the known
vectors by gate [PACK] H6). This model re-implements it in Lean; the
test vectors below are the Lean mirror of H6: evidence that the hash
used in the integrity theorems is a real SHA-256. The differential
gate checks parity with the C implementation on real archives.
-/
import Ddbp.Bytes

namespace Ddbp

/-! ### FIPS 180-4 constants -/

def shaK : List UInt32 := [
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2]

def shaH0 : List UInt32 := [
  0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
  0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19]

/-! ### round functions -/

def shr (x : UInt32) (n : Nat) : UInt32 := UInt32.ofNat (x.toNat / (2 ^ n))

def rotr (x : UInt32) (n : Nat) : UInt32 :=
  UInt32.ofNat ((x.toNat / (2 ^ n) + (x.toNat % (2 ^ n)) * (2 ^ (32 - n))) % 4294967296)

def sigma0 (x : UInt32) : UInt32 := rotr x 7 ^^^ rotr x 18 ^^^ shr x 3
def sigma1 (x : UInt32) : UInt32 := rotr x 17 ^^^ rotr x 19 ^^^ shr x 10
def Sigma0 (x : UInt32) : UInt32 := rotr x 2 ^^^ rotr x 13 ^^^ rotr x 22
def Sigma1 (x : UInt32) : UInt32 := rotr x 6 ^^^ rotr x 11 ^^^ rotr x 25

def shaCh (x y z : UInt32) : UInt32 := (x &&& y) ^^^ ((~~~ x) &&& z)
def shaMaj (x y z : UInt32) : UInt32 := (x &&& y) ^^^ (x &&& z) ^^^ (y &&& z)

structure ShaState where
  h0 : UInt32
  h1 : UInt32
  h2 : UInt32
  h3 : UInt32
  h4 : UInt32
  h5 : UInt32
  h6 : UInt32
  h7 : UInt32

def initialState : ShaState :=
  { h0 := 0x6a09e667, h1 := 0xbb67ae85, h2 := 0x3c6ef372, h3 := 0xa54ff53a,
    h4 := 0x510e527f, h5 := 0x9b05688c, h6 := 0x1f83d9ab, h7 := 0x5be0cd19 }

def shaRound (st : ShaState) (w k : UInt32) : ShaState :=
  let t1 := st.h7 + Sigma1 st.h4 + shaCh st.h4 st.h5 st.h6 + k + w
  let t2 := Sigma0 st.h0 + shaMaj st.h0 st.h1 st.h2
  { h0 := t1 + t2, h1 := st.h0, h2 := st.h1, h3 := st.h2,
    h4 := st.h3 + t1, h5 := st.h4, h6 := st.h5, h7 := st.h6 }

/-! ### message schedule and compression -/

def readU32BE (l : List UInt8) : UInt32 :=
  match l with
  | a :: b :: c :: d :: _ =>
      UInt32.ofNat (a.toNat * 16777216 + b.toNat * 65536 + c.toNat * 256 + d.toNat)
  | _ => 0

def messageSchedule (block : List UInt8) : List UInt32 :=
  go ((List.range 16).map (fun i => readU32BE ((block.drop (i * 4)).take 4))) 16
where
  go (w : List UInt32) (i : Nat) : List UInt32 :=
    if i ≥ 64 then w
    else
      let wi := w.getD (i - 16) 0 + sigma0 (w.getD (i - 15) 0)
                + w.getD (i - 7) 0 + sigma1 (w.getD (i - 2) 0)
      go (w ++ [wi]) (i + 1)
  termination_by 64 - i

def compressBlock (st : ShaState) (block : List UInt8) : ShaState :=
  let w := messageSchedule block
  let st' := (w.zip shaK).foldl (fun s p => shaRound s p.1 p.2) st
  { h0 := st.h0 + st'.h0, h1 := st.h1 + st'.h1, h2 := st.h2 + st'.h2, h3 := st.h3 + st'.h3,
    h4 := st.h4 + st'.h4, h5 := st.h5 + st'.h5, h6 := st.h6 + st'.h6, h7 := st.h7 + st'.h7 }

/-! ### padding and top-level -/

def shaPad (l : List UInt8) : List UInt8 :=
  let l1 := l ++ [0x80]
  let k := (56 + 64 - (l1.length % 64)) % 64
  let l2 := l1 ++ List.replicate k 0
  let bitLen := l.length * 8
  l2 ++ (List.range 8).map (fun i => UInt8.ofNat ((bitLen / (256 ^ (7 - i))) % 256))

def u32ToBytesBE (v : UInt32) : List UInt8 :=
  [UInt8.ofNat (v.toNat / 16777216 % 256), UInt8.ofNat (v.toNat / 65536 % 256),
   UInt8.ofNat (v.toNat / 256 % 256), UInt8.ofNat (v.toNat % 256)]

def stateToBytes (st : ShaState) : List UInt8 :=
  u32ToBytesBE st.h0 ++ u32ToBytesBE st.h1 ++ u32ToBytesBE st.h2 ++ u32ToBytesBE st.h3 ++
  u32ToBytesBE st.h4 ++ u32ToBytesBE st.h5 ++ u32ToBytesBE st.h6 ++ u32ToBytesBE st.h7

def sha256 (l : List UInt8) : List UInt8 :=
  let padded := shaPad l
  let nBlocks := padded.length / 64
  let st := (List.range nBlocks).foldl
    (fun st i => compressBlock st ((padded.drop (i * 64)).take 64)) initialState
  stateToBytes st

@[simp] theorem sha256_length (l : List UInt8) : (sha256 l).length = 32 := by
  unfold sha256 stateToBytes u32ToBytesBE
  simp

/-! ### FIPS test vectors (the Lean mirror of C gate [PACK] H6) -/

theorem sha256_empty :
    sha256 [] = [0xe3, 0xb0, 0xc4, 0x42, 0x98, 0xfc, 0x1c, 0x14,
                 0x9a, 0xfb, 0xf4, 0xc8, 0x99, 0x6f, 0xb9, 0x24,
                 0x27, 0xae, 0x41, 0xe4, 0x64, 0x9b, 0x93, 0x4c,
                 0xa4, 0x95, 0x99, 0x1b, 0x78, 0x52, 0xb8, 0x55] := by
  native_decide

theorem sha256_abc :
    sha256 [0x61, 0x62, 0x63] = [0xba, 0x78, 0x16, 0xbf, 0x8f, 0x01, 0xcf, 0xea,
                                 0x41, 0x41, 0x40, 0xde, 0x5d, 0xae, 0x22, 0x23,
                                 0xb0, 0x03, 0x61, 0xa3, 0x96, 0x17, 0x7a, 0x9c,
                                 0xb4, 0x10, 0xff, 0x61, 0xf2, 0x00, 0x15, 0xad] := by
  native_decide

end Ddbp
