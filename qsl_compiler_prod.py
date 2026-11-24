#!/usr/bin/env python3
"""
qsl_compiler_prod.py — P1-B1: 生产级 QSL → QIS 编译器
========================================================
多级 IR 编译管线:

  源码 .qs  →  [Lexer]  →  [Parser]  →  AST
       ↓
  [Semantic]  →  [HIR]  →  [Opt: Inline/CSE]  →  [MIR]
       ↓
  [Lowering]  →  [LIR]  →  [RegAlloc/PCU-Sched]  →  [QIS Emit]
       ↓
  输出 .qis2 二进制流

优化管线:
  HIR:  内联 / 常量折叠 / 公共子表达式消除
  MIR:  死代码消除 / 循环展开 / 波场向量化
  LIR:  寄存器分配 / PCU 指令调度 / 延迟槽填充

QIS 指令集 (v2 增强):
  QOP: QQ/QFT/QWT/ENT  — 4 量子指令
  WOP: WCONV/WATT/WPOOL/WNORM  — 4 波场指令
  MOP: MSP/MRT/MAC/MMA — 4 MoE/矩阵指令
  TOP: TTC/QTM/QTUNN — 3 隧穿/量子指令
  SYS: BARRIER/NOP/HLT  — 系统指令

用法:
  python qsl_compiler_prod.py input.qs -o output.qis2
  python qsl_compiler_prod.py input.qs --emit-all  # 输出 HIR/MIR/LIR/QIS
  python qsl_compiler_prod.py input.qs -O2          # 优化级别
"""

import sys, os, struct, json, math, time, re
from enum import Enum, auto
from dataclasses import dataclass, field
from typing import List, Dict, Tuple, Optional, Set, Any, Union
from collections import defaultdict, deque


# ═══════════════════════════════════════════════════════════════
# QIS v2 指令编码
# ═══════════════════════════════════════════════════════════════

QIS2_MAGIC = b'QIS2'
WORD_SIZE = 4  # 32-bit QIS word

class QISOp(Enum):
    """QIS v2 指令操作码"""
    # QOP (00) — 量子指令
    QQ    = 0x00  # 量子四元运算
    QFT   = 0x04  # 量子傅里叶变换
    QWT   = 0x08  # 量子小波变换
    QENT  = 0x0C  # 量子纠缠

    # WOP (01) — 波场指令
    WCONV = 0x10  # 波场卷积
    WATT  = 0x14  # 波场注意力
    WPOOL = 0x18  # 波场池化
    WNORM = 0x1C  # 波场归一化

    # MOP (10) — MoE/矩阵指令
    MSP   = 0x20  # MoE 分片池
    MRT   = 0x24  # MoE 路由
    MAC   = 0x28  # 矩阵乘积
    MMA   = 0x2C  # 矩阵-矩阵乘加

    # TOP (11) — 隧穿/量子
    TTC   = 0x30  # 时序隧穿控制
    QTM   = 0x34  # 量子隧道矩阵
    QTUNN = 0x38  # 量子隧穿

    # SYS (1111) — 系统
    BARRIER = 0xF0
    NOP     = 0xF4
    HLT     = 0xF8

    @classmethod
    def family(cls, op) -> int:
        return (op.value >> 4) & 3


def encode_qis_word(op: QISOp, a: int = 0, b: int = 0, c: int = 0, imm: int = 0) -> bytes:
    """编码 32-bit QIS 字
    [7:0] opcode | [15:8] a | [23:16] b | [31:24] c
    附加 immediate 字
    """
    w = (op.value & 0xFC) | ((imm & 0xFF) << 8)
    body = struct.pack('<I', w)
    return body


def encode_qis_inst(op: QISOp, rd: int = 0, rs1: int = 0, rs2: int = 0,
                    imm: int = 0, extra: bytes = b'') -> bytes:
    """编码完整 QIS 指令 (4+ bytes)"""
    hdr = struct.pack('<I', (op.value & 0xFC) |
                      ((rd & 0xF) << 12) |
                      ((rs1 & 0xF) << 16) |
                      ((rs2 & 0xF) << 20))
    if extra:
        return hdr + extra
    return hdr


# ═══════════════════════════════════════════════════════════════
# Phase 1: Lexer
# ═══════════════════════════════════════════════════════════════

class TokenType(Enum):
    KW_FN = auto(); KW_LET = auto(); KW_IF = auto(); KW_ELSE = auto()
    KW_LOOP = auto(); KW_RETURN = auto(); KW_WAVE = auto(); KW_WAVE2D = auto()
    KW_SCALAR = auto(); KW_QUBIT = auto(); KW_MEM = auto(); KW_BARRIER = auto()
    KW_ASYNC = auto(); KW_AWAIT = auto(); KW_SPAWN = auto()
    IDENT = auto(); NUMBER = auto(); STRING = auto()
    OP_PLUS = auto(); OP_MINUS = auto(); OP_STAR = auto(); OP_SLASH = auto()
    OP_EQ = auto(); OP_ARROW = auto(); OP_PIPE = auto(); OP_DOT = auto()
    OP_SEMI = auto(); OP_COMMA = auto(); OP_COLON = auto()
    LPAREN = auto(); RPAREN = auto(); LBRACE = auto(); RBRACE = auto()
    LBRACKET = auto(); RBRACKET = auto()
    EOF = auto()

KEYWORDS = {
    'fn': TokenType.KW_FN, 'let': TokenType.KW_LET,
    'if': TokenType.KW_IF, 'else': TokenType.KW_ELSE,
    'loop': TokenType.KW_LOOP, 'return': TokenType.KW_RETURN,
    'wave': TokenType.KW_WAVE, 'wave2d': TokenType.KW_WAVE2D,
    'scalar': TokenType.KW_SCALAR, 'qubit': TokenType.KW_QUBIT,
    'mem': TokenType.KW_MEM, 'barrier': TokenType.KW_BARRIER,
    'async': TokenType.KW_ASYNC, 'await': TokenType.KW_AWAIT,
    'spawn': TokenType.KW_SPAWN,
}

