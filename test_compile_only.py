"""test_compile_only.py - Test compilation."""
import sys
LOG = r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer\cmp_log.txt'
def log(msg):
    with open(LOG, 'a', encoding='utf-8') as f:
        f.write(msg + '\n')

log("=== START ===")
log("step 1: import")
try:
    sys.path.insert(0, r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer')
    log("importing qsl_compiler_v2...")
    from qsl_compiler_v2 import QSLCompilerV2
    log("imported OK")
except Exception as e:
    log(f"IMPORT ERROR: {e}")
    raise

log("step 2: read source")
try:
    with open(r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer\test_branch.qs', 'r', encoding='utf-8') as f:
        src = f.read()
    log(f"source: {len(src)} chars")
except Exception as e:
    log(f"READ ERROR: {e}")
    raise

log("step 3: compile")
try:
    c = QSLCompilerV2()
    c.compile(src)
    log(f"compiled: {len(c.code)} bytes code")
    log(f"debug items: {len(c.debug)}")
except Exception as e:
    log(f"COMPILE ERROR: {type(e).__name__}: {e}")
    import traceback
    log(traceback.format_exc())
    raise

log("step 4: save")
binary = bytes(c.code)
with open(r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer\test_branch.qis', 'wb') as f:
    f.write(binary)
log(f"saved test_branch.qis, {len(binary)} bytes")

log("=== DONE ===")
