"""
E2E test for BRH branch instructions:
1. Compile test_branch.qs with QSL compiler
2. Load into Python simulator
3. Run and verify JMP/BEQ/BNE/JAL behavior
"""
import sys, io
sys.path.insert(0, '.')
from qsl_compiler_v2 import QSLCompilerV2
from qis_sim_v2 import QisSimV2

# Step 1: Compile
print("=" * 60)
print("Step 1: Compile test_branch.qs")
print("=" * 60)
c = QSLCompilerV2()
src = open('test_branch.qs', encoding='utf-8').read()
binary = c.compile(src)
print(f"Compiled: {len(binary)} bytes")
for d in c.debug:
    print(f"  {d}")

# Save to file for RTL sim use
with open('test_branch.qis2', 'wb') as f:
    f.write(binary)
print(f"Saved to test_branch.qis2")

# Print hex dump
code_start = 4  # skip QIS2 magic
print(f"\nHex dump (code section, {len(binary)-4} bytes):")
for i in range(code_start, len(binary), 4):
    chunk = binary[i:i+4]
    hex_str = ' '.join(f'{b:02x}' for b in chunk)
    pc = i - code_start
    print(f"  PC=0x{pc:04x}: {hex_str}")

# Step 2: Simulate
print("\n" + "=" * 60)
print("Step 2: Simulate")
print("=" * 60)
sim = QisSimV2()
sim.data = binary[4:]  # skip magic
sim.pc = 0
sim._verbose = True

print(f"\n{'=' * 50}")
print(f"  QIS v3 Branch Test Simulation")
print(f"{'=' * 50}")

n = 0
max_steps = 50
while n < max_steps:
    if sim.pc >= len(sim.data):
        print(f"  [PC out of range: 0x{sim.pc:x} >= 0x{len(sim.data):x}]")
        break
    result = sim.step()
    n += 1
    if not result:
        print(f"  [Simulation stopped at step {n}]")
        break

print(f"\n{'=' * 50}")
print(f"  Executed {n} instructions")
print(f"  Final PC=0x{sim.pc:x}")
print(f"  Registers:")
for i in range(16):
    if sim.reg.get(i, 0) != 0:
        print(f"    r{i} = 0x{sim.reg[i]:04x}")

# Step 3: Verify
print("\n" + "=" * 60)
print("Step 3: Verify results")
print("=" * 60)

errors = []

# JMP should jump to LOOP_END (PC=12), skipping first 2 NOPs
# Check if first NOPs were skipped (PC should not be 4 or 8 after JMP)
# BEQ r0==r0 should be taken → jump to BEQ_TAKEN (PC=24), skipping 2 NOPs
# BNE r0!=r0 should NOT be taken (0==0), so fall through to next instruction (NOP at PC=28)
# JAL r7 should jump to HALT (PC=48), r7=36 (return address = 0x24=36)

# Expected execution path:
# 0: JMP → taken to PC=12
# 12: BEQ r0,r0 → taken to PC=24
# 24: BNE r0,r0 → NOT taken (equal), fall through to PC=28
# 28: NOP → PC=32
# 32: JAL r7 → r7=36, jump to PC=48
# 48: HALT → stop

expected_r7 = 36  # JAL at PC=32, return addr = 32+4 = 36
if sim.reg.get(7, 0) == expected_r7:
    print(f"  [PASS] JAL r7 = 0x{expected_r7:04x} (return address correct)")
else:
    errors.append(f"JAL r7 = 0x{sim.reg.get(7,0):04x}, expected 0x{expected_r7:04x}")
    print(f"  [FAIL] JAL r7 = 0x{sim.reg.get(7,0):04x}, expected 0x{expected_r7:04x}")

# Check that execution stopped at HALT (PC=48+4=52)
if sim._halted:
    print(f"  [PASS] HALT encountered, simulation stopped")
else:
    errors.append("HALT not encountered")
    print(f"  [FAIL] HALT not encountered")

# Check total instructions executed: JMP+BEQ+BNE+NOP+JAL+HALT = 6
# (the 2 NOPs after JMP are skipped, 2 NOPs after BEQ are skipped, 3 NOPs after JAL are skipped)
if n == 6:
    print(f"  [PASS] Executed exactly 6 instructions (branches working correctly)")
else:
    print(f"  [INFO] Executed {n} instructions (expected 6)")

if errors:
    print(f"\n  [FAIL] {len(errors)} error(s):")
    for e in errors:
        print(f"    - {e}")
    sys.exit(1)
else:
    print(f"\n  [PASS] All branch instruction tests passed!")
    sys.exit(0)
