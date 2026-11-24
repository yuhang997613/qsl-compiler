"""test_brh_direct.py - 直接构造 BRH 指令字节流测试"""
import sys, os, struct
sys.path.insert(0, r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer')

# 手工构造 BRH 指令的二进制
# BRH 格式: [31:24]opcode [23:20]rd [19:16]rs1 [15:12]rs2 [11:0]imm
# BEQ=0x60, BNE=0x64, JMP=0x68, JAL=0x6C
# PC 字节地址; BRH 长度=4 字节; NOP=1 字节; HALT=1 字节

def make_brh(opcode, rd, rs1, rs2, imm):
    b0 = opcode
    b1 = ((rd & 0xF) << 4) | (rs1 & 0xF)
    b2 = ((rs2 & 0xF) << 4) | ((imm >> 8) & 0xF)
    b3 = imm & 0xFF
    return bytes([b0, b1, b2, b3])

NOP = bytes([0xF0])  # SYS NOOP
HALT = bytes([0xF4])  # SYS HALT

# 字节布局 (length in bytes):
#   jmp   (4):  0..3
#   nop×3 (3):  4..6
#   beq   (4):  7..10
#   nop×2 (2):  11..12
#   bne   (4):  13..16
#   nop   (1):  17
#   jal   (4):  18..21
#   nop×3 (3):  22..24
#   halt  (1):  25
#
# 跳转计算 (imm 按指令计, 1 指令 = 4 字节):
#   jmp +3 → 下一条 PC=4, target=4+3*4=16 → 但 16 字节是 0x01 错误!
#   改为 jmp +2 → 4+2*4=12, 但 12 字节是 0xf0 NOP, 不是 BRH
#   重新设计程序

# 新程序 (字节布局):
#   jmp +2 (4):    0..3
#   nop×2 (2):     4..5
#   beq +3 (4):    6..9      → 10+3*4=22
#   nop×3 (3):     10..12
#   bne -2 (4):    13..16    → 不等不成立, 不跳; 但 bne 实际 +1 = 17+1*4=21
#   nop            17
#   jal +1 (4):    18..21    → 22+1*4=26  but halt is at 22!
#   halt           22
# 让 jal 跳到 halt, r7 = 22 (字节地址)

# 新版: 更紧凑
#   jmp +2 (4):    0..3      → 4+2*4=12
#   nop×2 (2):     4..5
#   beq +2 (4):    6..9      → 10+2*4=18
#   nop×2 (2):     10..11
#   bne +0 (4):    12..15    → 16+0*4=16; 不等不成立, 不跳
#   nop            16
#   jal +1 (4):    17..20    → 21+1*4=25; r7 = 21 (字节地址)
#   nop×3 (3):     21..23
#   halt           24
# PC byte 24: HALT

# 重新写
prog = b''
prog += make_brh(0x68, 0, 0, 0, 2)  # PC=0: jmp +2 → 4+8=12
prog += NOP                          # PC=4: nop
prog += NOP                          # PC=5: nop
prog += make_brh(0x60, 0, 0, 0, 2)  # PC=6: beq +2 → 10+8=18
prog += NOP                          # PC=10: nop
prog += NOP                          # PC=11: nop
prog += make_brh(0x64, 0, 0, 0, 0)  # PC=12: bne +0 (NOT TAKEN) → 不跳
prog += NOP                          # PC=16: nop
prog += make_brh(0x6C, 7, 0, 0, 1)  # PC=17: jal r7, +1 → 21+4=25; r7=21
prog += NOP                          # PC=21: nop
prog += NOP                          # PC=22: nop
prog += NOP                          # PC=23: nop
prog += HALT                         # PC=24: halt

# 包 QIS2 头
binary = b'QIS2' + prog
print(f"程序长度: {len(binary)} bytes")
print(f"  指令字节: {' '.join(f'{b:02x}' for b in prog)}")

# 写入文件
with open(r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer\test_branch_direct.qis', 'wb') as f:
    f.write(binary)
print(f"  保存到 test_branch_direct.qis")

# 现在用 qis_sim_v2 测试
print("\n=== Python 模拟器测试 ===")
from qis_sim_v2 import QisSimV2
sim = QisSimV2()
ver = sim.load_qis(r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer\test_branch_direct.qis')
print(f"加载: QISv{ver}, {len(sim.data)} bytes")

# 静默执行
sim._verbose = False
step_count = 0
while sim.step(debug=False):
    step_count += 1
    if step_count > 30:
        break

print(f"\n=== 结果 ===")
print(f"执行步数: {step_count}")
print(f"PC = 0x{sim.pc:04x}")
print(f"R0 = 0x{sim.reg.get(0, 0):08x}")
print(f"R7 = 0x{sim.reg.get(7, 0):08x}")

# 期望: r7 = 0x0015 (21, 字节地址), PC停在 HLT 之后
expected_r7 = 0x15
r7_actual = sim.reg.get(7, 0)

# print trace
print("\n=== 指令追踪 ===")
for t in sim._inst_trace:
    print(f"  PC=0x{t['pc']:04x} family={t['family']:x} {t['name']} cycle={t['cycle']}")

if r7_actual == expected_r7:
    print(f"\n✓ PASS: R7 = 0x{expected_r7:04x} (JAL link 正确)")
else:
    print(f"\n✗ FAIL: R7 期望 0x{expected_r7:04x}, 实际 0x{r7_actual:04x}")
    print("  这是 Python 模拟器与 RTL 的差异点 - 需修复 PC 写回逻辑")
