// demo_generic_simple.qs — 最简通用计算示例：EWOP操作序列
include "math.qs"

// 主程序：简单的波场元素运算
wave x = load("default", 8)
wave y = load("default", 8)
wave sum = wadd(x, y)
wave prod = wmul(sum, x)
scalar total = wsum(prod)

export
