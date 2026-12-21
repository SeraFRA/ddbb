/-
Ddbp.Manifest — the 100-byte .ddbp manifest and the integrity chain,
mirroring `verifica_archivio` in motore.c:

  [0..4)    magic "DDBP"
  [4..8)    format version (u32 LE, = 1)
  [8..24)   engine version (ASCII, zero-padded to 16)
  [24..28)  tick of the pack (u32 LE)
  [28..32)  declared live keys (u32 LE)
  [32..36)  payload bytes (u32 LE)
  [36..68)  sha256 of the payload
  [68..100) seal: sha256 of the first 68 bytes
  [100..)   payload (PDB2 records, canonical key order)
-/
import Ddbp.Record
import Ddbp.Sha256

namespace Ddbp

def magicDDBP : List UInt8 := [0x44, 0x44, 0x42, 0x50]

def padVersion (ver : List UInt8) : List UInt8 :=
  ver.take 16 ++ List.replicate (16 - (ver.take 16).length) 0

theorem padVersion_length (ver : List UInt8) : (padVersion ver).length = 16 := by
  unfold padVersion
  rw [List.length_append, List.length_replicate, List.length_take]
  omega

/-! ### The first 68 bytes as a right-associated tail chain -/

def manTailSha (payload : List UInt8) : List UInt8 := sha256 payload

def manTailPBytes (pbytes : Nat) (payload : List UInt8) : List UInt8 :=
  writeU32 pbytes ++ manTailSha payload

def manTailLive (live pbytes : Nat) (payload : List UInt8) : List UInt8 :=
  writeU32 live ++ manTailPBytes pbytes payload

def manTailTick (tick live pbytes : Nat) (payload : List UInt8) : List UInt8 :=
  writeU32 tick ++ manTailLive live pbytes payload

def manTailVer (ver : List UInt8) (tick live pbytes : Nat) (payload : List UInt8) : List UInt8 :=
  padVersion ver ++ manTailTick tick live pbytes payload

def manFirst68 (tick live pbytes : Nat) (ver payload : List UInt8) : List UInt8 :=
  magicDDBP ++ (writeU32 1 ++ manTailVer ver tick live pbytes payload)

def buildManifest (tick live pbytes : Nat) (ver payload : List UInt8) : List UInt8 :=
  manFirst68 tick live pbytes ver payload ++ sha256 (manFirst68 tick live pbytes ver payload)

theorem manFirst68_length (tick live pbytes : Nat) (ver payload : List UInt8) :
    (manFirst68 tick live pbytes ver payload).length = 68 := by
  unfold manFirst68 manTailVer manTailTick manTailLive manTailPBytes manTailSha
  simp only [List.length_append, writeU32_length, padVersion_length, sha256_length]
  rfl

theorem buildManifest_length (tick live pbytes : Nat) (ver payload : List UInt8) :
    (buildManifest tick live pbytes ver payload).length = 100 := by
  unfold buildManifest
  rw [List.length_append, manFirst68_length, sha256_length]

/-! ### drop/take/read lemmas on the manifest chain.
Each drop step peels one fixed-size piece off the front. -/

theorem drop4_magic {rest : List UInt8} : (magicDDBP ++ rest).drop 4 = rest := by
  unfold magicDDBP; rfl

theorem take4_magic {rest : List UInt8} : (magicDDBP ++ rest).take 4 = magicDDBP := by
  unfold magicDDBP; rfl

theorem drop4_manFirst68 (tick live pbytes : Nat) (ver payload : List UInt8) :
    (manFirst68 tick live pbytes ver payload).drop 4 = writeU32 1 ++ manTailVer ver tick live pbytes payload := by
  unfold manFirst68; rw [drop4_magic]