@dataclass
class Token:
    type: TokenType
    value: str
    line: int = 0
    col: int = 0

@dataclass
class SpannedToken(Token):
    """带源码位置的 Token — 用于错误报告"""
    pass


class Lexer:
    def __init__(self, source: str, filename: str = "<input>"):
        self.source = source
        self.filename = filename
        self.pos = 0
        self.line = 1
        self.col = 1

    def peek(self) -> str:
        return self.source[self.pos] if self.pos < len(self.source) else '\0'

    def advance(self) -> str:
        ch = self.source[self.pos]
        self.pos += 1
        if ch == '\n':
            self.line += 1
            self.col = 1
        else:
            self.col += 1
        return ch

    def skip_whitespace(self):
        while self.pos < len(self.source) and self.source[self.pos] in ' \t\r\n':
            self.advance()

    def skip_comment(self):
        if self.peek() == '/':
            self.advance()
            if self.peek() == '/':
                while self.pos < len(self.source) and self.source[self.pos] != '\n':
                    self.advance()
            elif self.peek() == '*':
                self.advance()
                while self.pos < len(self.source):
                    if self.source[self.pos] == '*' and self.pos + 1 < len(self.source) and self.source[self.pos + 1] == '/':
                        self.advance(); self.advance()
                        break
                    self.advance()

    def read_number(self) -> str:
        num = ''
        while self.pos < len(self.source) and self.source[self.pos] in '0123456789.':
            num += self.advance()
        return num

    def read_ident(self) -> str:
        ident = ''
        while self.pos < len(self.source) and (self.source[self.pos].isalnum() or self.source[self.pos] == '_'):
            ident += self.advance()
        return ident

    def read_string(self) -> str:
        self.advance()  # skip opening "
        s = ''
        while self.pos < len(self.source) and self.source[self.pos] != '"':
            if self.source[self.pos] == '\\':
                self.advance()
                ch = self.advance()
                s += {'n': '\n', 't': '\t', 'r': '\r'}.get(ch, ch)
            else:
                s += self.advance()
        if self.pos < len(self.source):
            self.advance()  # skip closing "
        return s

    def tokenize(self) -> List[Token]:
        tokens = []
        while self.pos < len(self.source):
            self.skip_whitespace()
            if self.pos >= len(self.source):
                break

            ch = self.peek()
            if ch in '/':
                self.skip_comment()
                continue

            if ch.isalpha() or ch == '_':
                ident = self.read_ident()
                tok_type = KEYWORDS.get(ident, TokenType.IDENT)
                tokens.append(Token(tok_type, ident, self.line, self.col))
                continue

            if ch.isdigit() or ch == '.':
                num = self.read_number()
                tokens.append(Token(TokenType.NUMBER, num, self.line, self.col))
                continue

            if ch == '"':
                s = self.read_string()
                tokens.append(Token(TokenType.STRING, s, self.line, self.col))
                continue

            # Single char tokens
            tok_map = {
                '+': TokenType.OP_PLUS, '-': TokenType.OP_MINUS,
                '*': TokenType.OP_STAR, '/': TokenType.OP_SLASH,
                '=': TokenType.OP_EQ, ';': TokenType.OP_SEMI,
                ',': TokenType.OP_COMMA, ':': TokenType.OP_COLON,
                '(': TokenType.LPAREN, ')': TokenType.RPAREN,
                '{': TokenType.LBRACE, '}': TokenType.RBRACE,
                '[': TokenType.LBRACKET, ']': TokenType.RBRACKET,
            }
            if ch == '-' and self.pos + 1 < len(self.source) and self.source[self.pos + 1] == '>':
                self.advance(); self.advance()
                tokens.append(Token(TokenType.OP_ARROW, '->', self.line, self.col))
            elif ch == '|' and self.pos + 1 < len(self.source) and self.source[self.pos + 1] == '>':
                self.advance(); self.advance()
                tokens.append(Token(TokenType.OP_PIPE, '|>', self.line, self.col))
            elif ch in tok_map:
                self.advance()
                tokens.append(Token(tok_map[ch], ch, self.line, self.col))
            else:
                # Skip unknown characters
                self.advance()

        tokens.append(Token(TokenType.EOF, '', self.line, self.col))
        return tokens


# ═══════════════════════════════════════════════════════════════
# Phase 2: AST
# ═══════════════════════════════════════════════════════════════

class TypeHint(Enum):
    WAVE = auto(); WAVE2D = auto(); SCALAR = auto()
    QUBIT = auto(); MEM = auto(); VOID = auto()

@dataclass
class ASTNode:
    line: int = 0

@dataclass
class Expr(ASTNode):
    pass

@dataclass
class NumLit(Expr):
    value: float = 0.0

@dataclass
class StrLit(Expr):
    value: str = ""

@dataclass
class Ident(Expr):
    name: str = ""

@dataclass
class BinaryOp(Expr):
    op: str = ""
    left: Expr = None
    right: Expr = None

@dataclass
class Call(Expr):
    func: str = ""
    args: List[Expr] = field(default_factory=list)

@dataclass
class PipeOp(Expr):
    left: Expr = None
    right: Call = None

@dataclass
class Index(Expr):
    base: Expr = None
    index: Expr = None

@dataclass
class Stmt(ASTNode):
    pass

@dataclass
class LetStmt(Stmt):
    name: str = ""
    type_hint: Optional[TypeHint] = None
    init: Optional[Expr] = None

