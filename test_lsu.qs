// test_lsu.qs — QIS v3.0 LD/ST 指令端到端测试
// 测试策略:
//   1. JAL r1, STORE_TEST  — r1 = PC+1 (非零返回地址), 跳转到STORE_TEST
//   2. STORE_TEST:
//      ST r1, r0, 0x20    — mem[r0+0x20] = r1  (r0=0, 写DMEM[0x20])
//      LD r2, r0, 0x20    — r2 = mem[0x20]      (读回, 期望 r2 == r1)
//      NOP
//      HALT

// JAL: r1 = 下一条指令PC(=1), 跳转到STORE_TEST(=2)
jal r1, STORE_TEST
nop
STORE_TEST:
st r1, r0, 0x20
ld r2, r0, 0x20
nop
halt
