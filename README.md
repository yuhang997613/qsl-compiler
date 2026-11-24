# QSL to QIS Compiler (Python)

Four Python compiler chains that lower the QSL wave-domain language to QIS/QIS2, plus the optimizer, regression harness and runnable demo programs.

> One repository, one subproject. Part of a fine-grained portfolio extracted
> from the WeaveSummer monorepo (source commit `a68ec4a0ce57ee1e455592095faafa563aa9da41`).

## What is in here

| Component | Files | Size |
|---|---:|---:|
| `(root)` | 74 | 507 KiB |
| `qsl_viz_engine` | 17 | 29 KiB |

91 files, 0.5 MiB.

## Quick start

```bash
git clone https://github.com/yuhang997613/qsl-compiler.git
cd qsl-compiler
python verify.py
```

## Verification

`python verify.py` checks every file hash in `PROVENANCE.json`, compiles the
Python sources and resolves README links. CI runs the same check.

## Provenance

Extracted from the WeaveSummer monorepo at commit `a68ec4a0ce57ee1e455592095faafa563aa9da41`. Every file's
source path, source hash and export hash is recorded in `PROVENANCE.json`.

## License

MIT.