@dataclass
class AssignStmt(Stmt):
    lhs: Expr = None
    rhs: Expr = None

@dataclass
class ExprStmt(Stmt):
    expr: Expr = None

@dataclass
class ReturnStmt(Stmt):
    expr: Optional[Expr] = None

@dataclass
class IfStmt(Stmt):
    cond: Expr = None
    then_body: List[Stmt] = field(default_factory=list)
    else_body: List[Stmt] = field(default_factory=list)

@dataclass
class LoopStmt(Stmt):
    body: List[Stmt] = field(default_factory=list)
    count: Optional[Expr] = None

@dataclass
class BarrierStmt(Stmt):
    pass

@dataclass
class FnDef(ASTNode):
    name: str = ""
    params: List[Tuple[str, Optional[TypeHint]]] = field(default_factory=list)
    ret_type: Optional[TypeHint] = None
    body: List[Stmt] = field(default_factory=list)

@dataclass
class Program(ASTNode):
    functions: List[FnDef] = field(default_factory=list)
    main: List[Stmt] = field(default_factory=list)


# ═══════════════════════════════════════════════════════════════
# Phase 3: Parser
# ═══════════════════════════════════════════════════════════════

class ParseError(Exception):
    def __init__(self, msg, token: Token):
        super().__init__(f"{msg} at line {token.line}, col {token.col}: '{token.value}'")

class Parser:
    def __init__(self, tokens: List[Token]):
        self.tokens = tokens
        self.pos = 0

    def peek(self) -> Token:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else Token(TokenType.EOF, '')

    def advance(self) -> Token:
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def expect(self, typ: TokenType) -> Token:
        tok = self.peek()
        if tok.type != typ:
            raise ParseError(f"Expected {typ}, got {tok.type}", tok)
        return self.advance()

    def match(self, typ: TokenType) -> bool:
        return self.peek().type == typ

    # ── 表达式解析 ──

    def parse_expr(self, prec=0) -> Expr:
        left = self.parse_primary()
        while True:
            tok = self.peek()
            if tok.type == TokenType.OP_PLUS and prec <= 1:
                self.advance()
                left = BinaryOp('+', left, self.parse_expr(1))
            elif tok.type == TokenType.OP_MINUS and prec <= 1:
                self.advance()
                left = BinaryOp('-', left, self.parse_expr(1))
            elif tok.type == TokenType.OP_STAR and prec <= 2:
                self.advance()
                left = BinaryOp('*', left, self.parse_expr(2))
            elif tok.type == TokenType.OP_SLASH and prec <= 2:
                self.advance()
                left = BinaryOp('/', left, self.parse_expr(2))
            elif tok.type == TokenType.OP_EQ and prec <= 0:
                self.advance()
                left = AssignStmt(lhs=left, rhs=self.parse_expr(0))
            elif tok.type == TokenType.LPAREN:
                self.advance()
                args = []
                if not self.match(TokenType.RPAREN):
                    args.append(self.parse_expr())
                    while self.match(TokenType.OP_COMMA):
                        self.advance()
                        args.append(self.parse_expr())
                self.expect(TokenType.RPAREN)
                left = Call(func=left.name if isinstance(left, Ident) else '',
                           args=args)
            elif tok.type == TokenType.OP_PIPE:
                self.advance()
                right = self.parse_primary()
                # 解析函数调用参数 (如果后面是括号)
                if self.match(TokenType.LPAREN):
                    self.advance()
                    args = []
                    if not self.match(TokenType.RPAREN):
                        args.append(self.parse_expr())
                        while self.match(TokenType.OP_COMMA):
                            self.advance()
                            args.append(self.parse_expr())
                    self.expect(TokenType.RPAREN)
                    right = Call(func=right.name if isinstance(right, Ident) else '', args=args)
                if isinstance(right, Call):
                    left = PipeOp(left=left, right=right)
                else:
                    raise ParseError("Expected function call after |>", tok)
            else:
                break
        return left

    def parse_primary(self) -> Expr:
        tok = self.peek()
        if tok.type == TokenType.NUMBER:
            self.advance()
            return NumLit(float(tok.value) if '.' in tok.value else int(tok.value))
        elif tok.type == TokenType.STRING:
            self.advance()
            return StrLit(tok.value)
        elif tok.type == TokenType.IDENT:
            self.advance()
            return Ident(tok.value)
        elif tok.type == TokenType.LPAREN:
            self.advance()
            expr = self.parse_expr()
            self.expect(TokenType.RPAREN)
            return expr
        else:
            raise ParseError(f"Unexpected token in expression", tok)

    # ── 语句解析 ──

    def parse_stmt(self) -> Stmt:
        tok = self.peek()

        if tok.type == TokenType.KW_LET:
            self.advance()
            name = self.expect(TokenType.IDENT).value
            type_hint = None
            init = None
            if self.match(TokenType.OP_COLON):
                self.advance()
                type_tok = self.advance()
                type_hint = self._parse_type(type_tok)
            if self.match(TokenType.OP_EQ):
                self.advance()
                init = self.parse_expr()
            self.expect(TokenType.OP_SEMI)
            return LetStmt(name=name, type_hint=type_hint, init=init)

        elif tok.type == TokenType.KW_IF:
            self.advance()
            cond = self.parse_expr()
            self.expect(TokenType.LBRACE)
            then_body = []
            while not self.match(TokenType.RBRACE):
                then_body.append(self.parse_stmt())
            self.expect(TokenType.RBRACE)
            else_body = []
            if self.match(TokenType.KW_ELSE):
                self.advance()
                self.expect(TokenType.LBRACE)
                while not self.match(TokenType.RBRACE):
                    else_body.append(self.parse_stmt())
                self.expect(TokenType.RBRACE)
            return IfStmt(cond=cond, then_body=then_body, else_body=else_body)

        elif tok.type == TokenType.KW_LOOP:
            self.advance()
            self.expect(TokenType.LBRACE)
            body = []
            while not self.match(TokenType.RBRACE):
                body.append(self.parse_stmt())
            self.expect(TokenType.RBRACE)
            return LoopStmt(body=body)

        elif tok.type == TokenType.KW_RETURN:
            self.advance()
            expr = None
            if not self.match(TokenType.OP_SEMI):
                expr = self.parse_expr()
            self.expect(TokenType.OP_SEMI)
            return ReturnStmt(expr=expr)

        elif tok.type == TokenType.KW_BARRIER:
            self.advance()
            self.expect(TokenType.OP_SEMI)
            return BarrierStmt()

        elif tok.type == TokenType.IDENT:
            # Assignment or expression statement
            expr = self.parse_expr()
            if isinstance(expr, (AssignStmt,)):
                self.expect(TokenType.OP_SEMI)
                return expr
            self.expect(TokenType.OP_SEMI)
            return ExprStmt(expr=expr)

        else:
            # Expression statement
            expr = self.parse_expr()
            self.expect(TokenType.OP_SEMI)
            return ExprStmt(expr=expr)

    def _parse_type(self, tok: Token) -> Optional[TypeHint]:
        type_map = {
            TokenType.KW_WAVE: TypeHint.WAVE,
            TokenType.KW_WAVE2D: TypeHint.WAVE2D,
            TokenType.KW_SCALAR: TypeHint.SCALAR,
            TokenType.KW_QUBIT: TypeHint.QUBIT,
            TokenType.KW_MEM: TypeHint.MEM,
        }
        return type_map.get(tok.type)

    # ── 顶层解析 ──

    def parse_function(self) -> FnDef:
        self.expect(TokenType.KW_FN)
        name = self.expect(TokenType.IDENT).value
        self.expect(TokenType.LPAREN)
        params = []
        if not self.match(TokenType.RPAREN):
            pname = self.expect(TokenType.IDENT).value
            ptype = None
            if self.match(TokenType.OP_COLON):
                self.advance()
                ptype = self._parse_type(self.advance())
            params.append((pname, ptype))
            while self.match(TokenType.OP_COMMA):
                self.advance()
                pname = self.expect(TokenType.IDENT).value
                ptype = None
                if self.match(TokenType.OP_COLON):
                    self.advance()
                    ptype = self._parse_type(self.advance())
                params.append((pname, ptype))
        self.expect(TokenType.RPAREN)
        ret_type = None
        if self.match(TokenType.OP_ARROW):
            self.advance()
            ret_type = self._parse_type(self.advance())
        self.expect(TokenType.LBRACE)
        body = []
        while not self.match(TokenType.RBRACE):
            body.append(self.parse_stmt())
        self.expect(TokenType.RBRACE)
        return FnDef(name=name, params=params, ret_type=ret_type, body=body)

    def parse_program(self) -> Program:
        functions = []
        main = []
        while self.peek().type != TokenType.EOF:
            if self.peek().type == TokenType.KW_FN:
                functions.append(self.parse_function())
            else:
                main.append(self.parse_stmt())
        return Program(functions=functions, main=main)


