import Lean
open Lean

def projRoots : List String :=
  ["Lib","New",
   "Main","Statements"]

def kindOf : ConstantInfo → String
  | .thmInfo _ => "thm" | .defnInfo _ => "def" | .axiomInfo _ => "ax" | .opaqueInfo _ => "opaque"
  | .inductInfo _ => "ind" | .ctorInfo _ => "ctor" | .recInfo _ => "rec" | .quotInfo _ => "quot"

def main (args : List String) : IO Unit := do
  initSearchPath (← findSysroot)
  let env ← importModules #[{module := `Main}] {} (trustLevel := 1024)
  let out ← IO.FS.Handle.mk (args.getD 0 "graph.tsv") .write
  let mods := env.header.moduleNames
  let mut n := 0
  for (name, ci) in env.constants.map₁.toList do
    let some idx := env.getModuleIdxFor? name | continue
    let m := mods[idx.toNat]!
    unless projRoots.contains m.getRoot.toString do continue
    let td := ci.type.getUsedConstants
    let vd := match ci with
      | .thmInfo v => v.value.getUsedConstants
      | .defnInfo v => v.value.getUsedConstants
      | .opaqueInfo v => v.value.getUsedConstants
      | _ => #[]
    out.putStrLn s!"{name}\t{m}\t{kindOf ci}\t{" ".intercalate (td.toList.map toString)}\t{" ".intercalate (vd.toList.map toString)}"
    n := n + 1
    if n % 200000 == 0 then IO.eprintln s!"exported {n}"
  IO.eprintln s!"done {n}"
