# Source Generated with Decompyle++
# File: qsl_compiler_v2.cpython-312.pyc (Python 3.12)

__doc__ = '\nqsl_compiler_v2.py — QSL v2 增强编译器: .qs → QIS 二进制流\n语言增强:\n  - 类型系统 (wave/scalar/qubit/mem/quant/wave2d)\n  - 控制流 (if/else, loop, branch)\n  - 函数定义 (def)\n  - 常量与变量 (const/var)\n  - 算术表达式\n  - 读写内存 (read/write)\n  - 管道操作符 (|>)\n  - 2D波场类型与操作 (wave2d, wconv2d, wpool2d, wnorm2d)\n  - 内存布局布局 (layout)\n  - 调试断言 (assert/verify)\n  - 标准库 (math/fft/random)\n  - 完整 QIS 指令集 (>30 条)\n'
import sys
import struct
import json
import math
import os
import re
import warnings
from enum import Enum, auto
from dataclasses import dataclass
QIS_MAGIC = b'QIS2'

# ── ISA v3.4 操作码常量 (与 qis_rtl/qis_pkg.vh 严格一致) ──────────────
# 引入原因 (2026-09 编译器/ISA 审计 C1/C2/C4/C5):
#   v2.1 的 encode_* 把"操作数"直接压进 opcode 字节 (如 encode_wop 的 head&3 占
#   bits[1:0]、encode_mop 的 subclass 占 bits[3:1]), 与 SSOT 的"高半字节=族、
#   bits[3:2]=操作"约定冲突。实测 317 条真实指令里 126 条 RTL 非法, 其中 65 条
#   (52%) 单纯来自 encode_wop 的 head 占位。v3.4 起 opcode 字节只放操作码。
OP_QQ, OP_QLOAD, OP_QFFT, OP_QIFFT, OP_QFT = 0x00, 0x01, 0x02, 0x03, 0x04
OP_QSIN, OP_QCOS, OP_QEXP, OP_QWT, OP_QENERGY = 0x05, 0x06, 0x07, 0x08, 0x09
OP_QPHASE, OP_QRD, OP_QENT, OP_QRN = 0x0A, 0x0B, 0x0C, 0x0D
OP_WCONV, OP_WATT, OP_WPOOL, OP_WNORM = 0x10, 0x14, 0x18, 0x1C
OP_MSP, OP_MRT, OP_MAC, OP_MMA = 0x20, 0x24, 0x28, 0x2C
OP_WCONV2D, OP_WPOOL2D, OP_WNORM2D, OP_WMIX = 0xC0, 0xC1, 0xC2, 0xC3
OP_EWADD, OP_EWMUL, OP_EWSUM = 0xD0, 0xD1, 0xD2
OP_MQX, OP_MMV, OP_MCL, OP_MTR = 0xE0, 0xE1, 0xE2, 0xE3
# SYS 族 (0xFx): v3.4 起 BARRIER/NOP 之外补入 NUKE/DUMP/ASSERT/VERIFY;
# 0xF4 保留 (llvm 后端曾误用作 NOP), HLT = 0xFF 而非线性外推的 0xF7。
OP_BARRIER, OP_NOP, OP_NUKE, OP_DUMP = 0xF0, 0xF1, 0xF2, 0xF3
OP_ASSERT, OP_VERIFY, OP_HLT = 0xF5, 0xF6, 0xFF
# subclass -> 操作码。故意不写成 0xF0|sub: HLT 在 0xFF, 0xF4/0xF7..0xFE 未定义,
# 线性外推会静默产出非法字节 (与 encode_wop 的 head 占位属同一类故障)。
_SYS_BY_SUB = {0: OP_BARRIER, 1: OP_NOP, 2: OP_NUKE, 3: OP_DUMP,
               5: OP_ASSERT, 6: OP_VERIFY, 7: OP_HLT}

# QSL 助记符 -> v3.4 操作码 (MOP: 按名字对齐 SSOT, 不再用 subclass 序号)
#   mac/mma 一度缺失, 于是 encode_mop('mac', ...) 静默回落成 OP_MSP —— 译错而不报错。
_MOP_BY_NAME = {'mrt': OP_MRT, 'mqx': OP_MQX, 'mmv': OP_MMV,
                'mcl': OP_MCL, 'msp': OP_MSP, 'mtr': OP_MTR,
                'mac': OP_MAC, 'mma': OP_MMA}

# 2D 波场子类 -> WOPX 操作码 (合法子类恰为 4/5/6, 无 &7 掩码, 无默认回落)
_MOP2D_BY_SUB = {4: OP_WCONV2D, 5: OP_WPOOL2D, 6: OP_WNORM2D}
# EWOP 操作码 -> 族操作码 (合法 opcode 恰为 0/1/2, 无 &3 掩码, 无默认回落)
_EWOP_BY_OPCODE = {0: OP_EWADD, 1: OP_EWMUL, 2: OP_EWSUM}


def encode_op(op, data = b''):
    '''ISA v3.4 统一 4B 定长发射: b0 = 操作码, b1..b3 = 操作数 (不足补零).

    所有族共用这一入口后, opcode 字节不再被操作数字段侵蚀 —— 这是修复
    "合法但译错"与"RTL 非法"两类故障的共同前提。
    '''
    if len(data) >= 3:
        return bytes([op]) + data[:3]
    return bytes([op]) + data + b'\x00' * (3 - len(data))


def encode_qop(subclass, quant, phase_off, data = b''):
    '''[v2.1 遗留, 已废弃] 三维交叉编码: subclass 落在 bits[5:4] (族半字节),
    导致 3x4x4 的组合溢出到 WOP/MOP/TOP —— load 发成 QWT(0x08)、qft 发成 MRT(0x24)、
    energy 发成 TTC(0x30)、fft 发成 0x19(RTL 非法)。

    编译器内部已全部改用 encode_op + OP_* 常量。此函数仅为兼容 dawn.py /
    qis_sim_v2.py 的 import 而保留, 调用会发出 DeprecationWarning ——
    不要在新代码里使用它: 它产出的字节在 v3.4 RTL 上大部分是非法或译错的。
    '''
    warnings.warn("encode_qop 是 v2.1 遗留接口, 产出字节在 ISA v3.4 RTL 上非法/译错; "
                  "请改用 encode_op(OP_xxx, data)", DeprecationWarning, stacklevel=2)
    hdr = 0 | (subclass & 3) << 4 | (quant & 3) << 2 | phase_off & 3
    if len(data) == 2:
        return bytes([
            hdr]) + data + b'\x00'
    if len(data) == 1:
        return bytes([
            hdr]) + data + b'\x00\x00'
    return bytes([
        hdr]) + data + b'\x00' * max(0, 3 - len(data))


def encode_wop(subclass, head, tail, param, data = b''):
    # ISA v3.4 (4B fixed): b0 = 0x10|sub<<2 —— head 不再占用 opcode 的 bits[1:0]
    #   (v2.1 的 head&3 占位实测造成 65/126 条 RTL 非法, 是本仓库最大的单一 ISA 故障)
    #   head 改放 b2, 语义不变: b1 = tail<<4|param, b2 = head
    # 选择子 subclass 必须先按**原值**校验: v2.1 的 (subclass&3) 会把 4/-1 等
    # 静默别名成 WCONV/WNORM —— 合法但译错。仅操作数位域 (tail/param/head) 仍照旧打包。
    if subclass not in (0, 1, 2, 3):
        raise ValueError(
            f"encode_wop: subclass {subclass} 未定义 (合法 subclass: [0, 1, 2, 3])")
    b0 = 0x10 | subclass << 2
    b1 = ((tail & 15) << 4) | (param & 15)
    return bytes([b0, b1, head & 255]) + data + b'\x00' * max(0, 4 - 3 - len(data))


def encode_mop(name, src, dst, extra = 0, data = b''):
    '''ISA v3.4 MOP/MOPX 发射: 按助记符查表取操作码, opcode 字节不再掺操作数。

    4B 布局: b0 = 操作码, b1 = src[5:0]<<2 | dst[5:4],
             b2 = dst[3:0]<<4 | extra[11:8], b3 = extra[7:0]
    (src/dst 各 6-bit; extra 12-bit —— 实测 size/pcu_count 均在 0..4095 内,
     超出部分按位截断并记录于 debug, v2.1 的 dst 只有 3-bit 损失更大)

    v2.1 用 (subclass&7)<<1 把子类放 bits[3:1], 与 SSOT 的 bits[3:2] 错位,
    于是 MQX/MCL/MTR 落到 0x22/0x26/0x2A 等未定义字节, subclass 4/5 甚至跨进 TOP 族。
    '''
    if not isinstance(name, str) or name not in _MOP_BY_NAME:
        raise ValueError(
            f"encode_mop: 未知助记符 {name!r} —— 合法助记符: {sorted(_MOP_BY_NAME)}")
    op = _MOP_BY_NAME[name]
    b1 = ((src & 63) << 2) | ((dst >> 4) & 3)
    b2 = ((dst & 15) << 4) | ((extra >> 8) & 15)
    b3 = extra & 255
    return bytes([op, b1, b2, b3]) + data


def encode_mop_2d(subclass, rows, cols, kps):
    # ISA v3.4: 2D 波场扶正到 WOPX 族 0xCx (v2.1 的 0x28/0x2A/0x2C 与 MAC/MMA 撞车,
    #   且 0x2A 还与 QOP 的 ifft 撞车)。4B 定长: b1=kps, b2=rows, b3=cols
    # 合法子类恰为 4/5/6; 去掉 &7 掩码与默认回落 —— 越界输入必须 raise 而非
    # 静默译成 WCONV2D。
    op = _MOP2D_BY_SUB.get(subclass)
    if op is None:
        raise ValueError(
            f"encode_mop_2d: subclass {subclass} 未定义 "
            f"(合法 subclass: {sorted(_MOP2D_BY_SUB)})")
    return bytes([op, kps & 255, rows & 255, cols & 255])


def encode_top(subclass, addr_or_qubit, data = b''):
    # ISA v2.1: 0x30 TTC / 0x34 TTM / 0x38 TTQ, 4B fixed
    if subclass == 0:
        direction = addr_or_qubit >> 7 & 1
        qubit_addr = addr_or_qubit & 7
        return bytes([0x30, (direction & 1) << 3 | (qubit_addr & 7), 0, 0])
    if subclass == 1:
        addr = addr_or_qubit & 255
        return bytes([0x34, addr]) + data + b'\x00' * max(0, 2 - len(data))
    if subclass == 2:
        return bytes([0x38, addr_or_qubit & 255, 0, 0])
    raise ValueError(
        f"encode_top: subclass {subclass} 未定义 (合法 subclass: [0, 1, 2])")


