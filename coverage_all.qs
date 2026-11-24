// coverage_all.qs — QIS 全指令集覆盖测试
// 覆盖 QOP/WOP/MOP/TOP 四族共 32+ 条指令

// ═══ QOP 族 (Quantum Operation) ═══

// LOAD — 加载波场
wave psi = load(sensor, 64)

// QWT — 量化小波变换
psi_qwt = qwt(psi, 2)

// QQ — 量子化
psi_qq = qq(16)

// FFT — 快速傅里叶变换
psi_fft = fft(psi_qwt)

// IFFT — 逆傅里叶变换
psi_ifft = ifft(psi_fft)

// QFT — 量子傅里叶变换
psi_qft = qft(16)

// QRD — 量子随机数
psi_qrd = qrd(16)

// ENERGY — 能量谱
e = energy(psi_qwt)

// PHASE — 相位谱
phi = phase(psi_qwt)

// SIN / COS / EXP — 数学函数
psi_sin = sin(psi_qwt)
psi_cos = cos(psi_qwt)
psi_exp = exp(psi_qwt)

// QRD_HIGH — 高精度量子随机数 (quant=2,poff=1)
psi_qrd_h = qrd_high(16)

// SQRT — 整数平方根 (quant=2,poff=2)
psi_sqrt = sqrt(psi_qwt)

// LOG2 — 整数log2 (quant=2,poff=3)
psi_log2 = log2(psi_qwt)

// NORM — 归一化 (quant=3,poff=0)
psi_norm = norm(psi_qwt)

// CONJ — 共轭 (quant=3,poff=1)
psi_conj = conj(psi_qwt)

// ABS — 绝对值 (quant=3,poff=2)
psi_abs = abs(psi_qwt)

// RECIP — 倒数 (quant=3,poff=3)
psi_recip = recip(psi_qwt)


// ═══ WOP 族 (Wave Operation) ═══

// WCONV — 波场卷积
psi_conv = wconv(psi_qwt, 5)

// WATT — 波场注意力
psi_attn = attn(psi_qwt, 4)

// WPOOL — 波场池化
psi_pool = wpool(psi_qwt, 2)

// WNORM — 波场混合
psi_mix = wnorm(psi_conv, psi_pool)


// ═══ MOP 族 (MoE Operation) ═══

// MRT — MoE 路由
mrt(0, 1)

// MQX — 量化位宽
mqx(4)

// MMV — 内存移动
mmv(0, 1, 64)

// MCL — 集群管理
mcl(0)

// WCONV2D — 2D 卷积
wave2d img = load(frame, 64)
img_conv = wconv2d(img, 3)

// WPOOL2D — 2D 池化
img_pool = wpool2d(img_conv, 2)

// WNORM2D — 2D 归一化
img_norm = wnorm2d(img_pool)

// MCPY — 内存拷贝 (subclass=7)
mcpy(0x00, 0x10, 64)


// ═══ TOP 族 (Tunnel Operation) ═══

// TTC — 隧穿转换
ttc(1, 0)
ttc(0, 1)

// TTM — 隧穿存储读
ttm(0x1000, psi_conv)

// TTQ — 量子收敛
ttq(3)

// SYS — 系统指令
sync()
nuke()
dump()
noop()
assert(1)
verify(psi_conv, "conv_check")
sys(7, 0, 0)   // STAT
sys(8, 1, 0)   // CONFIG
sys(9, 0, 0)   // POWER
sys(10, 0, 0)  // RESET
sys(11, 1, 0)  // DEBUG
sys(12, 0, 0)  // BARRIER_WR
sys(13, 0, 0)  // BARRIER_RD
sys(14, 0, 0)  // CLOCK_LO
sys(15, 0, 0)  // CLOCK_HI

store(psi_mix, 0x0100)

halt()