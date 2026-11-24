// demo_generic.qs — 用QSL实现通用计算：斐波那契数列求和
include "math.qs"

// 常量定义
const LOOP_CNT = 8  // fib(2)到fib(9)共8个数
const BASE = 0x1000  // 内存基地址

// 内存布局声明
layout @BASE {
    fib0: 8,  // fib(0)
    fib1: 8,  // fib(1)
    sum: 16,  // 累加和
    cnt: 4    // 循环计数器
}

// 函数定义：计算并累加斐波那契数
def compute_fibs(wave init0, wave init1) -> wave {
    wave a = init0
    wave b = init1
    wave total = load("default", 1)

    loop(LOOP_CNT) {
        wave c = wadd(a, b)  // 元素级加法
        total = wadd(total, c)
        a = b
        b = c
    }

    return total
}

// 主程序
wave f0 = load("default", 1)
wave f1 = load("default", 1)
wave result = compute_fibs(f0, f1)

// 写出结果
write(result, BASE)
export