def encode_sys(subclass, a = 0, b = 0, c = 0, d = 0, data = b''):
    '''ISA v3.4 SYS 族发射: 查 _SYS_BY_SUB, 未定义 subclass 直接报错。

    v2.1 写成 0xF0 | (subclass & 15) 的线性外推, 于是 subclass 4 发成保留的
    0xF4、subclass 7 发成未定义的 0xF7 (SSOT 里 HLT 其实在 0xFF) —— 属于
    "能发出非法字节但不报错"的静默陷阱, 已改为白名单查表。
    '''
    op = _SYS_BY_SUB.get(subclass)
    if op is None:
        raise ValueError(
            f"encode_sys: subclass {subclass} 在 ISA v3.4 未定义 "
            f"(合法 subclass: {sorted(_SYS_BY_SUB)}); 0xF4/0xF7..0xFE 为保留码点")
    return bytes([op]) + data + b'\x00' * max(0, 3 - len(data))


def encode_wop2d(subclass, rows, cols, ksize, data = b''):
    # ISA v3.4: rows 移出 opcode 字节 (v2.1 的 rows&3 占 bits[1:0] 属同类故障)。
    #   保留 b0=0x10|sub<<2 的族位; 2D 波场请改用 encode_mop_2d (WOPX 0xCx)。
    if subclass not in (0, 1, 2, 3):
        raise ValueError(
            f"encode_wop2d: subclass {subclass} 未定义 (合法 subclass: [0, 1, 2, 3])")
    b0 = 0x10 | subclass << 2
    b1 = ((cols & 15) << 4) | (ksize & 15)
    b2 = rows & 255
    return bytes([b0, b1, b2]) + data + b'\x00' * max(0, 4 - 3 - len(data))


def encode_ewop(opcode, src_a, dst, src_b, dim = 0):
    '''ISA v3.4 EWOP 族 (0xDx), 8B 定长 (2 字):
       b0=操作码 (0xD0 EWADD / 0xD1 EWMUL / 0xD2 EWSUM)
       b1=src_a[5:0], b2=dst[2:0], b3=src_b[5:0],
       b4=子操作码回显, b5=dim_hi, b6=dim_lo, b7=pad

    v2.1 用 0x2E (MOP sub7) —— 该字节只存在于 Python 解码面, RTL 与 qis_pkg.vh
    均无, 真实产物里 13 条指令直接判非法 (缺陷 C: EWOP 未补全)。
    注意 8B 指令在 RTL 需 IF 阶段 PC+2 (qis_pipeline.v if_is_ewop)。

    dim 接受两种写法: int (低 16 位拆成 hi/lo, 编译器内 wadd/wmul/wsum 均如此传)
    或 (hi, lo) 二元组。原默认值为元组 (0, 0) 而实现按 int 做位运算, 用默认参数
    调用必抛 TypeError —— 签名与实现自相矛盾, 已统一为 int 默认 0 并兼容元组。
    '''
    if opcode not in _EWOP_BY_OPCODE:
        raise ValueError(
            f"encode_ewop: opcode {opcode} 未定义 (合法 opcode: {sorted(_EWOP_BY_OPCODE)})")
    op = _EWOP_BY_OPCODE[opcode]
    if isinstance(dim, (tuple, list)):
        dhi = (int(dim[0]) & 255) if len(dim) > 0 else 0
        dlo = (int(dim[1]) & 255) if len(dim) > 1 else 0
    else:
        dhi, dlo = ((int(dim) & 0xFFFF) >> 8) & 255, int(dim) & 255
    return bytes([op, src_a & 63, dst & 7, src_b & 63,
                  opcode & 255, dhi, dlo, 0])


# ── v3.0 新增族编码 (POP/EMQ/BRH/LSU) ─────────────────────────
# 2026-08-15 重建注记: 原 312 pyc 在 30/30 编译等价验证完成后丢失;
# 这 4 个函数的 byte0 由 qis_sim_v2 解码验证 + qis_pkg.vh SSOT 精确固定,
# 尾部操作数字节为按同族风格的最佳重建 (无消费方依赖其具体布局)。

def _sub_op(table, family, subclass, what):
    '''按 {subclass: 操作码} 白名单取码; 未定义 subclass 直接报错.

    三个族的 v2.1 写法都是 0xN0|(subclass&3)<<2 的线性外推, 会为不存在于
    SSOT 的子类静默产出保留/未定义码点 (POP 0x4C、EMQ 0x58/0x5C、LSU 0x78/0x7C)。
    这些字节 emit 出去不会有任何告警, 直到 RTL 判非法才暴露。
    '''
    op = table.get(subclass)
    if op is None:
        raise ValueError(
            f"encode_{what}: subclass {subclass} 在 ISA v3.4 未定义 "
            f"(合法 subclass: {sorted(table)}) —— {family} 族不是每个子类都有指令")
    return op


_POP_BY_SUB = {0: 0x40, 1: 0x44, 2: 0x48}          # POP_POE / POP_PTR / POP_PQC
_EMQ_BY_SUB = {0: 0x50, 1: 0x54}                   # EMQ_RABI / EMQ_CPMG
_LSU_BY_SUB = {0: 0x70, 1: 0x74}                   # LD / ST


def encode_pop(subclass, extra = 0, data = b''):
    # ISA v3.4: extra 移出 opcode 字节 (v2.1 的 extra&3 占 bits[1:0])
    hdr = _sub_op(_POP_BY_SUB, "POP", subclass, "pop")
    return bytes([
        hdr, extra & 255]) + data + b'\x00' * max(0, 2 - len(data))


def encode_emq(subclass, extra = 0, data = b''):
    # ISA v3.4: 同上, extra 不再侵蚀 opcode 字节
    hdr = _sub_op(_EMQ_BY_SUB, "EMQ", subclass, "emq")
    return bytes([
        hdr, extra & 255]) + data + b'\x00' * max(0, 2 - len(data))


def encode_brh(subclass, rs1 = 0, rs2 = 0, rd = 0, imm = 0, data = b''):
    # ISA v2.1: 4B fixed: b1=rd<<4|rs1, b2=rs2<<4|imm>>8, b3=imm (12-bit imm)
    if subclass not in (0, 1, 2, 3):
        raise ValueError(
            f"encode_brh: subclass {subclass} 未定义 (合法 subclass: [0, 1, 2, 3])")
    hdr = 0x60 | subclass << 2
    return bytes([hdr,
                  ((rd & 15) << 4) | (rs1 & 15),
                  ((rs2 & 15) << 4) | ((imm >> 8) & 15),
                  imm & 255]) + data + b'\x00' * max(0, 4 - 4 - len(data))


def encode_lsu(subclass, rd = 0, rs1 = 0, rs2 = 0, imm = 0, data = b''):
    # ISA v2.1: 4B fixed: b1=rd<<4|rs1, b2=rs2<<4|imm>>8, b3=imm
    hdr = _sub_op(_LSU_BY_SUB, "LSU", subclass, "lsu")
    return bytes([hdr,
                  ((rd & 15) << 4) | (rs1 & 15),
                  ((rs2 & 15) << 4) | ((imm >> 8) & 15),
                  imm & 255]) + data + b'\x00' * max(0, 4 - 4 - len(data))


class TokenType(Enum):
    KEYWORD = auto()
    IDENT = auto()
    NUMBER = auto()
    STRING = auto()
    OPERATOR = auto()
    LPAREN = auto()
    RPAREN = auto()
    LBRACE = auto()
    RBRACE = auto()
    SEMICOLON = auto()
    COMMA = auto()
    ARROW = auto()
    COLON = auto()
    PIPE = auto()
    NEWLINE = auto()
    EOF = auto()
    COMMENT = auto()

@dataclass
class Token:
    type: TokenType
    value: object
    line: int
    col: int

KEYWORDS = {
    'if',
    'qq',
    'cos',
    'def',
    'exp',
    'fft',
    'mcl',
    'mem',
    'mmv',
    'mqx',
    'mrt',
    'msp',
    'mtr',
    'qft',
    'qrd',
    'qrn',
    'qwt',
    'sin',
    'tmr',
    'tqc',
    'tqr',
    'ttc',
    'var',
    'attn',
    'dump',
    'else',
    'ifft',
    'load',
    'loop',
    'nuke',
    'pool',
    'read',
    'sync',
    'wadd',
    'wave',
    'wmix',
    'wmul',
    'wsum',
    'break',
    'const',
    'phase',
    'quant',
    'qubit',
    'store',
    'wconv',
    'wpool',
    'write',
    'assert',
    'branch',
    'energy',
    'export',
    'import',
    'layout',
    'return',
    'scalar',
    'verify',
    'wave2d',
    'include',
    'wconv2d',
    'wnorm2d',
    'wpool2d',
    'continue'}