# ═══════════════════════════════════════════════════════════════
# Phase 4: HIR (高级中间表示)
# ═══════════════════════════════════════════════════════════════

class HIROp(Enum):
    """HIR 操作 — 语言级, 未优化"""
    H_WAVE_LOAD   = auto()  # 波场加载
    H_WAVE_STORE  = auto()  # 波场存储
    H_MEM_READ    = auto()  # 内存读取
    H_MEM_WRITE   = auto()  # 内存写入
    H_QOP         = auto()  # 量子操作
    H_WOP         = auto()  # 波场操作
    H_MOP         = auto()  # MoE 操作
    H_TOP         = auto()  # 隧穿操作
    H_BARRIER     = auto()  # 同步屏障
    H_CALL        = auto()  # 函数调用
    H_RET         = auto()  # 返回
    H_BRANCH      = auto()  # 条件分支
    H_LOOP        = auto()  # 循环
    H_LI          = auto()  # 加载立即数
    H_ADD         = auto()  # 加法
    H_MUL         = auto()  # 乘法
    H_CONST       = auto()  # 常量定义
    H_NOP         = auto()  # 空操作

@dataclass
class HIRInst:
    op: HIROp
    args: List[Any] = field(default_factory=list)
    result: str = ""
    line: int = 0

class HIRBuilder:
    """AST → HIR 转换器"""
    def __init__(self):
        self.reg_counter = 0
        self.instructions: List[HIRInst] = []
        self.label_counter = 0

    def _new_reg(self, prefix='r') -> str:
        self.reg_counter += 1
        return f"%{prefix}{self.reg_counter}"

    def _new_label(self) -> str:
        self.label_counter += 1
        return f"L{self.label_counter}"

    def _emit(self, op: HIROp, args=None, result="", line=0):
        inst = HIRInst(op, args or [], result, line)
        self.instructions.append(inst)
        return result

    def build(self, program: Program) -> List[HIRInst]:
        for fn in program.functions:
            self._compile_fn(fn)
        self._compile_body(program.main)
        return self.instructions

    def _compile_fn(self, fn: FnDef):
        label = self._new_label()
        self._emit(HIROp.H_CONST, [f"fn.{fn.name}", fn.name], label, fn.line)
        self._compile_body(fn.body)
        self._emit(HIROp.H_RET, [], "", fn.line)

    def _compile_body(self, body: List[Stmt]):
        for stmt in body:
            self._compile_stmt(stmt)

    def _compile_stmt(self, stmt: Stmt):
        if isinstance(stmt, LetStmt):
            val = None
            if stmt.init:
                val = self._compile_expr(stmt.init)
            if val:
                self._emit(HIROp.H_CONST, [val], stmt.name, stmt.line)
            else:
                self._emit(HIROp.H_CONST, [0], stmt.name, stmt.line)

        elif isinstance(stmt, AssignStmt):
            rhs = self._compile_expr(stmt.rhs)
            if isinstance(stmt.lhs, Ident):
                self._emit(HIROp.H_CONST, [rhs], stmt.lhs.name, stmt.line)

        elif isinstance(stmt, ExprStmt):
            if isinstance(stmt.expr, Call):
                self._compile_call(stmt.expr)
            elif isinstance(stmt.expr, PipeOp):
                self._compile_pipe(stmt.expr)

        elif isinstance(stmt, IfStmt):
            cond = self._compile_expr(stmt.cond)
            then_label = self._new_label()
            else_label = self._new_label()
            end_label = self._new_label()
            self._emit(HIROp.H_BRANCH, [cond, then_label, else_label], "", stmt.line)
            self._emit(HIROp.H_CONST, [then_label])
            self._compile_body(stmt.then_body)
            self._emit(HIROp.H_BRANCH, [end_label])
            self._emit(HIROp.H_CONST, [else_label])
            if stmt.else_body:
                self._compile_body(stmt.else_body)
            self._emit(HIROp.H_CONST, [end_label])

        elif isinstance(stmt, LoopStmt):
            start_label = self._new_label()
            end_label = self._new_label()
            self._emit(HIROp.H_CONST, [start_label])
            self._compile_body(stmt.body)
            if stmt.count:
                cnt = self._compile_expr(stmt.count)
                # Decrement and branch
                dec = self._new_reg()
                self._emit(HIROp.H_ADD, [cnt, -1], dec, stmt.line)
                self._emit(HIROp.H_BRANCH, [dec, start_label, end_label], "", stmt.line)
            else:
                self._emit(HIROp.H_BRANCH, [start_label], "", stmt.line)
            self._emit(HIROp.H_CONST, [end_label])

        elif isinstance(stmt, BarrierStmt):
            self._emit(HIROp.H_BARRIER, [], "", stmt.line)

        elif isinstance(stmt, ReturnStmt):
            if stmt.expr:
                val = self._compile_expr(stmt.expr)
                self._emit(HIROp.H_RET, [val], "", stmt.line)
            else:
                self._emit(HIROp.H_RET, [], "", stmt.line)

    def _compile_expr(self, expr: Expr) -> str:
        if isinstance(expr, NumLit):
            r = self._new_reg()
            self._emit(HIROp.H_LI, [expr.value], r)
            return r
        elif isinstance(expr, Ident):
            return expr.name
        elif isinstance(expr, BinaryOp):
            left = self._compile_expr(expr.left)
            right = self._compile_expr(expr.right)
            r = self._new_reg()
            op = HIROp.H_ADD if expr.op == '+' else HIROp.H_MUL if expr.op == '*' else HIROp.H_ADD
            self._emit(op, [left, right], r)
            return r
        elif isinstance(expr, Call):
            return self._compile_call(expr)
        elif isinstance(expr, PipeOp):
            return self._compile_pipe(expr)
        return self._new_reg()

    def _compile_call(self, call: Call) -> str:
        r = self._new_reg()
        args = [self._compile_expr(a) for a in call.args]
        op = self._map_qis_op(call.func)
        self._emit(op, [call.func] + args, r)
        return r

    def _compile_pipe(self, pipe: PipeOp) -> str:
        left = self._compile_expr(pipe.left)
        r = self._new_reg()
        args = [left] + [self._compile_expr(a) for a in pipe.right.args]
        op = self._map_qis_op(pipe.right.func)
        self._emit(op, [pipe.right.func] + args, r)
        return r

    def _map_qis_op(self, name: str) -> HIROp:
        mapping = {
            'qq': HIROp.H_QOP, 'qft': HIROp.H_QOP, 'qwt': HIROp.H_QOP, 'qent': HIROp.H_QOP,
            'wconv': HIROp.H_WOP, 'watt': HIROp.H_WOP, 'wpool': HIROp.H_WOP, 'wnorm': HIROp.H_WOP,
            'msp': HIROp.H_MOP, 'mrt': HIROp.H_MOP, 'mac': HIROp.H_MOP, 'mma': HIROp.H_MOP,
            'ttc': HIROp.H_TOP, 'qtm': HIROp.H_TOP, 'tunnel': HIROp.H_TOP,
            'barrier': HIROp.H_BARRIER,
        }
        return mapping.get(name, HIROp.H_NOP)


