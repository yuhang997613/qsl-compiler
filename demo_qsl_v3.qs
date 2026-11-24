/*
 * demo_qsl_v3.qs — QSL v3 语言特性完整演示
 * 展示 QSLv3 所有增强特性:
 *   ├─ 类型系统 (wave/scalar/qubit/mem/quant/wave2d)
 *   ├─ 控制流 (if/else, loop, branch)
 *   ├─ 函数定义 (def) + 管道操作符 (|>)
 *   ├─ 2D波场操作 (wave2d, wconv2d, wpool2d, wnorm2d)
 *   ├─ 内存布局声明 (layout)
 *   ├─ 调试断言 (assert/verify)
 *   ├─ 标准库 (math/fft/random)
 *   ├─ 频谱分析 (fft/ifft)
 *   ├─ 波场诊断 (energy/phase)
 *   ├─ 非线性变换 (sin/cos/exp)
 *   └─ 完整 QIS 指令集 (>30 条)
 */

// ═══════════════════════════════════════════════
// 1. 常量定义
// ═══════════════════════════════════════════════
const FEATURE_DIM = 64
const KERNEL_SIZE = 5
const POOL_SIZE = 2
const HIDDEN_DIM = 32
const BASE_ADDR = 0x8000

// ═══════════════════════════════════════════════
// 2. 内存布局声明 (layout) — QSLv3 新特性
// ═══════════════════════════════════════════════
layout @BASE_ADDR {
    input_buffer: FEATURE_DIM * 4,
    weight_cache: 1024,
    output_buffer: 256,
    scratchpad: 512
}

// ═══════════════════════════════════════════════
// 3. 类型化变量声明 + 管道操作
// ═══════════════════════════════════════════════
wave psi_raw = load("sensor_stream", FEATURE_DIM)

// ── QSLv3 管道操作符 |> 链式波场变换 ──
wave psi_processed = psi_raw
    |> qwt(2)
    |> wconv(KERNEL_SIZE)
    |> attn(4)
    |> wpool(POOL_SIZE)

scalar threshold = 128
quant precision = 8

// ═══════════════════════════════════════════════
// 4. 控制流: if/else, loop
// ═══════════════════════════════════════════════
if (1) {
    wave psi_refined = psi_processed |> wconv(3)
    write(psi_refined, input_buffer + 0x100)
}

loop (3) {
    psi_processed = psi_processed |> wconv(3)
}

// ═══════════════════════════════════════════════
// 5. 函数定义 (支持管道返回)
// ═══════════════════════════════════════════════
def normalize(wave input, quant bits) -> wave {
    wave psi_a = qwt(input, 1)
    return psi_a |> wconv(3)
}

wave psi_norm = normalize(psi_raw)
write(psi_norm, output_buffer)

// ═══════════════════════════════════════════════
// 6. 2D波场操作 (wave2d) — QSLv3 新特性
// ═══════════════════════════════════════════════
wave2d image_psi = load("image_sensor", 64)
wave2d conv_psi = wconv2d(image_psi, 3)
wave2d pool_psi = wpool2d(conv_psi, 2)
wave2d norm_psi = wnorm2d(pool_psi)
write(norm_psi, scratchpad)

// ═══════════════════════════════════════════════
// 7. 频谱分析 (FFT/IFFT) — QSLv3 新特性
// ═══════════════════════════════════════════════
wave psi_freq = fft(psi_processed)
wave psi_time = ifft(psi_freq)

// ═══════════════════════════════════════════════
// 8. 波场诊断 — QSLv3 新特性
// ═══════════════════════════════════════════════
scalar e = energy(psi_processed)
scalar phi = phase(psi_processed)

// ═══════════════════════════════════════════════
// 9. 非线性变换 — QSLv3 新特性
// ═══════════════════════════════════════════════
wave psi_sin = sin(psi_processed)
wave psi_cos = cos(psi_processed)
wave psi_exp = exp(psi_processed)

// ═══════════════════════════════════════════════
// 10. 量子隧穿 + 内存传输
// ═══════════════════════════════════════════════
ttc(1, 0)
ttc(0, 1)
ttc(1, 2)
ttm(output_buffer, psi_processed)
ttm(scratchpad, norm_psi)

// ═══════════════════════════════════════════════
// 11. 调试断言 — QSLv3 新特性
// ═══════════════════════════════════════════════
assert(1, "pipeline executed successfully")
verify(psi_processed, "psi_out_valid")
verify(conv_psi, "conv2d_check")

// ═══════════════════════════════════════════════
// 12. 系统同步 + 导出
// ═══════════════════════════════════════════════
sync()
export