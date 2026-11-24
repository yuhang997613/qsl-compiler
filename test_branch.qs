// ═══════════════════════════════════════════════════════════════
//  test_branch.qs — BRH 分支指令 E2E 测试
//  测试 BEQ / BNE / JMP / JAL 四条指令
//  编译: python qsl_compiler_v2.py test_branch.qs -o test_branch.qis
//  仿真: python qis_sim_v2.py test_branch.qis
// ═══════════════════════════════════════════════════════════════

// 测试 1: JMP 无条件跳转到 LOOP_BEGIN
jmp LOOP_END

// 测试 2: 跳过这两条 NOP (因为 JMP 跳到 LOOP_END)
nop
nop

LOOP_END:
// 测试 3: BEQ 条件跳转 - 默认 R0=0, R0=0, 相等, 跳到 BEQ_TAKEN
beq r0, r0, BEQ_TAKEN
nop                        // 不应执行
nop                        // 不应执行

BEQ_TAKEN:
// 测试 4: BNE 条件跳转 - R0=R0, 不等不成立, 不跳转
bne r0, r0, BNE_TAKEN
nop                        // 应执行

BNE_TAKEN:
// 测试 5: JAL 跳转并链接 - r7 = PC+1, 跳到 HALT
jal r7, HALT
nop                        // 不应执行
nop                        // 不应执行
nop                        // 不应执行

HALT:
halt
