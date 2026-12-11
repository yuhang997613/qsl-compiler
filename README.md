# QSL → QIS Compiler (Python)

[![CI](https://github.com/yuhang997613/qsl-compiler/actions/workflows/ci.yml/badge.svg)](https://github.com/yuhang997613/qsl-compiler/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A Python toolchain that lowers **QSL**, a wave-domain array language, into
**QIS** instruction streams for a PCU-style accelerator. It ships four compiler
chains of different generations and targets, a register/CFG-level optimizer, a
regression harness, a byte-level self-check, and a corpus of runnable demo
programs with their compiled binaries.

> One repository, one subproject — part of the [open research portfolio](https://github.com/yuhang997613/research-portfolio). Extracted from the WeaveSummer monorepo
> (source commit `a68ec4a0ce57ee1e455592095faafa563aa9da41`). 91 files,
> 549,601 bytes are hash-locked by [PROVENANCE.json](PROVENANCE.json).

---

## What it is

QSL programs describe computations over *waves* (`Ψ`) — amplitude/phase
vectors — rather than scalars. One QSL statement becomes one instruction that
loads a wave, transforms it (QWT, WCONV, WATT, WPOOL), stores it, or drives
tunneling control (`ttc`). A QSL program therefore compiles to a very short
binary: 8 instructions / 36 bytes for a five-stage inference pipeline
(`demo_qsl.qs`), 32 instructions / 132 bytes for the full pipeline + layout demo
(`demo_qsl_v3.qs`).

The four chains differ in **language surface**, **IR depth** and, critically,
**binary encoding**. They are not a linear v1→v4 succession; the source headers
say so explicitly and the bytes prove it (see
[the encoding table](docs/ARCHITECTURE.md#4-binary-formats-in-this-repository)).

## Why it exists

- **Bring-up target for a wave-domain ISA.** Each chain is paired with a
  hardware consumer (RTL core, simulator, loader). Compiling real programs to
  real byte streams is how the ISA and the RTL were co-developed.
- **A language ladder, kept side by side.** Chain 2 is C-like; chain 3 is a
  multi-level-IR pipeline with its own optimizer; chain 4 is Rust-like (generics,
  traits, ADTs, ownership) and adds ML-guided optimization and PGO. Keeping every
  generation compilable beats documenting the history.
- **A conformance corpus.** `coverage_all.qs` intentionally touches the opcode
  space; the `demo_*.qis2` / `test_*.qis2` files are checked-in golden binaries.

## Features

| Area | What is implemented | Where |
|---|---|---|
| Lexing / parsing | Hand-written lexer + recursive-descent parser, C-like QSL v2 surface (types, `if`/`loop`/`branch`, `def`, `const`, `include`, pipes `\|>`, 2-D waves, `layout`, `assert`) | `qsl_compiler_v2.py` |
| Semantics | Symbol table with wave dims, const table, function table, `ErrorCollector` diagnostics | `qsl_compiler_v2.py` |
| Encoding | ISA v3.4 opcode table, 4-byte fixed-width emit for QOP/WOP/MOP/TOP/SYS, 8-byte EWOP, strict whitelists that raise instead of aliasing | `qsl_compiler_v2.py` |
| Multi-level IR | HIR → MIR (constant folding, DCE) → LIR (+ PCU scheduler) → emitter, with `--emit-all` dumping | `qsl_compiler_prod.py` |
| Advanced language | Generics, traits, ADTs, borrow checker, comptime, macros, `spawn`/`sync`, FFI, match, HIR/MIR/LIR, O1–O4 pass pipeline, AI heuristic optimizer, auto-vectorizer, PGO | `qsl_compiler_v3.py` |
| Optimization | 6 passes over a CFG built from disassembly: constant folding, CSE, DCE, loop analysis, scheduling, fusion; text report | `qsl_optimizer.py` |
| Binary tooling | QIS2 → hex word list converter (`qis2mem.py`), ad-hoc byte decoder (`debug_binary.py`) | root |
| Visualization | QSL / QIS2 / HLSL → circuit spec + HTML viewer | `qsl_viz_engine/` |
| Self-check | Hash gate over 91 files, `py_compile` over every `.py`, README link resolution | `verify.py` |

## Compiler chains

Four chains, five binary shapes. "Consumer" is the downstream component the
encoding targets — several live in the monorepo and are referenced, not bundled.

| # | Entry point | Language surface | IR | Output | Consumer | Status here |
|---|---|---|---|---|---|---|
| 1 | `qsl_compiler.py` | line-oriented subset: `load`, `qwt`, `wconv`, `attn`, `wpool`, `wmix`, `store`, `ttc`, `export` | none (direct emit) | `QIS1` + variable-length ops, `.qis` | `scripts/qis_sim.py` → `cricket_v2.v` (not bundled) | runs; argv ignored; silently drops unknown lines |
| 2 | `qsl_compiler_v2.py` | QSL v2: types, control flow, functions, pipes, 2-D waves, includes, assertions | token → AST → symbol/semantic → emit | `QIS2` + 4-byte words (no header), `.qis2` | `qis_top.v` / `qis_pipeline.v` (ISA v3.4 SSOT), `qis_sim_v2.py` | **canonical**; `--check` 15/20 PASS repo-wide |
| 3 | `qsl_compiler_prod.py` | QSL subset with `fn`/`let`/`loop`/`barrier`/`spawn` | HIR → MIR → LIR → emit | `QIS2` framed: version `0x0200` + count + words + NOP + checksum | self-test suite only; word layout is **not** ISA v3.4 | runs; self-test 7/7 PASS; writes files by default |
| 4 | `qsl_compiler_v3.py` | QSL v3/v4/v5: generics, traits, ADTs, ownership, comptime, macros, concurrency, FFI | AST → typed AST → HIR → O1–O4 → MIR/LIR | `QIS4` (v5 path prints `QIS5`), own opcode bases, 4–129 B | none — header states no RTL can execute `QIS4` | demo banner only; no CLI; exit 1 on a cp936 console |

Full detail — pass structure, per-stage descriptions, error model, extension
points — is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Where to put a new
pass, demo or binary is in [docs/LAYOUT.md](docs/LAYOUT.md).

## Implementation map

| File | Size | Role |
|---|---:|---|
| `qsl_compiler_v3.py` | 174 KB | Chain 4. Types/traits/ADT/borrow, multi-level IR, O1–O4 pass pipeline (9 passes at O4), AI advisor, auto-vectorizer, PGO, language-comparison report. Largest and least integrated module. |
| `qsl_compiler_v2.py` | 84 KB | Chain 2. Lexer, parser, AST, semantic analyser, ISA v3.4 encoders, legacy `encode_qop` shim. The de-facto front end. |
| `qsl_compiler_prod.py` | 46 KB | Chain 3. Span-carrying lexer, HIR/MIR/LIR, optimizer, PCU scheduler, framed emitter, 7 built-in test programs. |
| `qsl_optimizer.py` | 26 KB | CFG + IR over disassembled instructions; 6 passes; `OptimizationReport`. Not wired into byte emission. |
| `qsl_compiler.py` | 11 KB | Chain 1. String-matching line compiler + NumPy Ψ reference kernels (`psi_load/qwt/wconv/watt/wpool/wmix`). |
| `shared_constants.py` | 4.4 KB | Physical constants (CODATA 2018). Imported by nothing in this repo. |
| `shared_mixins.py` | 2.9 KB | Report mixins; imports `physical_detail_engine`, absent here. Imported by nothing in this repo. |
| `debug_binary.py` | 2.8 KB | One-off byte decoder for `demo_qsl_v3.qis2`; uses the pre-v3.4 family/subclass bit layout. |
| `qis2mem.py` | 868 B | QIS2 → `%08x` word list, for feeding RTL testbenches. |
| `build_rv32i_surface.py` | 0 B | Empty placeholder. |
| `verify.py` | 4.1 KB | Repo self-check (hash gate, compile gate, README links). |
| `qsl_viz_engine/` | 17 files | Engine that turns QSL/QIS2/HLSL into `circuit.spec.txt` + `viewer.html`; committed sample outputs. |
| `examples/` | 3 files | `run_regression.py` (24 KB harness), `smoke_test_qsl.py`, `run_e2e_v3.py`. Need monorepo siblings. |
| `test_*.py` (10) | — | Root-level micro-tests. All hardcode `<workspace>`. |
| `*.qs` (20) / `*.qis2` (23) / `*.qis` (6) | — | Source corpus and golden binaries (tree totals; 19 `.qs` and 21 `.qis2` sit in the root). |

## Quick start

No third-party dependency for the core (chain 1 imports NumPy only for its
reference kernels). Python 3.13 was used for every result below.

```bash
# 1. Repository self-check: hashes, syntax, README links
python verify.py
```

```
ok   provenance
ok   python-compile
ok   readme-links
PASS
```

```bash
# 2. Compile-gate the canonical chain on known-good programs (writes nothing)
python qsl_compiler_v2.py --check coverage_all.qs demo_qsl_v3.qs
```

```
  coverage_all.qs: PASS (168 bytes)
  demo_qsl_v3.qs: PASS (132 bytes)
QSL check: 2/2 PASS (0 SKIP)
```

```bat
REM 3. Production chain, explicit output path (writes nothing into the repo)
python qsl_compiler_prod.py demo_prod.qs -o %TEMP%\x.qis2
```

```
  Source:  18 lines
  Tokens:  64 tokens
  HIR:     19 instructions
  MIR:     6 instructions (optimized)
  LIR:     6 instructions (PCU-ready)
  Binary:  42 bytes
  Time:    64.57 ms
```

`make verify` and `make check` wrap steps 1–2; `make ci` runs both. (These
targets were exercised with `mingw32-make` on Windows; `make` itself was not
installed in the review environment.)

> **Run chain 1 and chain 3 in a scratch copy.** `python qsl_compiler.py <f>.qs`
> ignores its argument, compiles every `*.qs` in the current directory, and
> rewrites `<stem>.qis` in place — in the repo that overwrites three
> hash-locked artifacts. `qsl_compiler_prod.py --test` rewrites seven tracked
> `test_*.qis2` files and `--demo` rewrites `demo_prod.qs`. Copy the tree to
> `%TEMP%` and run there. See
> [docs/REVIEW.md](docs/REVIEW.md#destructive-by-default).

## Example: `demo_qsl.qs` → QIS2, byte by byte

Input ([demo_qsl.qs](demo_qsl.qs), 20 lines, five-stage inference pipeline):

```qsl
wave Ψ_eeg = load(eeg_adc, 96)
Ψ_qwt  = qwt(Ψ_eeg, 3)
Ψ_conv = wconv(Ψ_qwt, 5)
Ψ_attn = attn(Ψ_conv, 8)
Ψ_pool = wpool(Ψ_attn, 2)
Ψ_mix  = wnorm(Ψ_pool, Ψ_qwt)
store(Ψ_mix, 0x8000)
ttc(1, 42)
store(Ψ_mix, 0x8000)
export
```

Compile:

```
$ python qsl_compiler_v2.py --check demo_qsl.qs
  demo_qsl.qs: PASS (36 bytes)
```

The 36 bytes are `QIS2` magic plus eight 4-byte words, opcode in byte 0. Bytes
are listed exactly as they appear in the file, one instruction per row:

| # | Bytes | Opcode | Meaning (from the compiler debug trace) |
|---:|---|---|---|
| — | `51 49 53 32` | — | magic `QIS2` |
| 0 | `01 00 60 00` | `0x01` QLOAD | `LOAD Ψ_eeg[96]` — dim `0x60` = 96 in byte 2 |
| 1 | `08 00 0c 03` | `0x08` QWT | `QWT Ψ_eeg→Ψ_qwt lv=3` — out-dim 12, level 3 |
| 2 | `10 05 00 00` | `0x10` WCONV | `WCONV k=5` |
| 3 | `14 08 00 00` | `0x14` WATT | `WATT hd=8` (attention head dim) |
| 4 | `18 02 00 00` | `0x18` WPOOL | `WPOOL ps=2` |
| 5 | `34 00 00 40` | `0x34` TMR | `STORE` — destination dim 64 in byte 3 |
| 6 | `30 0a 00 00` | `0x30` TTC | `TTC dir=1`, qubit field `0x0a` |
| 7 | `34 00 00 40` | `0x34` TMR | second `STORE` |

Two behaviours are visible right here, both documented in the review:
`wnorm` produces **no instruction** (only `[WARN] unknown call: wnorm`), and
`store(Ψ_mix, 0x8000)` encodes **only the low 8 address bits** — `0x8000 & 0xFF
= 0x00`, which is why byte 1 of word 5 is zero while the debug line still prints
`@0x8000`.

## Applications

- **Wave-domain inference pipelines.** The corpus is real workload shapes, not
  toys: EEG sensor pipeline (`demo_qsl.qs`), MoE routing (`weave_llm.qs`),
  GRU cell (`wavelm_gru.qs`), FFT/random/math libraries (`fft.qs`, `random.qs`,
  `math.qs`), kernel workloads (`os_kernel_b.qs`, `test_lsu.qs`).
- **ISA bring-up and conformance.** `coverage_all.qs` plus the golden `.qis2`
  binaries give an RTL simulator something concrete to execute; `qis2mem.py`
  converts to the `%08x` word list that Verilog testbenches read.
- **Compiler-course material.** Four front ends of increasing sophistication
  over one instruction family — line-matcher, recursive descent, multi-level IR,
  and an ML-guided pass pipeline — in one directory.
- **Circuit visualization.** `qsl_viz_engine/` renders a QSL/QIS2/HLSL source
  into `circuit.spec.txt` and a self-contained `viewer.html` (needs the
  monorepo toolchain; see limitations).
- **Portfolio subproject.** A self-contained, hash-verifiable export of the
  compiler layer of WeaveSummer.

## Tests and CI

| Check | Command | Result in this checkout |
|---|---|---|
| Hash + syntax + links | `python verify.py` | PASS (3/3 checks, exit 0) |
| Canonical chain compile gate | `python qsl_compiler_v2.py --check coverage_all.qs demo_qsl_v3.qs` | 2/2 PASS, exit 0 |
| Whole corpus | `python qsl_compiler_v2.py --check` (no args → `**/*.qs`) | 15/20 PASS, 5 SKIP, exit 0 |
| Production chain self-test | `python qsl_compiler_prod.py --test` | PASS=7 FAIL=0, exit 0 (rewrites tracked files) |
| Chain 4 demo | `python qsl_compiler_v3.py` | exit 1 (`UnicodeEncodeError` on a cp936 console) |
| Root micro-tests (10 files) | `python test_qsl_*.py` etc. | 0/10 pass here — see [docs/REVIEW.md](docs/REVIEW.md#3-the-test-harness) |
| Examples | `python examples/run_regression.py` etc. | need absent monorepo modules; exit 1 |

CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs two gates plus a
working-tree guard — `python verify.py`, the compile gate on two known-good
programs, then `git diff --exit-code` — all verified, side-effect-free, on
Python 3.13.

## Limitations

1. **Four chains, three encoders, no shared ISA module.** Constants are
   duplicated between `qsl_compiler_v2.py` (ISA v3.4: `NOP=0xF1`, `HLT=0xFF`)
   and `qsl_compiler_prod.py` (`NOP=0xF4`, `HLT=0xF8`), and chain 4 invents its
   own bases. Only chain 2 matches the v3.4 reference the comments cite.
2. **Chain 4 is a dead end by its own admission.** Its header states that no
   RTL core can execute `QIS4` output. It is a language/optimization study, not
   a deliverable binary path.
3. **Checked-in binaries are stale.** The 10 artifacts chain 2 can reproduce
   have the right size but differ in 98 of 154 instruction words — they were
   emitted before the v3.4 opcode correction.
4. **`qis2mem.py` reads one of the three on-disk shapes.** It succeeds on 9 of
   the 21 `*.qis2` files and fails on 12 — including every current chain-2
   output and chain 3's own output.
5. **The harness is machine-bound.** All 10 root tests hardcode
   `<workspace>` and read sources from there; `examples/`
   need `qis_sim_v2`, `weave_summer_os`, `circuits`, `qslc.exe` or RTL files
   that are not bundled.
6. **Windows console encoding.** Scripts that print `✗`, `░` or `█` abort with
   `UnicodeEncodeError` under the default cp936 code page. `PYTHONIOENCODING=utf-8`
   works around it.
7. **`shared_constants.py`, `shared_mixins.py`, `build_rv32i_surface.py`
   (empty) and `debug_binary.py`** are inert in this repository.
8. **Provenance is frozen.** `verify.py` fails if any hash-locked file changes,
   so defects are documented rather than fixed here.

## Provenance

Every artifact's source path, source hash and export hash is recorded in
[PROVENANCE.json](PROVENANCE.json). `verify.py` re-hashes each file (normalising
CRLF) and fails on drift. Text files are stored byte-exactly (`* -text` in
`.gitattributes`). License: MIT — see [LICENSE](LICENSE).
