# Review — QSL to QIS Compiler

Scope: the exported tree at `dist/repos-v2/qsl-compiler` (91 hash-locked files).
Method: read every module header and CLI entry, then run each documented command
in a throwaway copy under `%TEMP%` and record the real exit code and output.
Nothing was modified except `README.md`, `docs/*.md`, `Makefile` and
`.github/workflows/*` — the provenance gate covers everything else.

Environment: Windows, `Python 3.13.5`, console code page **cp936**, Icarus
Verilog 12.0 present, no `weave_summer_os` / `qis_sim_v2` / `papercrane` /
`circuits` packages installed.

---

## 1. Commands run and observed results

Every row below was executed in this session. "Drift" means a file listed in
`PROVENANCE.json` was rewritten by the command.

| # | Command (cwd = scratch copy) | Exit | Observed |
|---:|---|---:|---|
| 1 | `python verify.py` (real repo) | 0 | `ok provenance / ok python-compile / ok readme-links / PASS` |
| 2 | `python qsl_compiler.py demo_qsl.qs` | 0 | compiled **all 19** `*.qs`; drift: `demo_qsl.qis`, `test_branch.qis`, `w2w_program.qis` |
| 3 | `python qsl_compiler.py does_not_exist.qs` (dir with 2 `.qs`) | 0 | still compiled both real files |
| 4 | `python qsl_compiler_v2.py --check demo_qsl_v3.qs` | 0 | `PASS (132 bytes)` |
| 5 | `python qsl_compiler_v2.py --check coverage_all.qs demo_qsl_v3.qs` | 0 | `2/2 PASS (0 SKIP)`; probe confirmed **no tracked file changed** |
| 6 | `python qsl_compiler_v2.py --check` (no args) | 0 | `15/20 PASS (5 SKIP)` over `**/*.qs` |
| 7 | `python qsl_compiler_v2.py --check nope.qs` | 1 | `FAIL (FileNotFoundError…)`, `0/1 PASS` |
| 8 | `python qsl_compiler_v2.py demo_qsl.qs` (no `--check`) | 0 | **no output at all** |
| 9 | `python qsl_compiler_prod.py demo_prod.qs -o %TEMP%\x.qis2` | 0 | `LIR 6 / Binary 42 bytes`, magic `QIS2` |
| 10 | `python qsl_compiler_prod.py demo_prod.qs -O 2 -o …` | 0 | 42 bytes |
| 11 | `python qsl_compiler_prod.py demo_prod.qs -O2 -o …` | 2 | `argument -O/-O2: expected one argument` |
| 12 | `python qsl_compiler_prod.py --test` | 0 | `PASS=7 FAIL=0`; drift: 7 tracked `test_*.qis2` |
| 13 | `python qsl_compiler_prod.py --demo` | 0 | drift: `demo_prod.qs` + the 7 above |
| 14 | `python qsl_compiler_v3.py` | 1 | 150 lines of report, then `UnicodeEncodeError: 'gbk' … '\u2591'` |
| 15 | `$env:PYTHONIOENCODING='utf-8'; python qsl_compiler_v3.py` | 0 | full banner report completes |
| 16 | `python qsl_optimizer.py` | 1 | `ModuleNotFoundError: No module named 'qis_disasm_test'` |
| 17 | `python qis2mem.py <prod output>` | 1 | `struct.error … offset 42 (buffer 42)` — no terminator word |
| 18 | `python qis2mem.py` over all 21 `*.qis2` | mixed | 9 pass (framed), **12 fail** (`struct.error`), incl. every chain-2 and chain-3 output |
| 19 | `python examples/run_regression.py --list` | 0 | lists 16 tests; only `qsl_compiler_v2.py` exists in this repo |
| 20 | `python examples/run_regression.py` | 1 | `2 tests \| PASS=1 FAIL=1`, 7 `[??]`, `1.67 s`; its one PASS is `qsl_compiler_v2.py --check` |
| 21 | `python examples/smoke_test_qsl.py` | 1 | `ModuleNotFoundError: No module named 'qis_sim_v2'` |
| 22 | `python examples/run_e2e_v3.py` | 1 | iverilog found; RTL sources absent; then `UnicodeEncodeError` printing `✗` |
| 23 | all 10 root `test_*.py` | 1 | 0 pass — see [below](#3-the-test-harness) |
| 24 | `python demo_swarm.py` | 1 | `ModuleNotFoundError: No module named 'papercrane'` |
| 25 | `python -m qsl_viz_engine.engine --demo` | 1 | `runs=4 ok=0`; needs `qslc.exe`, `weave_summer_os`, `circuits`; rewrote `out/engine_report.json` |
| 26 | byte-compare chain-2 output vs 10 committed artifacts | — | identical sizes, **98 of 154 words differ** |
| 27 | determinism: chain 2 on `coverage_all.qs` twice | — | same SHA-256 both runs |

## 2. Findings

### F1 — Chain 1 ignores `argv` (high)

```python
files = glob.glob('*.qs')
if not files:
    ...
    files = sys.argv[1:] if len(sys.argv) > 1 else []
```

The command-line argument is only consulted when the directory contains **no**
`.qs` file. `python qsl_compiler.py demo_qsl.qs` in this repo compiles all 19
programs, and `python qsl_compiler.py does_not_exist.qs` succeeds (exit 0)
because the argument is never read. Verified twice (rows 2–3).

### Destructive by default

Three entry points overwrite hash-locked files without being asked:

| Command | Files rewritten in the repo root |
|---|---|
| `python qsl_compiler.py <any>` | `demo_qsl.qis`, `test_branch.qis`, `w2w_program.qis` (regenerated for every `.qs`) |
| `python qsl_compiler_prod.py --test` | `test_full_stack.qis2`, `test_hello_wave.qis2`, `test_if_else_branch.qis2`, `test_loop_unroll.qis2`, `test_moe_routing.qis2`, `test_pipe_chain.qis2`, `test_quantum_pipeline.qis2` |
| `python qsl_compiler_prod.py --demo` | the seven above **plus** `demo_prod.qs` |
| `python -m qsl_viz_engine.engine --demo` | `qsl_viz_engine/out/engine_report.json` |

Each of these breaks `python verify.py` (hash gate) in a checked-out tree. They
are documented in the README with a scratch-directory recipe; the Makefile
deliberately does not wrap them.

### F3 — Chain 2 has no output mode

`qsl_compiler_v2.py` only defines `--check`. With a bare filename it produces no
output and exits 0 (row 8); with `--check` it compiles and throws the bytes away.
There is no supported way to write a `.qis2` from the canonical chain — the
committed artifacts must have come from a script that has since been removed.

### F4 — Operand truncation in `encode_top` (high)

`encode_top` builds the TMR ("store") word from these two lines (comments added):

```python
if subclass == 1:
    addr = addr_or_qubit & 255   # 16-bit address reduced to 8 bits
```

`store(Ψ, 0x8000)` in `demo_qsl.qs` emits `34 00 00 40`: byte 1 (the address) is
`0x00` while the debug trace still prints `@0x8000`. The same function masks TTC
to 3 qubit bits:

```python
qubit_addr = addr_or_qubit & 7
```

so `ttc(1, 42)` becomes `qubit = 42 & 7 = 2`, which is exactly what the compiler
reports (`TTC dir=1 qubit=2`). Both are silent — no warning, no error.

### F5 — 1-D `wnorm` is unimplemented but advertised

`OP_WNORM = 0x1C` is defined at module scope and **never used**; only `wnorm2d`
has a codegen branch. `demo_qsl.qs` calls `wnorm(...)`, so `_gen_call` appends
`[WARN] unknown call: wnorm` and emits nothing. The subsequent `store(Ψ_mix, …)`
then resolves the undefined symbol to the default dim 64. Exit code stays 0 and
`--check` still prints `PASS`.

### F6 — Silent line dropping in chain 1

`_compile_line` is an `if/elif` chain with no final `else`. Any statement whose
spelling is not one of the nine recognised substrings is discarded without a
diagnostic. `demo_qsl.qs` loses its `wnorm` line this way, which is why chain 1
yields 25 bytes where the committed `demo_qsl.qis` (produced before the drop)
has 29.

### F7 — Broken `-O2` alias

`ap.add_argument('-O', '-O2', dest='opt', type=int, …)` registers `-O2` as an
option that *takes a value*, so the habitual `-O2` flag aborts with argparse
status 2. `-O 2` works.

### F8 — Three encoders, one name

| Module | Container | Word layout | SYS opcodes |
|---|---|---|---|
| `qsl_compiler_v2.py` | bare `QIS2` + words | `b0=opcode` (ISA v3.4) | `NOP=0xF1`, `HLT=0xFF`, `0xF4` reserved |
| `qsl_compiler_prod.py` | framed `QIS2`, version `0x0200` | `[5:0] op, [9:6] rd, [13:10] rs1, [17:14] rs2, [31:18] imm` | `NOP=0xF4`, `HLT=0xF8` |
| `qsl_compiler_v3.py` | `QIS4` | own bases `0x00/0x40/0x80/0xC0/0xE0`, 4–129 B | own space |

`qsl_compiler_prod.py` is titled "production compiler" but emits a
register-machine word that the v3.4 RTL cannot decode. There is no shared
opcode module: the constants are copied, and they have already diverged.

### F9 — Chain 4 is a dead end (documented by its own header)

> 本编译器产出 **QIS4** 容器 … 目前**没有任何 RTL 核能执行 QIS4 产物**。
> (`qsl_compiler_v3.py`, lines 7–15)

It has no CLI, no file output, and `main()` ignores `argv` entirely: every run
recompiles the embedded `DEMO_QSL_V4` twice (O3 and O4) and prints a 150-line
benchmark/comparison banner. On a cp936 console it exits 1 halfway through
(row 14) because the progress bar uses `░`. With `PYTHONIOENCODING=utf-8` it
completes (row 15) — the code is fine, the console is not.

### F10 — Committed binaries are stale

Chain 2 is deterministic (row 27) but does not reproduce the checked-in
artifacts: same length, different bytes.

| Artifact | Words | Differing |
|---|---:|---:|
| `coverage_all.qis2` | 41 | 34 |
| `demo_qsl_v3.qis2` | 32 | 17 |
| `wavelm_gru.qis2` | 23 | 15 |
| `weave_llm.qis2` | 13 | 11 |
| `demo_qsl.qis2` | 8 | 2 |
| **total (10 files)** | **154** | **98** |

The pattern is the pre-v3.4 opcode overlap the source header describes: the
committed `demo_qsl.qis2` starts `QIS2 08 00 …` (`load` encoded as `QWT 0x08`),
the current compiler emits `QIS2 01 00 …` (`QLOAD 0x01`). The artifacts are
valid history, not a regression baseline.

### F11 — `qis2mem.py` only understands one of three containers

It assumes an 18-byte header, a word count at offset 6, and a mandatory HLT
trailer word. It therefore decodes 9 of the 21 root `*.qis2` files
(`test_*.qis2`, `vertex_VSMain.qis2`, `x.qis2`) and fails on 12 — including
*every* current chain-2 output and chain-3's own output.

### F12 — Degenerate entries in the export

| File | Problem |
|---|---|
| `build_rv32i_surface.py` | 0 bytes |
| `shared_constants.py` | imported by nothing in this repo |
| `shared_mixins.py` | imported by nothing; imports `physical_detail_engine`, absent |
| `debug_binary.py` | one-off decoder for `demo_qsl_v3.qis2` using the pre-v3.4 family/subclass bit layout; prints a stale decode |
| `demo_swarm.py` | `from papercrane import *` — package absent |
| `test_qsl_minimal.py` | hardcodes `c:\Users\lenovo\…\WeaveSummer` and reads `test_branch.qs` from there |

## 3. The test harness

All ten root `test_*.py` scripts exit 1 in a clean checkout. They fall into three
groups:

| Script | Failure |
|---|---|
| `test_qsl_parser.py`, `test_qsl_minimal.py`, `test_qsl_pc.py`, `test_qsl_pc2.py`, `test_compile_only.py`, `test_branch_e2e.py`, `test_brh_qsl_e2e.py` | `sys.path.insert(0, r'c:\Users\lenovo\…\WeaveSummer')` — they import the **monorepo** copy of `qsl_compiler_v2` (visible in the traceback path) and parse the monorepo `test_branch.qs`, which raises `SyntaxError: None:29:9: unexpected token ':'`. The repository's own copy is never exercised. |
| `test_brh_e2e.py` | same hardcoded path, then `ModuleNotFoundError: qis_sim_v2` |
| `test_brh_direct.py`, `test_brh_e2e_simple.py` | same hardcoded path; compile fails, and the failure handler itself dies on `UnicodeEncodeError` when printing `✗` to the cp936 console |

What *does* provide real signal:

- `verify.py` — provenance (91 hashes), `py_compile` over 29 modules, README links. **PASS.**
- `qsl_compiler_v2.py --check` — 15/20 programs compile; the 5 `SKIP`s are
  `demo_prod.qs`, `os_kernel_b.qs`, `test_branch.qs`, `test_lsu.qs`,
  `qsl_viz_engine/out/_tmp/shader_vs.qs` (different dialects / unsupported
  syntax). Exit 0, no side effects.
- `qsl_compiler_prod.py --test` — 7/7 of its own programs pass, but it writes
  into the working directory.
- `examples/run_regression.py` — the only green test of the 16 it lists is the
  `qsl_compiler_v2.py --check` call above; the rest need monorepo siblings.

The harness also shows the correct invocation for CI, with the encoding fixed:

```python
env["PYTHONIOENCODING"] = "utf-8"
[sys.executable, "qsl_compiler_v2.py", "--check"], cwd=PROJECT_ROOT
```

## 4. What is genuinely good

- **The v3.4 encoder cleanup is real and documented.** Whitelist tables
  (`_MOP_BY_NAME`, `_SYS_BY_SUB`, `_EWOP_BY_OPCODE`, `_MOP2D_BY_SUB`) replaced
  `subclass & mask` aliasing with explicit `ValueError`s; the comments quantify
  the old fault rates (126/317 RTL-illegal, 65 from `encode_wop`). The byte diff
  in F10 is that fix taking effect.
- **Chain 2 is deterministic and its compile gate is honest**: `SKIP` is
  separated from `FAIL`, so an unsupported dialect does not mask a regression.
- **Chain 3's IR ladder is cleanly factored**: `CompileResult` carries every
  level, `--emit-all` dumps them, `MIROptimizer` is the only stage that changes
  counts.
- **Chain 4's pass registry is a one-line extension surface** and the file is
  honest about the missing RTL.
- **The provenance gate works**: 91 files verified, CRLF-normalised, and it
  caught every destructive command above during this review.

## 5. Verdict

**Partially green research artifact — keep the compiler, distrust the harness.**

| Area | Verdict |
|---|---|
| Chain 2 (canonical) | Solid for its language subset; deterministic; needs an output CLI and a `wnorm` implementation |
| Chain 3 | Works as a self-test; its binary format is a private dialect and must not be wired to the v3.4 RTL |
| Chain 1 | Legacy; broken CLI, silent drops, destructive writes — archive it |
| Chain 4 | Valuable language/optimizer study; not a compiler you can ship to hardware |
| Optimizer | Good CFG pass structure; disconnected from byte emission and its self-test cannot import |
| Regression harness | Not runnable in this repo (absolute paths, missing siblings); `verify.py` + `--check` are the only trustworthy gates |
| Binary tooling | `qis2mem.py` covers one of three containers; nothing decodes current chain-2 output |

Recommended next steps, in order: (1) give chain 2 a `-o` output mode and a
`wnorm` branch, stop masking operands in `encode_top`; (2) make the harness
relocatable by dropping the absolute paths and vendoring the simulator stubs;
(3) regenerate or delete the stale `.qis2` artifacts and record the producer in
`PROVENANCE.json`; (4) extract the ISA v3.4 constants into one module that all
chains import; (5) decide whether chain 3/4 remain research fixtures or are
retired. None of this is possible inside this export — the hash gate forbids
editing those files here.