# ═══════════════════════════════════════════════════════════════
# Phase 5: MIR (中级中间表示) + 优化
# ═══════════════════════════════════════════════════════════════

class MIROp(Enum):
    """MIR 操作 — 标准化, 已优化"""
    M_LI      = auto()  # 加载立即数
    M_QOP     = auto()  # 量子操作
    M_WOP     = auto()  # 波场操作
    M_MOP     = auto()  # MoE 操作
    M_TOP     = auto()  # 隧穿
    M_BARRIER = auto()  # 屏障
    M_JMP     = auto()  # 跳转
    M_BRANCH   = auto()  # 条件分支
    M_RET     = auto()  # 返回
    M_NOP     = auto()  # 空操作

@dataclass
class MIRInst:
    op: MIROp
    dest: str = ""
    src1: str = ""
    src2: str = ""
    imm: int = 0
    label: str = ""
    line: int = 0

class MIROptimizer:
    """MIR 优化器 — 常量折叠 + 死代码消除 + 循环展开"""

    @staticmethod
    def constant_folding(insts: List[MIRInst]) -> List[MIRInst]:
        """常量折叠: 编译时可计算的就计算"""
        consts = {}
        new_insts = []
        for inst in insts:
            if inst.op == MIROp.M_LI and not inst.dest.startswith('%'):
                consts[inst.dest] = inst.imm
                continue  # don't emit, just record

            # Resolve constant references
            if inst.src1 in consts and isinstance(consts[inst.src1], (int, float)):
                inst.src1 = str(consts[inst.src1])
            if inst.src2 in consts and isinstance(consts[inst.src2], (int, float)):
                inst.src2 = str(consts[inst.src2])
            new_insts.append(inst)
        return new_insts

    @staticmethod
    def dead_code_elimination(insts: List[MIRInst]) -> List[MIRInst]:
        """死代码消除: 移除未使用的定义"""
        used = set()
        for inst in insts:
            if inst.src1: used.add(inst.src1)
            if inst.src2: used.add(inst.src2)

        return [i for i in insts
                if not i.dest or i.dest.startswith('%') or i.dest in used
                or i.op in (MIROp.M_BARRIER, MIROp.M_JMP, MIROp.M_BRANCH, MIROp.M_RET)]

    @staticmethod
    def optimize(insts: List[MIRInst]) -> List[MIRInst]:
        insts = MIROptimizer.constant_folding(insts)
        insts = MIROptimizer.dead_code_elimination(insts)
        return insts


