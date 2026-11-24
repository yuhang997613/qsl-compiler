#!/usr/bin/env python3
"""WeaveSummer 共享物理常数与预计算值

消除跨模块重复定义，统一物理常数源。
所有模块 import 此处获取常数，确保一致性。
"""

import math

# ═══════════════════════════════════════════════════════════════
# 基础物理常数 (CODATA 2018)
# ═══════════════════════════════════════════════════════════════

Q_E      = 1.602176634e-19
HBAR     = 1.054571817e-34
H_PLANCK = 6.62607015e-34
M_E      = 9.10938356e-31
K_B      = 1.380649e-23
EPS0     = 8.854187817e-12
MU0      = 1.25663706212e-6
C_LIGHT  = 2.99792458e8
MU_B     = 9.274009994e-24
PHI_0    = 2.067833848e-15
ALPHA_FS = 7.2973525693e-3

# ═══════════════════════════════════════════════════════════════
# 预计算组合常数 (避免重复计算)
# ═══════════════════════════════════════════════════════════════

TWO_PI        = 2.0 * math.pi
Q_E_OVER_HBAR = Q_E / HBAR
HBAR_OVER_Q_E = HBAR / Q_E
M_E_OVER_HBAR2 = M_E / (HBAR * HBAR)
K_B_OVER_Q_E = K_B / Q_E
Q_E_OVER_K_B = Q_E / K_B
SQRT_2M_E_OVER_HBAR = math.sqrt(2.0 * M_E) / HBAR
TWO_Q_E_OVER_HBAR = 2.0 * Q_E / HBAR
FOUR_K_B = 4.0 * K_B

# ═══════════════════════════════════════════════════════════════
# 材料物理参数 (全局共享)
# ═══════════════════════════════════════════════════════════════

# MgO 势垒
MGO_BARRIER_HEIGHT_EV = 0.40
MGO_EFFECTIVE_MASS_M0 = 0.18
MGO_KAPPA_MIN_PER_NM = math.sqrt(2.0 * MGO_EFFECTIVE_MASS_M0 * M_E * MGO_BARRIER_HEIGHT_EV * Q_E) / HBAR * 1e-9

# CoFeB 磁性参数
COFEB_MS_A_M = 1.2e6
COFEB_SPIN_POLARIZATION = 0.65
COFEB_ANISOTROPY_KU_JM3 = 1.5e5
COFEB_GILBERT_DAMPING = 0.02
COFEB_GYROMAGNETIC = 1.76e11

# Si 半导体
SI_BANDGAP_EV = 1.12
SI_ELECTRON_AFFINITY_EV = 4.05
SI_ABSORPTION_850NM_PER_CM = 800.0

# Ge 半导体
GE_BANDGAP_EV = 0.66
GE_DIRECT_GAP_EV = 0.80

# ═══════════════════════════════════════════════════════════════
# 光子能量转换 (波长 ↔ 能量)
# ═══════════════════════════════════════════════════════════════

def photon_energy_ev(wavelength_nm: float) -> float:
    return H_PLANCK * C_LIGHT / (wavelength_nm * 1e-9 * Q_E)

def wavelength_nm(energy_ev: float) -> float:
    return H_PLANCK * C_LIGHT / (energy_ev * Q_E * 1e-9)

# 预计算常用波长
E_850NM_EV = photon_energy_ev(850.0)
E_1310NM_EV = photon_energy_ev(1310.0)
E_1550NM_EV = photon_energy_ev(1550.0)

# ═══════════════════════════════════════════════════════════════
# Numpy 预分配矩阵 (2x2 量子系统常用)
# ═══════════════════════════════════════════════════════════════

def _make_pauli_matrices():
    import numpy as np
    D = np.complex128
    return {
        'sigma_x': np.array([[0, 1], [1, 0]], dtype=D),
        'sigma_y': np.array([[0, -1j], [1j, 0]], dtype=D),
        'sigma_z': np.array([[1, 0], [0, -1]], dtype=D),
        'sigma_plus': np.array([[0, 1], [0, 0]], dtype=D),
        'sigma_minus': np.array([[0, 0], [1, 0]], dtype=D),
        'identity': np.eye(2, dtype=D),
    }

_PAULI_CACHE = None

def pauli_matrices():
    global _PAULI_CACHE
    if _PAULI_CACHE is None:
        _PAULI_CACHE = _make_pauli_matrices()
    return _PAULI_CACHE