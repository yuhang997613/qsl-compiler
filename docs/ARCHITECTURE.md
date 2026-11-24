# Architecture — QSL to QIS Compiler

This document describes how QSL source becomes a QIS binary stream in each of
the four chains, what the intermediate representations look like, how errors
travel, and where to attach new work. Everything stated here was read from the
sources or produced by the commands quoted in [REVIEW.md](REVIEW.md).

---

## 1. Shape of the system

```
                         QSL source (.qs)
                                │
      ┌─────────────────────────┼──────────────────────────┬───────────────────────┐
      │                         │                          │                       │
  chain 1                   chain 2                    chain 3                chain 4
qsl_compiler.py         qsl_compiler_v2.py        qsl_compiler_prod.py     qsl_compiler_v3.py
 line matcher            lexer → parser            lexer → parser           regex lexer → parser
 + direct emit           → semantic → emit         → HIR → MIR → LIR        → types → borrow
      │                         │                  → scheduler → emit       → HIR → O1..O4
      │                         │                          │                → MIR/LIR → emit
      ▼                         ▼                          ▼                       ▼
 QIS1 var-len            QIS2 + 4B words           QIS2 framed + checksum    QIS4 (own opcodes)
 .qis                    .qis2                     .qis2                     (never written)
      │                         │                          │                       │
 qis_sim.py →            qis_top.v /               self-test only            (no consumer)
 cricket_v2.v            qis_pipeline.v            (monorepo loader)
 (not bundled)           (ISA v3.4 SSOT)
```

Two orthogonal layers run through the whole repository:

- **The Ψ reference layer** (`psi_*` in chain 1): NumPy implementations of the
  wave operations used to check what the hardware *should* compute. It emits no
  bytes (except the header from `encode_qop` in the legacy chain).
- **The optimizer layer** (`qsl_optimizer.py`): a CFG/IR pass pipeline that
  consumes *disassembled* instructions, so it sits beside the compiler rather
  than inside it.

## 2. Chain-by-chain pipeline

### 2.1 Chain 1 — `qsl_compiler.py` (QIS1, line matcher)

No lexer, no AST. `QSLCompiler.compile()` splits the source on newlines,
strips and skips blanks/`//`, then hands each line to `_compile_line()`, which
is a chain of substring tests:

```
'= load('   → QLOAD header + >H dim, records symbol dim
'= qwt('    → QWT   header + >BB out_dim,level
'= wconv('  → WOP subclass 0, symbol dim - k + 1
'= attn('   → WOP subclass 1
'= wpool('  → WOP subclass 2, dim // pool
'= wmix('   → WOP subclass 3 + >H dim
'store('    → TOP subclass 1 (TMR) + >H dim
'ttc('      → TOP subclass 0 (TTC)
'export'    → debug note only
```

There is no `else` branch: an unhandled statement is silently skipped. Errors
are re-raised with `file:line` context prefixed.

Output: `QIS1` magic followed by variable-length op bytes. Encoders are
`encode_qop` (1 byte), `encode_wop` (2 bytes + data), `encode_mop` (3 bytes),
`encode_top` (1–3 bytes), `encode_sys`.

### 2.2 Chain 2 — `qsl_compiler_v2.py` (QIS2, ISA v3.4) — canonical

```
source
  → Lexer.tokenize()                  Token(kind, value, line, col)
  → Parser.parse_program()            Program(list[Stmt])
  → QSLCompilerV2._pass1_collect()    functions{}, constants{}
  → SemanticAnalyzer.check_program()  ErrorCollector
  → _pass2_codegen()                  self.code (bytes), self.symbols{}
      _gen_stmt dispatch → _gen_var_decl / _gen_assign / _gen_call / _gen_if
                          / _gen_loop / _gen_branch / _gen_func_def / _gen_layout
  → _apply_patches()                  back-patch labels / branch targets
  → bytes
```

Statement classes in the AST: `VarDecl`, `ConstDecl`, `AssignStmt`,
`FuncCallStmt`, `IfStmt`, `LoopStmt`, `BranchStmt`, `ReturnStmt`, `BreakStmt`,
`ContinueStmt`, `ExportStmt`, `IncludeStmt`, `FuncDef`, `LayoutDecl`,
`AssertStmt`, `VerifyStmt`. Expressions: `NumberExpr`, `StringExpr`,
`IdentExpr`, `BinaryExpr`, `UnaryExpr`, `CallExpr`, `PipelineExpr`.

The semantic pass builds a symbol table of dicts
`{type, dim, addr, rows, cols}`. Unknown calls do **not** fail compilation;
`_gen_call` appends `[WARN] unknown call: <name>` to the debug log and returns
(the source of the missing `wnorm` instruction described in the README).