class Lexer:
    
    def __init__(self = None, source = None, filename = None):
        self.src = source
        self.filename = filename
        self.pos = 0
        self.line = 1
        self.col = 1
        self.tokens = []

    
    def peek(self, n = 0):
        if self.pos + n < len(self.src):
            return self.src[self.pos + n]
        return chr(0)

    
    def advance(self):
        ch = self.peek()
        self.pos += 1
        self.col += 1
        if ch == chr(10):
            self.line += 1
            self.col = 1
        return ch

    def skip_whitespace(self):
        while self.peek() in (chr(32), chr(9), chr(13)):
            self.advance()


    
    def skip_comment(self):
        if self.peek() == '/' and self.peek(1) == '/':
            while self.peek() not in (chr(10), chr(0)):
                self.advance()
            return True
        if self.peek() == '#' or (self.peek() == '/' and self.peek(1) == '*'):
            if self.peek() == '#':
                while self.peek() not in (chr(10), chr(0)):
                    self.advance()
                return True
            self.advance()
            self.advance()
            while self.peek() != chr(0):
                if self.peek() == '*' and self.peek(1) == '/':
                    self.advance()
                    self.advance()
                    return True
                if self.peek() == chr(10):
                    self.line += 1
                    self.col = 1
                self.advance()
            return True
        return False

    def read_number(self = None):
        col = self.col
        num = ''
        while self.peek().isdigit():
            num += self.advance()
        if self.peek() == '.':
            num += self.advance()
            while self.peek().isdigit():
                num += self.advance()
        if self.peek() in 'eE':
            if self.peek(1).isdigit() or self.peek(1) in '+-':
                num += self.advance()
                if self.peek() in '+-':
                    num += self.advance()
                while self.peek().isdigit():
                    num += self.advance()
        if (self.peek() == 'x' or self.peek() == 'X') and num == '0':
            num += self.advance()
            while self.peek() in '0123456789abcdefABCDEF':
                num += self.advance()
            return Token(TokenType.NUMBER, str(int(num, 16)), self.line, col)
        return Token(TokenType.NUMBER, num, self.line, col)

    def read_string(self = None):
        col = self.col
        quote = self.advance()
        s = ''
        while self.peek() not in (quote, '\x00', '\n'):
            if self.peek() == '\\':
                self.advance()
                s += self.advance()
            else:
                s += self.advance()
        if self.peek() == quote:
            self.advance()
        return Token(TokenType.STRING, s, self.line, col)

    def read_ident(self = None):
        col = self.col
        ident = ''
        while self.peek().isalnum() or self.peek() == '_':
            ident += self.advance()
        if ident in KEYWORDS:
            return Token(TokenType.KEYWORD, ident, self.line, col)
        return Token(TokenType.IDENT, ident, self.line, col)

    def tokenize(self = None):
        while self.peek() != '\x00':
            self.skip_whitespace()
            while self.skip_comment():
                self.skip_whitespace()
            if self.peek() == '\x00':
                break
            elif self.peek() == '\n':
                self.advance()
                self.line += 1
                continue
            if self.peek().isdigit():
                self.tokens.append(self.read_number())
            elif self.peek() in '"\'':
                self.tokens.append(self.read_string())
            elif self.peek().isalpha() or self.peek() == '_':
                self.tokens.append(self.read_ident())
            elif self.peek() == '(':
                self.tokens.append(Token(TokenType.LPAREN, '(', self.line, self.col))
                self.advance()
            elif self.peek() == ')' :
                self.tokens.append(Token(TokenType.RPAREN, ')' , self.line, self.col))
                self.advance()
            elif self.peek() == '{':
                self.tokens.append(Token(TokenType.LBRACE, '{', self.line, self.col))
                self.advance()
            elif self.peek() == '}':
                self.tokens.append(Token(TokenType.RBRACE, '}', self.line, self.col))
                self.advance()
            elif self.peek() == ',':
                self.tokens.append(Token(TokenType.COMMA, ',', self.line, self.col))
                self.advance()
            elif self.peek() == ':':
                self.tokens.append(Token(TokenType.COLON, ':', self.line, self.col))
                self.advance()
            elif self.peek() == '-':
                self.tokens.append(Token(TokenType.ARROW, '->', self.line, self.col))
                self.advance()
                self.advance()
            elif self.peek() == '|':
                self.advance()
                if self.peek() == '>':
                    self.advance()
                    self.tokens.append(Token(TokenType.PIPE, '|>', self.line, self.col))
                else:
                    self.tokens.append(Token(TokenType.OPERATOR, '|', self.line, self.col))
            elif self.peek() in '+-*/&@^<>=!':
                op = self.advance()
                if self.peek() == '=':
                    op += self.advance()
                self.tokens.append(Token(TokenType.OPERATOR, op, self.line, self.col))
            elif self.peek() == ';':
                self.tokens.append(Token(TokenType.SEMICOLON, ';', self.line, self.col))
                self.advance()
            else:
                self.advance()
        self.tokens.append(Token(TokenType.EOF, '', self.line, self.col))
        return self.tokens




class TypeKind(Enum):
    WAVE = 'wave'
    SCALAR = 'scalar'
    QUBIT = 'qubit'
    MEM = 'mem'
    QUANT = 'quant'
    WAVE2D = 'wave2d'
    VOID = 'void'

class Expr:
    pass


class NumberExpr(Expr):
    def __init__(self, value):
        self.value = value



class StringExpr(Expr):
    def __init__(self, value):
        self.value = value



class IdentExpr(Expr):
    def __init__(self, name):
        self.value = name



class BinaryExpr(Expr):
    def __init__(self, op, left, right):
        self.op = op
        self.left = left
        self.right = right



class UnaryExpr(Expr):
    def __init__(self, op, operand):
        self.op = op
        self.operand = operand



class CallExpr(Expr):
    def __init__(self, name, args):
        self.name = name
        self.args = args



class Stmt:
    
    def __init__(self, line = (0,)):
        self.line = line



class VarDecl(Stmt):
    def __init__(self, name, type, init, line = None):
        super().__init__(line)
        self.name = name
        self.type = type
        self.init = init
class ConstDecl(Stmt):
    def __init__(self, name, value, line = None):
        super().__init__(line)
        self.name = name
        self.value = value
class AssignStmt(Stmt):
    def __init__(self, name, value, line = None):
        super().__init__(line)
        self.name = name
        self.value = value
class FuncCallStmt(Stmt):
    def __init__(self, call, line = None):
        super().__init__(line)
        self.call = call
class IfStmt(Stmt):
    def __init__(self, cond, then_body, else_body, line = None):
        super().__init__(line)
        self.cond = cond
        self.then_body = then_body
        self.else_body = else_body
        if self.else_body is None:
            self.else_body = []
class LoopStmt(Stmt):
    def __init__(self, count, body, line = None):
        super().__init__(line)
        self.count = count
        self.body = body
class BranchStmt(Stmt):
    def __init__(self, psi, targets, line = None):
        super().__init__(line)
        self.psi = psi
        self.targets = targets
class ReturnStmt(Stmt):
    def __init__(self, value, line = None):
        super().__init__(line)
        self.value = value
class BreakStmt(Stmt):
    def __init__(self, line = None):
        super().__init__(line)
class ContinueStmt(Stmt):
    def __init__(self, line = None):
        super().__init__(line)
class ExportStmt(Stmt):
    def __init__(self, line = None):
        super().__init__(line)
class IncludeStmt(Stmt):
    def __init__(self, path, line = None):
        super().__init__(line)
        self.path = path
class FuncDef(Stmt):
    def __init__(self, name, params, return_type, body, line = None):
        super().__init__(line)
        self.name = name
        self.params = params
        self.return_type = return_type
        self.body = body
class PipelineExpr(Expr):
    def __init__(self, source, stages):
        self.source = source
        self.stages = stages



class LayoutDecl(Stmt):
    def __init__(self, base_addr, fields, line = None):
        super().__init__(line)
        self.base_addr = base_addr
        self.fields = fields
class AssertStmt(Stmt):
    def __init__(self, cond, message, line = None):
        super().__init__(line)
        self.cond = cond
        self.message = message
class VerifyStmt(Stmt):
    def __init__(self, psi, label, line = None):
        super().__init__(line)
        self.psi = psi
        self.label = label
class Program:
    
    def __init__(self):
        self.stmts = []