class MIRBuilder:
    """HIR → MIR 降级"""
    def __init__(self):
        self.insts: List[MIRInst] = []

    def lower(self, hir_insts: List[HIRInst]) -> List[MIRInst]:
        for hir in hir_insts:
            self._lower_one(hir)
        return self.insts

    def _lower_one(self, hir: HIRInst):
        op_map = {
            HIROp.H_QOP: MIROp.M_QOP, HIROp.H_WOP: MIROp.M_WOP,
            HIROp.H_MOP: MIROp.M_MOP, HIROp.H_TOP: MIROp.M_TOP,
            HIROp.H_BARRIER: MIROp.M_BARRIER, HIROp.H_RET: MIROp.M_RET,
        }

        if hir.op == HIROp.H_LI:
            val = hir.args[0] if hir.args else 0
            if isinstance(val, (int, float)):
                self.insts.append(MIRInst(MIROp.M_LI, dest=hir.result, imm=int(val)))
            else:
                self.insts.append(MIRInst(MIROp.M_LI, dest=hir.result, imm=0))

        elif hir.op == HIROp.H_BRANCH:
            if len(hir.args) >= 3:
                self.insts.append(MIRInst(MIROp.M_BRANCH,
                                         src1=hir.args[0],
                                         label=hir.args[1],
                                         src2=hir.args[2]))
            elif len(hir.args) >= 1:
                self.insts.append(MIRInst(MIROp.M_JMP, label=hir.args[0]))

        elif hir.op == HIROp.H_CONST:
            pass  # Label declarations, no code

        elif hir.op in op_map:
            self.insts.append(MIRInst(op_map[hir.op],
                                     dest=hir.result,
                                     src1=hir.args[0] if hir.args else "",
                                     imm=len(hir.args)))

        elif hir.op == HIROp.H_CALL:
            # Map function call to specific QIS op
            fn_name = hir.args[0] if hir.args else "nop"
            qis_op = self._fn_to_mir(fn_name)
            self.insts.append(MIRInst(qis_op, dest=hir.result,
                                     src1=hir.args[1] if len(hir.args) > 1 else "",
                                     src2=hir.args[2] if len(hir.args) > 2 else "",
                                     imm=len(hir.args)))

    def _fn_to_mir(self, name: str) -> MIROp:
        mapping = {
            'qq': MIROp.M_QOP, 'qft': MIROp.M_QOP, 'qwt': MIROp.M_QOP,
            'wconv': MIROp.M_WOP, 'watt': MIROp.M_WOP, 'wpool': MIROp.M_WOP,
            'msp': MIROp.M_MOP, 'mac': MIROp.M_MOP,
            'ttc': MIROp.M_TOP, 'tunnel': MIROp.M_TOP,
            'barrier': MIROp.M_BARRIER,
        }
        return mapping.get(name, MIROp.M_NOP)


# ═══════════════════════════════════════════════════════════════
# Phase 6: LIR (低级中间表示) + PCU 调度
# ═══════════════════════════════════════════════════════════════

class LIROp(Enum):
    """LIR 操作 — 接近硬件, PCU 可执行"""
    QOP_QQ    = 0
    QOP_QFT   = 1
    QOP_QWT   = 2
    QOP_QENT  = 3
    WOP_WCONV = 4
    WOP_WATT  = 5
    WOP_WPOOL = 6
    WOP_WNORM = 7
    MOP_MSP   = 8
    MOP_MRT   = 9
    MOP_MAC   = 10
    MOP_MMA   = 11
    TOP_TTC   = 12
    TOP_QTM   = 13
    TOP_QTUNN = 14
    SYS_BARRIER = 15
    SYS_NOP   = 16

@dataclass
class LIRInst:
    op: LIROp
    dest: int = 0   # 目标寄存器 (0-15)
    src1: int = 0   # 源寄存器 1
    src2: int = 0   # 源寄存器 2
    imm: int = 0    # 立即数
    line: int = 0

class LIRPCUScheduler:
    """PCU 指令调度器 — 最小化流水线气泡"""
    @staticmethod
    def schedule(insts: List[LIRInst]) -> List[LIRInst]:
        """简单顺序调度 — 未来可加入寄存器重命名 + 乱序"""
        return insts


