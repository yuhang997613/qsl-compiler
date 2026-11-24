/*
 * random.qs — QSL v3 随机波场生成标准库
 * 提供随机波场初始化、噪声注入、随机采样
 * 用法: include "random.qs"
 */

const RANDOM_DEFAULT_DIM = 64
const RANDOM_SEED_DIM = 32

// ═══════════════════════════════════════════════
// 随机初始化: 从传感器噪声生成随机波场
// ═══════════════════════════════════════════════
def rand_init(scalar dim) -> wave {
    wave psi_noise = load("noise_source", dim)
    wave psi_random = psi_noise |> qwt(3) |> wconv(7) |> wpool(2)
    return psi_random
}

// ═══════════════════════════════════════════════
// 随机种子: 生成确定性的随机种子波场
// ═══════════════════════════════════════════════
def rand_seed(scalar seed) -> wave {
    wave psi_seed = load("seed_source", RANDOM_SEED_DIM)
    wave psi_noisy = psi_seed |> wconv(seed) |> attn(2)
    return psi_noisy
}

// ═══════════════════════════════════════════════
// 噪声注入: 向波场注入随机噪声
// ═══════════════════════════════════════════════
def inject_noise(wave psi, scalar intensity) -> wave {
    wave psi_noise = load("noise_source", 64)
    wave psi_noisy = psi
    return psi_noisy
}

// ═══════════════════════════════════════════════
// 随机投影: 通过随机卷积核进行维度变换
// ═══════════════════════════════════════════════
def random_project(wave psi, scalar target_dim) -> wave {
    wave psi_proj = psi |> wconv(target_dim)
    return psi_proj
}

// ═══════════════════════════════════════════════
// 随机池化: 随机化池化操作引入可变性
// ═══════════════════════════════════════════════
def rand_pool(wave psi, scalar pool_range) -> wave {
    wave psi_pooled = psi |> wconv(pool_range) |> wpool(2)
    return psi_pooled
}

// ═══════════════════════════════════════════════
// 高斯扰动: 通过指数非线性模拟高斯噪声
// ═══════════════════════════════════════════════
def gauss_perturb(wave psi, scalar sigma) -> wave {
    wave psi_perturbed = psi |> exp() |> wconv(3)
    return psi_perturbed
}

export