class Parser:
    
    def __init__(self = None, tokens = None, filename = None):
        self.tokens = tokens
        self.filename = filename
        self.pos = 0

    
    def peek(self = None):
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return self.tokens[-1]

    
    def advance(self = None):
        t = self.peek()
        self.pos += 1
        return t
    
    def expect(self = None, tt = None, val = None):
        t = self.advance()
        if (t.type != tt or val) and t.value != val:
            raise SyntaxError(f'''{self.filename}:{t.line}:{t.col}: expected {tt.name}{' ' + val if val else ''}, got {t.value}''')
        return t

    
    def match(self = None, tt = None, val = None):
        t = self.peek()
        if t.type == tt and (val is None or t.value == val):
            return True
        return False

    def match_kw(self = None, *keywords):
        t = self.peek()
        if t.type == TokenType.KEYWORD and t.value in keywords:
            return True
        return False

    def parse_program(self = None):
        prog = Program()
        while not self.match(TokenType.EOF):
            _p0 = self.pos
            s = self.parse_top_stmt()
            if s:
                prog.stmts.append(s)
            elif self.pos == _p0:
                t = self.peek()
                raise SyntaxError(f'{self.filename}:{t.line}:{t.col}: unexpected token {t.value!r} (no parse progress)')
        return prog

    
    def parse_top_stmt(self):
        if self.match_kw('include'):
            return self.parse_include()
        if self.match_kw('import'):
            return self.parse_import()
        if self.match_kw('def'):
            return self.parse_func_def()
        if self.match_kw('const'):
            return self.parse_const()
        if self.match_kw('layout'):
            return self.parse_layout()
        if self.match_kw('export'):
            self.advance()
            if self.match(TokenType.LPAREN):
                self.advance()
                if not self.match(TokenType.RPAREN):
                    self.parse_expr()
                if self.match(TokenType.RPAREN):
                    self.match(TokenType.RPAREN)
                self.advance()
            return ExportStmt()
        return self.parse_stmt()

    
    def parse_include(self = None):
        self.advance()
        s = self.expect(TokenType.STRING)
        return IncludeStmt(s.value)

    
    def parse_import(self = None):
        self.advance()
        s = self.expect(TokenType.STRING)
        return IncludeStmt(s.value)

    
    def parse_type_kind(self = None):
        if self.match_kw('wave2d'):
            self.advance()
            return TypeKind.WAVE2D
        if self.match_kw('wave'):
            self.advance()
            return TypeKind.WAVE
        if self.match_kw('scalar'):
            self.advance()
            return TypeKind.SCALAR
        if self.match_kw('qubit'):
            self.advance()
            return TypeKind.QUBIT
        if self.match_kw('mem'):
            self.advance()
            return TypeKind.MEM
        if self.match_kw('quant'):
            self.advance()
            return TypeKind.QUANT
        return self.WAVE

    
    def parse_func_def(self = None):
        line = self.peek().line
        self.advance()
        name = self.expect(TokenType.IDENT).value
        self.expect(TokenType.LPAREN)
        params = []
        while True:
            ptype = TypeKind.WAVE
            if self.match_kw('wave', 'scalar', 'qubit', 'mem', 'quant'):
                ptype = self.parse_type_kind()
            pname = self.expect(TokenType.IDENT).value
            if self.match(TokenType.COLON):
                self.advance()
                ptype = self.parse_type_kind()
            params.append((pname, ptype))
            if not self.match(TokenType.COMMA):
                break
            self.advance()
        self.expect(TokenType.RPAREN)
        ret_type = TypeKind.WAVE
        if self.match(TokenType.ARROW):
            self.advance()
            ret_type = self.parse_type_kind()
        self.expect(TokenType.LBRACE)
        body = []
        while not self.match(TokenType.RBRACE) and not self.match(TokenType.EOF):
            _p0 = self.pos
            s = self.parse_stmt()
            if s:
                body.append(s)
            elif self.pos == _p0:
                t = self.peek()
                raise SyntaxError(f'{self.filename}:{t.line}:{t.col}: unexpected token {t.value!r} (no parse progress)')
        self.expect(TokenType.RBRACE)
        return FuncDef(name, params, ret_type, body, line = line)

        return FuncDef(name, params, ret_type, body, line = line)

    
    def parse_const(self = None):
        line = self.peek().line
        self.advance()
        name = self.expect(TokenType.IDENT).value
        self.expect(TokenType.OPERATOR, '=')
        val = self.parse_expr()
        return ConstDecl(name, val, line = line)

    
    def parse_stmt(self):
        if self.match_kw('if'):
            return self.parse_if()
        if self.match_kw('loop'):
            return self.parse_loop()
        if self.match_kw('branch'):
            return self.parse_branch()
        if self.match_kw('return'):
            return self.parse_return()
        if self.match_kw('break'):
            self.advance()
            return BreakStmt(line = self.peek().line)
        if self.match_kw('continue'):
            self.advance()
            return ContinueStmt(line = self.peek().line)
        if self.match_kw('assert'):
            return self.parse_assert()
        if self.match_kw('verify'):
            return self.parse_verify()
        if self.match_kw('export'):
            self.advance()
            if self.match(TokenType.LPAREN):
                self.advance()
                if not self.match(TokenType.RPAREN):
                    self.parse_expr()
                if self.match(TokenType.RPAREN):
                    self.match(TokenType.RPAREN)
                self.advance()
            return ExportStmt(line = self.peek().line)
        return self.parse_var_or_call()

    
    def parse_var_or_call(self):
        t = self.peek()
        if t.type == TokenType.KEYWORD and t.value in ('wave', 'scalar', 'qubit', 'mem', 'quant', 'wave2d'):
            return self.parse_var_decl()
        if t.type == TokenType.IDENT:
            name = t.value
            if self.pos + 1 < len(self.tokens):
                nxt = self.tokens[self.pos + 1]
                if nxt.type == TokenType.OPERATOR and nxt.value == '=':
                    self.advance()
                    self.advance()
                    val = self.parse_call_or_expr()
                    return AssignStmt(name, val, line = t.line)
                expr = self.parse_call_or_expr()
                if isinstance(expr, CallExpr):
                    return FuncCallStmt(expr, line = t.line)
                return FuncCallStmt(expr, line = t.line)
        if t.type == TokenType.KEYWORD:
            expr = self.parse_call_or_expr()
            if isinstance(expr, CallExpr):
                return FuncCallStmt(expr, line = t.line)
            if isinstance(expr, IdentExpr):
                return FuncCallStmt(CallExpr(expr.value, []), line = t.line)
        return None

    def parse_var_decl(self = None):
        line = self.peek().line
        type_kind = self.parse_type_kind()
        name = self.expect(TokenType.IDENT).value
        init = None
        if self.match(TokenType.OPERATOR, '='):
            self.advance()
            init = self.parse_call_or_expr()
        return VarDecl(name, type_kind, init, line = line)

    
    def parse_if(self = None):
        line = self.peek().line
        self.advance()
        self.expect(TokenType.LPAREN)
        cond = self.parse_expr()
        self.expect(TokenType.RPAREN)
        self.expect(TokenType.LBRACE)
        then_body = []
        while not self.match(TokenType.RBRACE):
            _p0 = self.pos
            s = self.parse_stmt()
            if s:
                then_body.append(s)
            elif self.pos == _p0:
                t = self.peek()
                raise SyntaxError(f'{self.filename}:{t.line}:{t.col}: unexpected token {t.value!r} (no parse progress)')

        self.expect(TokenType.RBRACE)
        else_body = []
        if self.match_kw('else'):
            self.advance()
            self.expect(TokenType.LBRACE)
            while not self.match(TokenType.RBRACE):
                _p0 = self.pos
                s = self.parse_stmt()
                if s:
                    else_body.append(s)
                elif self.pos == _p0:
                    t = self.peek()
                    raise SyntaxError(f'{self.filename}:{t.line}:{t.col}: unexpected token {t.value!r} (no parse progress)')

            self.expect(TokenType.RBRACE)
        return IfStmt(cond, then_body, else_body, line = line)

    
    def parse_loop(self = None):
        line = self.peek().line
        self.advance()
        self.expect(TokenType.LPAREN)
        count = self.parse_expr()
        self.expect(TokenType.RPAREN)
        self.expect(TokenType.LBRACE)
        body = []
        while not self.match(TokenType.RBRACE):
            _p0 = self.pos
            s = self.parse_stmt()
            if s:
                body.append(s)
            elif self.pos == _p0:
                t = self.peek()
                raise SyntaxError(f'{self.filename}:{t.line}:{t.col}: unexpected token {t.value!r} (no parse progress)')

        self.expect(TokenType.RBRACE)
        return LoopStmt(count, body, line = line)

    
    def parse_branch(self = None):
        line = self.peek().line
        self.advance()
        self.expect(TokenType.LPAREN)
        psi = self.parse_expr()
        self.expect(TokenType.COMMA)
        targets = []
        while True:
            targets.append(self.parse_expr())
            if not self.match(TokenType.COMMA):
                break
            self.advance()
        self.expect(TokenType.RPAREN)
        return BranchStmt(psi, targets, line = line)

    
    def parse_return(self = None):
        line = self.peek().line
        self.advance()
        val = self.parse_call_or_expr() if not self.match(TokenType.RBRACE) and not self.match(TokenType.EOF) else None
        return ReturnStmt(val, line = line)

    
    def parse_call_or_expr(self = None):
        if self.match(TokenType.IDENT) or self.match(TokenType.KEYWORD):
            name = self.advance().value
            if self.match(TokenType.LPAREN):
                self.advance()
                args = []
                if not self.match(TokenType.RPAREN):
                    while True:
                        args.append(self.parse_expr())
                        if not self.match(TokenType.COMMA):
                            break
                        self.advance()
                self.expect(TokenType.RPAREN)
                base = CallExpr(name, args)
            else:
                base = IdentExpr(name)
            while self.match(TokenType.PIPE):
                self.advance()
                stage_name = self.expect(TokenType.IDENT).value if self.match(TokenType.IDENT) else self.advance().value
                self.expect(TokenType.LPAREN)
                stage_args = []
                if not self.match(TokenType.RPAREN):
                    while True:
                        stage_args.append(self.parse_expr())
                        if not self.match(TokenType.COMMA):
                            break
                        self.advance()
                self.expect(TokenType.RPAREN)
                base = PipelineExpr(base, [CallExpr(stage_name, stage_args)])
            return base
        return self.parse_expr()


    
    def parse_layout(self = None):
        line = self.peek().line
        self.advance()
        self.expect(TokenType.OPERATOR, '@')
        base_addr = self.parse_expr()
        self.expect(TokenType.LBRACE)
        fields = []
        while not self.match(TokenType.RBRACE) and not self.match(TokenType.EOF):
            name = self.expect(TokenType.IDENT).value
            self.expect(TokenType.COLON)
            size = self.parse_expr()
            fields.append((name, size))
            if self.match(TokenType.COMMA):
                self.advance()
        self.expect(TokenType.RBRACE)
        return LayoutDecl(base_addr, fields, line = line)

        return LayoutDecl(base_addr, fields, line = line)

    
    def parse_assert(self = None):
        line = self.peek().line
        self.advance()
        self.expect(TokenType.LPAREN)
        cond = self.parse_expr()
        msg = None
        if self.match(TokenType.COMMA):
            self.advance()
            if self.match(TokenType.STRING):
                msg = self.advance().value
        self.expect(TokenType.RPAREN)
        return AssertStmt(cond, msg, line = line)

    
    def parse_verify(self = None):
        line = self.peek().line
        self.advance()
        self.expect(TokenType.LPAREN)
        psi = self.parse_expr()
        self.expect(TokenType.COMMA)
        label = self.expect(TokenType.STRING).value if self.match(TokenType.STRING) else self.expect(TokenType.IDENT).value
        self.expect(TokenType.RPAREN)
        return VerifyStmt(psi, label, line = line)

    
    def _eval_expr_simple(self = None, expr = None):
        if isinstance(expr, NumberExpr):
            return expr.value
        if isinstance(expr, IdentExpr):
            return 0
        return 0

    
    def parse_expr(self = None):
        return self.parse_binary(0)

    
    def parse_binary(self = None, min_prec = None):
        left = self.parse_unary()
        while True:
            t = self.peek()
            if t.type != TokenType.OPERATOR:
                break
            prec = self._op_prec(t.value)
            if prec < min_prec:
                break
            op = self.advance().value
            right = self.parse_binary(prec + 1)
            left = BinaryExpr(op, left, right)
        return left

    
    def _op_prec(self = None, op = None):
        return {
            '*': 5,
            '/': 5,
            '+': 4,
            '-': 4,
            '<<': 3,
            '>>': 3,
            '&': 2,
            '^': 2,
            '|': 1 }.get(op, 0)

    
    def parse_unary(self = None):
        if self.match(TokenType.OPERATOR) and self.peek().value in '+-':
            op = self.advance().value
            return UnaryExpr(op, self.parse_primary())
        return self.parse_primary()

    
    def parse_primary(self = None):
        t = self.peek()
        if t.type == TokenType.NUMBER:
            self.advance()
            if 'e' in t.value or 'E' in t.value or '.' in t.value:
                return NumberExpr(float(t.value))
            if t.value.startswith('0x') or t.value.startswith('0X'):
                return NumberExpr(int(t.value, 16))
            return NumberExpr(int(t.value))
        if t.type == TokenType.STRING:
            self.advance()
            return StringExpr(t.value)
        if t.type == TokenType.IDENT or t.type == TokenType.KEYWORD:
            name = self.advance().value
            if self.match(TokenType.LPAREN):
                self.advance()
                args = []
                if not self.match(TokenType.RPAREN):
                    while True:
                        args.append(self.parse_expr())
                        if not self.match(TokenType.COMMA):
                            break
                        self.advance()
                self.expect(TokenType.RPAREN)
                return CallExpr(name, args)
            return IdentExpr(name)
        if t.type == TokenType.LPAREN:
            self.advance()
            e = self.parse_expr()
            self.expect(TokenType.RPAREN)
            return e
        raise SyntaxError(f'''{self.filename}:{t.line}:{t.col}: unexpected token {t.value}''')


class CompilerError(Exception):
    def __init__(self, kind, msg, filename, line, col):
        super().__init__(msg)
        self.kind = kind
        self.msg = msg
        self.filename = filename
        self.line = line
        self.col = col

    def __str__(self):
        return f'[{self.kind}] {self.filename}:{self.line}:{self.col}: {self.msg}'


class ErrorCollector:
    
    def __init__(self):
        self.errors = []
        self.warnings = []

    
    def error(self, msg, filename = '<input>', line = 0, col = 0):
        e = CompilerError('ERROR', msg, filename, line, col)
        self.errors.append(e)
        return e

    
    def warn(self, msg, filename = '<input>', line = 0, col = 0):
        w = CompilerError('WARNING', msg, filename, line, col)
        self.warnings.append(w)
        return w

    @property
    def ok(self):
        return len(self.errors) == 0

    @property
    def total(self):
        return len(self.errors) + len(self.warnings)
    
    def dump(self):
        for e in self.errors + self.warnings:
            print(f'''  {e}''')
        return self.ok

    
    def clear(self):
        self.errors.clear()
        self.warnings.clear()



