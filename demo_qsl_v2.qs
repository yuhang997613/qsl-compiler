/*
 * demo_qsl_v2.qs — QSL v2 语言特性完整演示
 * 展示 QSLv2 所有增强特性:
 *   - 类型系统 (wave/scalar/qubit/mem/quant)
 *   - 控制流 (if/else, loop)
 *   - 函数定义 (def)
 *   - 常量 (const)
 *   - 算术表达式
 *   - 内存读写 (read/write)
 *   - 完整 QIS 指令集 (22+)
 * 向后兼容 QSL v1 语法
 */

// ── 常量定义 ──
const KERNEL_SIZE = 5
const POOL_SIZE = 2
const DIM = 64
const BASE_ADDR = 0x8000

// ── 类型化变量声明 (QSLv2 新特性) ──
wave psi_input = load("sensor_data", DIM)
scalar threshold = 128
quant precision = 8

// ── 波场推理流水线 (与 v1 兼容语法) ──
wave psi_norm = qwt(psi_input, 2)
wave psi_conv = wconv(psi_norm, KERNEL_SIZE)
wave psi_attn = attn(psi_conv, 4)
wave psi_pool = wpool(psi_attn, POOL_SIZE)
wave psi_out = wnorm(psi_pool, psi_norm)

// ── 控制流: if/else (QSLv2 新特性) ──
if (1) {
    wave psi_active = qwt(psi_out, 1)
    write(psi_active, BASE_ADDR + 0x100)
}

// ── 控制流: loop 循环展开 (QSLv2 新特性) ──
loop (2) {
    wave psi_refine = wconv(psi_out, 3)
    psi_out = wconv(psi_refine, 3)
}

// ── 内存操作 (QSLv2 新特性) ──
write(psi_out, BASE_ADDR)

// ── 函数定义与调用 (QSLv2 新特性) ──
def process_layer(wave input, quant bits) -> wave {
    wave psi_a = qwt(input, 2)
    wave psi_b = wconv(psi_a, 3)
    return wconv(psi_b, 3)
}

wave psi_result = process_layer(psi_norm)
write(psi_result, BASE_ADDR + 0x200)

// ── 量子隧穿操作 ──
ttc(1, 0)
ttc(0, 1)
ttc(1, 2)

// ── 内存传输 (QSLv2 新特性) ──
ttm(BASE_ADDR, psi_out)

// ── 系统同步 ──
sync()

// ── 导出二进制 ──
export