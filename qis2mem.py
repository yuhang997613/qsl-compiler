import struct, sys
data = open(sys.argv[1], "rb").read()
n_insts = struct.unpack_from("<I", data, 6)[0]
words = []
off = 18
for i in range(n_insts):
    q = struct.unpack_from("<I", data, off)[0]
    off += 4
    # qslc stream: op[7:0] dest[11:8] rs1[15:12] rs2[19:16] imm[31:20]
    # RTL 真核:     op[31:24] rd[23:20] rs1[19:16] rs2[15:12] imm[11:0]
    rtl = ((q & 0xFF) << 24) | (((q >> 8) & 0xF) << 20) | (((q >> 12) & 0xF) << 16) | (((q >> 16) & 0xF) << 12) | ((q >> 20) & 0xFFF)
    words.append(rtl)
hlt = struct.unpack_from("<I", data, off)[0]
assert (hlt & 0xFF) == 0xFF, hex(hlt)  # trailer HLT (low-byte op 0xFF)
words.append(0xFF000000)  # RTL-format HLT
open(sys.argv[2], "w").write("\n".join("%08x" % w for w in words) + "\n")
for i, w in enumerate(words):
    print("%2d 0x%08X" % (i, w))
print("n_insts", n_insts, "->", len(words), "words incl HLT")