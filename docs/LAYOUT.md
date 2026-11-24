# Layout — where everything lives and where new work goes

The repository is **flat by design**: compiler modules sit at the root so they can
import each other by bare module name (`import qsl_optimizer`), and programs sit
next to them so the demo commands in the README work from the root with no path
setup. Only `qsl_viz_engine/` is a real package.

## 1. Root vs `examples/`

| Directory | Contains | Imports | Runs standalone here? |
|---|---|---|---|
| **root** | the four compiler chains, the optimizer, binary tools, the verify gate, the `.qs` corpus and its golden `.qis`/`.qis2` binaries, the micro-tests | `import qsl_compiler_v2` and friends assume **cwd = repo root** (Python puts the script's directory on `sys.path`) | chains 1–3 and `verify.py`: yes; chain 4: banner only |
| **qsl_viz_engine/** | a package: `engine.py`, `process.py`, `util.py`, `out/` fixtures, `samples/` | `from qsl_viz_engine.util import …`, so it must be invoked as `python -m qsl_viz_engine.engine` | no — needs `qslc.exe`, `weave_summer_os`, `circuits` |
| **examples/** | orchestration scripts that drive *many* root scripts: `run_regression.py` (the full harness), `smoke_test_qsl.py`, `run_e2e_v3.py` | each inserts `Path(__file__).resolve().parents[1]` into `sys.path`, then imports root modules and shell tools | no — they need monorepo siblings (`qis_sim_v2`, RTL, Rust binaries) |
| **docs/** | this file, `ARCHITECTURE.md`, `REVIEW.md` | — | — |
| **.github/workflows/** | CI | — | — |

The rule the export already follows: **a script that implements one compiler or
one tool lives in the root; a script that runs a suite of root scripts lives in
`examples/`.** Keep it that way — `examples/` is not "extra demos", it is the
harness layer, and it is the layer that is currently red.

## 2. File-placement matrix

| You are adding… | Put it in | Notes |
|---|---|---|
| QSL demo program | root, `name.qs` | the corpus is in the root (19 files); `examples/` has no `.qs` |
| Golden binary for a demo | root, `name.qis2` | name must match the source stem; chain 2 output is bare `QIS2` + words |
| New instruction / encoder branch | `qsl_compiler_v2.py` | opcode in the `OP_*` block, encoder next to its family, call handling in `_gen_call` |
| New statement form | `qsl_compiler_v2.py` | `Stmt` subclass → `Parser.parse_statement` → `_gen_stmt` dispatch |
| New optimization pass (chain 4) | `qsl_compiler_v3.py` | subclass `OptimizationPass`, register in `OptimizationPipeline.PASS_CLASSES` |
| New optimization pass (standalone) | `qsl_optimizer.py` | subclass `OptimizationPass`, append in `_setup_passes` |
| New IR level (chain 3) | `qsl_compiler_prod.py` | insert between `MIRBuilder.lower` and `LIRBuilder.lower`; extend `CompileResult` + `dump_ir` |
| Binary reader / converter | root, single small module like `qis2mem.py` | teach it an existing dialect instead of adding a new one |
| Suite that runs several root scripts | `examples/` | add `sys.path.insert(0, …parents[1])` like the existing three |
| Documentation | `docs/` | link it from the README so CI's link check covers it |

## 3. Where to add a new pass

**Chain 2 (canonical) has no pass structure.** `compile()` runs
`_pass1_collect` → `SemanticAnalyzer.check_program` → `_pass2_codegen` →
`_apply_patches`. A new transformation either walks the AST between the
semantic pass and codegen (add a `_passN_*` method and call it in `compile()`),
or rewrites `self.code` after `_apply_patches`. The latter requires parsing
fixed 4-byte words — do not attempt it without teaching the module a decoder
first; there is none.

**Chain 3** is the only chain with a declared pass registry:

```python
OptimizationPipeline.PASS_CLASSES = {1: [...], 2: [...], 3: [...], 4: [...]}
```

Subclass `OptimizationPass`, implement `name` and `run(func) -> func`, append to
the level you want. Passes at level 4 are partly declared as **strings** and
resolved via `globals()` (the v5 block), so a new v5-class pass must exist in
that module's namespace before it can be registered by name.

**Chain 4** is a plain sequence: `MIROptimizer.optimize` = constant folding +
DCE. A new stage is a new static method plus a call in `optimize`.

**Standalone optimizer** composes passes over a `CFG`:

| Level | Passes |
|---|---|
| 0 | `ConstantFoldingPass` |
| 1 | + `CommonSubexpressionEliminationPass`, `DeadCodeEliminationPass` |
| 2 | + `LoopAnalysisPass`, `InstructionSchedulerPass` |

`InstructionFusionPass` is implemented but unregistered — the obvious first
extension.

## 4. Where to add a demo

1. Write `name.qs` in the **root**.
2. Compile-gate it: `python qsl_compiler_v2.py --check name.qs` → expect `PASS`.
   If you get `SKIP … 非 QSL 方言`, the file uses syntax chain 2 does not parse
   (`demo_prod.qs`, `test_branch.qs`, `test_lsu.qs`, `os_kernel_b.qs` are in that
   state) — write it in the v2 dialect or accept that only chain 3 can read it.
3. If it should be a golden binary, produce it with chain 2 and check it in as
   `name.qis2` (bare `QIS2` + 4-byte words). Do **not** generate goldens with
   chain 1 into the root — it rewrites the existing `.qis` files.
4. Add it to the `check` target in the [Makefile](../Makefile) so CI keeps it
   compiling. Do not add it to the harness in `examples/` — that harness is
   currently non-functional.
5. If the demo needs a write side effect, put it in a scratch directory:
   `python qsl_compiler_prod.py name.qs -o %TEMP%\name.qis2` (chain 3 defaults to
   `output.qis2` in the cwd).

## 5. Naming and encoding conventions

- **Modules:** `qsl_compiler.py` (v1), `qsl_compiler_v2.py`, `qsl_compiler_prod.py`,
  `qsl_compiler_v3.py`. The suffix order is historical, not semantic — read the
  chain table in the README, not the filename.
- **Programs:** `demo_*.qs` (language features), `test_*.qs` (ISA corners),
  `weave_*` / `wavelm_*` / `fft` / `math` / `random` (workload libraries).
- **Binaries:** same stem as the source; `.qis` = chain 1 / legacy, `.qis2` =
  chain 2 or the monorepo loader (see
  [binary formats](ARCHITECTURE.md#4-binary-formats-in-this-repository)).
- **Sources are UTF-8 with Chinese comments**; several print statements use
  `✗`/`█`/`░`, which need `PYTHONIOENCODING=utf-8` on a cp936 console.
- **No `__init__.py` at the root.** There is no installable package here; CI and
  every command assume "run from the repository root".

## 6. What not to touch

`PROVENANCE.json` lists 91 files whose SHA-256 `verify.py` enforces. Editing any
of them (including a whitespace-only change, since hashes are CRLF-normalised
but not whitespace-normalised) fails the gate. The editable surface of this
repository is:

```
README.md
docs/*.md
Makefile
.github/workflows/*.yml
pyproject.toml   (absent; add only if packaging becomes real)
```

Everything else is frozen evidence. Defects found in frozen files belong in
[REVIEW.md](REVIEW.md), not in a patch.
