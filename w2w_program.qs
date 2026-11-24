// QSL 波场程序 — W2W 五层前向 (自动生成)
// cricket_v2.v 解码 → dewdrop CU → stream WOP → lily WATT

wave Psi_l1 = qwt(Psi_in, 3)
wave Psi_l2 = wconv(Psi_l1, 5)
wave Psi_l3 = attn(Psi_l2, 8)
wave Psi_l4 = pool(Psi_l3, 2)
wave Psi_l5 = wnorm(Psi_l4, 2)
store(Psi_l5, 0x8000)
export
