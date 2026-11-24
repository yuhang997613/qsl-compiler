/*
 * fft.qs — QSL v3 频谱分析标准库
 * 提供 FFT/IFFT 频谱处理、频域滤波、相位分析
 * 用法: include "fft.qs"
 */

const FFT_DEFAULT_DIM = 64
const FFT_WINDOW_SIZE = 16

// ═══════════════════════════════════════════════
// 频谱分析: 完整频谱信息提取
// ═══════════════════════════════════════════════
def spectrum(wave psi) -> wave {
    wave psi_freq = fft(psi)
    return psi_freq
}

// ═══════════════════════════════════════════════
// 频谱逆变换: 从频域恢复时域
// ═══════════════════════════════════════════════
def inverse_spectrum(wave psi_freq) -> wave {
    wave psi_time = ifft(psi_freq)
    return psi_time
}

// ═══════════════════════════════════════════════
// 频域能量分析: 提取频谱能量分布
// ═══════════════════════════════════════════════
def freq_energy(wave psi) -> scalar {
    wave psi_freq = fft(psi)
    scalar e = energy(psi_freq)
    return e
}

// ═══════════════════════════════════════════════
// 频域卷积: 在频谱域执行等价卷积操作
// ═══════════════════════════════════════════════
def freq_conv(wave psi, scalar kernel_size) -> wave {
    wave psi_freq = fft(psi)
    wave psi_conv = wconv(psi_freq, kernel_size)
    wave psi_result = ifft(psi_conv)
    return psi_result
}

// ═══════════════════════════════════════════════
// 相位提取: 获取波场相位信息
// ═══════════════════════════════════════════════
def phase_info(wave psi) -> scalar {
    wave psi_freq = fft(psi)
    scalar phi = phase(psi_freq)
    return phi
}

// ═══════════════════════════════════════════════
// 频谱平滑: 在频域平滑处理后返回时域
// ═══════════════════════════════════════════════
def spectral_smooth(wave psi, scalar window) -> wave {
    wave psi_freq = fft(psi)
    wave psi_smoothed = psi_freq |> wconv(window) |> wpool(2)
    wave psi_result = ifft(psi_smoothed)
    return psi_result
}

// ═══════════════════════════════════════════════
// 全变换管道: FFT→处理→IFFT 完整链路
// ═══════════════════════════════════════════════
def transform_pipe(wave psi, scalar ksize) -> wave {
    wave result = psi
        |> fft()
        |> wconv(ksize)
        |> attn(4)
        |> ifft()
    return result
}

export