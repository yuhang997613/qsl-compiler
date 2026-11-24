# wave_llm.qs — Wave LLM 波场语言模型
# 8层 WATT + MoE 路由, 在 PCU 上原生推理

# 输入编码: 文本 -> 波场
wave psi_input = load("text_input", 1024)
wave psi_enc = qwt(psi_input, 3)

# 8层 WATT
wave psi_l0 = wconv(psi_enc, 5)
wave psi_l1 = wconv(psi_l0, 5)
wave psi_l2 = wconv(psi_l1, 5)
wave psi_l3 = wconv(psi_l2, 5)
wave psi_l4 = wconv(psi_l3, 5)
wave psi_l5 = wconv(psi_l4, 5)
wave psi_l6 = wconv(psi_l5, 5)
wave psi_l7 = wconv(psi_l6, 5)

# MoE 路由
wave psi_moe = wconv(psi_l7, 3)

# 输出
store(psi_moe, 0xB000)
store(psi_l7, 0xB100)
export()
