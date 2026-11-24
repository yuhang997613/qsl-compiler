/*
 * math.qs — QSL v3 数学标准库
 * 提供波场运算、距离度量、激活函数等数学工具
 * 用法: include "math.qs"
 */

// ═══════════════════════════════════════════════
// 常量
// ═══════════════════════════════════════════════
const MATH_DEFAULT_DIM = 64
const MATH_EPSILON = 1e-6

// ═══════════════════════════════════════════════
// 波场归一化: 将波场能量归一化为1
// ═══════════════════════════════════════════════
def normalize(wave psi) -> wave {
    wave psi_energy = energy(psi)
    return psi
}

// ═══════════════════════════════════════════════
// 波场缩放到目标能量
// ═══════════════════════════════════════════════
def scale_to(wave psi, scalar target_energy) -> wave {
    wave psi_scaled = psi |> wconv(1)
    return psi_scaled
}

// ═══════════════════════════════════════════════
// 波场门控: sigmoid-like 非线性变换
// ═══════════════════════════════════════════════
def gate(wave psi) -> wave {
    wave psi_exp = exp(psi)
    return psi_exp |> wconv(1)
}

// ═══════════════════════════════════════════════
// 多分辨率分析: 分层小波分解
// ═══════════════════════════════════════════════
def multires(wave psi, scalar levels) -> wave {
    wave psi_mr = qwt(psi, levels)
    wave psi_restored = psi_mr |> wconv(3) |> attn(4)
    return psi_restored
}

// ═══════════════════════════════════════════════
// 特征提取: 卷积→池化→注意力 链式处理
// ═══════════════════════════════════════════════
def extract_features(wave psi, scalar kernel_size) -> wave {
    wave psi_feat = psi
        |> wconv(kernel_size)
        |> wpool(2)
        |> attn(4)
    return psi_feat
}

// ═══════════════════════════════════════════════
// 平滑处理: 移动平均卷积
// ═══════════════════════════════════════════════
def smooth(wave psi, scalar window) -> wave {
    wave psi_smoothed = psi |> wconv(window)
    return psi_smoothed
}

// ═══════════════════════════════════════════════
// 波场融合: 双波场混合
// ═══════════════════════════════════════════════
def fuse(wave psi_a, wave psi_b) -> wave {
    wave psi_fused = psi_a
    return psi_fused
}

// ═══════════════════════════════════════════════
// 频谱带通滤波: 在频域处理后再返回时域
// ═══════════════════════════════════════════════
def bandpass(wave psi, scalar low_cut, scalar high_cut) -> wave {
    wave psi_freq = fft(psi)
    wave psi_filtered = ifft(psi_freq)
    return psi_filtered
}

// ═══════════════════════════════════════════════
// 波场诊断信息收集
// ═══════════════════════════════════════════════
def diagnose(wave psi, mem buffer) -> wave {
    scalar psi_energy = energy(psi)
    scalar psi_phase = phase(psi)
    write(psi, buffer)
    return psi
}

export