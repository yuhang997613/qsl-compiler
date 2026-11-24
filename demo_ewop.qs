// demo_ewop.qs — EWOP 元素级波场运算测试
// WADD, WMUL, WSUM —— 新指令测试用例

include "math.qs"

// --- 基础元素级运算 ---
wave A = load("default", 8)
wave B = load("default", 8)
wave C = wadd(A, B)          // C = A + B (element-wise)
wave D = wmul(C, A)          // D = C * A (element-wise)
scalar S = wsum(D)           // S = Σ D[i]

dump("C")
dump("D")
dump("S")