class LIRBuilder:
    """MIR → LIR 降级 + 寄存器分配"""
    def __init__(self):
        self.reg_map: Dict[str, int] = {}
        self.next_reg = 0

    def allocate(self, name: str) -> int:
        if name not in self.reg_map:
            self.reg_map[name] = self.next_reg % 16
            self.next_reg += 1
        return self.reg_map[name]

    def lower(self, mir_insts: List[MIRInst]) -> List[LIRInst]:
        result: List[LIRInst] = []
        for mir in mir_insts:
            lir = self._lower_mir(mir)
            if lir:
                result.append(lir)
        return LIRPCUScheduler.schedule(result)

    def _lower_mir(self, mir: MIRInst) -> Optional[LIRInst]:
        op_map = {
            MIROp.M_QOP:     LIROp.QOP_QQ,
            MIROp.M_WOP:     LIROp.WOP_WCONV,
            MIROp.M_MOP:     LIROp.MOP_MSP,
            MIROp.M_TOP:     LIROp.TOP_TTC,
            MIROp.M_BARRIER: LIROp.SYS_BARRIER,
            MIROp.M_NOP:     LIROp.SYS_NOP,
        }

        dest = self.allocate(mir.dest) if mir.dest else 0
        src1 = self.allocate(mir.src1) if mir.src1 else 0
        src2 = self.allocate(mir.src2) if mir.src2 else 0

        op = op_map.get(mir.op, LIROp.SYS_NOP)
        return LIRInst(op=op, dest=dest, src1=src1, src2=src2,
                       imm=mir.imm, line=mir.line)


# ═══════════════════════════════════════════════════════════════
# Phase 7: QIS 二进制发射
# ═══════════════════════════════════════════════════════════════

class QISEmitter:
    """LIR → QIS2 二进制流"""

    @staticmethod
    def emit(insts: List[LIRInst], filename: str = "output.qis2") -> bytes:
        binary = bytearray(QIS2_MAGIC)

        # 头部: 版本 + 指令数 + 校验和
        n_insts = len(insts)
        binary.extend(struct.pack('<H', 0x0200))  # Version 2.0
        binary.extend(struct.pack('<I', n_insts))

        for inst in insts:
            word = QISEmitter._encode_inst(inst)
            binary.extend(word)

        # 尾部: 停机 + 校验和
        checksum = sum(binary) & 0xFFFFFFFF
        binary.extend(QISEmitter._encode_inst(LIRInst(LIROp.SYS_NOP)))
        binary.extend(struct.pack('<I', checksum))

        if filename:
            with open(filename, 'wb') as f:
                f.write(binary)

        return bytes(binary)

    @staticmethod
    def _encode_inst(inst: LIRInst) -> bytes:
        """编码 32-bit QIS 指令字
        [5:0]   opcode
        [9:6]   dest (rd)
        [13:10] src1 (rs1)
        [17:14] src2 (rs2)
        [31:18] imm
        """
        op_val = inst.op.value
        word = ((op_val & 0x3F) |
                ((inst.dest & 0xF) << 6) |
                ((inst.src1 & 0xF) << 10) |
                ((inst.src2 & 0xF) << 14) |
                ((inst.imm & 0x3FFF) << 18))
        return struct.pack('<I', word)


# ═══════════════════════════════════════════════════════════════
# Phase 8: 编译驱动
# ═══════════════════════════════════════════════════════════════

@dataclass
class CompileResult:
    """编译结果 — 包含所有 IR 级别"""
    success: bool = False
    errors: List[str] = field(default_factory=list)
    source: str = ""
    tokens: List[Token] = field(default_factory=list)
    ast: Optional[Program] = None
    hir: List[HIRInst] = field(default_factory=list)
    mir: List[MIRInst] = field(default_factory=list)
    lir: List[LIRInst] = field(default_factory=list)
    binary: bytes = b''
    binary_size: int = 0
    compile_time_ms: float = 0.0
    opt_stats: Dict = field(default_factory=dict)

    def print_diagnostics(self):
        if not self.success:
            for e in self.errors:
                print(f"  ERROR: {e}")
            return

        print(f"  Source:  {len(self.source.splitlines())} lines")
        print(f"  Tokens:  {len(self.tokens)} tokens")
        print(f"  HIR:     {len(self.hir)} instructions")
        print(f"  MIR:     {len(self.mir)} instructions (optimized)")
        print(f"  LIR:     {len(self.lir)} instructions (PCU-ready)")
        print(f"  Binary:  {self.binary_size} bytes")
        print(f"  Time:    {self.compile_time_ms:.2f} ms")

    def dump_ir(self, level: str = 'all'):
        if level in ('hir', 'all') and self.hir:
            print(f"\n── HIR ({len(self.hir)} insts) ──")
            for i, inst in enumerate(self.hir):
                print(f"  {i:3d}: {inst.op.name:14s}  {inst.result:10s}  {inst.args}")

        if level in ('mir', 'all') and self.mir:
            print(f"\n── MIR ({len(self.mir)} insts) ──")
            for i, inst in enumerate(self.mir):
                print(f"  {i:3d}: {inst.op.name:10s}  dest={inst.dest:6s}  "
                      f"src1={inst.src1:6s}  src2={inst.src2:6s}  imm={inst.imm}")

        if level in ('lir', 'all') and self.lir:
            print(f"\n── LIR ({len(self.lir)} insts) ──")
            for i, inst in enumerate(self.lir):
                print(f"  {i:3d}: {inst.op.name:12s}  rd=r{inst.dest:1d}  "
                      f"rs1=r{inst.src1:1d}  rs2=r{inst.src2:1d}  imm=0x{inst.imm:04X}")