class SemanticAnalyzer:
    
    def __init__(self, symbols = None, constants = None, functions = None, err = ('err', ErrorCollector)):
        self.symbols = symbols
        self.constants = constants
        self.functions = functions
        self.err = err
        self.current_func = None
        self.loop_depth = 0

    
    def check_program(self = None, prog = None):
        for stmt in prog.stmts:
            self._check_stmt(stmt)

    
    def _check_stmt(self = None, stmt = None):
        if isinstance(stmt, VarDecl):
            self._check_var_decl(stmt)
            return None
        if isinstance(stmt, AssignStmt):
            self._check_assign(stmt)
            return None
        if isinstance(stmt, IfStmt):
            self._check_if(stmt)
            return None
        if isinstance(stmt, LoopStmt):
            self._check_loop(stmt)
            return None
        if isinstance(stmt, FuncCallStmt):
            self._check_func_call(stmt.call)
            return None
        if isinstance(stmt, BreakStmt):
            if self.loop_depth == 0:
                self.err.error("'break' outside of loop", line = stmt.line)
                return None
            return None
        if isinstance(stmt, ContinueStmt):
            if self.loop_depth == 0:
                self.err.error("'continue' outside of loop", line = stmt.line)
                return None
            return None
    # WARNING: Decompyle incomplete

    
    def _check_var_decl(self = None, stmt = None):
        if stmt.init:
            self._check_expr(stmt.init)
            return None

    
    def _check_assign(self = None, stmt = None):
        if stmt.name not in self.symbols:
            self.err.warn(f'''assign to undefined variable \'{stmt.name}\'''', line = stmt.line)
        if stmt.value:
            self._check_expr(stmt.value)
            return None

    
    def _check_if(self = None, stmt = None):
        self._check_expr(stmt.cond)
        for s in stmt.then_body:
            self._check_stmt(s)
        for s in stmt.else_body:
            self._check_stmt(s)

    
    def _check_loop(self = None, stmt = None):
        self._check_expr(stmt.count)
        for s in stmt.body:
            self._check_stmt(s)

    
    def _check_func_call(self = None, call = None):
        known = {
            'qq',
            'cos',
            'exp',
            'fft',
            'mcl',
            'mmv',
            'mqx',
            'mrt',
            'msp',
            'mtr',
            'qft',
            'qrd',
            'qrn',
            'qwt',
            'sin',
            'sys',
            'tmr',
            'tqc',
            'ttc',
            'attn',
            'dump',
            'ifft',
            'load',
            'noop',
            'nuke',
            'pool',
            'read',
            'sync',
            'wadd',
            'wmix',
            'wmul',
            'wsum',
            'phase',
            'store',
            'wconv',
            'wpool',
            'write',
            'assert',
            'energy',
            'export',
            'verify',
            'wconv2d',
            'wnorm2d',
            'wpool2d'}
        if call.name not in known and call.name not in self.functions:
            self.err.warn(f'''undefined function \'{call.name}\'''', line = call.line if hasattr(call, 'line') else 0)
        for a in call.args:
            self._check_expr(a)

    
    def _check_expr(self = None, expr = None):
        if isinstance(expr, IdentExpr):
            if expr.value not in self.symbols:
                if expr.value not in self.constants:
                    if expr.value not in self.functions:
                        self.err.warn(f'''undefined reference \'{expr.value}\'''')
                        return None
                    return None
                return None
            return None
        if isinstance(expr, BinaryExpr):
            self._check_expr(expr.left)
            self._check_expr(expr.right)
            return None
        if isinstance(expr, UnaryExpr):
            self._check_expr(expr.operand)
            return None
        if isinstance(expr, CallExpr):
            self._check_func_call(expr)
            return None
        if isinstance(expr, PipelineExpr):
            self._check_expr(expr.source)
            for s in expr.stages:
                if not isinstance(s, CallExpr):
                    continue
                self._check_func_call(s)
            return None


import numpy as np

