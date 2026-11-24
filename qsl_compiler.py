"""
qsl_compiler.py — QSL 语言编译器: .qs → QIS 二进制流

⚠️ 目标机器澄清 (2026-09-20 修正, 原注释有误导性):
  本文件**不是**"v2 的旧版本", 而是**另一颗 RTL 核**的配对前端 ——
  它产出 QIS1 容器 + QISv2【变长】指令流, 目标核是 **cricket_v2.v**
  (QISv2 前缀解码器: QOP 4B / WOP 2B / MOP0-3 4B / MOP4-6 5B / TOP0 1B,
   b0 布局 [family:2][subclass:2][quant:2][poff:2])。

  与 qsl_compiler_v2.py 的关系是「并列」而非「先后」:
    qsl_compiler.py      → QIS1/变长 → scripts/qis_sim.py   → cricket_v2.v
    qsl_compiler_v2.py   → QIS2/4B定长 → weave_summer_os/qsl → qis_top.v / qis_pipeline.v (ISA v3.4)

  因此: 拿本文件产物去比 qis_pkg.vh 的 v3.4 SSOT 是**范畴错误**
  (等于用 RISC-V 的规则判 ARM 码)。两条链各自自洽, 不要互相"迁移"。
  详见 docs/COMPILER_TARGET_MAP.md。

  psi_* 系列是纯 NumPy 的 Ψ 域数值参考实现 (load/qwt/wconv/watt/wpool/wmix),
  不产生任何指令字节, 与本文件的编码器是正交的两层。
"""

import sys, struct, json, math
from typing import List, Tuple

QIS_MAGIC = b'QIS1'

# ── QIS 指令编码 ──
def encode_qop(subclass, quant, phase_off):
    """Q-OP: 8bit 头 + 可变数据"""
    hdr = (0b00 << 6) | (subclass << 4) | (quant << 2) | phase_off
    return bytes([hdr])

def encode_wop(subclass, head, tail, param, data=b''):
    """W-OP: 16bit 头 + 数据"""
    hdr = (0b01 << 14) | (subclass << 12) | (head << 8) | (tail << 4) | param
    return struct.pack('>H', hdr) + data

def encode_mop(subclass, src, dst, tail=b''):
    """M-OP: 17-35bit 头, 2+1 字节"""
    # bits[15:12]=4'b1010 (prefix + subclass), bits[11:6]=src, bits[5:0]=dst
    prefix = (0b1010 << 12)
    v = prefix | ((subclass & 3) << 11) | (src & 0x3F << 6) | (dst & 0x3F)
    hi = (v >> 11) & 0x1F
    lo = v & 0x7FF
    return struct.pack('>BH', hi, lo) + tail  # 3 bytes total

def encode_top(subclass, addr, data=b''):
    """T-OP: 可变"""
    if subclass == 0:  # TTC
        return bytes([0b11000000 | addr])
    elif subclass == 1:  # TMR
        return bytes([0b11010000 | (addr >> 8), addr & 0xFF]) + data
    elif subclass == 2:  # TQC
        return bytes([0b11100000 | addr])
    return bytes([0b11000000])

def encode_sys(subclass):
    return bytes([0b11000000 | (subclass << 4)])

# ── 波场运算 (Python 参考实现) ──
import numpy as np

def psi_load(data, dim=None):
    arr = np.array(data, dtype=np.complex64)
    if dim: arr = arr[:dim]
    return arr / (np.linalg.norm(arr) + 1e-8)

def psi_qwt(psi, level=1):
    N = len(psi)
    for _ in range(level):
        N2 = N // 2
        low = (psi[:N2] + psi[N2:2*N2]) / np.sqrt(2)
        high = (psi[:N2] - psi[N2:2*N2]) / np.sqrt(2)
        psi = np.concatenate([low, high])
    return psi

def psi_wconv(psi, kernel=None):
    if kernel is None:
        kernel = np.ones(3, dtype=np.complex64) / 3
    N = len(psi)
    out = np.zeros(N - len(kernel) + 1, dtype=np.complex64)
    for i in range(len(out)):
        out[i] = np.sum(psi[i:i+len(kernel)] * np.conj(kernel[::-1]))
    return out

