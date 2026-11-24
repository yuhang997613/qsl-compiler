# PaperCraneAI on PCU — 三层 AI 推理 (纯 QIS 指令)
# 没有 NPU, 没有加速器. AI = PCU 上跑的 QIS 指令序列.

# L1: 虚拟池化推理 (4 PCU)
wave psi_emram = load("emram_usage", 4)
wave psi_l1_out = qwt(psi_emram, 2)
store(psi_l1_out, 0x1000)

# L2: 进程调度推理 (8 PCU)
wave psi_pcu_load = load("pcu_load", 8)
wave psi_l2_out = wconv(psi_pcu_load, 3)
store(psi_l2_out, 0x2000)

# L3: 意图路由推理 (16 PCU)
wave psi_intent = load("intent_vector", 16)
wave psi_l3_out = wconv(psi_intent, 5)
store(psi_l3_out, 0x3000)

# 进化: 更新权重 (软件层自适应)
ttm(0x1000, psi_l1_out)
ttm(0x2000, psi_l2_out)
ttm(0x3000, psi_l3_out)
export()
