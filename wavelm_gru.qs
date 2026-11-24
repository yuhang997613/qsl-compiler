/*
 * wavelm_gru.qs — WaveLM WaveGRU 一步更新 (QSL/QIS 直接编译与计算)
 *
 * 架构来源: WaveNAS (P0-20) Pareto 前沿 — 光域 P (MZI 0.3pJ/op) 优先,
 *           波算子 WOP 为主计算原语
 * 映射 (ISA v2.1):
 *   线性投影  -> attn (WOP 波注意力 = 保持维度的光域投影)
 *   门求和    -> wadd  (EWOP WADD 光合束)
 *   重置门控  -> wmul  (EWOP WMUL 幅度逐元素乘)
 *   更新合成  -> wmul + wadd (z 选通候选, r 选通旧态, 波域 GRU)
 */
const DIM = 64
const GATE_DIM = 64

// 输入: token 嵌入波场 + 隐状态波场
wave x = load("token_embedding", DIM)
wave h = load("hidden_state", DIM)

// ── 门投影 (光域 WOP: 6 路线性投影) ──
wave p_xz = x |> attn(8)
wave p_hz = h |> attn(8)
wave p_xr = x |> attn(8)
wave p_hr = h |> attn(8)
wave p_xh = x |> attn(8)

// ── 门求和 (EWOP WADD) ──
wave z_raw = wadd(p_xz, p_hz)
wave r_raw = wadd(p_xr, p_hr)

// ── 重置门控: r ⊙ h (EWOP WMUL) ──
wave rh = wmul(r_raw, h)

// ── 候选隐状态: W_h x + U_h (r⊙h) ──
wave p_rh = rh |> attn(8)
wave cand = wadd(p_xh, p_rh)

// ── 更新门合成: h_new = z⊙cand + r⊙h (波域选通) ──
wave g_cand = wmul(z_raw, cand)
wave g_h = wmul(r_raw, h)
wave h_new = wadd(g_cand, g_h)

// 输出: 波场内存 + 导出
store(h_new, 0x9000)
export