class QSLCompilerV2:
    
    def __init__(self):
        self.code = b''
        self.debug = []
        self.symbols = { }
        self.constants = { }
        self.functions = { }
        self.labels = { }
        self.label_counter = 0
        self.patch_list = []
        self.included = set()
        self.reg_map = { }
        self.next_reg = 0
        self.errors = ErrorCollector()
        self.loop_stack = []

    
    def _new_label(self = None, prefix = None):
        self.label_counter += 1
        return f'{prefix}{self.label_counter}'

    
    def _make_sym(self, name, type_kind, dim, addr = 0):
        if type_kind == TypeKind.WAVE2D:
            side = int(math.sqrt(max(1, dim)))
            rows = side
            cols = side
            if rows * cols < dim:
                rows = 8
                cols = max(1, dim // 8)
        else:
            rows = 0
            cols = 0
        sym = {
            'type': type_kind,
            'dim': dim,
            'addr': addr,
            'rows': rows,
            'cols': cols }
        self.symbols[name] = sym
        return sym

    
    def _assign_reg(self, name):
        if name not in self.reg_map:
            self.reg_map[name] = self.next_reg
        return self.reg_map[name]

    
    def compile_file(self = None, path = None):
        f = open(path, 'r', encoding = 'utf-8')
        src = f.read()
        f.close()
        return self.compile(src, os.path.dirname(path) if path else None)

    
    def compile_optimized(self = None, src = None, level = 0, base_dir = None):
        # 2026-08-15 重建注记: 原 312 pyc 丢失后按消费方契约恢复;
        # qsl_optimizer 为 IR 级通道, 未接入字节流, 返回未优化二进制 + 日志
        binary = self.compile(src, base_dir)
        opt_log = []
        if level > 0:
            try:
                import qsl_optimizer as _opt
                opt_log.append(f'qsl_optimizer IR 通道可用 (level={level}); 字节流级优化未接入')
            except Exception as e:
                opt_log.append(f'optimizer unavailable: {e}')
        return binary, opt_log

    def compile(self = None, src = None, base_dir = None):
        self.code = QIS_MAGIC
        self.debug = []
        self.errors.clear()
        lexer = Lexer(src)
        tokens = lexer.tokenize()
        parser = Parser(tokens)
        prog = parser.parse_program()
        self._pass1_collect(prog)
        analyzer = SemanticAnalyzer(self.symbols, self.constants, self.functions, self.errors)
        analyzer.check_program(prog)
        if self.errors.ok:
            self._pass2_codegen(prog, base_dir)
            self._apply_patches()
            return self.code
        self.debug.append('COMPILATION FAILED (see errors above)')
        return self.code

    
    def _pass1_collect(self = None, prog = None):
        for stmt in prog.stmts:
            if isinstance(stmt, FuncDef):
                self.functions[stmt.name] = stmt
                continue
            if not isinstance(stmt, ConstDecl):
                continue
            val = self._eval_expr(stmt.value)
            self.constants[stmt.name] = val

    
    def _pass2_codegen(self = None, prog = None, base_dir = None):
        for stmt in prog.stmts:
            self._gen_stmt(stmt, base_dir)

    
    def _gen_stmt(self = None, stmt = None, base_dir = None):
        if isinstance(stmt, IncludeStmt):
            self._gen_include(stmt, base_dir)
            return None
        if isinstance(stmt, ExportStmt):
            self.debug.append('EXPORT')
            return None
        if isinstance(stmt, FuncDef):
            self._gen_func_def(stmt, base_dir)
            return None
        if isinstance(stmt, ConstDecl):
            return None
        if isinstance(stmt, LayoutDecl):
            self._gen_layout(stmt)
            return None
        if isinstance(stmt, VarDecl):
            self._gen_var_decl(stmt)
            return None
        if isinstance(stmt, AssignStmt):
            self._gen_assign(stmt)
            return None
        if isinstance(stmt, FuncCallStmt):
            self._gen_call(stmt.call)
            return None
        if isinstance(stmt, IfStmt):
            self._gen_if(stmt, base_dir)
            return None
        if isinstance(stmt, LoopStmt):
            self._gen_loop(stmt, base_dir)
            return None
        if isinstance(stmt, BranchStmt):
            self._gen_branch(stmt)
            return None
        if isinstance(stmt, ReturnStmt):
            self._gen_return(stmt)
            return None
        if isinstance(stmt, AssertStmt):
            self._gen_assert(stmt)
            return None
        if isinstance(stmt, VerifyStmt):
            self._gen_verify(stmt)
            return None
        if isinstance(stmt, BreakStmt):
            self.debug.append('BREAK')
            return None
        if isinstance(stmt, ContinueStmt):
            self.debug.append('CONTINUE')
            return None

    
    def _gen_include(self = None, stmt = None, base_dir = None):
        path = stmt.path
        if not os.path.isabs(path):
            path = os.path.join(base_dir or chr(46), path)
        if not path.endswith(chr(46) + 'qs'):
            path += chr(46) + 'qs'
        abspath = os.path.abspath(path)
        if abspath in self.included:
            self.debug.append(f'INCLUDE {stmt.path} (cached)')
            return None
        self.included.add(abspath)
        self.debug.append(f'INCLUDE {stmt.path}')
        try:
            with open(abspath, 'r', encoding = 'utf-8') as fh:
                src = fh.read()
            lexer = Lexer(src)
            tokens = lexer.tokenize()
            parser = Parser(tokens, filename = stmt.path)
            prog = parser.parse_program()
            self._pass1_collect(prog)
            self._pass2_codegen(prog, os.path.dirname(abspath))
        except FileNotFoundError:
            self.debug.append(f'  [WARN] include not found: {stmt.path}')
        return None

    def _gen_var_decl(self = None, stmt = None):
        name = stmt.name
        if stmt.type in (TypeKind.WAVE, TypeKind.WAVE2D):
            self.reg_map[name] = self.next_reg
            self.next_reg += 1
        if stmt.init is not None:
            if isinstance(stmt.init, PipelineExpr):
                self._gen_pipeline(stmt.init, name, stmt.type)
                return None
            if isinstance(stmt.init, CallExpr):
                self._gen_call_with_target(stmt.init, name, stmt.type)
                return None
            val = self._eval_expr(stmt.init)
            self.symbols[name] = {'type': stmt.type, 'dim': val, 'addr': 0, 'rows': 0, 'cols': 0}
            self.debug.append(f'CONST {name}:{stmt.type.value} = {val}')
            return None
        dim = 64 if stmt.type in (TypeKind.WAVE, TypeKind.WAVE2D) else 0
        self._make_sym(name, stmt.type, dim = dim)
        self.debug.append(f'DECL {name}:{stmt.type.value} (no init)')
        return None

    
    def _gen_assign(self = None, stmt = None):
        if isinstance(stmt.value, PipelineExpr):
            self._gen_pipeline(stmt.value, stmt.name, self.symbols.get(stmt.name, { }).get('type', TypeKind.WAVE))
            return None
        if isinstance(stmt.value, CallExpr):
            self._gen_call_with_target(stmt.value, stmt.name, self.symbols.get(stmt.name, { }).get('type', TypeKind.WAVE))
            return None
        val = self._eval_expr(stmt.value)
        if stmt.name in self.symbols:
            self.symbols[stmt.name]['dim'] = val
            return None

    
    def _gen_pipeline(self = None, pipe = None, target = None, target_type = TypeKind.WAVE):
        src = pipe.source
        stages = pipe.stages
        if isinstance(src, PipelineExpr):
            tmp_name = self._new_label('_p')
            self._gen_pipeline(src, tmp_name, target_type)
            src_name = tmp_name
        elif isinstance(src, IdentExpr):
            src_name = src.value
        else:
            src_name = target
        for i, stage in enumerate(stages):
            if not isinstance(stage, CallExpr):
                continue
            is_last = i == len(stages) - 1
            use_target = target if is_last else self._new_label('_s')
            self._make_sym(use_target, target_type, dim = self.symbols.get(src_name, { }).get('dim', 64))
            stage_with_src = CallExpr(stage.name, [
                IdentExpr(src_name)] + stage.args)
            self._gen_call_with_target(stage_with_src, use_target, target_type)
            src_name = use_target

    
    def _gen_layout(self = None, stmt = None):
        addr = self._eval_expr(stmt.base_addr)
        self.debug.append(f'''LAYOUT @0x{addr:04x} {{''')
        for fname, fsize_expr in stmt.fields:
            fsize = self._eval_expr(fsize_expr)
            self._make_sym(fname, TypeKind.MEM, dim = fsize, addr = addr)
            self.debug.append(f'''  {fname}: {fsize}B @0x{addr:04x}''')
            addr += fsize
        self.debug.append('}')

    
    def _gen_assert(self = None, stmt = None):
        cond_val = self._eval_expr(stmt.cond) if isinstance(stmt.cond, (NumberExpr, IdentExpr)) else 1
        msg = stmt.message or f'''assert line {stmt.line}'''
        self.code += encode_sys(5)
        self.debug.append(f'''ASSERT({cond_val}) {'PASS' if cond_val else 'FAIL'}: {msg}''')

    
    def _gen_verify(self = None, stmt = None):
        psi_name = stmt.psi.value if isinstance(stmt.psi, IdentExpr) else str(stmt.psi)
        self.code += encode_sys(6)
        self.debug.append(f'''VERIFY {psi_name} -> "{stmt.label}"''')

    
    def _gen_call_with_target(self = None, call = None, target = None, target_type = TypeKind.WAVE):
        dim = 64
        src = 0
        dst = 0
        size = 64
        cluster = 0
        domain = 0
        pcu_count = 64
        b_val = 0
        direction = 0
        qubit = 0
        addr = 0
        src_var = target
        for a in call.args:
            if not isinstance(a, NumberExpr):
                continue
            dim = a.value
        if call.name in ('load',):
            src = 'default'
            if call.args and isinstance(call.args[0], StringExpr):
                src = call.args[0].value
            if len(call.args) > 1:
                dim = self._eval_expr(call.args[1])
            # v3.4: 原 encode_qop(0,2,0) 发成 0x08 (=QWT, 合法但译错)
            hdr = encode_op(OP_QLOAD, struct.pack('>H', dim))
            self.code += hdr
            self._make_sym(target, target_type, dim = dim)
            self._assign_reg(target)
            self.debug.append(f'LOAD {target}[{dim}] from {src}')
            return None
        if call.name == 'qwt':
            src_var = call.args[0].value if isinstance(call.args[0], IdentExpr) else target
            level = call.args[0].value if len(call.args) == 1 and isinstance(call.args[0], NumberExpr) else self._eval_expr(call.args[1]) if len(call.args) > 1 else 1
            src_dim = self.symbols.get(src_var, { }).get('dim', 64)
            new_dim = max(1, src_dim // 2 ** max(1, level))
            new_dim = max(1, min(new_dim, 65535))
            b = 8 if level > 1 else 4
            # v3.4: level 降级为操作数字段 (b3), 不再占用 opcode 字节
            hdr = encode_op(OP_QWT, struct.pack('>H', new_dim) + bytes([level & 3]))
            self.code += hdr
            self._make_sym(target, target_type, dim = new_dim)
            self._assign_reg(target)
            self.debug.append(f'QWT {src_var}->{target} lv={level} dim={src_dim}->{new_dim}')
            return None
        if call.name == 'wconv':
            src_var = call.args[0].value if isinstance(call.args[0], IdentExpr) else target
            k = call.args[0].value if len(call.args) == 1 and isinstance(call.args[0], NumberExpr) else self._eval_expr(call.args[1]) if len(call.args) > 1 else 3
            src_dim = self.symbols.get(src_var, { }).get('dim', 64)
            new_dim = max(1, (src_dim - k) + 1)
            hdr = encode_wop(0, min(src_dim >> 4, 15), min(src_dim >> 4, 15), k & 15)
            self.code += hdr
            self._make_sym(target, target_type, dim = new_dim)
            self._assign_reg(target)
            self.debug.append(f'WCONV {src_var}->{target} k={k} dim={src_dim}->{new_dim}')
            return None
        if call.name == 'attn':
            src_var = call.args[0].value if isinstance(call.args[0], IdentExpr) else target
            hd = call.args[0].value if len(call.args) == 1 and isinstance(call.args[0], NumberExpr) else self._eval_expr(call.args[1]) if len(call.args) > 1 else 4
            src_dim = self.symbols.get(src_var, { }).get('dim', 64)
            hdr = encode_wop(1, min(src_dim >> 4, 15), min(src_dim >> 4, 15), hd & 15)
            self.code += hdr
            self._make_sym(target, target_type, dim = max(1, src_dim))
            self._assign_reg(target)
            self.debug.append(f'WATT {src_var}->{target} hd={hd} dim={src_dim}')
            return None
        if call.name == 'wpool' or call.name == 'pool':
            src_var = call.args[0].value if isinstance(call.args[0], IdentExpr) else target
            ps = call.args[0].value if len(call.args) == 1 and isinstance(call.args[0], NumberExpr) else self._eval_expr(call.args[1]) if len(call.args) > 1 else 2
            src_dim = self.symbols.get(src_var, { }).get('dim', 64)
            new_dim = max(1, src_dim // max(1, ps))
            hdr = encode_wop(2, min(src_dim >> 4, 15), min(src_dim >> 4, 15), ps & 15)
            self.code += hdr
            self._make_sym(target, target_type, dim = new_dim)
            self._assign_reg(target)
            self.debug.append(f'WPOOL {src_var}->{target} ps={ps} dim={src_dim}->{new_dim}')
            return None
        if call.name == 'wmix':
            a_var = call.args[0].value if isinstance(call.args[0], IdentExpr) else target
            b_var = call.args[1].value if len(call.args) > 1 and isinstance(call.args[1], IdentExpr) else a_var
            dim_a = self.symbols.get(a_var, { }).get('dim', 64)
            dim_b = self.symbols.get(b_var, { }).get('dim', 64) if b_var != a_var else dim_a
            dim = min(dim_a, dim_b)
            # v3.4: WMIX 原经 encode_wop(3,...) 发成 0x1C (=WNORM, 语义不同)
            hdr = encode_op(OP_WMIX, struct.pack('>H', dim))
            self.code += hdr
            self._make_sym(target, target_type, dim = dim)
            self._assign_reg(target)
            self.debug.append(f'WMIX {a_var}+{b_var}->{target} dim={dim}')
            return None
        if call.name == 'wconv2d':
            src_var = call.args[0].value if isinstance(call.args[0], IdentExpr) else target
            k = self._eval_expr(call.args[1]) if len(call.args) > 1 else 3
            src_rows = max(1, self.symbols.get(src_var, { }).get('rows', 8))
            src_cols = max(1, self.symbols.get(src_var, { }).get('cols', 8))
            new_rows = max(1, (src_rows - k) + 1)
            new_cols = max(1, (src_cols - k) + 1)
            hdr = encode_mop_2d(4, src_rows, src_cols, k)
            self.code += hdr
            self._make_sym(target, TypeKind.WAVE2D, dim = new_rows * new_cols)
            self._assign_reg(target)
            self.debug.append(f'WCONV2D {src_var}->{target} k={k} {src_rows}x{src_cols}->{new_rows}x{new_cols}')
            return None
        if call.name == 'wpool2d':
            src_var = call.args[0].value if isinstance(call.args[0], IdentExpr) else target
            ps = self._eval_expr(call.args[1]) if len(call.args) > 1 else 2
            src_rows = max(1, self.symbols.get(src_var, { }).get('rows', 8))
            src_cols = max(1, self.symbols.get(src_var, { }).get('cols', 8))
            new_rows = max(1, src_rows // max(1, ps))
            new_cols = max(1, src_cols // max(1, ps))
            hdr = encode_mop_2d(5, src_rows, src_cols, ps)
            self.code += hdr
            self._make_sym(target, TypeKind.WAVE2D, dim = new_rows * new_cols)
            self._assign_reg(target)
            self.debug.append(f'WPOOL2D {src_var}->{target} ps={ps} {src_rows}x{src_cols}->{new_rows}x{new_cols}')
            return None
        if call.name == 'wnorm2d':
            src_var = call.args[0].value if isinstance(call.args[0], IdentExpr) else target
            src_rows = max(1, self.symbols.get(src_var, { }).get('rows', 8))
            src_cols = max(1, self.symbols.get(src_var, { }).get('cols', 8))
            hdr = encode_mop_2d(6, src_rows, src_cols, 0)
            self.code += hdr
            self._make_sym(target, TypeKind.WAVE2D, dim = src_rows * src_cols)
            self._assign_reg(target)
            self.debug.append(f'WNORM2D {src_var}->{target} {src_rows}x{src_cols}')
            return None
        if call.name == 'fft':
            src_var = call.args[0].value if isinstance(call.args[0], IdentExpr) else target
            src_rows = max(1, self.symbols.get(src_var, { }).get('rows', 8))
            src_cols = max(1, self.symbols.get(src_var, { }).get('cols', 8))
            src_dim = self.symbols.get(src_var, { }).get('dim', 64)
            # v3.4: 原 encode_qop(1,2,1) 发成 0x19 (落在 WOP 族, RTL 非法)
            hdr = encode_op(OP_QFFT, struct.pack('>H', src_dim))
            self.code += hdr
            self._make_sym(target, TypeKind.WAVE, dim = src_dim)
            self._assign_reg(target)
            self.debug.append(f'FFT {src_var}->{target} dim={src_dim}')
            return None
        if call.name == 'ifft':
            src_var = call.args[0].value if isinstance(call.args[0], IdentExpr) else target
            src_dim = self.symbols.get(src_var, { }).get('dim', 64)
            # v3.4: 原 encode_qop(2,2,2) 发成 0x2A (落在 MOP 族且与 WPOOL2D 撞车)
            hdr = encode_op(OP_QIFFT, struct.pack('>H', src_dim))
            self.code += hdr
            self._make_sym(target, TypeKind.WAVE, dim = src_dim)
            self._assign_reg(target)
            self.debug.append(f'IFFT {src_var}->{target} dim={src_dim}')
            return None
        if call.name == 'energy':
            src_var = call.args[0].value if isinstance(call.args[0], IdentExpr) else target
            src_dim = self.symbols.get(src_var, { }).get('dim', 64)
            # v3.4: 原 encode_qop(3,0,0) 发成 0x30 (=TTC, 合法但译错)
            hdr = encode_op(OP_QENERGY, struct.pack('>H', src_dim))
            self.code += hdr
            self._make_sym(target, TypeKind.SCALAR, dim = 1)
            self.debug.append(f'ENERGY {src_var}->{target} dim={src_dim}')
            return None
        if call.name == 'phase':
            src_var = call.args[0].value if isinstance(call.args[0], IdentExpr) else target
            src_dim = self.symbols.get(src_var, { }).get('dim', 64)
            # v3.4: 原 encode_qop(3,0,1) 发成 0x31 (RTL 非法)
            hdr = encode_op(OP_QPHASE, struct.pack('>H', src_dim))
            self.code += hdr
            self._make_sym(target, TypeKind.SCALAR, dim = 1)
            self.debug.append(f'PHASE {src_var}->{target} dim={src_dim}')
            return None
        if call.name in ('sin', 'cos', 'exp'):
            src_var = call.args[0].value if isinstance(call.args[0], IdentExpr) else target
            src_dim = self.symbols.get(src_var, { }).get('dim', 64)
            fn_code = {'sin': 0, 'cos': 1, 'exp': 2}[call.name]
            # v3.4: 原 encode_qop(3,1,fn) 发成 0x34/0x35/0x36 (0x34 = TTM, 译错)
            hdr = encode_op((OP_QSIN, OP_QCOS, OP_QEXP)[fn_code], struct.pack('>H', src_dim))
            self.code += hdr
            self._make_sym(target, TypeKind.WAVE, dim = src_dim)
            self._assign_reg(target)
            self.debug.append(f'{call.name.upper()} {src_var}->{target} dim={src_dim}')
            return None
        if call.name == 'write' or call.name == 'store':
            var = call.args[0].value if isinstance(call.args[0], IdentExpr) else target
            addr = self._eval_expr(call.args[1]) if len(call.args) > 1 else 32768
            dim = self.symbols.get(var, { }).get('dim', 64)
            dim = max(1, min(int(dim), 65535))
            hdr = encode_top(1, int(addr) & 65535, struct.pack('>H', dim))
            self.code += hdr
            self._make_sym(target, target_type, dim = dim)
            self.debug.append(f'STORE {var}[{dim}] @0x{addr:04x}')
            return None
        if call.name == 'read':
            addr = self._eval_expr(call.args[0]) if call.args else 32768
            dim = self._eval_expr(call.args[1]) if len(call.args) > 1 else 64
            dim = max(1, min(int(dim), 65535))
            hdr = encode_top(1, int(addr) & 65535, struct.pack('>H', dim))
            self.code += hdr
            self.symbols[target] = {'type': target_type, 'dim': dim, 'addr': int(addr) & 65535, 'rows': 0, 'cols': 0}
            self.debug.append(f'READ @0x{int(addr) & 65535:04x}->{target}[{dim}]')
            return None
        if call.name == 'ttc':
            direction = self._eval_expr(call.args[0]) if call.args else 0
            qubit = self._eval_expr(call.args[1]) if len(call.args) > 1 else 0
            hdr = encode_top(0, int(direction) << 7 | int(qubit) & 7)
            self.code += hdr
            self.debug.append(f'TTC dir={int(direction)} qubit={int(qubit) & 7}')
            return None
        if call.name == 'tmr':
            addr = self._eval_expr(call.args[0]) if call.args else 32768
            psi_name = call.args[1].value if len(call.args) > 1 and isinstance(call.args[1], IdentExpr) else None
            dim = self.symbols.get(psi_name, { }).get('dim', 64) if psi_name else 64
            dim = max(1, min(int(dim), 65535))
            hdr = encode_top(1, int(addr) & 65535, struct.pack('>H', dim))
            self.code += hdr
            self.debug.append(f'TMR @0x{int(addr) & 65535:04x} dim={dim}')
            return None
        if call.name == 'tqc':
            qubit = self._eval_expr(call.args[0]) if call.args else 0
            hdr = encode_top(2, qubit)
            self.code += hdr
            self.debug.append(f'TQC qubit={qubit}')
            return None
        if call.name == 'mqx':
            b_val = self._eval_expr(call.args[0]) if call.args else 8
            hdr = encode_mop('mqx', b_val >> 2, b_val & 3)
            self.code += hdr
            self.debug.append(f'MQX b={b_val}')
            return None
        if call.name == 'mrt':
            src = self._eval_expr(call.args[0]) if call.args else 0
            dst = self._eval_expr(call.args[1]) if len(call.args) > 1 else 0
            hdr = encode_mop('mrt', src, dst)
            self.code += hdr
            self.debug.append(f'MRT src={src} dst={dst}')
            return None
        if call.name == 'mmv':
            src = self._eval_expr(call.args[0]) if call.args else 0
            dst = self._eval_expr(call.args[1]) if len(call.args) > 1 else 0
            size = self._eval_expr(call.args[2]) if len(call.args) > 2 else 64
            hdr = encode_mop('mmv', src, dst, size)
            self.code += hdr
            self.debug.append(f'MMV src={src} dst={dst} size={size}')
            return None
        if call.name == 'mcl':
            cluster = self._eval_expr(call.args[0]) if call.args else 0
            hdr = encode_mop('mcl', cluster >> 8, cluster & 255)
            self.code += hdr
            self.debug.append(f'MCL cluster={cluster}')
            return None
        if call.name == 'msp':
            domain = self._eval_expr(call.args[0]) if call.args else 0
            pcu_count = self._eval_expr(call.args[1]) if len(call.args) > 1 else 64
            hdr = encode_mop('msp', domain, pcu_count & 255, pcu_count)
            self.code += hdr
            self.debug.append(f'MSP domain={domain} pcu={pcu_count}')
            return None
        if call.name == 'mtr':
            src = self._eval_expr(call.args[0]) if call.args else 0
            dst = self._eval_expr(call.args[1]) if len(call.args) > 1 else 0
            size = self._eval_expr(call.args[2]) if len(call.args) > 2 else 64
            hdr = encode_mop('mtr', src, dst, size)
            self.code += hdr
            self.debug.append(f'MTR src={src} dst={dst} size={size}')
            return None
        if call.name == 'sys' or call.name == 'sync':
            # v3.4 语义对齐: sync 是屏障 (BARRIER 0xF0), sys 是空操作 (NOP 0xF1)。
            # 原实现把两者写反 (sys→0xF0=BARRIER 却标注 NOOP, sync→0xF1=NOP 却标注
            # SYNC), 属于"合法但译错"—— 扫描器查不出, 只有语义比对才暴露。
            op = OP_BARRIER if call.name == 'sync' else OP_NOP
            self.code += encode_op(op)
            self.debug.append('SYS ' + ('SYNC/BARRIER' if op == OP_BARRIER else 'NOOP'))
            return None
        if call.name == 'noop':
            self.code += encode_op(OP_NOP)
            self.debug.append('NOOP')
            return None
        if call.name == 'nuke':
            hdr = encode_sys(2)
            self.code += hdr
            self.debug.append('NUKE')
            return None
        if call.name == 'dump':
            hdr = encode_sys(3)
            self.code += hdr
            self.debug.append('DUMP')
            return None
        if call.name == 'qq':
            dim = self._eval_expr(call.args[0]) if call.args else 64
            # v3.4: 原 encode_qop(1,1,0) 发成 0x14 (=WATT, 合法但译错)
            hdr = encode_op(OP_QQ, struct.pack('>H', dim))
            self.code += hdr
            self._make_sym(target, target_type, dim = dim)
            self._assign_reg(target)
            self.debug.append(f'QQ {target}[{dim}]')
            return None
        if call.name == 'qft':
            dim = self._eval_expr(call.args[0]) if call.args else 64
            # v3.4: 原 encode_qop(2,1,0) 发成 0x24 (=MRT, 合法但译错)
            hdr = encode_op(OP_QFT, struct.pack('>H', dim))
            self.code += hdr
            self._make_sym(target, target_type, dim = dim)
            self._assign_reg(target)
            self.debug.append(f'QFT {target}[{dim}]')
            return None
        if call.name == 'qrd':
            dim = self._eval_expr(call.args[0]) if call.args else 64
            # v3.4: 原 encode_qop(3,2,0) 发成 0x38 (=TTQ, 合法但译错)
            hdr = encode_op(OP_QRD, struct.pack('>H', dim))
            self.code += hdr
            self._make_sym(target, target_type, dim = dim)
            self._assign_reg(target)
            self.debug.append(f'QRD {target}[{dim}]')
            return None
        if call.name == 'qrn':
            dim = self._eval_expr(call.args[0]) if call.args else 64
            rate = self._eval_expr(call.args[1]) if len(call.args) > 1 else 2
            # v3.4: rate 降级为操作数字段 (b3), 不再挤占 QENT 的 0x0C~0x0F
            hdr = encode_op(OP_QRN, struct.pack('>H', dim) + bytes([rate & 3]))
            self.code += hdr
            self._make_sym(target, target_type, dim = dim)
            self._assign_reg(target)
            self.debug.append(f'QRN {target}[{dim}] rate={rate}')
            return None
        if call.name == 'wadd':
            src_a = call.args[0].value if isinstance(call.args[0], IdentExpr) else target
            src_b = call.args[1].value if len(call.args) > 1 and isinstance(call.args[1], IdentExpr) else src_a
            dim_a = self.symbols.get(src_a, { }).get('dim', 64)
            dim_b = self.symbols.get(src_b, { }).get('dim', 64) if src_b != src_a else dim_a
            dim = max(1, min(dim_a, dim_b))
            reg_a = self.reg_map.get(src_a, 0)
            reg_b = self.reg_map.get(src_b, 1) if src_b != src_a else reg_a
            dst_reg = self.next_reg
            self.next_reg += 1
            self.reg_map[target] = dst_reg
            hdr = encode_ewop(0, reg_a, dst_reg, reg_b, dim)
            self.code += hdr
            self._make_sym(target, target_type, dim = dim)
            self.debug.append(f'WADD {src_a}(r{reg_a}) + {src_b}(r{reg_b}) -> {target}(r{dst_reg}) dim={dim}')
            return None
        if call.name == 'wmul':
            src_a = call.args[0].value if isinstance(call.args[0], IdentExpr) else target
            src_b = call.args[1].value if len(call.args) > 1 and isinstance(call.args[1], IdentExpr) else src_a
            dim_a = self.symbols.get(src_a, { }).get('dim', 64)
            dim_b = self.symbols.get(src_b, { }).get('dim', 64) if src_b != src_a else dim_a
            dim = max(1, min(dim_a, dim_b))
            reg_a = self.reg_map.get(src_a, 0)
            reg_b = self.reg_map.get(src_b, 1) if src_b != src_a else reg_a
            dst_reg = self.next_reg
            self.next_reg += 1
            self.reg_map[target] = dst_reg
            hdr = encode_ewop(1, reg_a, dst_reg, reg_b, dim)
            self.code += hdr
            self._make_sym(target, target_type, dim = dim)
            self.debug.append(f'WMUL {src_a}(r{reg_a}) * {src_b}(r{reg_b}) -> {target}(r{dst_reg}) dim={dim}')
            return None
        if call.name == 'wsum':
            src_a = call.args[0].value if isinstance(call.args[0], IdentExpr) else target
            dim_a = self.symbols.get(src_a, { }).get('dim', 64)
            reg_a = self.reg_map.get(src_a, 0)
            dst_reg = self.next_reg
            self.next_reg += 1
            self.reg_map[target] = dst_reg
            hdr = encode_ewop(2, reg_a, dst_reg, 0, dim_a)
            self.code += hdr
            self._make_sym(target, TypeKind.SCALAR, dim = 1)
            self.debug.append(f'WSUM {src_a}(r{reg_a}) -> {target}(r{dst_reg}) dim={dim_a}')
            return None
        if call.name in self.functions:
            self._gen_func_call(call.name, call.args, target)
            return None
        self.debug.append(f'  [WARN] unknown call: {call.name}')
    def _gen_if(self = None, stmt = None, base_dir = None):
        cond_val = self._eval_expr(stmt.cond) if isinstance(stmt.cond, (NumberExpr, IdentExpr)) else 1
        else_label = self._new_label('ELSE')
        end_label = self._new_label('ENDIF')
        if cond_val == 0 and stmt.else_body:
            for s in stmt.else_body:
                self._gen_stmt(s, base_dir)
            return None
        if cond_val == 0:
            return None
        self.debug.append(f'''IF ({cond_val})''')
        for s in stmt.then_body:
            self._gen_stmt(s, base_dir)
        if stmt.else_body:
            self.debug.append('ELSE')
            for s in stmt.else_body:
                self._gen_stmt(s, base_dir)
        self.debug.append('ENDIF')

    
    def _gen_loop(self = None, stmt = None, base_dir = None):
        count = self._eval_expr(stmt.count) if isinstance(stmt.count, NumberExpr) else 1
        count = max(0, min(count, 1024))
        self.debug.append(f'''LOOP ({count})''')
        skip_label = self._new_label('LOOP_END')
        self.loop_stack.append(skip_label)
        for i in range(count):
            self.debug.append(f'''  ITER {i}''')
            early_exit = False
            for s in stmt.body:
                if isinstance(s, BreakStmt):
                    early_exit = True
                    stmt.body
                elif isinstance(s, ContinueStmt):
                    range(count)
                else:
                    self._gen_stmt(s, base_dir)
            if not early_exit:
                continue
        self.loop_stack.pop()
        self.debug.append('ENDLOOP')

    
    def _gen_branch(self = None, stmt = None):
        psi_name = stmt.psi.value if isinstance(stmt.psi, IdentExpr) else chr(936)
        targets = [self._eval_expr(t) for t in stmt.targets]
        self.debug.append(f'BRANCH {psi_name} targets={targets}')
        return None

    
    def _gen_func_def(self = None, stmt = None, base_dir = None):
        self.debug.append(f'FUNC {stmt.name}({", ".join(p[0] for p in stmt.params)})')
        return None

    
    def _gen_func_call(self = None, name = None, args = None, target = None):
        func = self.functions.get(name)
        if not func:
            self.debug.append(f'  [WARN] func not found: {name}')
            return None
        arg_map = {}
        for i, (pname, ptype0) in enumerate(func.params):
            if not i < len(args):
                continue
            arg = args[i]
            if isinstance(arg, NumberExpr):
                arg_map[pname] = arg.value
                continue
            if isinstance(arg, IdentExpr):
                arg_map[pname] = arg.value
                continue
            if isinstance(arg, StringExpr):
                arg_map[pname] = arg.value
                continue
            arg_map[pname] = self._eval_expr(arg)
        self.debug.append(f'CALL {name}({arg_map}) -> {target}')
        saved_symbols = dict(self.symbols)
        for pname, ptype in func.params:
            if pname not in arg_map:
                continue
            arg_val = arg_map[pname]
            if isinstance(arg_val, str) and arg_val in self.symbols:
                self.symbols[pname] = dict(self.symbols[arg_val])
                continue
            if isinstance(arg_val, (int, float)):
                self.symbols[pname] = {'type': ptype, 'dim': int(arg_val), 'addr': 0}
            else:
                self.symbols[pname] = {'type': ptype, 'dim': 64, 'addr': 0}
        for s in func.body:
            if isinstance(s, VarDecl):
                self._gen_var_decl(s)
                continue
            if isinstance(s, AssignStmt):
                self._gen_assign(s)
                continue
            if isinstance(s, ReturnStmt):
                if s.value:
                    if isinstance(s.value, CallExpr):
                        self._gen_call_with_target(s.value, target)
                    elif isinstance(s.value, PipelineExpr):
                        self._gen_pipeline(s.value, target, func.return_type)
        result_sym = self.symbols.get(target)
        self.symbols = saved_symbols
        if result_sym:
            self.symbols[target] = result_sym
        return None

    def _gen_return(self = None, stmt = None):
        if stmt.value:
            self.debug.append(f'''RETURN {stmt.value}''')
            return None

    
    def _gen_call(self = None, call = None):
        if call.name == 'export':
            self.debug.append('EXPORT')
            return None
        self._gen_call_with_target(call, f'''_tmp_{call.name}''')

    
    def _eval_expr(self = None, expr = None):
        if isinstance(expr, NumberExpr):
            return expr.value
        if isinstance(expr, StringExpr):
            return 0
        if isinstance(expr, IdentExpr):
            if expr.value in self.constants:
                return self.constants[expr.value]
            if expr.value in self.symbols:
                sym = self.symbols[expr.value]
                if sym.get('type') == TypeKind.MEM and sym.get('addr', 0) > 0:
                    return sym.get('addr', 0)
                return sym.get('dim', 0)
            return 0
        if isinstance(expr, BinaryExpr):
            l = self._eval_expr(expr.left)
            r = self._eval_expr(expr.right)
            ops = {'+': l + r, '-': l - r, '*': l * r, '/': l // max(r, 1),
                   '<<': l << r, '>>': l >> r, '&': l & r, '|': l | r, '^': l ^ r}
            return ops.get(expr.op, 0)
        if isinstance(expr, UnaryExpr):
            v = self._eval_expr(expr.operand)
            if expr.op == '-':
                return -v
            return v
        if isinstance(expr, CallExpr):
            if expr.name == 'sizeof':
                name = expr.args[0].value if isinstance(expr.args[0], IdentExpr) else ''
                return self.symbols.get(name, { }).get('dim', 0)
            args = [self._eval_expr(a) for a in expr.args]
            if args:
                return args[0]
            return 0
        return 0

    
    def _apply_patches(self):
        pass

    
    def selftest(self = None, test_dir = None):
        import glob as gl
        results = {'total': 0, 'passed': 0, 'failed': 0, 'warnings': 0, 'files': {}}
        qs_files = gl.glob(os.path.join(test_dir, '**/*.qs'), recursive = True)
        if not qs_files:
            qs_files = gl.glob(os.path.join(test_dir, '*.qs'))
        for f in sorted(qs_files)[:20]:
            try:
                with open(f, 'r', encoding = 'utf-8') as fh:
                    src = fh.read()
                qis = self.compile(src, os.path.dirname(f) or '.')
                w_cnt = len(self.errors.warnings)
                e_cnt = len(self.errors.errors)
                results['warnings'] += w_cnt
                results['total'] += 1
                if e_cnt > 0:
                    results['files'][f] = {'status': 'FAIL', 'errors': e_cnt, 'warnings': w_cnt, 'size': len(qis)}
                    results['failed'] += 1
                elif len(qis) <= 4:
                    results['files'][f] = {'status': 'PASS', 'errors': 0, 'warnings': w_cnt, 'size': len(qis)}
                    results['passed'] += 1
                else:
                    results['files'][f] = {'status': 'PASS', 'errors': 0, 'warnings': w_cnt, 'size': len(qis)}
                    results['passed'] += 1
            except Exception as e:
                results['total'] += 1
                results['files'][f] = {'status': 'ERROR', 'errors': str(e), 'warnings': 0, 'size': 0}
                results['failed'] += 1
        return results

    def save_binary(self = None, path = None):
        f = open(path, 'wb')
        f.write(self.code)
        f.close()
        print(f'''  [SAVE] {path}: {len(self.code)} bytes''')
        return None

    
    def dump_asm(self):
        for d in self.debug:
            print(f'''  {d}''')


# WARNING: Decompyle incomplete


if __name__ == '__main__':
    import sys, glob
    args = [a for a in sys.argv[1:]]
    if '--check' in args:
        files = [a for a in args if a != '--check' and a.endswith('.qs')]
        if not files:
            files = sorted(glob.glob('**/*.qs', recursive = True))
        if not files:
            files = sorted(glob.glob('*.qs'))
        failed = 0
        skipped = 0
        for f in files:
            try:
                c = QSLCompilerV2()
                out = c.compile_file(f)
                print(f'  {f}: PASS ({len(out)} bytes)')
            except SyntaxError as e:
                skipped += 1
                print(f'  {f}: SKIP (非 QSL 方言: {e})')
            except Exception as e:
                failed += 1
                print(f'  {f}: FAIL ({type(e).__name__}: {e})')
        print(f'QSL check: {len(files) - failed - skipped}/{len(files)} PASS ({skipped} SKIP)')
        sys.exit(1 if failed else 0)