Encoding (ISA v3.4): every family goes through `encode_op(op, data)`, which
emits exactly 4 bytes — `b0 = opcode`, `b1..b3 = operands`, zero-padded. Per
family:

| Family | Emitter | Layout |
|---|---|---|
| QOP | `encode_qop` (deprecated) / `encode_op(OP_Q*)` | `b0=0x0_`, operands follow |
| WOP | `encode_wop(subclass, head, tail, param)` | `b0=0x10\|sub<<2`, `b1=tail<<4\|param`, `b2=head` |
| MOP | `encode_mop(name, src, dst, extra)` | `b0=opcode` from `_MOP_BY_NAME`, `src[5:0]`, `dst` 6-bit, `extra` 12-bit |
| MOPX/2-D | `encode_mop_2d(subclass, rows, cols, kps)` | WOPX family `0xCx` |
| EWOP | `encode_ewop(opcode, src_a, dst, src_b, dim)` | 8 bytes, `b4` echoes the sub-opcode |
| TOP | `encode_top(subclass, addr_or_qubit, data)` | `0x30` TTC / `0x34` TMR / `0x38` TQC |
| SYS | `encode_sys(subclass, ...)` | whitelist `_SYS_BY_SUB` → `0xF0/0xF1/0xF2/0xF3/0xF5/0xF6/0xFF` |

The whitelists are deliberate. The module header records that the pre-v3.4
scheme pushed operands into the opcode byte, producing 126 RTL-illegal
instructions out of 317, 65 of them from `encode_wop` alone. Every encoder now
validates its subclass against a table and raises `ValueError` rather than
masking (`& 3`) into a valid-but-wrong neighbour.

Legacy compatibility: `encode_qop` survives only for `dawn.py` /
`qis_sim_v2.py` imports and raises `DeprecationWarning`; its output is
documented as illegal on v3.4 RTL.

### 2.3 Chain 3 — `qsl_compiler_prod.py` (framed QIS2)

```
source
  → Lexer (SpannedToken: line/col)     TokenType.KEYWORDS
  → Parser                             Program(FnDef*, statements)
  → HIRBuilder                         HIRInst  (high-level, virtual results)
  → MIROptimizer.optimize()            constant folding + dead-code elimination
  → MIRBuilder.lower()                 MIRInst  (dest/src1/src2/imm, labels)
  → LIRBuilder.lower() + LIRPCUScheduler
  → QISEmitter.emit()                  framed bytes
```

`CompileResult` carries every level (`tokens`, `ast`, `hir`, `mir`, `lir`,
`binary`, `binary_size`, timings) and offers `print_diagnostics()` and
`dump_ir('hir'|'mir'|'lir'|'all')`.

The emitter writes:

```
"QIS2" | <H 0x0200 (version 2.0) | <I n_insts | n × 4B words | 4B SYS_NOP | <I checksum
```

with each word `[5:0] opcode, [9:6] rd, [13:10] rs1, [17:14] rs2, [31:18] imm`.
That is a **register-machine layout**, unrelated to chain 2's opcode-first
4-byte words; its `QISOp` enum also disagrees with ISA v3.4 on SYS opcodes
(`NOP=0xF4`, `HLT=0xF8`).

`--test` runs seven embedded programs (`TEST_PROGRAMS`) through the full
pipeline; `--demo` writes `DEMO_QSL` to `demo_prod.qs` and compiles it.

### 2.4 Chain 4 — `qsl_compiler_v3.py` (QIS4/QIS5, research)

```
source
  → regex Lexer                       (type, value, line, col)
  → QSLParser.parse()                 Program(FnDef|StructDef|EnumDef|TraitDef|ImplDef…)
  → QSLTypeChecker.check_program()    generics instantiation, inference
  → QSLBorrowChecker.check_program()  ownership / lifetimes
  → HIRBuilder.build_program()        IRFunction(blocks of IRInstruction)
  → OptimizationPipeline(level).optimize()
  → MIR / LIR lowering
  → _codegen()                        QIS4
```

The AST surface is large (`FnDef`, `StructDef`, `EnumDef`, `TraitDef`,
`ImplDef`, `LetStmt`, `MatchStmt`/`MatchArm`/`Pattern`, `SpawnExpr`,
`SyncExpr`, `ComptimeStmt`, `MacroDef`, `BarrierStmt`, `ExternFnDef`,
`RefExpr`, `DerefExpr`, `RangeExpr`, …), as is the type system (`TypeKind`,
`Type`, `Trait`, `ADTEnum`, `ADTStruct`, `Variant`, `Lifetime`).

Codegen uses its own opcode space (`QOP_BASE=0x00`, `WOP_BASE=0x40`,
`MOP_BASE=0x80`, `TOP_BASE=0xC0`, `SYS_BASE=0xE0`) with 4–129 B instructions.
The file header states that this differs from ISA v3.4 (`0x4x=POP`, `0x8x=GWIDE`,
`0xCx=WOPX`, `0xEx=MOPX`) and that **no RTL core executes QIS4**.