def psi_watt(psi, head_dim=4):
    N = len(psi)
    scores = np.zeros((N, N), dtype=np.float32)
    for i in range(N):
        for j in range(N):
            scores[i,j] = (np.abs(psi[i]) * np.abs(psi[j]) *
                          math.cos(np.angle(psi[i]) - np.angle(psi[j])))
    attn = np.exp(scores) / np.sum(np.exp(scores), axis=1, keepdims=True)
    out = np.zeros(N, dtype=np.complex64)
    for i in range(N):
        out[i] = np.sum(attn[i,:,None] * psi)
    return out

def psi_wpool(psi, pool_size=2):
    N = len(psi)
    out = np.zeros(N // pool_size, dtype=np.complex64)
    for i in range(len(out)):
        pool = psi[i*pool_size:(i+1)*pool_size]
        a_max = max(np.abs(p) for p in pool)
        phi_mean = np.mean([np.angle(p) for p in pool])
        out[i] = a_max * complex(math.cos(phi_mean), math.sin(phi_mean))
    return out

def psi_wmix(psi_a, psi_b):
    return (psi_a + psi_b) / np.sqrt(2)

# ── QSL 编译器 ──
class QSLCompiler:
    def __init__(self):
        self.symbols = {}
        self.code = b''
        self.debug = []
        self._line_num = 0

    def compile_file(self, path: str) -> bytes:
        with open(path, 'r', encoding='utf-8') as f:
            src = f.read()
        return self.compile(src, filename=path)

    def compile(self, src: str, filename='<string>') -> bytes:
        self.code = QIS_MAGIC
        self.debug = []
        self._line_num = 0
        raw_lines = src.split('\n')
        for i, line in enumerate(raw_lines):
            stripped = line.strip()
            if not stripped or stripped.startswith('//'):
                continue
            self._line_num = i + 1
            try:
                self._compile_line(stripped)
            except Exception as e:
                raise type(e)(
                    '%s:%d: %s\n  -> %s' % (filename, i + 1, e, stripped)
                )
        return self.code

    def _compile_line(self, line: str):
        # wave Ψ = load(source, dim)
        if '= load(' in line:
            var = line.split('=')[0].strip().split()[-1]
            rest = line.split('load(')[1].rstrip(')')
            parts = [p.strip() for p in rest.split(',')]
            src = parts[0].strip('"\'')
            dim = int(parts[1]) if len(parts) > 1 else 64
            b = 8 if dim > 64 else 4
            hdr = encode_qop(0, 1 if b == 8 else 0, 0)
            self.code += hdr
            self.code += struct.pack('>H', dim)
            self.symbols[var] = dim
            self.debug.append(f"LOAD {var}[{dim}] → QWT hdr={hdr.hex()} b={b}")

        # Ψ_out = qwt(Ψ_in, level=N)
        elif '= qwt(' in line:
            var = line.split('=')[0].strip().split()[-1]
            rest = line.split('qwt(')[1].rstrip(')')
            args = [a.strip() for a in rest.split(',')]
            src_var = args[0]
            level = int(args[1]) if len(args) > 1 else 1
            dim = self.symbols.get(src_var, 64)
            b = 8 if level > 1 else 4
            hdr = encode_qop(0, 1 if b == 8 else 0, 0)
            self.code += hdr
            self.code += struct.pack('>BB', dim // (2**level), level)
            self.symbols[var] = dim // (2**level)
            self.debug.append(f"QWT {src_var}→{var} lv={level} dim={dim}→{dim//2**level}")

        # Ψ_out = wconv(Ψ_in, kernel=N)
        elif '= wconv(' in line:
            var = line.split('=')[0].strip().split()[-1]
            rest = line.split('wconv(')[1].rstrip(')')
            parts = [a.strip() for a in rest.split(',')]
            src_var = parts[0]
            k = int(parts[1]) if len(parts) > 1 else 3
            dim = self.symbols.get(src_var, 64)
            hdr = encode_wop(0, dim>>4, dim>>4, k)
            self.code += hdr
            self.symbols[var] = dim - k + 1
            self.debug.append(f"WCONV {src_var}→{var} k={k} dim={dim}→{dim-k+1}")

        # Ψ_out = attn(Ψ_in, dim=N)
        elif '= attn(' in line:
            var = line.split('=')[0].strip().split()[-1]
            rest = line.split('attn(')[1].rstrip(')')
            parts = [a.strip() for a in rest.split(',')]
            src_var = parts[0]
            hd = int(parts[1]) if len(parts) > 1 else 4
            dim = self.symbols.get(src_var, 64)
            hdr = encode_wop(1, dim>>4, dim>>4, hd)
            self.code += hdr
            self.symbols[var] = dim
            self.debug.append(f"WATT {src_var}→{var} hd={hd} dim={dim}")

        # Ψ_out = wpool(Ψ_in, pool=N)
        elif '= wpool(' in line:
            var = line.split('=')[0].strip().split()[-1]
            rest = line.split('wpool(')[1].rstrip(')')
            parts = [a.strip() for a in rest.split(',')]
            src_var = parts[0]
            ps = int(parts[1]) if len(parts) > 1 else 2
            dim = self.symbols.get(src_var, 64)
            hdr = encode_wop(2, dim>>4, dim>>4, ps)
            self.code += hdr
            self.symbols[var] = dim // ps
            self.debug.append(f"WPOOL {src_var}→{var} ps={ps} dim={dim}→{dim//ps}")

        # Ψ_mix = wmix(Ψ_a, Ψ_b)
        elif '= wmix(' in line:
            var = line.split('=')[0].strip().split()[-1]
            rest = line.split('wmix(')[1].rstrip(')')
            parts = [a.strip() for a in rest.split(',')]
            dim = self.symbols.get(parts[0], 64)
            hdr = encode_wop(3, dim>>4, dim>>4, 0)
            self.code += hdr + struct.pack('>H', dim)
            self.symbols[var] = dim
            self.debug.append(f"WMIX {parts[0]}+{parts[1]}→{var} dim={dim}")

        # store(Ψ, address)
        elif line.startswith('store('):
            rest = line.split('store(')[1].rstrip(')')
            parts = [p.strip() for p in rest.split(',')]
            var = parts[0]
            addr = int(parts[1], 0)
            dim = self.symbols.get(var, 64)
            hdr = encode_top(1, addr)
            self.code += hdr + struct.pack('>H', dim)
            self.debug.append(f"STORE {var}[{dim}] @0x{addr:04x}")

        # ttc(direction, qubit_addr)
        elif line.startswith('ttc('):
            rest = line.split('ttc(')[1].rstrip(')')
            dir_, addr = [int(p.strip(), 0) for p in rest.split(',')]
            self.code += encode_top(0, (dir_ << 7) | addr)
            self.debug.append(f"TTC dir={dir_} qubit={addr}")

        elif line.startswith('export'):
            self.debug.append("EXPORT (QIS binary follows)")

    def save_binary(self, path: str):
        """.qis 输出"""
        with open(path, 'wb') as f:
            f.write(self.code)
        print(f"  [SAVE] {path}: {len(self.code)} bytes")

    def dump_asm(self):
        for d in self.debug:
            print(f"  {d}")

# ── 命令行 ──
if __name__ == '__main__':
    import glob
    files = glob.glob('*.qs')
    if not files:
        print("QSL Compiler — 用法:")
        print("  python qsl_compiler.py <file.qs>")
        print("  或在同目录放 .qs 文件自动编译")
        files = sys.argv[1:] if len(sys.argv) > 1 else []
    for f in files:
        print(f"\n=== {f} ===")
        c = QSLCompiler()
        if f.endswith('.qs'):
            try:
                qis = c.compile_file(f)
                c.dump_asm()
                out = f.replace('.qs', '.qis')
                c.save_binary(out)
                print(f"  [DONE] {len(qis)} bytes QIS binary")
            except Exception as e:
                print(f"  [FAIL] {e}")
        else:
            print(f"  [SKIP] not .qs")