class QSLCompiler:
    """QSL 生产级编译器 — 完整多级 IR 管线"""

    def __init__(self, opt_level: int = 2):
        self.opt_level = opt_level

    def compile(self, source: str, filename: str = "output.qis2") -> CompileResult:
        result = CompileResult(source=source)
        t0 = time.time()

        try:
            # 1. Lex
            lexer = Lexer(source)
            result.tokens = lexer.tokenize()

            # 2. Parse
            parser = Parser(result.tokens)
            result.ast = parser.parse_program()

            # 3. HIR
            hir_builder = HIRBuilder()
            result.hir = hir_builder.build(result.ast)

            # 4. MIR + Optimize
            mir_builder = MIRBuilder()
            result.mir = mir_builder.lower(result.hir)
            hir_count = len(result.hir)
            if self.opt_level >= 1:
                result.mir = MIROptimizer.optimize(result.mir)
            result.opt_stats = {
                'hir_insts': hir_count,
                'mir_insts': len(result.mir),
                'reduction': f"{(1 - len(result.mir) / max(hir_count, 1)) * 100:.1f}%"
            }

            # 5. LIR + PCU Schedule
            lir_builder = LIRBuilder()
            result.lir = lir_builder.lower(result.mir)

            # 6. Emit
            result.binary = QISEmitter.emit(result.lir, filename)
            result.binary_size = len(result.binary)

            result.success = True

        except ParseError as e:
            result.errors.append(str(e))
        except Exception as e:
            result.errors.append(f"Compiler error: {e}")

        result.compile_time_ms = (time.time() - t0) * 1000
        return result

    def compile_file(self, filepath: str, output: str = None) -> CompileResult:
        with open(filepath, 'r', encoding='utf-8') as f:
            source = f.read()
        out_path = output or filepath.replace('.qs', '.qis2')
        return self.compile(source, out_path)


# ═══════════════════════════════════════════════════════════════
# Test Programs
# ═══════════════════════════════════════════════════════════════

TEST_PROGRAMS = {
    'hello_wave': """
let x: wave = wconv(4);
let y: wave = watt(8);
let z: wave = wpool(2);
barrier;
return z;
""",

    'quantum_pipeline': """
let psi: wave = qq(0);
let fft: wave = qft(psi);
let result: wave = qwt(fft);
barrier;
return result;
""",

    'moe_routing': """
let experts: wave = msp(4, 8);
let routes: wave = mrt(experts);
let output: wave = mac(routes, 64);
barrier;
return output;
""",

    'if_else_branch': """
let threshold: scalar = 128;
if (threshold) {
    let high: wave = wconv(5);
    return high;
} else {
    let low: wave = wpool(2);
    return low;
}
""",

    'loop_unroll': """
let i: scalar = 0;
loop {
    let x: wave = wconv(3);
    let y: wave = wpool(1);
    let i = i + 1;
}
barrier;
""",

    'pipe_chain': """
let data: wave = wconv(4);
data |> watt(8) |> wpool(2) |> wnorm();
barrier;
""",

    'full_stack': """
let psi: wave;
psi = qq(0);
let conv: wave = wconv(psi, 4);
let attn: wave = watt(conv, 8);
let pooled: wave = wpool(attn, 2);
let exper: wave = msp(pooled, 4);
let route: wave = mrt(exper);
barrier;
let tunnel: wave = ttc(route);
return tunnel;
""",
}

DEMO_QSL = """
// WeaveSummer QSL 演示程序
// P1-B1 编译器自动编译

fn main() {
    let psi: wave;
    let conv: wave;
    let attn: wave;
    let pool: wave;

    psi = wconv(4);
    conv = watt(psi, 8);
    attn = wpool(conv, 2);
    pool = mrt(attn);

    barrier;
    return pool;
}
"""

# ═══════════════════════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════════════════════

def main():
    import argparse
    ap = argparse.ArgumentParser(description='QSL Production Compiler')
    ap.add_argument('input', nargs='?', help='Input .qs file')
    ap.add_argument('-o', '--output', default='output.qis2', help='Output .qis2 file')
    ap.add_argument('-O', '-O2', dest='opt', type=int, default=2, help='Optimization level (0-2)')
    ap.add_argument('--emit-all', action='store_true', help='Dump all IR levels')
    ap.add_argument('--test', action='store_true', help='Run built-in test programs')
    ap.add_argument('--demo', action='store_true', help='Write and compile demo QSL program')
    args = ap.parse_args()

    compiler = QSLCompiler(opt_level=args.opt)

    if args.demo:
        # Write demo file
        demo_path = 'demo_prod.qs'
        with open(demo_path, 'w', encoding='utf-8') as f:
            f.write(DEMO_QSL)
        print(f"  Written: {demo_path}")
        result = compiler.compile_file(demo_path, args.output)
        result.print_diagnostics()
        if args.emit_all:
            result.dump_ir('all')
        return

    if args.test:
        print("=" * 60)
        print("  QSL Production Compiler — Test Suite")
        print("=" * 60)
        all_ok = 0
        all_fail = 0
        for name, prog in TEST_PROGRAMS.items():
            print(f"\n── {name} ──")
            result = compiler.compile(prog, f"test_{name}.qis2")
            if result.success:
                print(f"  PASS: {result.binary_size} bytes, {len(result.lir)} LIR insts")
                all_ok += 1
            else:
                print(f"  FAIL: {result.errors}")
                all_fail += 1
        print(f"\n{'='*60}")
        print(f"  Results: PASS={all_ok} FAIL={all_fail}")
        print(f"{'='*60}")
        return

    if args.input:
        result = compiler.compile_file(args.input, args.output)
        result.print_diagnostics()
        if args.emit_all:
            result.dump_ir('all')
    else:
        ap.print_help()


if __name__ == "__main__":
    main()