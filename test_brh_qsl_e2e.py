"""test_brh_qsl_e2e.py - 完整 QSL→Python E2E 测试"""
import sys, os
sys.path.insert(0, r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer')

print("=" * 60)
print("  QIS v3.0 BRH QSL E2E Test")
print("=" * 60)

# 1. 编译
print("\n[1/4] 编译 test_branch.qs...")
from qsl_compiler_v2 import QSLCompilerV2
src = open(r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer\test_branch.qs', encoding='utf-8').read()
c = QSLCompilerV2()
c.compile(src)
binary = bytes(c.code)
print(f"  编译成功: {len(binary)} bytes, {len(c.debug)} instructions")
for i, d in enumerate(c.debug):
    print(f"    [{i:2d}] {d}")

# 显示编译后字节
print(f"  二进制: {' '.join(f'{b:02x}' for b in binary)}")
with open(r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer\test_branch_qsl.qis', 'wb') as f:
    f.write(binary)

# 2. 加载并执行
print("\n[2/4] 加载 test_branch_qsl.qis 到 Python 模拟器...")
from qis_sim_v2 import QisSimV2
sim = QisSimV2()
ver = sim.load_qis(r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer\test_branch_qsl.qis')
print(f"  加载: QISv{ver}, {len(sim.data)} bytes")

print("\n[3/4] 执行...")
sim._verbose = False
step_count = 0
while sim.step(debug=False):
    step_count += 1
    if step_count > 30:
        break
print(f"  步数: {step_count}")

print("\n[4/4] 验证结果...")
print(f"  PC = 0x{sim.pc:04x}")
print(f"  R0 = 0x{sim.reg.get(0, 0):08x}")
print(f"  R7 = 0x{sim.reg.get(7, 0):08x}")

print("\n  --- 指令追踪 ---")
for t in sim._inst_trace:
    print(f"    PC=0x{t['pc']:04x} family={t['family']:x} {t['name']} cycle={t['cycle']}")

# 期望 (test_branch.qs):
# 0: jmp LOOP_END  → 跳到 LOOP_END 标签
# 1: nop
# 2: nop
# 3: LOOP_END: beq r0, r0, BEQ_TAKEN
# 4: nop
# 5: nop
# 6: BEQ_TAKEN: bne r0, r0, BNE_TAKEN (不跳)
# 7: nop
# 8: BNE_TAKEN: jal r7, HALT
# 9-11: nop
# 12: HALT: halt
# 跳转 (按指令计): jmp +3 (跳过 3 指令到 LOOP_END)
#   jmp at PC 0, next PC 1, target = 1+3=4... 但 LOOP_END 是指令 3?

# 让我们从编译后的实际布局验证
# 编译后是 (4 字节 1 指令):
#   PC 0: jmp +3 → target 1+3=4 (LOOP_END 的 PC)
#   PC 1: nop (NOOP 优化后被移除?)
#   PC 2: nop (NOOP 优化后被移除?)
#   PC 3: beq r0,r0,+1 → target 4+1=5 (BEQ_TAKEN)
#   PC 4: nop
#   PC 5: bne r0,r0,+0 (不跳) → PC=6
#   PC 6: jal r7, +0 → r7=7, target 7+0=7 (HALT)
#   PC 7: halt

# 实际上要看编译后 _apply_patches 移除 NOOP 后的结果
# NOOP 移除后 实际为:
#   PC 0: jmp +3 (4 bytes)
#   PC 1: beq +1 (4 bytes)  ← LOOP_END 标签
#   PC 2: bne +0 (4 bytes)  ← BEQ_TAKEN
#   PC 3: jal r7, +0 (4 bytes)  ← BNE_TAKEN
#   PC 4: halt (1 byte)     ← HALT
#
# jmp +3 → 1+3=4 ✓
# beq +1 → 2+1=3 ✓ (跳到 jal)
# bne +0 (不跳) → PC=3
# jal +0 → r7=4 (下一条指令 PC=4) + 0*4 = 4 ✓
# halt

# 所以期望 r7 = 0x04 (4, 字节地址 16)
expected_r7 = 0x04  # 字节地址
r7_actual = sim.reg.get(7, 0)

if r7_actual == expected_r7:
    print(f"\n✓ PASS: R7 = 0x{expected_r7:04x} (JAL link 正确)")
    pass_count = 1
else:
    print(f"\n✗ FAIL: R7 期望 0x{expected_r7:04x}, 实际 0x{r7_actual:04x}")
    pass_count = 0

# 同时验证 PC 终值
expected_pc = 0x05  # halt (1 byte at PC 4) + 1 = 5
if sim.pc == expected_pc:
    print(f"✓ PASS: PC = 0x{expected_pc:04x}")
    pass_count += 1
else:
    print(f"✗ FAIL: PC 期望 0x{expected_pc:04x}, 实际 0x{sim.pc:04x}")

print(f"\n{'=' * 60}")
print(f"  Result: {pass_count}/2 PASS")
print(f"{'=' * 60}")
sys.exit(0 if pass_count == 2 else 1)
