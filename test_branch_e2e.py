"""test_branch_e2e.py - Python E2E test for BRH instructions."""
import sys
import os
sys.path.insert(0, r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer')

# Compile .qs to .qis
from qsl_compiler_v2 import QSLCompilerV2
src = open(r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer\test_branch.qs', 'r', encoding='utf-8').read()
c = QSLCompilerV2()
c.compile(src)
binary = bytes(c.code)
with open(r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer\test_branch.qis', 'wb') as f:
    f.write(binary)

# Show debug
print("=== Compiled Instructions ===")
for d in c.debug[:20]:
    print(f"  {d}")

print(f"\n[OK] Compiled to test_branch.qis, size={os.path.getsize(r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer\test_branch.qis')} bytes")

# Simulate
from qis_sim_v2 import QisSimV2
sim = QisSimV2()
ver = sim.load_qis(r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer\test_branch.qis')

# Run all instructions
print("\n=== E2E Simulation ===")
for i in range(20):
    if not sim.step(debug=False):
        break

# Verify final state
print(f"\n=== Final State ===")
print(f"PC = {sim.pc}")
print(f"R7 = {sim.reg.get(7, 'N/A')} (JAL ret addr)")
print(f"Total cycles = {sim._total_cycles}")
print(f"Pass count = {sim.pass_cnt}, Fail count = {sim.fail_cnt}")

# Check
assert sim.reg.get(7) is not None, "R7 not set"
expected_r7 = 6  # JAL at PC=5, return addr = 5+1=6 (after NOPs are skipped)
print(f"\nR7 = {sim.reg[7]} (expected {expected_r7})")
print(f"PASS" if sim.reg[7] == expected_r7 else f"FAIL")
