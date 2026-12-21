/-
ddbp-validate — the Lean side of the differential gate.

Usage: ddpb-validate <archive.ddbp> [tick]

Reads the file, runs the model's verifyArchive + unpackModel walk (the
mirror of motore_unpack's decision procedure) at the given tick
(default 0), and prints exactly one line:

  ACCETTA vive=<n> scartate=<k> tick=<t>     (exit code 0)
  RIFIUTA <motivo>                            (exit code 1)

The C side (formal/c_side/c_decides.c) prints the same shape from
motore_unpack; formal/gate/run_gate.py compares the two decisions.
-/
import Ddbp

open Ddbp

def main (args : List String) : IO UInt32 := do
  let path := args.getD 0 ""
  let tick := match args[1]? with
    | some s => s.toNat?.getD 0
    | none => 0
  let bytes ← IO.FS.readBinFile path
  let a := bytes.toList
  match unpackModel a tick with
  | .error e =>
    IO.println s!"RIFIUTA {e}"
    return 1
  | .ok r =>
    IO.println s!"ACCETTA vive={r.records.length} scartate={r.scartate} tick={r.tickEff}"
    return 0