theorem drop24_manFirst68 (tick live pbytes : Nat) (ver payload : List UInt8) :
    (manFirst68 tick live pbytes ver payload).drop 24 =
      writeU32 tick ++ manTailLive live pbytes payload := by
  unfold manFirst68 manTailVer manTailTick
  rw [show 24 = 4 + 20 by omega, drop_add', drop4_magic]
  rw [show 20 = 4 + 16 by omega, drop_add', drop4_writeU32]
  rw [show 16 = 16 + 0 by omega, drop_add']
  rw [drop_append_of_ge (by rw [padVersion_length]; omega)]
  rw [padVersion_length]
  rfl

theorem drop28_manFirst68 (tick live pbytes : Nat) (ver payload : List UInt8) :
    (manFirst68 tick live pbytes ver payload).drop 28 =
      writeU32 live ++ manTailPBytes pbytes payload := by
  rw [show 28 = 24 + 4 by omega, drop_add', drop24_manFirst68, drop4_writeU32]
  rfl

theorem drop32_manFirst68 (tick live pbytes : Nat) (ver payload : List UInt8) :
    (manFirst68 tick live pbytes ver payload).drop 32 =
      writeU32 pbytes ++ manTailSha payload := by
  rw [show 32 = 28 + 4 by omega, drop_add', drop28_manFirst68, drop4_writeU32]
  rfl

theorem drop36_manFirst68 (tick live pbytes : Nat) (ver payload : List UInt8) :
    (manFirst68 tick live pbytes ver payload).drop 36 = manTailSha payload := by
  rw [show 36 = 32 + 4 by omega, drop_add', drop32_manFirst68, drop4_writeU32]

theorem readU32_drop4_manFirst68 (tick live pbytes : Nat) (ver payload : List UInt8) :
    readU32 ((manFirst68 tick live pbytes ver payload).drop 4) = 1 := by
  rw [drop4_manFirst68, readU32_writeU32_append (by omega : 1 < 4294967296)]

theorem readU32_drop24_manFirst68 (tick live pbytes : Nat) (ver payload : List UInt8)
    (htick : tick < 4294967296) :
    readU32 ((manFirst68 tick live pbytes ver payload).drop 24) = tick := by
  rw [drop24_manFirst68, readU32_writeU32_append htick]

theorem readU32_drop28_manFirst68 (tick live pbytes : Nat) (ver payload : List UInt8)
    (hlive : live < 4294967296) :
    readU32 ((manFirst68 tick live pbytes ver payload).drop 28) = live := by
  rw [drop28_manFirst68, readU32_writeU32_append hlive]

theorem readU32_drop32_manFirst68 (tick live pbytes : Nat) (ver payload : List UInt8)
    (hpbytes : pbytes < 4294967296) :
    readU32 ((manFirst68 tick live pbytes ver payload).drop 32) = pbytes := by
  rw [drop32_manFirst68, readU32_writeU32_append hpbytes]

theorem take32_drop36_manFirst68 (tick live pbytes : Nat) (ver payload : List UInt8) :
    ((manFirst68 tick live pbytes ver payload).drop 36).take 32 = sha256 payload := by
  rw [drop36_manFirst68]
  unfold manTailSha
  exact take_eq_of_length_le (by rw [sha256_length]; omega)

theorem take4_manFirst68_append (tick live pbytes : Nat) (ver payload rest : List UInt8) :
    (manFirst68 tick live pbytes ver payload ++ rest).take 4 = magicDDBP := by
  rw [take_append_of_le (by rw [manFirst68_length]; omega)]
  unfold manFirst68
  rw [take4_magic]

theorem take68_manFirst68_append (tick live pbytes : Nat) (ver payload rest : List UInt8) :
    (manFirst68 tick live pbytes ver payload ++ rest).take 68 = manFirst68 tick live pbytes ver payload := by
  rw [take_append_of_le (by rw [manFirst68_length]; omega)]
  exact take_eq_of_length_le (by rw [manFirst68_length]; omega)

theorem drop68_manFirst68_append (tick live pbytes : Nat) (ver payload rest : List UInt8) :
    (manFirst68 tick live pbytes ver payload ++ rest).drop 68 = rest := by
  rw [drop_append_of_ge (by rw [manFirst68_length]; omega)]
  rw [manFirst68_length]
  simp

theorem drop100_manFirst68_append (tick live pbytes : Nat) (ver payload rest : List UInt8) :
    (manFirst68 tick live pbytes ver payload ++ sha256 (manFirst68 tick live pbytes ver payload) ++
      rest).drop 100 = rest := by
  rw [show 100 = 68 + 32 by omega, drop_add']
  rw [List.append_assoc]
  rw [drop68_manFirst68_append]
  rw [drop_append_of_ge (by rw [sha256_length]; omega)]
  rw [sha256_length, Nat.sub_self, List.drop_zero]

/-! ### verifyArchive: the mirror of `verifica_archivio` in motore.c -/

structure Archive where
  tick : Nat
  declared : Nat
  payloadDim : Nat

def verifyArchive (a : List UInt8) : Except String Archive :=
  if a.length < 100 then .error "troppo corto"
  else if a.take 4 ≠ magicDDBP then .error "magia"
  else if readU32 (a.drop 4) ≠ 1 then .error "versione formato"
  else if sha256 (a.take 68) ≠ (a.drop 68).take 32 then .error "sigillo manifesto"
  else
    let pdim := readU32 (a.drop 32)
    if 100 + pdim ≠ a.length then .error "dimensione"
    else if sha256 (a.drop 100) ≠ (a.drop 36).take 32 then .error "sha256 payload"
    else .ok { tick := readU32 (a.drop 24), declared := readU32 (a.drop 28), payloadDim := pdim }

/-! ### What a verified archive guarantees (extracted once, used by the
rejection theorems) -/

theorem verifyArchive_ok_facts {a : List UInt8} {m : Archive} (h : verifyArchive a = .ok m) :
    100 ≤ a.length ∧ a.take 4 = magicDDBP ∧ readU32 (a.drop 4) = 1 ∧
    sha256 (a.take 68) = (a.drop 68).take 32 ∧
    100 + readU32 (a.drop 32) = a.length ∧
    sha256 (a.drop 100) = (a.drop 36).take 32 ∧
    m.tick = readU32 (a.drop 24) ∧ m.declared = readU32 (a.drop 28) ∧
    m.payloadDim = readU32 (a.drop 32) := by
  unfold verifyArchive at h
  split at h <;> try simp at h
  rename_i hlen
  split at h <;> try simp at h
  rename_i hmagic
  split at h <;> try simp at h
  rename_i hver
  split at h <;> try simp at h
  rename_i hseal
  split at h <;> try simp at h
  rename_i hsize
  split at h <;> try simp at h
  rename_i hpsha
  subst m
  refine And.intro (by omega) ?_
  refine And.intro hmagic ?_
  refine And.intro hver ?_
  refine And.intro hseal ?_
  refine And.intro hsize ?_
  refine And.intro hpsha ?_
  exact And.intro rfl (And.intro rfl rfl)

/-! ### pack output verifies (the bridge between buildManifest and verifyArchive) -/

theorem verifyArchive_buildManifest (tick live pbytes : Nat) (ver payload : List UInt8)
    (htick : tick < 4294967296) (hlive : live < 4294967296) (hpbytes : pbytes < 4294967296)
    (hpaylen : payload.length = pbytes) :
    verifyArchive (buildManifest tick live pbytes ver payload ++ payload) =
      .ok { tick := tick, declared := live, payloadDim := pbytes } := by
  rw [show buildManifest tick live pbytes ver payload ++ payload =
      manFirst68 tick live pbytes ver payload ++
        (sha256 (manFirst68 tick live pbytes ver payload) ++ payload) by
    unfold buildManifest; simp only [List.append_assoc]]
  unfold verifyArchive
  -- (1) length check: 68 + (32 + pbytes) >= 100
  rw [List.length_append, List.length_append, manFirst68_length, sha256_length, hpaylen]
  rw [ite_eq_right (by omega)]
  -- (2) magic check
  rw [take4_manFirst68_append tick live pbytes ver payload
    (sha256 (manFirst68 tick live pbytes ver payload) ++ payload)]
  rw [ite_eq_right (by simp [magicDDBP])]
  -- (3) version check: readU32 (drop 4) = 1
  rw [drop_append_of_le (by rw [manFirst68_length]; omega :
    4 ≤ (manFirst68 tick live pbytes ver payload).length)]
  rw [drop4_manFirst68, List.append_assoc,
    readU32_writeU32_append (by omega : 1 < 4294967296)]
  rw [ite_eq_right (by omega)]
  -- (4) seal check: sha256 (take 68) = (drop 68).take 32
  rw [take68_manFirst68_append tick live pbytes ver payload
    (sha256 (manFirst68 tick live pbytes ver payload) ++ payload)]
  rw [drop68_manFirst68_append tick live pbytes ver payload
    (sha256 (manFirst68 tick live pbytes ver payload) ++ payload)]
  rw [take_append_of_le (by rw [sha256_length]; omega :
    32 ≤ (sha256 (manFirst68 tick live pbytes ver payload)).length)]
  rw [take_eq_of_length_le (by rw [sha256_length]; omega)]
  rw [ite_eq_right (by simp)]
  -- (5) size check: pdim = pbytes, 100 + pbytes = length
  dsimp only
  rw [drop_append_of_le (by rw [manFirst68_length]; omega :
    32 ≤ (manFirst68 tick live pbytes ver payload).length)]
  rw [drop32_manFirst68, List.append_assoc, readU32_writeU32_append hpbytes]
  rw [ite_eq_right (by omega)]
  -- (6) payload sha check
  rw [show 100 = 68 + 32 by omega, drop_add']
  rw [drop68_manFirst68_append tick live pbytes ver payload
    (sha256 (manFirst68 tick live pbytes ver payload) ++ payload)]
  rw [drop_append_of_ge (by rw [sha256_length]; omega :
    (sha256 (manFirst68 tick live pbytes ver payload)).length ≤ 32)]
  rw [sha256_length, Nat.sub_self, List.drop_zero]
  rw [drop_append_of_le (by rw [manFirst68_length]; omega :
    36 ≤ (manFirst68 tick live pbytes ver payload).length)]
  rw [drop36_manFirst68]
  unfold manTailSha
  rw [take_append_of_le (by rw [sha256_length]; omega : 32 ≤ (sha256 payload).length)]
  rw [take_eq_of_length_le (by rw [sha256_length]; omega)]
  rw [ite_eq_right (by simp)]
  -- (7) fields
  rw [drop_append_of_le (by rw [manFirst68_length]; omega :
    24 ≤ (manFirst68 tick live pbytes ver payload).length)]
  rw [drop24_manFirst68, List.append_assoc, readU32_writeU32_append htick]
  rw [drop_append_of_le (by rw [manFirst68_length]; omega :
    28 ≤ (manFirst68 tick live pbytes ver payload).length)]
  rw [drop28_manFirst68, List.append_assoc, readU32_writeU32_append hlive]

end Ddbp
