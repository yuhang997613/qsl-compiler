"""test_qsl_minimal.py - minimal QSL compile test"""
import sys, time
sys.path.insert(0, r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer')

t0 = time.time()
print(f"[{time.time()-t0:.2f}s] start", flush=True)

from qsl_compiler_v2 import QSLCompilerV2
print(f"[{time.time()-t0:.2f}s] imported", flush=True)

src = open(r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer\test_branch.qs', encoding='utf-8').read()
print(f"[{time.time()-t0:.2f}s] read {len(src)} chars", flush=True)

c = QSLCompilerV2()
print(f"[{time.time()-t0:.2f}s] compiling...", flush=True)
c.compile(src)
print(f"[{time.time()-t0:.2f}s] done: {len(c.code)} bytes, {len(c.debug)} entries", flush=True)
for d in c.debug:
    print(f"  {d}", flush=True)
print(f"BYTES: {' '.join(f'{b:02x}' for b in bytes(c.code))}", flush=True)