## 3. IRs and pass structure

### 3.1 Chain 2 — no explicit IR objects

Chain 2 compiles in two walks over the AST. "IR" is the `Program` AST plus the
`symbols`/`constants`/`functions` tables; codegen appends to a byte buffer as it
walks. Patches (`_apply_patches`) fix up branch offsets afterwards. This keeps
the chain small and is why it is the most testable path in the repo.

### 3.2 Chain 3 — HIR/MIR/LIR with labeled targets

`HIRInst` holds a result name and args; `MIRBuilder` assigns virtual registers
(`%n`) or stack slots and materialises labels; `LIRBuilder` maps to physical
`r0..r15` through a simple allocator and runs `LIRPCUScheduler` for PCU issue
slots. `MIROptimizer` is the only optimization stage that can change
instruction count.

### 3.3 Chain 4 — the O1–O4 ladder

`OptimizationPipeline.PASS_CLASSES` is the single source of truth for the
ladder:

| Level | Passes |
|---|---|
| 1 | `ConstantFoldingPass`, `DeadCodeEliminationPass` |
| 2 | + `InlinePass` |
| 3 | + `LoopUnrollPass`, `WaveVectorizationPass`, `PCUInstructionScheduler` |
| 4 | + `AIAssistedOptimizer`, `AutoVectorizationPass`, `PGOOptimizer` |

Each pass subclasses `OptimizationPass` and implements `run(func) -> func`;
`optimize()` records `before - after` instruction counts per pass in
`self.stats`, which `main()` prints as the O4 pipeline report.

The v5 experiments live in the same file: `CodeFeature`/`CodeFeatureVector`
(6-D feature vector), `WeightedFeatureScorer`, `HotPathPredictor`,
`PCUAllocationAdvisor`, `AIAssistedOptimizer` (strategy scores + confidence),
`DependenceAnalyzer`, `VectorWidthInferrer`, `AutoVectorizationPass`,
`ProfileInstrumenter`, `ProfileEvaluator`, `PGOOptimizer`.

### 3.4 Standalone optimizer — CFG passes

`qsl_optimizer.py` is independent of all four chains. `IRBuilder.build_from_disasm()`
turns decoded instructions into `BasicBlock`s of `IRInst` (opcode, operands,
virtual dest) inside a `CFG`; `OptimizationPipeline(level)` then composes:

| Level | Passes |
|---|---|
| 0 | `ConstantFoldingPass` |
| 1 | + `CommonSubexpressionEliminationPass`, `DeadCodeEliminationPass` |
| 2 | + `LoopAnalysisPass`, `InstructionSchedulerPass` |

`InstructionFusionPass` and `OptimizationReport` exist but are not in the
default ladder. The pipeline is not called by any compiler; `qsl_compiler_v2.compile_optimized()`
returns the *unoptimized* bytes plus a log line saying the byte-level link is
not wired.

## 4. Binary formats in this repository

Five shapes coexist. They are identified by the magic and by the four bytes that
follow it.

| Dialect | Magic | Framing | Produced by | Decodable here by |
|---|---|---|---|---|
| D1 | `QIS1` | variable-length ops, no count | chain 1 (`qsl_compiler.py`) | nothing |
| D2 | `QIS2` | **no header**: magic then 4-byte words | chain 2 (`qsl_compiler_v2.py`) | nothing (`qis2mem` misreads it) |
| D3 | `QIS2` | `<H version>` + `<I count>` + words + NOP + `<I checksum>`; version `0x0200` | chain 3, and monorepo `qslc` artifacts that carry a symbol table | `qis2mem.py` when a terminator word is present |
| D4 | `QIS2` | 18-byte header (version `0x0300`, count at offset 6, 8 reserved) + words + HLT word + symbol table | monorepo assembler/loader (`test_*.qis2`, `x.qis2`) | `qis2mem.py` |
| D5 | `QIS4` / `QIS5` | own opcode bases, 4–129 B | chain 4 (in memory only) | nothing |

Measured distribution over the 21 `*.qis2` files in the root: 10 are D2
(`coverage_all`, `demo_*`, `w2w_program`, `wavelm_gru`, `weave_*`), 3 are D3
(`demo_prod`, `os_kernel_b`, `vertex_VSMain`), 8 are D4 (seven `test_*.qis2`
plus `x.qis2`). `qis2mem.py` succeeds on 9 of them — the seven D4 `test_*.qis2`,
`x.qis2`, and `vertex_VSMain` (whose framed D3 carries a terminator word) — and
fails on the other 12.

Instruction encodings differ as much as the containers:

| Chain | Word width | Field order (byte 0 first) |
|---|---|---|
| 1 | variable | family/subclass/quant nibbles |
| 2 | 4 B fixed | `op, b1, b2, b3` — opcode high nibble = family per ISA v3.4 |
| 3 | 4 B fixed | `[5:0] op, [9:6] rd, [13:10] rs1, [17:14] rs2, [31:18] imm` |
| 4 | 4–129 B | `QOP/WOP/MOP/TOP/SYS` bases `0x00/0x40/0x80/0xC0/0xE0` |

## 5. Error model

| Chain | Mechanism | Failure surfaces as |
|---|---|---|
| 1 | `try/except` per line re-raises the same exception type with `file:line: msg -> source line` | exception aborts the file; the CLI prints `[FAIL]` and continues with the next file |
| 2 | `CompilerError(kind, msg, filename, line, col)` + `ErrorCollector{errors, warnings, ok}`; parser raises `SyntaxError` for no-progress | `--check` prints `FAIL (TypeName: msg)` and exits 1; non-QSL dialects are caught as `SyntaxError` and reported `SKIP` (does not fail the run) |
| 3 | `ParseError` from the parser, collected into `CompileResult.errors` + `success` flag | `print_diagnostics()` prints `ERROR: …`; `--test` counts PASS/FAIL |
| 4 | parser/type/borrow checkers print `[Parse Error]` / diagnostic lines; `main()` has no error path | process exits non-zero only via an uncaught exception |
| optimizer | `try/except` around the self-test import | prints `WARNING` and continues with an empty decode list |

Chain 2 is the only chain with a real diagnostics object. Chain 4 has no
non-zero exit for a bad program — it prints and keeps going.

## 6. File map

```
qsl_compiler.py            chain 1 entry + Ψ reference kernels
qsl_compiler_v2.py         chain 2: lexer, parser, AST, semantics, ISA v3.4 encoders
qsl_compiler_prod.py       chain 3: HIR/MIR/LIR, optimizer, emitter, self-test corpus
qsl_compiler_v3.py         chain 4: types, traits, ADTs, borrow, O1-O4, AI/PGO
qsl_optimizer.py           CFG + 6 passes + report (standalone)
qis2mem.py                 binary → "%08x" word list for RTL testbenches
debug_binary.py            ad-hoc byte decoder (pre-v3.4 layout)
shared_constants.py        physical constants (unused here)
shared_mixins.py           report mixins (unused here; imports absent engine)
build_rv32i_surface.py     empty placeholder
demo_swarm.py              papercrane demo; imports absent package
verify.py                  hash + compile + link gate (CI)
test_*.py                  micro-tests; hardcoded monorepo paths
examples/                  regression harness, smoke test, Verilog E2E (need monorepo)
qsl_viz_engine/            circuit-spec/HTML renderer + committed sample outputs
*.qs                       source corpus (19 in root)
*.qis2 / *.qis             golden binaries (21 / 6 in root)
*.json                     benchmark, eval and regression reports
```

## 7. Extension points

- **New instruction (canonical path).** Add the opcode to the `OP_*` block in
  `qsl_compiler_v2.py`, add an encoder branch (or reuse `encode_wop`/
  `encode_mop`/`encode_mop_2d`), and handle the call in `_gen_call`. Keep the
  whitelist-and-raise style: never mask an operand into a neighbouring opcode.
  Add a case to `coverage_all.qs` so `--check` exercises it.
- **New statement form.** Add a `Stmt` subclass, a parse rule in
  `Parser.parse_statement`, and a `_gen_stmt` branch; the `isinstance` chain in
  `_gen_stmt` is the dispatch table.
- **New optimization pass (chain 4).** Subclass `OptimizationPass` with
  `name` + `run(func)`; append to the desired level in
  `OptimizationPipeline.PASS_CLASSES`. Deferred (v5) passes are named as strings
  and resolved through `globals()` — add the class to the module namespace.
- **New optimization pass (standalone optimizer).** Subclass
  `OptimizationPass` with `name` + `run(cfg)` returning `(cfg, eliminated)`;
  append in `OptimizationPipeline._setup_passes`.
- **New chain-3 IR stage.** `MIRBuilder.lower` → `LIRBuilder.lower` is a plain
  sequence; insert a stage between them and extend `CompileResult` so
  `--emit-all` can dump it.
- **New demo program.** Put `name.qs` in the root (the corpus lives there, not
  in `examples/`), compile with `python qsl_compiler_v2.py --check name.qs`, and
  add it to the `make check` target. See [LAYOUT.md](LAYOUT.md).
- **New binary consumer.** `qis2mem.py` shows the minimal pattern: read the
  header, convert to words, print one word per line. Prefer teaching it the D2
  layout rather than adding a sixth dialect.
