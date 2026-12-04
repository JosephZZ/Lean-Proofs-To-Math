import Mathlib
/-! Which of the candidate names (one per line in @CANDS@) are namespaces of Mathlib?
Used by `reorg.py namespaces`: `open X` for a project-only namespace X needs an import of a file
declaring something in X. -/
open Lean in
#eval show CoreM Unit from do
  let env ← getEnv
  let cands ← IO.FS.lines "@CANDS@"
  let mut out : Array String := #[]
  for c in cands do
    if c.isEmpty then continue
    let n := c.splitOn "." |>.foldl (fun acc s => Name.mkStr acc s) Name.anonymous
    if env.isNamespace n then out := out.push c
  IO.FS.writeFile "@OUT@" (String.intercalate "\n" out.toList)
