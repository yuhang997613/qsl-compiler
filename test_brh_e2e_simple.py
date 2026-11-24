"""test_brh_e2e_simple.py - 简化的 BRH E2E 测试"""
import sys
import os
sys.path.insert(0, r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer')

print("=" * 60)
print("  QIS v3.0 BRH E2E Test")
print("=" * 60)

# 1. 编译 .qs → .qis
print("\n[1/3] 编译 test_branch.qs...")
try:
    from qsl_compiler_v2 import QSLCompilerV2
    src = open(r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer\test_branch.qs', 'r', encoding='utf-8').read()
    c = QSLCompilerV2()
    c.compile(src)
    binary = bytes(c.code)
    print(f"  ✓ 编译成功: {len(binary)} bytes, {len(c.debug)} instructions")
    for i, d in enumerate(c.debug[:15]):
        print(f"    [{i:2d}] {d}")
    with open(r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer\test_branch.qis', 'wb') as f:
        f.write(binary)
    print(f"  ✓ 保存到 test_branch.qis")
except Exception as e:
    print(f"  ✗ 编译失败: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

# 2. 加载并执行
print("\n[2/3] 仿真 test_branch.qis...")
try:
    from qis_sim_v2 import QisSimV2
    sim = QisSimV2()
    ver = sim.load_qis(r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer\test_branch.qis')
    print(f"  ✓ 加载成功: QISv{ver}, {len(sim.data)} bytes code")

    # 执行直到 HLT
    step_count = 0
    while sim.step(debug=False):
        step_count += 1
        if step_count > 30:
            print("  ✗ 仿真超时 (>30 steps)")
            break
    print(f"  ✓ 仿真完成: {step_count} 指令, {sim._total_cycles} 周期")
except Exception as e:
    print(f"  ✗ 仿真失败: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

# 3. 验证结果
print("\n[3/3] 验证结果...")
print(f"  PC = 0x{sim.pc:04x}")
print(f"  R7 (JAL link) = 0x{sim.reg.get(7, 0):08x}")
print(f"  R0 (default) = 0x{sim.reg.get(0, 0):08x}")

# 期望: JAL r7, HALT 时 r7 = PC+1 (JAL 后的下一条)
# test_branch.qs:
#   PC=0: jmp LOOP_END (跳 +3, 即跳到 PC=4? 或者代码如何?)
#   PC=1: nop
#   PC=2: nop
#   PC=3: LOOP_END: beq r0, r0, BEQ_TAKEN (跳 +2? 跳到 PC=6)
#   PC=4: nop
#   PC=5: nop
#   PC=6: BEQ_TAKEN: bne r0, r0, BNE_TAKEN (不等不成立, 不跳)
#   PC=7: nop
#   PC=8: BNE_TAKEN: jal r7, HALT (r7 = PC+1 = 9, 跳到 HALT)
#   PC=9: nop (跳过)
#   PC=A: nop (跳过)
#   PC=B: nop (跳过)
#   PC=C: HALT: halt

# 实际JAL 写回 = JAL 指令的 PC + 1 = 8 + 1 = 9
expected_r7 = 9
r7_actual = sim.reg.get(7, 0)

if r7_actual == expected_r7:
    print(f"  ✓ PASS: R7 = {expected_r7} (JAL link 正确)")
    pass_count = 1
else:
    print(f"  ✗ FAIL: R7 期望 {expected_r7}, 实际 {r7_actual}")
    pass_count = 0

print(f"\n{'=' * 60}")
print(f"  Result: {pass_count}/1 PASS")
print(f"{'=' * 60}")
sys.exit(0 if pass_count == 1 else 1)
