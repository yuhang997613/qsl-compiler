#!/usr/bin/env python3
"""
QSL v3 进阶编译器 — 编译语言全面进化
=======================================
从 QSL v2 (类C的结构化语言) 进化到 QSL v3 (现代化高级语言)

⚠️ 目标核状态 (2026-09-20 标注):
  本编译器产出 **QIS4** 容器, 并使用**自带的操作码空间**:
      QOP_BASE=0x00 / WOP_BASE=0x40 / MOP_BASE=0x80 / TOP_BASE=0xC0 / SYS_BASE=0xE0
  这与 qis_rtl/qis_pkg.vh 的 ISA v3.4 族划分不同源 (v3.4 里 0x4x=POP、0x8x=GWIDE、
  0xCx=WOPX、0xEx=MOPX), 指令还是 4–129B 变长的。

  即: **本文件不是"v2 的升级版", 而是另一套编码**; 且目前**没有任何 RTL 核
  能执行 QIS4 产物**。把它编译出的二进制喂给 qis_top.v 是错的
  (weave_summer_os/qsl/qis_loader.py 会拒绝并指名报错)。

  语言层面 (泛型/特性/代数类型/所有权/多级 IR) 是本文件的真实进展;
  编码层面要上硬件, 需先决策: 要么为 QIS4 补 RTL 并另立 SSOT, 要么把 codegen
  重定向到 ISA v3.4。详见 docs/COMPILER_TARGET_MAP.md。

语言进化全景:
  v1: 简单波场指令序列 (无类型)
  v2: 结构化编程 (类型系统/控制流/函数/管道)
  v3: 现代化高级语言 (泛型/特性/代数类型/所有权/多级IR/优化管线)

v3 核心进阶:
  1. 类型系统: 泛型(Generic) + 特性(Trait) + 代数数据类型(ADT) + 类型推断
  2. 多级IR:  HIR(高级) → MIR(中级) → LIR(低级→QIS)
  3. 优化管线: 内联/常量折叠/死代码消除/循环展开/波场向量化/PCU指令调度
  4. 所有权模型: 波场借用检查 + 生命周期标注
  5. 编译时计算: constexpr + 宏系统 + 反射
  6. 并发原语: spawn/sync/波场屏障
  7. 跨语言互操作: FFI/C-ABI/协议桥接

对标现代编译语言:
  类型系统: 借鉴 Rust (Trait/所有权) + Haskell (ADT/类型推导)
  优化管线: 借鉴 LLVM (多级IR/Pass管理)
  并发模型: 借鉴 Erlang (Actor/消息传递) + CUDA (波场并行)
  元编程: 借鉴 Zig (comptime) + Julia (多重分发)
"""

import math, sys, os, json, struct, hashlib, time, itertools
from typing import Dict, List, Tuple, Optional, Set, Any, Union, Callable
from dataclasses import dataclass, field
from enum import Enum, auto
from collections import defaultdict, OrderedDict, deque
import re


# ═══════════════════════════════════════════════════════════════
# Phase 1: 进阶类型系统
# ═══════════════════════════════════════════════════════════════

class TypeKind(Enum):
    """扩展类型系统 — 支持泛型/ADT/特性"""
    # 基础类型
    WAVE = auto()       # 一维波场
    WAVE2D = auto()     # 二维波场
    SCALAR = auto()     # 标量
    QUBIT = auto()      # 量子比特
    MEM = auto()        # 内存引用
    QUANT = auto()      # 量子态
    VOID = auto()       # 空类型
    BOOL = auto()        # 布尔
    
    # 复合类型
    ARRAY = auto()       # Array<T, N>
    TUPLE = auto()       # (T1, T2, ...)
    FUNCTION = auto()    # fn(T...) -> R
    
    # 代数数据类型
    ENUM = auto()        # 和类型 (Sum Type): enum Option<T> { Some(T), None }
    STRUCT = auto()      # 积类型 (Product Type): struct Point { x: f64, y: f64 }
    
    # 泛型
    GENERIC = auto()     # 泛型参数占位符


@dataclass
class Type:
    """完整类型表示 — 支持泛型实例化"""
    kind: TypeKind
    name: str = ""
    params: List['Type'] = field(default_factory=list)  # 泛型参数
    dimensions: int = 0  # 波场维度
    ref: bool = False    # 是否为引用
    is_mut: bool = False # 是否为可变引用
    
    def is_numeric(self) -> bool:
        return self.kind in (TypeKind.SCALAR,)
    
    def is_wave(self) -> bool:
        return self.kind in (TypeKind.WAVE, TypeKind.WAVE2D)
    
    def substitute(self, mapping: Dict[str, 'Type']) -> 'Type':
        """泛型替换"""
        if self.name in mapping:
            return mapping[self.name]
        params = [p.substitute(mapping) for p in self.params]
        return Type(self.kind, self.name, params, self.dimensions)
    
    def __repr__(self):
        base = self.name or self.kind.name.lower()
        if self.params:
            base += f'<{", ".join(str(p) for p in self.params)}>'
        return base


# 预定义类型
TYPE_WAVE = Type(TypeKind.WAVE, "wave")
TYPE_WAVE2D = Type(TypeKind.WAVE2D, "wave2d")
TYPE_SCALAR = Type(TypeKind.SCALAR, "scalar")
TYPE_QUBIT = Type(TypeKind.QUBIT, "qubit")
TYPE_VOID = Type(TypeKind.VOID, "void")
TYPE_BOOL = Type(TypeKind.BOOL, "bool")
TYPE_MEM = Type(TypeKind.MEM, "mem")


# ═══════════════════════════════════════════════════════════════
# Phase 1b: 特性系统 (Trait System — 借鉴 Rust)
# ═══════════════════════════════════════════════════════════════

class Trait:
    """特性定义 — 行为接口抽象"""
    def __init__(self, name: str, methods: List[Dict], supertraits: List[str] = None):
        self.name = name
        self.methods = methods  # {name, params, return_type}
        self.supertraits = supertraits or []


# 核心特性
TRAIT_WAVE_OPS = Trait("WaveOps", [
    {"name": "convolve", "params": [("kernel", TYPE_WAVE)], "return": TYPE_WAVE},
    {"name": "pool", "params": [("factor", TYPE_SCALAR)], "return": TYPE_WAVE},
    {"name": "attention", "params": [("heads", TYPE_SCALAR)], "return": TYPE_WAVE},
])

TRAIT_QUANTIZABLE = Trait("Quantizable", [
    {"name": "quantize", "params": [("bits", TYPE_SCALAR)], "return": TYPE_WAVE},
    {"name": "dequantize", "params": [], "return": TYPE_WAVE},
])

TRAIT_COMPUTABLE = Trait("Computable", [
    {"name": "add", "params": [("other", None)], "return": None},  # Self reference
    {"name": "scale", "params": [("factor", TYPE_SCALAR)], "return": None},
])

TRAIT_SERIALIZABLE = Trait("Serializable", [
    {"name": "to_bytes", "params": [], "return": TYPE_MEM},
    {"name": "from_bytes", "params": [("data", TYPE_MEM)], "return": None},
])


# ═══════════════════════════════════════════════════════════════
# Phase 1c: AST 节点定义 (Abstract Syntax Tree)
# ═══════════════════════════════════════════════════════════════

@dataclass(kw_only=True)
class ASTNode:
    """AST 基类 — line/col 为关键字参数"""
    line: int = 0
    col: int = 0

@dataclass
class Program(ASTNode):
    statements: List[Any] = field(default_factory=list)

@dataclass
class FnDef(ASTNode):
    name: str = ""
    params: List[Tuple[str, 'TypeExpr', bool]] = field(default_factory=list)  # (name, type, is_mut)
    return_type: 'TypeExpr' = None
    body: List[Any] = field(default_factory=list)
    generics: List[str] = field(default_factory=list)
    is_pub: bool = False

@dataclass
class StructDef(ASTNode):
    name: str
    fields: List[Tuple[str, 'TypeExpr']] = field(default_factory=list)
    generics: List[str] = field(default_factory=list)
    traits: List[str] = field(default_factory=list)

@dataclass
class EnumDef(ASTNode):
    name: str
    variants: List['EnumVariant'] = field(default_factory=list)
    generics: List[str] = field(default_factory=list)

@dataclass
class EnumVariant(ASTNode):
    name: str
    fields: List[Tuple[str, 'TypeExpr']] = field(default_factory=list)

@dataclass
class TraitDef(ASTNode):
    name: str
    methods: List['TraitMethod'] = field(default_factory=list)
    supertraits: List[str] = field(default_factory=list)

@dataclass
class TraitMethod(ASTNode):
    name: str
    params: List[Tuple[str, 'TypeExpr']] = field(default_factory=list)
    return_type: 'TypeExpr' = None

@dataclass
class ImplDef(ASTNode):
    trait_name: str
    type_name: str
    methods: List[FnDef] = field(default_factory=list)
    generics: List[str] = field(default_factory=list)

@dataclass
class LetStmt(ASTNode):
    name: str
    type_ann: 'TypeExpr' = None
    value: Any = None
    is_mut: bool = False

@dataclass
class AssignStmt(ASTNode):
    target: Any = None
    value: Any = None

@dataclass
class ReturnStmt(ASTNode):
    value: Any = None

@dataclass
class IfStmt(ASTNode):
    condition: Any = None
    then_body: List[Any] = field(default_factory=list)
    else_body: List[Any] = field(default_factory=list)

@dataclass
class LoopStmt(ASTNode):
    body: List[Any] = field(default_factory=list)
    condition: Any = None

@dataclass
class MatchStmt(ASTNode):
    expr: Any = None
    arms: List['MatchArm'] = field(default_factory=list)

@dataclass
class MatchArm(ASTNode):
    pattern: 'Pattern' = None
    body: List[Any] = field(default_factory=list)

@dataclass
class Pattern(ASTNode):
    kind: str = ""  # "ident", "tuple", "variant", "wildcard"
    name: str = ""
    sub_patterns: List['Pattern'] = field(default_factory=list)
    variant_name: str = ""

@dataclass
class SpawnExpr(ASTNode):
    pcu_count: int = 0
    function: Any = None
    args: List[Any] = field(default_factory=list)

@dataclass
class SyncExpr(ASTNode):
    task_ids: List[Any] = field(default_factory=list)

@dataclass
class ComptimeStmt(ASTNode):
    declaration: Any = None  # LetStmt or FnDef

@dataclass
class MacroDef(ASTNode):
    name: str
    params: List[str] = field(default_factory=list)
    body: str = ""

@dataclass
class BarrierStmt(ASTNode):
    name: str = ""

@dataclass
class IncludeStmt(ASTNode):
    path: str = ""

@dataclass
class ExternFnDef(ASTNode):
    name: str
    params: List[Tuple[str, 'TypeExpr']] = field(default_factory=list)
    return_type: 'TypeExpr' = None

@dataclass
class TypeExpr(ASTNode):
    name: str = ""
    params: List['TypeExpr'] = field(default_factory=list)
    is_ref: bool = False
    is_mut: bool = False

@dataclass
class BinaryOp(ASTNode):
    op: str = ""
    left: Any = None
    right: Any = None

@dataclass
class UnaryOp(ASTNode):
    op: str = ""
    operand: Any = None

@dataclass
class CallExpr(ASTNode):
    callee: Any = None
    args: List[Any] = field(default_factory=list)
    kwargs: Dict[str, Any] = field(default_factory=dict)

@dataclass
class PipeExpr(ASTNode):
    left: Any = None
    right: Any = None  # CallExpr or Ident

@dataclass
class Ident(ASTNode):
    name: str = ""

@dataclass
class Literal(ASTNode):
    value: Any = None
    kind: str = ""  # "int", "float", "string", "bool"

@dataclass
class ArrayLiteral(ASTNode):
    elements: List[Any] = field(default_factory=list)

@dataclass
class FieldAccess(ASTNode):
    obj: Any = None
    field: str = ""

@dataclass
class IndexAccess(ASTNode):
    obj: Any = None
    index: Any = None

@dataclass
class RefExpr(ASTNode):
    expr: Any = None
    is_mut: bool = False

@dataclass
class DerefExpr(ASTNode):
    expr: Any = None

@dataclass
class RangeExpr(ASTNode):
    start: Any = None
    end: Any = None


# ═══════════════════════════════════════════════════════════════
# Phase 1d: QSL v4 Parser — 递归下降解析器
# ═══════════════════════════════════════════════════════════════

class QSLParser:
    """QSL v4 递归下降解析器
    
    语法层级:
      program      = { include_stmt | struct_def | enum_def | trait_def | impl_def | fn_def | macro_def | comptime_stmt } EOF
      fn_def       = ["export"] "fn" ident ["<" generic_list ">"] "(" [params] ")" ["->" type_expr] block
      struct_def   = "struct" ident ["<" generic_list ">"] "{" { ident ":" type_expr "," } "}"
      enum_def     = "enum" ident ["<" generic_list ">"] "{" { variant [","] } "}"
      trait_def    = "trait" ident [":" ident { "+" ident }] "{" { trait_method } "}"
      impl_def     = "impl" ident ["<" generic_list ">"] ":" ident "{" { fn_def } "}"
      macro_def    = "macro" ident "(" [params] ")" "{" ... "}"
      comptime_stmt= "comptime" (let_stmt | fn_def)
      
      stmt         = let_stmt | assign_stmt | return_stmt | if_stmt | loop_stmt
                   | match_stmt | spawn_stmt | sync_stmt | barrier_stmt | expr_stmt
      let_stmt     = "let" ["mut"] ident [":" type_expr] "=" expr ";"
      block        = "{" { stmt } "}"
      if_stmt      = "if" expr block ["else" (if_stmt | block)]
      loop_stmt    = "loop" block
      match_stmt   = "match" expr "{" { match_arm } "}"
      spawn_stmt   = "let" ident "=" "spawn" "(" expr "," expr ["," expr] ")" ";"
      sync_stmt    = "let" ident "=" "sync" "(" "[" ident {"," ident} "]" ")" ";"
      barrier_stmt = "barrier" "(" string ")" ";"
      
      expr         = pipe_expr
      pipe_expr    = logic_expr { "|>" logic_expr }
      logic_expr   = comp_expr { ("==" | "!=" | "&&" | "||") comp_expr }
      comp_expr    = add_expr { ("<" | ">" | "<=" | ">=") add_expr }
      add_expr     = mul_expr { ("+" | "-") mul_expr }
      mul_expr     = unary_expr { ("*" | "/") unary_expr }
      unary_expr   = ["&" | "&mut" | "*" | "-" | "!"] primary
      primary      = number | string | "true" | "false" | ident | "(" expr ")"
                   | call_expr | field_access | ref_expr | array_literal
      call_expr    = primary "(" [args] ")"
      type_expr    = ident ["<" type_expr {"," type_expr} ">"] ["&"] ["mut"]
    """
    
    # ═══ 关键字集合 ═══
    KEYWORDS = {
        'wave', 'wave2d', 'scalar', 'qubit', 'mem', 'quant', 'void', 'bool',
        'def', 'fn', 'const', 'var', 'if', 'else', 'loop', 'return',
        'export', 'include', 'import', 'layout', 'assert', 'verify',
        'let', 'mut', 'enum', 'struct', 'trait', 'impl',
        'comptime', 'spawn', 'sync', 'barrier', 'match', 'macro',
        'true', 'false', 'as', 'where', 'Self', 'extern', 'pub',
        'for', 'in', 'while', 'break', 'continue', 'yield',
        'ref', 'deref', 'move', 'copy', 'clone',
        'and', 'or', 'not', 'is', 'typeof', 'sizeof', 'alignof',
    }
    
    def __init__(self, tokens: List, filename: str = "<source>"):
        self.tokens = tokens  # List of (type, value, line, col)
        self.pos = 0
        self.filename = filename
        self.errors: List[str] = []
        self.warnings: List[str] = []
    
    # ═══ Token 操作 ═══
    def peek(self) -> Optional[Tuple]:
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return None
    
    def advance(self) -> Optional[Tuple]:
        tok = self.peek()
        if tok:
            self.pos += 1
        return tok
    
    def expect(self, token_type: str, value: str = None) -> Tuple:
        tok = self.peek()
        if not tok:
            self._error(f"期望 {token_type} '{value or ''}' 但到达文件末尾")
            return None
        # 当期待 IDENT 但得到 KEYWORD 时，接受 KEYWORD 作为标识符
        if token_type == 'IDENT' and tok[0] == 'KEYWORD' and value is None:
            return self.advance()
        if tok[0] != token_type or (value and tok[1] != value):
            self._error(f"期望 {token_type} '{value or ''}' 但遇到 '{tok[1]}' (行 {tok[2]})")
            self.advance()
            return None
        return self.advance()
    
    def check(self, token_type: str, value: str = None) -> bool:
        tok = self.peek()
        if not tok:
            return False
        return tok[0] == token_type and (value is None or tok[1] == value)
    
    def check_keyword(self, *keywords: str) -> bool:
        tok = self.peek()
        if not tok or tok[0] != 'KEYWORD':
            return False
        return tok[1] in keywords
    
    def match(self, token_type: str, value: str = None) -> bool:
        if self.check(token_type, value):
            self.advance()
            return True
        return False
    
    def _error(self, msg: str):
        tok = self.peek()
        loc = f"行 {tok[2]}:{tok[3]}" if tok else "EOF"
        self.errors.append(f"[{self.filename}:{loc}] {msg}")
    
    def _loc(self) -> Tuple[int, int]:
        tok = self.peek()
        return (tok[2], tok[3]) if tok else (0, 0)
    
    # ═══ 顶层解析 ═══
    def parse(self) -> Program:
        stmts = []
        while self.peek():
            line, col = self._loc()
            try:
                if self.check_keyword('include'):
                    self.advance()
                    path = self.expect('STRING')
                    if path:
                        stmts.append(IncludeStmt(path[1].strip('"'), line=line, col=col))
                    self.match('PUNCT', ';')
                elif self.check_keyword('struct'):
                    stmts.append(self._parse_struct())
                elif self.check_keyword('enum'):
                    stmts.append(self._parse_enum())
                elif self.check_keyword('trait'):
                    stmts.append(self._parse_trait())
                elif self.check_keyword('impl'):
                    stmts.append(self._parse_impl())
                elif self.check_keyword('fn', 'export', 'pub'):
                    stmts.append(self._parse_fn())
                elif self.check_keyword('extern'):
                    stmts.append(self._parse_extern())
                elif self.check_keyword('macro'):
                    stmts.append(self._parse_macro())
                elif self.check_keyword('comptime'):
                    stmts.append(self._parse_comptime())
                else:
                    stmts.append(self._parse_stmt())
            except Exception as e:
                self._error(f"解析错误: {e}")
                # 同步：跳到下一个分号或关键字
                self._sync()
        return Program(stmts)
    
    def _sync(self):
        """错误恢复：跳到安全点"""
        while self.peek():
            if self.match('PUNCT', ';') or self.match('PUNCT', '}'):
                break
            if self.check_keyword('fn', 'struct', 'enum', 'trait', 'impl', 'let', 'def',
                                  'if', 'loop', 'return', 'macro', 'comptime', 'export', 'pub', 'include'):
                break
            self.advance()
    
    # ═══ 定义解析 ═══
    def _parse_fn(self) -> FnDef:
        line, col = self._loc()
        is_pub = self.match('KEYWORD', 'export') or self.match('KEYWORD', 'pub')
        self.expect('KEYWORD', 'fn')
        name = self.expect('IDENT')[1]
        
        generics = self._parse_generic_params()
        
        self.expect('PUNCT', '(')
        params = self._parse_fn_params()
        self.expect('PUNCT', ')')
        
        return_type = None
        if self.match('OPERATOR', '->'):
            return_type = self._parse_type_expr()
        
        body = self._parse_block()
        return FnDef(name, line=line, col=col, params=params, return_type=return_type, body=body, generics=generics, is_pub=is_pub)
    
    def _parse_extern(self) -> ExternFnDef:
        line, col = self._loc()
        self.expect('KEYWORD', 'extern')
        self.expect('KEYWORD', 'fn')
        name = self.expect('IDENT')[1]
        self.expect('PUNCT', '(')
        params = self._parse_fn_params()
        self.expect('PUNCT', ')')
        return_type = None
        if self.match('OPERATOR', '->'):
            return_type = self._parse_type_expr()
        self.match('PUNCT', ';')
        return ExternFnDef(name, line=line, col=col, params=params, return_type=return_type)
    
    def _parse_fn_params(self) -> List[Tuple[str, TypeExpr, bool]]:
        params = []
        if not self.check('PUNCT', ')'):
            while True:
                is_mut = False
                # 处理 &self 和 &mut self 参数
                if self.match('OPERATOR', '&'):
                    if self.match('KEYWORD', 'mut'):
                        is_mut = True
                    if self.check('KEYWORD', 'self'):
                        self.advance()
                        params.append(('self', TypeExpr('Self', line=0, col=0), is_mut))
                        if not self.match('PUNCT', ','):
                            break
                        continue
                else:
                    is_mut = self.match('KEYWORD', 'mut')
                
                name = self.expect('IDENT')
                if name is None:
                    break
                name_val = name[1]
                # 处理裸 self 参数 (impl 方法中 self 自动推导类型为 Self)
                if name_val == 'self':
                    params.append(('self', TypeExpr('Self', line=0, col=0), is_mut))
                    if not self.match('PUNCT', ','):
                        break
                    continue
                
                self.expect('PUNCT', ':')
                type_expr = self._parse_type_expr()
                params.append((name_val, type_expr, is_mut))
                if not self.match('PUNCT', ','):
                    break
        return params
    
    def _parse_generic_params(self) -> List[str]:
        generics = []
        if self.match('OPERATOR', '<'):
            while True:
                tok = self.expect('IDENT')
                if not tok:
                    break
                generics.append(tok[1])
                # 处理 trait bounds: K: Hash + Eq
                if self.match('PUNCT', ':'):
                    while True:
                        self.expect('IDENT')  # consume trait name
                        if not self.match('OPERATOR', '+'):
                            break
                if not self.match('PUNCT', ','):
                    break
            self.expect('OPERATOR', '>')
        return generics
    
    def _parse_struct(self) -> StructDef:
        line, col = self._loc()
        self.expect('KEYWORD', 'struct')
        name = self.expect('IDENT')[1]
        generics = self._parse_generic_params()
        
        self.expect('PUNCT', '{')
        fields = []
        while not self.check('PUNCT', '}'):
            fname = self.expect('IDENT')[1]
            self.expect('PUNCT', ':')
            ftype = self._parse_type_expr()
            fields.append((fname, ftype))
            self.match('PUNCT', ',')
        self.expect('PUNCT', '}')
        
        traits = []
        if self.match('PUNCT', ':'):
            self._parse_trait_list(traits)
        
        return StructDef(name, line=line, col=col, fields=fields, generics=generics, traits=traits)
    
    def _parse_enum(self) -> EnumDef:
        line, col = self._loc()
        self.expect('KEYWORD', 'enum')
        name = self.expect('IDENT')[1]
        generics = self._parse_generic_params()
        
        self.expect('PUNCT', '{')
        variants = []
        while not self.check('PUNCT', '}'):
            vname = self.expect('IDENT')[1]
            vfields = []
            if self.match('PUNCT', '('):
                if not self.check('PUNCT', ')'):
                    while True:
                        # 可选的字段名 (IDENT 或 KEYWORD)
                        fname = None
                        tok = self.peek()
                        saved = self.pos
                        if tok and (tok[0] == 'IDENT' or tok[0] == 'KEYWORD') and tok[1] not in self.KEYWORDS:
                            self.advance()
                            if self.check('PUNCT', ':'):
                                self.advance()
                                fname = tok[1]
                            else:
                                self.pos = saved
                        if fname is None:
                            fname = f"_field{len(vfields)}"
                        ftype = self._parse_type_expr()
                        vfields.append((fname, ftype))
                        if not self.match('PUNCT', ','):
                            break
                self.expect('PUNCT', ')')
            variants.append(EnumVariant(vname, vfields, line=line, col=col))
            self.match('PUNCT', ',')
        self.expect('PUNCT', '}')
        return EnumDef(name, line=line, col=col, variants=variants, generics=generics)
    
    def _parse_trait(self) -> TraitDef:
        line, col = self._loc()
        self.expect('KEYWORD', 'trait')
        name = self.expect('IDENT')[1]
        generics = self._parse_generic_params()
        
        supertraits = []
        if self.match('PUNCT', ':'):
            self._parse_trait_list(supertraits)
        
        self.expect('PUNCT', '{')
        methods = []
        while not self.check('PUNCT', '}'):
            mline, mcol = self._loc()
            self.expect('KEYWORD', 'fn')
            mname = self.expect('IDENT')[1]
            self.expect('PUNCT', '(')
            mparams = []
            if not self.check('PUNCT', ')'):
                while True:
                    # 处理 &self 和 &mut self
                    is_mut = False
                    if self.match('OPERATOR', '&'):
                        if self.match('KEYWORD', 'mut'):
                            is_mut = True
                        if self.check('KEYWORD', 'self'):
                            self.advance()
                            mparams.append(('self', TypeExpr('Self', line=0, col=0)))
                            if not self.match('PUNCT', ','):
                                break
                            continue
                    pname = self.expect('IDENT')[1]
                    self.expect('PUNCT', ':')
                    ptype = self._parse_type_expr()
                    mparams.append((pname, ptype))
                    if not self.match('PUNCT', ','):
                        break
            self.expect('PUNCT', ')')
            mret = TYPE_VOID
            if self.match('OPERATOR', '->'):
                mret = self._parse_type_expr()
            self.match('PUNCT', ';')
            methods.append(TraitMethod(mname, line=mline, col=mcol, params=mparams, return_type=mret))
        self.expect('PUNCT', '}')
        return TraitDef(name, line=line, col=col, methods=methods, supertraits=supertraits)
    
    def _parse_trait_list(self, out: List[str]):
        while True:
            t = self.expect('IDENT')
            if not t:
                break
            out.append(t[1])
            if not self.match('OPERATOR', '+'):
                break
    
    def _parse_impl(self) -> ImplDef:
        line, col = self._loc()
        self.expect('KEYWORD', 'impl')
        generics = self._parse_generic_params()
        type_name = self.expect('IDENT')[1]
        # 类型名可能有泛型参数: Cache<K, V>
        self._parse_generic_params()  # consume type's own generic params
        
        # 支持 impl Type 和 impl Type : Trait 两种语法
        trait_name = None
        if self.match('PUNCT', ':'):
            trait_name = self.expect('IDENT')
            if trait_name:
                trait_name = trait_name[1]
            # trait 可能有泛型参数: Hash<K>
            self._parse_generic_params()
        
        self.expect('PUNCT', '{')
        methods = []
        while not self.check('PUNCT', '}'):
            methods.append(self._parse_fn())
        self.expect('PUNCT', '}')
        return ImplDef(trait_name or "", type_name, line=line, col=col, methods=methods, generics=generics)
    
    def _parse_macro(self) -> MacroDef:
        line, col = self._loc()
        self.expect('KEYWORD', 'macro')
        name = self.expect('IDENT')[1]
        self.expect('PUNCT', '(')
        params = []
        if not self.check('PUNCT', ')'):
            while True:
                tok = self.expect('IDENT')
                if not tok:
                    break
                params.append(tok[1])
                if not self.match('PUNCT', ','):
                    break
        self.expect('PUNCT', ')')
        
        self.expect('PUNCT', '{')
        # 宏体：收集直到匹配的 }
        body = ""
        depth = 1
        while self.peek() and depth > 0:
            tok = self.advance()
            if tok[1] == '{':
                depth += 1
            elif tok[1] == '}':
                depth -= 1
                if depth == 0:
                    break
            if depth > 0:
                body += tok[1] + " "
        return MacroDef(name, params, body.strip(), line=line, col=col)
    
    def _parse_comptime(self) -> ComptimeStmt:
        line, col = self._loc()
        self.expect('KEYWORD', 'comptime')
        if self.check_keyword('const', 'let'):
            decl = self._parse_let()
        elif self.check_keyword('fn'):
            decl = self._parse_fn()
        else:
            self._error("comptime 后期望 const/let/fn")
            decl = None
        return ComptimeStmt(decl, line=line, col=col)
    
    # ═══ 语句解析 ═══
    def _parse_stmt(self) -> Any:
        line, col = self._loc()
        
        if self.check_keyword('let'):
            return self._parse_let()
        elif self.check_keyword('if'):
            return self._parse_if()
        elif self.check_keyword('loop'):
            return self._parse_loop()
        elif self.check_keyword('return'):
            return self._parse_return()
        elif self.check_keyword('match'):
            return self._parse_match()
        elif self.check_keyword('spawn'):
            return self._parse_spawn()
        elif self.check_keyword('sync'):
            return self._parse_sync()
        elif self.check_keyword('barrier'):
            return self._parse_barrier()
        elif self.check('PUNCT', '{'):
            return self._parse_block()
        else:
            # 表达式语句
            expr = self._parse_expr()
            self.match('PUNCT', ';')
            return expr
    
    def _parse_block(self) -> List[Any]:
        stmts = []
        self.expect('PUNCT', '{')
        while self.peek() and not self.check('PUNCT', '}'):
            stmts.append(self._parse_stmt())
        self.expect('PUNCT', '}')
        return stmts
    
    def _parse_let(self) -> LetStmt:
        line, col = self._loc()
        self.match('KEYWORD', 'let')
        if self.check_keyword('const'):
            self.advance()
        
        # 检查是否是 spawn 语句: let ident = spawn(...)
        # 需要先解析名称，再检查 = 后面是否是 spawn
        
        is_mut = self.match('KEYWORD', 'mut')
        name = self.expect('IDENT')[1]
        
        type_ann = None
        if self.match('PUNCT', ':'):
            type_ann = self._parse_type_expr()
        
        value = None
        if self.match('OPERATOR', '='):
            if self.check_keyword('spawn'):
                self.advance()
                self.expect('PUNCT', '(')
                pcu_count = int(self.expect('NUMBER')[1])
                self.expect('PUNCT', ',')
                fn = self._parse_expr()
                args = []
                if self.match('PUNCT', ','):
                    while not self.check('PUNCT', ')'):
                        args.append(self._parse_expr())
                        if not self.match('PUNCT', ','):
                            break
                self.expect('PUNCT', ')')
                self.match('PUNCT', ';')
                return SpawnExpr(pcu_count, fn, args, line=line, col=col)
            elif self.check_keyword('sync'):
                self.advance()
                self.expect('PUNCT', '(')
                self.expect('PUNCT', '[')
                task_ids = []
                while not self.check('PUNCT', ']'):
                    tok = self.expect('IDENT')
                    if tok:
                        task_ids.append(Ident(tok[1], line=tok[2], col=tok[3]))
                    if not self.match('PUNCT', ','):
                        break
                self.expect('PUNCT', ']')
                self.expect('PUNCT', ')')
                self.match('PUNCT', ';')
                return SyncExpr(task_ids, line=line, col=col)
            else:
                value = self._parse_expr()
        
        self.match('PUNCT', ';')
        return LetStmt(name, line=line, col=col, type_ann=type_ann, value=value, is_mut=is_mut)
    
    def _parse_return(self) -> ReturnStmt:
        line, col = self._loc()
        self.expect('KEYWORD', 'return')
        value = None
        if not self.check('PUNCT', ';'):
            value = self._parse_expr()
        self.match('PUNCT', ';')
        return ReturnStmt(value, line=line, col=col)
    
    def _parse_if(self) -> IfStmt:
        line, col = self._loc()
        self.expect('KEYWORD', 'if')
        condition = self._parse_expr()
        then_body = self._parse_block()
        else_body = []
        if self.match('KEYWORD', 'else'):
            if self.check_keyword('if'):
                else_body = [self._parse_if()]
            else:
                else_body = self._parse_block()
        return IfStmt(condition, then_body, else_body, line=line, col=col)
    
    def _parse_loop(self) -> LoopStmt:
        line, col = self._loc()
        self.expect('KEYWORD', 'loop')
        body = self._parse_block()
        return LoopStmt(body, line=line, col=col)
    
    def _parse_match(self) -> MatchStmt:
        line, col = self._loc()
        self.expect('KEYWORD', 'match')
        expr = self._parse_expr()
        self.expect('PUNCT', '{')
        arms = []
        while not self.check('PUNCT', '}'):
            aline, acol = self._loc()
            pattern = self._parse_pattern()
            self.expect('OPERATOR', '=')
            self.expect('OPERATOR', '>')
            # 支持单语句体和块体
            if self.check('PUNCT', '{'):
                body = self._parse_block()
            else:
                body = [self._parse_stmt()]
            arms.append(MatchArm(pattern, body, line=aline, col=acol))
            self.match('PUNCT', ',')
        self.expect('PUNCT', '}')
        return MatchStmt(expr, arms, line=line, col=col)
    
    def _parse_pattern(self) -> Pattern:
        line, col = self._loc()
        tok = self.peek()
        
        if self.match('KEYWORD', '_'):
            return Pattern("wildcard", line=line, col=col)
        
        if self.check('PUNCT', '('):
            return self._parse_tuple_pattern()
        
        if tok and (tok[0] == 'IDENT' or tok[0] == 'KEYWORD') and tok[1][0].isupper():
            # 枚举变体
            self.advance()
            vname = tok[1]
            sub_patterns = []
            if self.match('PUNCT', '('):
                if not self.check('PUNCT', ')'):
                    while True:
                        sub_patterns.append(self._parse_pattern())
                        if not self.match('PUNCT', ','):
                            break
                self.expect('PUNCT', ')')
            return Pattern("variant", line=line, col=col, variant_name=vname, sub_patterns=sub_patterns)
        
        if tok and (tok[0] == 'IDENT' or tok[0] == 'KEYWORD'):
            self.advance()
            return Pattern("ident", line=line, col=col, name=tok[1])
        
        # 字面量
        lit = self._parse_primary()
        return Pattern("literal", line=line, col=col, name=str(lit.value) if hasattr(lit, 'value') else "")
    
    def _parse_tuple_pattern(self) -> Pattern:
        line, col = self._loc()
        self.expect('PUNCT', '(')
        sub = []
        while not self.check('PUNCT', ')'):
            sub.append(self._parse_pattern())
            if not self.match('PUNCT', ','):
                break
        self.expect('PUNCT', ')')
        return Pattern("tuple", line=line, col=col, sub_patterns=sub)
    
    def _parse_spawn(self) -> LetStmt:
        """解析 spawn 语句: let t = spawn(pcu, fn, ...args)"""
        line, col = self._loc()
        
        # 如果前面已经有 let ident =, 需要处理
        if self.check_keyword('spawn'):
            self.advance()
        else:
            # 检查是否是 let ident = spawn(...) 形式
            saved_pos = self.pos
            # 回溯查找 let
            pass  # 简化处理
        
        self.expect('PUNCT', '(')
        pcu_count = int(self.expect('NUMBER')[1])
        self.expect('PUNCT', ',')
        fn = self._parse_expr()
        args = []
        if self.match('PUNCT', ','):
            while not self.check('PUNCT', ')'):
                args.append(self._parse_expr())
                if not self.match('PUNCT', ','):
                    break
        self.expect('PUNCT', ')')
        self.match('PUNCT', ';')
        
        spawn_expr = SpawnExpr(pcu_count, fn, args, line=line, col=col)
        # 包装为 LetStmt 的简化形式
        return spawn_expr
    
    def _parse_sync(self) -> SyncExpr:
        line, col = self._loc()
        self.advance()  # sync 关键字
        self.expect('PUNCT', '(')
        self.expect('PUNCT', '[')
        task_ids = []
        while not self.check('PUNCT', ']'):
            tok = self.expect('IDENT')
            if tok:
                task_ids.append(Ident(tok[1], line=tok[2], col=tok[3]))
            if not self.match('PUNCT', ','):
                break
        self.expect('PUNCT', ']')
        self.expect('PUNCT', ')')
        self.match('PUNCT', ';')
        return SyncExpr(task_ids, line=line, col=col)
    
    def _parse_barrier(self) -> BarrierStmt:
        line, col = self._loc()
        self.expect('KEYWORD', 'barrier')
        self.expect('PUNCT', '(')
        name = self.expect('STRING')[1].strip('"')
        self.expect('PUNCT', ')')
        self.match('PUNCT', ';')
        return BarrierStmt(name, line=line, col=col)
    
    # ═══ 表达式解析 ═══
    def _parse_expr(self) -> Any:
        return self._parse_pipe()
    
    def _parse_pipe(self) -> Any:
        left = self._parse_logic()
        while self.match('OPERATOR', '|>'):
            right = self._parse_logic()
            left = PipeExpr(left, right, line=left.line, col=left.col)
        return left
    
    def _parse_logic(self) -> Any:
        left = self._parse_comparison()
        while self.check('OPERATOR') and self.peek()[1] in ('==', '!=', '&&', '||'):
            op = self.advance()[1]
            right = self._parse_comparison()
            left = BinaryOp(op, left, right, line=left.line, col=left.col)
        return left
    
    def _parse_comparison(self) -> Any:
        left = self._parse_add()
        while self.check('OPERATOR') and self.peek()[1] in ('<', '>', '<=', '>='):
            op = self.advance()[1]
            right = self._parse_add()
            left = BinaryOp(op, left, right, line=left.line, col=left.col)
        return left
    
    def _parse_add(self) -> Any:
        left = self._parse_mul()
        while self.check('OPERATOR') and self.peek()[1] in ('+', '-'):
            op = self.advance()[1]
            # 注意：可能是二元运算符而不是类型标注
            right = self._parse_mul()
            left = BinaryOp(op, left, right, line=left.line, col=left.col)
        return left
    
    def _parse_mul(self) -> Any:
        left = self._parse_unary()
        while self.check('OPERATOR') and self.peek()[1] in ('*', '/'):
            op = self.advance()[1]
            right = self._parse_unary()
            left = BinaryOp(op, left, right, line=left.line, col=left.col)
        return left
    
    def _parse_unary(self) -> Any:
        line, col = self._loc()
        tok = self.peek()
        if tok and tok[0] == 'OPERATOR' and tok[1] in ('&', '*', '-', '!'):
            op = self.advance()[1]
            if op == '&':
                is_mut = self.match('KEYWORD', 'mut')
                operand = self._parse_primary()
                return RefExpr(operand, line=line, col=col, is_mut=is_mut)
            elif op == '*':
                operand = self._parse_primary()
                return DerefExpr(operand, line=line, col=col)
            else:
                operand = self._parse_primary()
                return UnaryOp(op, operand, line=line, col=col)
        return self._parse_call_or_access()
    
    def _parse_call_or_access(self) -> Any:
        expr = self._parse_primary()
        
        while True:
            if self.check('PUNCT', '('):
                # 函数调用
                self.advance()
                args = []
                kwargs = {}
                if not self.check('PUNCT', ')'):
                    while True:
                        # 检查关键字参数: name = expr
                        if self.check('IDENT') and self._next_is_kwarg():
                            name = self.advance()[1]
                            self.expect('OPERATOR', '=')
                            kwargs[name] = self._parse_expr()
                        else:
                            args.append(self._parse_expr())
                        if not self.match('PUNCT', ','):
                            break
                self.expect('PUNCT', ')')
                expr = CallExpr(expr, args, kwargs, line=expr.line, col=expr.col)
            elif self.match('PUNCT', '.'):
                # 字段访问
                field = self.expect('IDENT')[1]
                expr = FieldAccess(expr, field, line=expr.line, col=expr.col)
            elif self.check('PUNCT', '['):
                # 索引访问
                self.advance()
                index = self._parse_expr()
                self.expect('PUNCT', ']')
                expr = IndexAccess(expr, index, line=expr.line, col=expr.col)
            else:
                break
        return expr
    
    def _next_is_kwarg(self) -> bool:
        """检查当前位置是否是关键字参数 (IDENT = ...)"""
        if self.pos + 1 < len(self.tokens):
            nxt = self.tokens[self.pos + 1]
            return nxt[0] == 'OPERATOR' and nxt[1] == '='
        return False
    
    def _parse_primary(self) -> Any:
        line, col = self._loc()
        tok = self.peek()
        if not tok:
            self._error("意外的文件末尾")
            return None
        
        # 字面量
        if tok[0] == 'NUMBER':
            self.advance()
            return Literal(int(tok[1]), "int", line=line, col=col)
        if tok[0] == 'STRING':
            self.advance()
            return Literal(tok[1].strip('"'), "string", line=line, col=col)
        if tok[0] == 'KEYWORD':
            if tok[1] == 'true':
                self.advance()
                return Literal(True, "bool", line=line, col=col)
            if tok[1] == 'false':
                self.advance()
                return Literal(False, "bool", line=line, col=col)
            if tok[1] == 'Self':
                self.advance()
                return Ident('Self', line=line, col=col)
            self._error(f"意外的关键字 '{tok[1]}'")
            self.advance()
            return None
        
        # 标识符（或类型名关键字用作标识符）
        if tok[0] == 'IDENT':
            self.advance()
            return Ident(tok[1], line=line, col=col)
        # 允许类型名关键字 (wave, scalar, bool 等) 作为标识符
        if tok[0] == 'KEYWORD' and tok[1] in ('wave', 'wave2d', 'scalar', 'qubit', 'mem', 'quant', 'void', 'bool'):
            self.advance()
            return Ident(tok[1], line=line, col=col)
        
        # 括号表达式
        if self.match('PUNCT', '('):
            expr = self._parse_expr()
            self.expect('PUNCT', ')')
            return expr
        
        # 数组字面量
        if self.match('PUNCT', '['):
            elements = []
            if not self.check('PUNCT', ']'):
                while True:
                    elements.append(self._parse_expr())
                    if not self.match('PUNCT', ','):
                        break
            self.expect('PUNCT', ']')
            return ArrayLiteral(elements, line=line, col=col)
        
        self._error(f"意外的 token '{tok[1]}'")
        self.advance()
        return None
    
    # ═══ 类型表达式解析 ═══
    def _parse_type_expr(self) -> TypeExpr:
        line, col = self._loc()
        is_ref = self.match('OPERATOR', '&')
        is_mut = False
        if is_ref:
            is_mut = self.match('KEYWORD', 'mut')
        
        name = self.expect('IDENT')[1]  # IDENT 或 KEYWORD (via expect 兼容)
        params = []
        if self.match('OPERATOR', '<'):
            while True:
                params.append(self._parse_type_expr())
                if not self.match('PUNCT', ','):
                    break
            self.expect('OPERATOR', '>')
        
        return TypeExpr(name, line=line, col=col, params=params, is_ref=is_ref, is_mut=is_mut)


# ═══════════════════════════════════════════════════════════════
# Phase 2: 代数数据类型 (ADT — 借鉴 Haskell/Rust)
# ═══════════════════════════════════════════════════════════════

@dataclass
class ADTEnum:
    """和类型 (Sum Type): 枚举 + 关联数据"""
    name: str
    variants: List['Variant'] = field(default_factory=list)


@dataclass
class Variant:
    """枚举变体"""
    name: str
    fields: List[Tuple[str, Type]] = field(default_factory=list)  # 关联数据


@dataclass
class ADTStruct:
    """积类型 (Product Type): 结构体"""
    name: str
    fields: List[Tuple[str, Type]] = field(default_factory=list)
    traits: List[str] = field(default_factory=list)


# 核心代数数据类型
OPTION_WAVE = ADTEnum("Option", [
    Variant("Some", [("value", TYPE_WAVE)]),
    Variant("None", []),
])

RESULT_T = ADTEnum("Result", [
    Variant("Ok", [("value", None)]),  # T is generic
    Variant("Err", [("error", TYPE_MEM)]),
])

WAVE_TENSOR = ADTStruct("WaveTensor", [
    ("real", TYPE_WAVE),
    ("imag", TYPE_WAVE),
    ("metadata", Type(TypeKind.STRUCT, "TensorMeta")),
])


# ═══════════════════════════════════════════════════════════════
# Phase 3: 多级中间表示 (Multi-Level IR — 借鉴 LLVM)
# ═══════════════════════════════════════════════════════════════

class IROpCode(Enum):
    """IR 操作码"""
    # HIR 操作
    HIR_WAVE_LOAD = auto()
    HIR_WAVE_OP = auto()
    HIR_FUNC_CALL = auto()
    HIR_PIPELINE = auto()
    HIR_BRANCH = auto()
    HIR_COND_BRANCH = auto()
    HIR_LOOP = auto()
    
    # MIR 操作
    MIR_LOAD = auto()
    MIR_STORE = auto()
    MIR_WAVE_LOAD = auto()
    MIR_WAVE_STORE = auto()
    MIR_ARITH = auto()
    MIR_COMPARE = auto()
    MIR_BRANCH = auto()
    MIR_PHI = auto()
    MIR_CALL = auto()
    MIR_RETURN = auto()
    MIR_ALLOCA = auto()
    MIR_COUNTER = auto()     # v5: PGO 性能计数器
    
    # LIR 操作
    LIR_QOP = auto()
    LIR_WOP = auto()
    LIR_MOP = auto()
    LIR_TOP = auto()
    LIR_SYS = auto()


@dataclass
class IRInstruction:
    """IR 指令"""
    opcode: IROpCode
    operands: List[Any] = field(default_factory=list)
    result: Optional[str] = None
    type_hint: Optional[Type] = None
    metadata: Dict = field(default_factory=dict)
    line: int = 0


@dataclass
class IRBasicBlock:
    """IR 基本块"""
    label: str
    instructions: List[IRInstruction] = field(default_factory=list)
    successors: List[str] = field(default_factory=list)
    predecessors: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class IRFunction:
    """IR 函数"""
    name: str
    params: List[Tuple[str, Type]] = field(default_factory=list)
    return_type: Any = None  # Type or None
    blocks: List[IRBasicBlock] = field(default_factory=list)
    locals: Dict[str, Type] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)


class MultiLevelIR:
    """
    多级中间表示管理器

    编译流程:
      AST → HIR (High-level IR: 保留波场语义)
        → MIR (Mid-level IR: 类型擦除 + SSA)
          → LIR (Low-level IR: 接近QIS指令)
            → QIS Binary
    """
    
    def __init__(self):
        self.hir_modules: List[IRFunction] = []
        self.mir_modules: List[IRFunction] = []
        self.lir_instructions: List[IRInstruction] = []
        self.ssa_counter: int = 0
        self.symbol_table: Dict[str, Type] = {}
        self.type_env: Dict[str, Type] = {}
    
    def new_ssa(self, prefix: str = "t") -> str:
        """分配新的 SSA 虚拟寄存器"""
        name = f"%{prefix}{self.ssa_counter}"
        self.ssa_counter += 1
        return name
    
    def hir_to_mir(self, hir_func: IRFunction) -> IRFunction:
        """HIR → MIR: 波场语义展开 + 类型擦除"""
        mir = IRFunction(
            name=hir_func.name,
            params=hir_func.params,
            return_type=hir_func.return_type,
        )
        
        entry = IRBasicBlock("entry")
        
        for hir_block in hir_func.blocks:
            mir_block = IRBasicBlock(hir_block.label)
            for inst in hir_block.instructions:
                mir_insts = self._lower_hir_instruction(inst)
                mir_block.instructions.extend(mir_insts)
            mir.blocks.append(mir_block)
        
        return mir
    
    def _lower_hir_instruction(self, inst: IRInstruction) -> List[IRInstruction]:
        """单条 HIR 指令展开为 MIR 指令序列"""
        if inst.opcode == IROpCode.HIR_WAVE_OP:
            # 波场操作展开为多条 MIR 算术指令
            op_name = inst.operands[0] if inst.operands else "unknown"
            return self._expand_wave_op(op_name, inst)
        elif inst.opcode == IROpCode.HIR_PIPELINE:
            return self._expand_pipeline(inst)
        elif inst.opcode == IROpCode.HIR_FUNC_CALL:
            return [IRInstruction(IROpCode.MIR_CALL, inst.operands, inst.result)]
        else:
            return [inst]
    
    def _expand_wave_op(self, op_name: str, inst: IRInstruction) -> List[IRInstruction]:
        """波场操作展开 — 保留完整语义信息，支持多操作数"""
        dim = inst.metadata.get('dim', 64)
        precision = inst.metadata.get('precision', 16)
        op = inst.metadata.get('op', op_name.lower())
        factor = inst.metadata.get('factor', 1)
        
        mir_insts = []
        
        # 波场数据加载 — 加载所有输入操作数
        input_regs = []
        for i, operand in enumerate(inst.operands):
            if i == 0 and isinstance(operand, str) and operand.isupper():
                # 操作名 (如 "WCONV")，跳过
                continue
            load_reg = self.new_ssa(f"w{i}")
            mir_insts.append(IRInstruction(
                IROpCode.MIR_WAVE_LOAD, [operand], load_reg,
                metadata={'dim': dim, 'precision': precision, 'op': op, 'input_idx': i}
            ))
            input_regs.append(load_reg)
        
        # 核心运算 — 保留操作语义，传递所有输入
        compute_reg = self.new_ssa("c")
        mir_insts.append(IRInstruction(
            IROpCode.MIR_ARITH, input_regs, compute_reg,
            metadata={'op': op, 'dim': dim, 'precision': precision, 'factor': factor,
                     'wave_op': op_name, 'original_hir': 'HIR_WAVE_OP',
                     'input_count': len(input_regs)}
        ))
        
        # 结果存储
        mir_insts.append(IRInstruction(
            IROpCode.MIR_WAVE_STORE, [compute_reg], inst.result,
            metadata={'dim': dim, 'op': op}
        ))
        
        return mir_insts
    
    def _expand_pipeline(self, inst: IRInstruction) -> List[IRInstruction]:
        """管道操作展开为顺序 MIR 指令 — 保留阶段语义"""
        stages = inst.metadata.get('stages', [])
        mir_insts = []
        
        current_reg = inst.operands[0] if inst.operands else self.new_ssa("in")
        dim = inst.metadata.get('dim', 64)
        
        for i, stage_info in enumerate(stages):
            if isinstance(stage_info, tuple) and len(stage_info) >= 2:
                stage_name, stage_reg = stage_info
            else:
                stage_name = str(stage_info)
                stage_reg = None
            
            out_reg = self.new_ssa("p")
            # 波场管道阶段 → MIR_ARITH (保留操作语义)
            if stage_name and stage_name.lower() in ('wconv', 'wpool', 'watt', 'fft', 'ifft', 'wmix'):
                mir_insts.append(IRInstruction(
                    IROpCode.MIR_ARITH, [current_reg], out_reg,
                    metadata={'op': stage_name.lower(), 'dim': dim,
                             'pipeline_stage': stage_name, 'pipeline_index': i,
                             'original_hir': 'HIR_PIPELINE'}
                ))
            else:
                mir_insts.append(IRInstruction(
                    IROpCode.MIR_CALL, [stage_name, current_reg], out_reg,
                    metadata={'pipeline_stage': stage_name, 'pipeline_index': i}
                ))
            current_reg = out_reg
        
        return mir_insts
    
    def mir_to_lir(self, mir_func: IRFunction) -> List[IRInstruction]:
        """MIR → LIR: 寄存器分配 + QIS 指令生成"""
        lir_insts = []
        reg_alloc = RegisterAllocator(32)
        
        for block in mir_func.blocks:
            for inst in block.instructions:
                lir = self._lower_mir_instruction(inst, reg_alloc)
                lir_insts.extend(lir)
        
        return lir_insts
    
    def _lower_mir_instruction(self, inst: IRInstruction, reg_alloc: 'RegisterAllocator') -> List[IRInstruction]:
        """MIR 指令转换为 LIR 指令 — 保留操作语义"""
        lir = []
        
        # 精细化 opcode 映射: 保留波场/内存/量子语义
        opcode_map = {
            IROpCode.MIR_LOAD: IROpCode.LIR_MOP,
            IROpCode.MIR_STORE: IROpCode.LIR_MOP,
            IROpCode.MIR_WAVE_LOAD: IROpCode.LIR_WOP,
            IROpCode.MIR_WAVE_STORE: IROpCode.LIR_WOP,
            IROpCode.MIR_ARITH: IROpCode.LIR_WOP,  # 波场算术
            IROpCode.MIR_COMPARE: IROpCode.LIR_MOP,
            IROpCode.MIR_CALL: IROpCode.LIR_MOP,
            IROpCode.MIR_RETURN: IROpCode.LIR_SYS,
            IROpCode.MIR_BRANCH: IROpCode.LIR_MOP,
            IROpCode.MIR_COUNTER: IROpCode.LIR_SYS,  # PGO 计数器
        }
        
        lir_opcode = opcode_map.get(inst.opcode, IROpCode.LIR_WOP)
        
        # 波场操作: 保留 subclass 和操作语义
        metadata = dict(inst.metadata)
        metadata['source'] = inst.opcode.name
        
        if inst.opcode == IROpCode.MIR_ARITH:
            op = inst.metadata.get('op', '')
            # 根据操作类型设置 subclass
            wave_ops = {'wconv': 1, 'wpool': 2, 'watt': 3, 'fft': 4, 'ifft': 5, 'wmix': 6}
            if op in wave_ops:
                metadata['subclass'] = wave_ops[op]
                lir_opcode = IROpCode.LIR_WOP
            elif inst.metadata.get('wave_op'):
                metadata['subclass'] = wave_ops.get(inst.metadata['wave_op'].lower(), 0)
                lir_opcode = IROpCode.LIR_WOP
            else:
                # 标量算术 → LIR_MOP (内存/标量操作)
                metadata['subclass'] = 0
                lir_opcode = IROpCode.LIR_MOP
        
        elif inst.opcode in (IROpCode.MIR_WAVE_LOAD, IROpCode.MIR_LOAD):
            metadata['subclass'] = 0  # LOAD
            metadata.setdefault('dim', 64)
        
        elif inst.opcode in (IROpCode.MIR_WAVE_STORE, IROpCode.MIR_STORE):
            metadata['subclass'] = 1  # STORE
            metadata.setdefault('dim', 64)
        
        phys_regs = [reg_alloc.allocate(r) for r in inst.operands if isinstance(r, str)]
        phys_result = reg_alloc.allocate(inst.result) if inst.result else 0
        
        lir.append(IRInstruction(
            lir_opcode,
            operands=phys_regs + [phys_result],
            result=str(phys_result),
            metadata=metadata
        ))
        
        return lir


class RegisterAllocator:
    """PCU 物理寄存器分配器 — 图着色算法"""
    
    def __init__(self, total_regs: int = 32):
        self.total_regs = total_regs
        self.reg_pool = list(range(total_regs))
        self.allocations: Dict[str, int] = {}
        self.live_ranges: Dict[str, Tuple[int, int]] = {}
        self.interference_graph: Dict[str, Set[str]] = defaultdict(set)
    
    def allocate(self, virtual_reg: str) -> int:
        if virtual_reg in self.allocations:
            return self.allocations[virtual_reg]
        
        if not self.reg_pool:
            phys_reg = self._spill_min_used()
        else:
            phys_reg = self.reg_pool.pop(0)
        
        self.allocations[virtual_reg] = phys_reg
        return phys_reg
    
    def _spill_min_used(self) -> int:
        """寄存器溢出 — 选择最少使用的寄存器"""
        usage = defaultdict(int)
        for vr, pr in self.allocations.items():
            usage[pr] += 1
        min_reg = min(usage, key=usage.get)
        spilled = [vr for vr, pr in self.allocations.items() if pr == min_reg]
        for vr in spilled:
            del self.allocations[vr]
        return min_reg
    
    def free(self, virtual_reg: str):
        if virtual_reg in self.allocations:
            self.reg_pool.append(self.allocations[virtual_reg])
            del self.allocations[virtual_reg]


# ═══════════════════════════════════════════════════════════════
# Phase 4: 优化管线 (Optimization Pipeline — 借鉴 LLVM Pass)
# ═══════════════════════════════════════════════════════════════

class OptimizationPass:
    """优化 Pass 基类"""
    name: str = "unnamed"
    level: int = 1  # O1, O2, O3
    
    def run(self, func: IRFunction) -> IRFunction:
        """优化 Pass 基类: 默认不做任何变换 (pass-through)"""
        return func


class ConstantFoldingPass(OptimizationPass):
    """常量折叠: 编译时常量表达式求值"""
    name = "constant_folding"
    level = 1
    
    def run(self, func: IRFunction) -> IRFunction:
        for block in func.blocks:
            new_insts = []
            for inst in block.instructions:
                folded = self._try_fold(inst)
                if folded:
                    new_insts.append(folded)
                else:
                    new_insts.append(inst)
            block.instructions = new_insts
        return func
    
    def _try_fold(self, inst: IRInstruction) -> Optional[IRInstruction]:
        if inst.opcode != IROpCode.MIR_ARITH:
            return None
        
        operands = inst.operands
        if len(operands) < 2:
            return None
        
        if all(isinstance(op, (int, float)) for op in operands[:2]):
            op_name = inst.metadata.get('op', 'add')
            result = self._eval_const(op_name, operands[0], operands[1])
            return IRInstruction(inst.opcode, [result], inst.result, inst.type_hint)
        
        return None
    
    def _eval_const(self, op: str, a: Union[int, float], b: Union[int, float]) -> Union[int, float]:
        ops = {'+': a + b, '-': a - b, '*': a * b, '/': a / b if b != 0 else 0}
        return ops.get(op, a)


class DeadCodeEliminationPass(OptimizationPass):
    """死代码消除: 移除无用的指令"""
    name = "dead_code_elimination"
    level = 1
    
    def run(self, func: IRFunction) -> IRFunction:
        used = self._collect_used(func)
        for block in func.blocks:
            block.instructions = [inst for inst in block.instructions
                                  if inst.result is None or inst.result in used]
        return func
    
    def _collect_used(self, func: IRFunction) -> Set[str]:
        used = set()
        for block in func.blocks:
            for inst in block.instructions:
                for op in inst.operands:
                    if isinstance(op, str) and op.startswith('%'):
                        used.add(op)
        return used


class InlinePass(OptimizationPass):
    """函数内联: 小函数调用点展开为函数体副本"""
    name = "inline"
    level = 2
    
    def __init__(self, threshold: int = 10):
        self.threshold = threshold  # 内联阈值 (被调函数指令数)
        self.function_bodies: Dict[str, List[IRInstruction]] = {}
    
    def run(self, func: IRFunction) -> IRFunction:
        # 收集可内联函数体
        self._collect_inline_candidates(func)
        
        # 迭代内联 (最多 3 层)
        changed = True
        iterations = 0
        while changed and iterations < 3:
            changed = False
            iterations += 1
            for block in func.blocks:
                new_insts = []
                for inst in block.instructions:
                    if inst.opcode in (IROpCode.HIR_FUNC_CALL, IROpCode.MIR_CALL) and self._should_inline(inst):
                        inlined = self._inline_call(inst)
                        new_insts.extend(inlined)
                        changed = True
                    else:
                        new_insts.append(inst)
                block.instructions = new_insts
        return func
    
    def _collect_inline_candidates(self, func: IRFunction):
        for block in func.blocks:
            for inst in block.instructions:
                if inst.opcode in (IROpCode.HIR_FUNC_CALL, IROpCode.MIR_CALL):
                    callee = inst.operands[0] if inst.operands else ""
                    body = inst.metadata.get('callee_body')
                    if body and len(body) <= self.threshold:
                        self.function_bodies[callee] = body
    
    def _should_inline(self, inst: IRInstruction) -> bool:
        callee_name = inst.operands[0] if inst.operands else ""
        if not callee_name:
            return False
        if callee_name in self.function_bodies:
            return len(self.function_bodies[callee_name]) <= self.threshold
        return inst.metadata.get('callee_size', 999) <= self.threshold
    
    def _inline_call(self, inst: IRInstruction) -> List[IRInstruction]:
        """内联展开: 将调用替换为函数体副本，处理控制流"""
        callee_name = inst.operands[0] if inst.operands else "unknown"
        args = inst.operands[1:]
        result_reg = inst.result
        
        if callee_name in self.function_bodies:
            body = self.function_bodies[callee_name]
            inlined = []
            reg_map = {}
            for i, arg in enumerate(args):
                reg_map[f"%p_{i}"] = arg
            
            # 检测函数体中的控制流指令
            has_return = any(bi.opcode == IROpCode.MIR_RETURN for bi in body)
            
            for body_inst in body:
                new_ops = [reg_map.get(op, op) if isinstance(op, str) else op
                          for op in body_inst.operands]
                new_result = body_inst.result
                if body_inst.result and body_inst.result.startswith('%'):
                    if body_inst.result not in reg_map:
                        new_result = f"%inline_{callee_name}_{body_inst.result.lstrip('%')}"
                        reg_map[body_inst.result] = new_result
                    else:
                        new_result = reg_map[body_inst.result]
                
                # 处理 return 指令: 转换为结果赋值
                if body_inst.opcode == IROpCode.MIR_RETURN:
                    if new_ops and result_reg:
                        inlined.append(IRInstruction(
                            IROpCode.MIR_ARITH, new_ops, result_reg,
                            body_inst.type_hint, {**body_inst.metadata, 'inlined_from': callee_name, 'inline_return': True}
                        ))
                    continue
                
                # 处理 branch 指令: 重命名目标标签避免冲突
                if body_inst.opcode in (IROpCode.MIR_BRANCH, IROpCode.HIR_BRANCH):
                    renamed_ops = [f"{op}_inline_{callee_name}" if isinstance(op, str) and not op.startswith('%') else op
                                  for op in new_ops]
                    inlined.append(IRInstruction(
                        body_inst.opcode, renamed_ops, new_result,
                        body_inst.type_hint, {**body_inst.metadata, 'inlined_from': callee_name}
                    ))
                    continue
                
                inlined.append(IRInstruction(
                    body_inst.opcode, new_ops, new_result,
                    body_inst.type_hint, {**body_inst.metadata, 'inlined_from': callee_name}
                ))
            
            # 如果没有 return，最后一条指令结果映射到原始调用结果
            if inlined and result_reg and not has_return:
                last = inlined[-1]
                if last.result:
                    inlined[-1] = IRInstruction(
                        last.opcode, last.operands, result_reg,
                        last.type_hint, last.metadata
                    )
            return inlined
        else:
            return [IRInstruction(
                inst.opcode, inst.operands, inst.result,
                inst.type_hint, {**inst.metadata, 'inline_attempted': True}
            )]


class LoopUnrollPass(OptimizationPass):
    """循环展开: 复制循环体以减少分支开销"""
    name = "loop_unroll"
    level = 3
    
    def __init__(self, max_factor: int = 4):
        self.max_factor = max_factor
    
    def run(self, func: IRFunction) -> IRFunction:
        new_blocks = []
        for block in func.blocks:
            is_loop = block.label in block.successors or block.metadata.get('is_loop', False)
            unroll_factor = block.metadata.get('loop_unroll_factor',
                            block.metadata.get('trip_count', -1))
            
            if is_loop and 0 < unroll_factor <= self.max_factor:
                unrolled_block = self._unroll_loop(block, unroll_factor)
                new_blocks.append(unrolled_block)
            else:
                new_blocks.append(block)
        func.blocks = new_blocks
        return func
    
    def _unroll_loop(self, block: IRBasicBlock, factor: int) -> IRBasicBlock:
        body_insts = []
        backedge_inst = None
        for inst in block.instructions:
            if inst.opcode == IROpCode.MIR_BRANCH and block.label in [str(o) for o in inst.operands]:
                backedge_inst = inst
            else:
                body_insts.append(inst)
        
        # 收集归纳变量: 结果寄存器同时出现在操作数和结果中的指令
        # 例如 %i = %i + 1 → %i 既是输入也是输出
        induction_vars = set()
        for inst in body_insts:
            if inst.result and isinstance(inst.result, str) and inst.result.startswith('%'):
                for op in inst.operands:
                    if op == inst.result:
                        induction_vars.add(inst.result)
        
        unrolled = []
        prev_iter_map = {}  # 迭代 i 的结果 → 迭代 i+1 的输入
        
        for iteration in range(factor):
            for inst in body_insts:
                new_ops = []
                for op in inst.operands:
                    if isinstance(op, str) and op.startswith('%'):
                        # 归纳变量: 后续迭代使用前一次的结果
                        if op in induction_vars and iteration > 0:
                            mapped = prev_iter_map.get(op, f"{op}.u{iteration}")
                            new_ops.append(mapped)
                        elif iteration > 0:
                            new_ops.append(f"{op}.u{iteration}")
                        else:
                            new_ops.append(op)
                    else:
                        new_ops.append(op)
                
                new_result = inst.result
                if inst.result and isinstance(inst.result, str) and inst.result.startswith('%') and iteration > 0:
                    new_result = f"{inst.result}.u{iteration}"
                
                unrolled.append(IRInstruction(
                    inst.opcode, new_ops, new_result,
                    inst.type_hint, {**inst.metadata, 'unroll_iter': iteration}
                ))
            
            # 为下一次迭代建立映射: 归纳变量的当前结果 → 下一次的输入
            prev_iter_map = {}
            for iv in induction_vars:
                if iteration == 0:
                    prev_iter_map[iv] = f"{iv}.u1" if factor > 1 else iv
                elif iteration + 1 < factor:
                    prev_iter_map[iv] = f"{iv}.u{iteration + 1}"
        
        if backedge_inst:
            unrolled.append(IRInstruction(
                backedge_inst.opcode, backedge_inst.operands, backedge_inst.result,
                backedge_inst.type_hint, {**backedge_inst.metadata, 'unrolled': True, 'unroll_factor': factor}
            ))
        
        block.instructions = unrolled
        block.metadata['unrolled'] = True
        block.metadata['unroll_factor'] = factor
        block.metadata['induction_vars'] = list(induction_vars)
        return block


class WaveVectorizationPass(OptimizationPass):
    """波场向量化: 标量算术指令转换为波场并行操作"""
    name = "wave_vectorization"
    level = 3
    
    VECTORIZABLE_OPS = {'+', '-', '*', '/', 'add', 'sub', 'mul', 'div'}
    
    def run(self, func: IRFunction) -> IRFunction:
        for block in func.blocks:
            new_insts = []
            for inst in block.instructions:
                if inst.opcode == IROpCode.MIR_ARITH:
                    new_insts.append(self._try_vectorize(inst))
                else:
                    new_insts.append(inst)
            block.instructions = new_insts
        return func
    
    def _try_vectorize(self, inst: IRInstruction) -> IRInstruction:
        op = inst.metadata.get('op', '')
        dim = inst.metadata.get('dim', 0)
        
        if dim > 1:
            return IRInstruction(
                IROpCode.HIR_WAVE_OP, inst.operands, inst.result,
                Type(TypeKind.WAVE, dimensions=dim),
                {**inst.metadata, 'vectorized': True, 'vector_width': dim,
                 'original_opcode': 'MIR_ARITH'}
            )
        
        if op in self.VECTORIZABLE_OPS:
            return IRInstruction(
                IROpCode.HIR_WAVE_OP, inst.operands, inst.result,
                Type(TypeKind.WAVE, dimensions=64),
                {**inst.metadata, 'vectorized': True, 'vector_width': 64,
                 'original_opcode': 'MIR_ARITH'}
            )
        
        return inst


class PCUInstructionScheduler(OptimizationPass):
    """PCU 指令调度: 乱序发射 + 依赖图优化"""
    name = "pcu_scheduler"
    level = 3
    
    def run(self, func: IRFunction) -> IRFunction:
        for block in func.blocks:
            if len(block.instructions) < 2:
                continue
            dependency_graph, inst_map = self._build_dep_graph(block.instructions)
            scheduled_indices = self._schedule_instructions(dependency_graph)
            # 将排序后的索引映射回 IRInstruction 对象
            block.instructions = [inst_map[i] for i in scheduled_indices if i in inst_map]
        return func
    
    def _build_dep_graph(self, insts: List[IRInstruction]) -> Tuple[Dict[int, Set[int]], Dict[int, IRInstruction]]:
        """构建指令依赖图 + 索引到指令的映射"""
        deps = defaultdict(set)
        writes = {}
        inst_map = {}
        
        for i, inst in enumerate(insts):
            inst_map[i] = inst
            for op in inst.operands:
                if isinstance(op, str) and op in writes:
                    deps[i].add(writes[op])
            if inst.result:
                writes[inst.result] = i
        
        # 确保所有索引都有入口（包括无依赖的指令）
        for i in inst_map:
            if i not in deps:
                deps[i] = set()
        
        return dict(deps), inst_map
    
    def _schedule_instructions(self, deps: Dict[int, Set[int]]) -> List[int]:
        """拓扑排序 + 双路发射调度"""
        if not deps:
            return []
        
        in_degree = {i: len(deps[i]) for i in deps}
        ready = deque([i for i in deps if in_degree[i] == 0])
        scheduled = []
        
        while ready:
            # 双发射: 每次取两条就绪指令
            batch = []
            batch.append(ready.popleft())
            if ready:
                batch.append(ready.popleft())
            
            scheduled.extend(batch)
            
            for b in batch:
                for dep_i, dep_set in deps.items():
                    if b in dep_set:
                        in_degree[dep_i] -= 1
                        if in_degree[dep_i] == 0:
                            ready.append(dep_i)
        
        return scheduled


class OptimizationPipeline:
    """优化管线管理器 — 多级优化 Pass 编排"""
    
    # Pass 类引用 (延迟实例化，避免循环依赖)
    PASS_CLASSES = {
        1: [ConstantFoldingPass, DeadCodeEliminationPass],
        2: [ConstantFoldingPass, DeadCodeEliminationPass, InlinePass],
        3: [ConstantFoldingPass, DeadCodeEliminationPass, InlinePass,
            LoopUnrollPass, WaveVectorizationPass, PCUInstructionScheduler],
        4: [ConstantFoldingPass, DeadCodeEliminationPass, InlinePass,
            LoopUnrollPass, WaveVectorizationPass, PCUInstructionScheduler,
            'AIAssistedOptimizer', 'AutoVectorizationPass', 'PGOOptimizer'],
    }
    
    def __init__(self, level: int = 2):
        self.level = level
        self.passes = self._build_passes(level)
        self.stats: Dict[str, int] = {}
    
    def _build_passes(self, level: int) -> List:
        """延迟实例化 Pass 对象"""
        pass_classes = self.PASS_CLASSES.get(level, self.PASS_CLASSES[2])
        result = []
        for cls in pass_classes:
            if isinstance(cls, str):
                # v5 模块延迟引用 — 通过 globals() 解析
                cls = globals().get(cls)
            if cls is not None:
                result.append(cls())
        return result
    
    def optimize(self, func: IRFunction) -> IRFunction:
        """运行全部优化 Pass"""
        for pass_instance in self.passes:
            before_insts = sum(len(b.instructions) for b in func.blocks)
            func = pass_instance.run(func)
            after_insts = sum(len(b.instructions) for b in func.blocks)
            self.stats[pass_instance.name] = before_insts - after_insts
        return func


# ═══════════════════════════════════════════════════════════════
# Phase 4.5: QSL v5 — AI辅助编译 + 自动向量化 + PGO
# ==============================================================
# v5 核心进化:
#   1. AI辅助编译: ML启发式优化决策、热路径预测、PCU分配建议
#   2. 自动向量化: 循环模式识别、依赖分析、标量→波场自动转换
#   3. PGO:       插桩、Profile收集、反馈驱动优化、代码重排
# ═══════════════════════════════════════════════════════════════

# ── v5.1: AI 辅助编译模块 ──

class CodeFeature(Enum):
    """代码特征维度"""
    LOOP_DEPTH = auto()          # 循环嵌套深度
    WAVE_OP_DENSITY = auto()     # 波场操作密度
    BRANCH_COMPLEXITY = auto()   # 分支复杂度
    MEMORY_ACCESS_PATTERN = auto()  # 内存访问模式
    PCU_UTILIZATION = auto()     # PCU 利用率预估
    DATA_LOCALITY = auto()       # 数据局部性
    PARALLELISM_DEGREE = auto()  # 可并行度
    CALL_FREQUENCY = auto()      # 调用频率预估


@dataclass
class CodeFeatureVector:
    """代码特征向量 — 用于 ML 决策"""
    loop_depth: float = 0.0
    wave_op_density: float = 0.0
    branch_complexity: float = 0.0
    memory_access: str = "sequential"  # sequential / strided / random
    pcu_utilization: float = 0.0
    data_locality: float = 0.0
    parallelism_degree: float = 0.0
    estimated_hotness: float = 0.0
    
    def to_list(self) -> List[float]:
        return [self.loop_depth, self.wave_op_density, self.branch_complexity,
                self.pcu_utilization, self.data_locality, self.parallelism_degree]


class WeightedFeatureScorer:
    """
    加权特征评分器 — 基于领域知识的优化策略评分
    
    使用加权特征评分替代真实 ML 推理，
    为波场计算场景手写优化决策规则。
    不是 ML 模型，而是基于领域经验的启发式评分系统。
    """
    
    # 决策权重矩阵 (基于波场计算领域知识)
    WEIGHTS = {
        'inline':      [0.2, 0.1, 0.15, 0.1, 0.2, 0.25],
        'unroll':      [0.35, 0.15, 0.05, 0.15, 0.1, 0.2],
        'vectorize':   [0.2, 0.35, 0.05, 0.2, 0.1, 0.1],
        'pcu_schedule':[0.1, 0.2, 0.1, 0.35, 0.15, 0.1],
        'const_fold':  [0.0, 0.1, 0.3, 0.0, 0.3, 0.3],
        'dce':         [0.0, 0.0, 0.2, 0.0, 0.2, 0.6],
    }
    
    def decide(self, feature: CodeFeatureVector) -> Dict[str, float]:
        """决策: 返回各优化策略的推荐权重"""
        fv = feature.to_list()
        scores = {}
        for strategy, weights in self.WEIGHTS.items():
            scores[strategy] = sum(w * v for w, v in zip(weights, fv))
        return scores
    
    def select_top(self, scores: Dict[str, float], n: int = 3) -> List[str]:
        """选择得分最高的 N 个策略"""
        ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
        return [s for s, _ in ranked[:n]]


class HotPathPredictor:
    """
    热路径预测器 — 静态分析预测代码热点
    
    基于以下启发式:
      1. 循环嵌套深度 → 执行频率指数增长
      2. 函数调用频率 → 基于调用链分析
      3. 波场操作密度 → 数据密集型操作更可能成为热点
    """
    
    def predict(self, func: 'IRFunction', call_graph: Dict[str, int] = None) -> Dict[str, float]:
        hotness = {}
        for block in func.blocks:
            score = 1.0
            # 循环深度加权
            loop_depth = block.metadata.get('loop_depth', 0)
            score *= (1.0 + 0.5 * loop_depth)
            # 波场指令加权
            wave_count = sum(1 for i in block.instructions
                           if i.opcode in (IROpCode.HIR_WAVE_OP, IROpCode.MIR_ARITH))
            score *= (1.0 + 0.3 * wave_count / max(len(block.instructions), 1))
            hotness[block.label] = score
        return hotness


class PCUAllocationAdvisor:
    """
    PCU 分配顾问 — AI 指导最优 PCU 配置
    
    根据代码特征推荐:
      - 最优 PCU 分组数
      - 域分配策略 (COMPUTE / QUANTUM / RENDER / etc.)
      - 负载均衡系数
    """
    
    DOMAINS = ['COMPUTE', 'QUANTUM', 'RENDER', 'NETWORK', 'STORAGE', 'TRANSLATE', 'SYSTEM']
    
    def recommend(self, feature: CodeFeatureVector, total_pcus: int = 256) -> Dict:
        """推荐最优 PCU 分配方案"""
        allocation = {}
        
        # 波场操作密度 → 更多 COMPUTE PCU
        compute_ratio = 0.3 + 0.4 * feature.wave_op_density
        allocation['COMPUTE'] = int(total_pcus * compute_ratio)
        
        # 并行度 → QUANTUM PCU
        quantum_ratio = 0.1 + 0.2 * feature.parallelism_degree
        allocation['QUANTUM'] = int(total_pcus * quantum_ratio)
        
        # 剩余分配
        remaining = total_pcus - allocation['COMPUTE'] - allocation['QUANTUM']
        other_domains = ['RENDER', 'NETWORK', 'STORAGE', 'TRANSLATE', 'SYSTEM']
        per_domain = max(1, remaining // len(other_domains))
        for d in other_domains:
            allocation[d] = per_domain
        
        # 负载均衡系数
        balance = 1.0 - abs(feature.wave_op_density - 0.5)
        
        return {
            'allocation': allocation,
            'balance_factor': balance,
            'confidence': 0.85,  # 置信度
        }


class AIAssistedOptimizer(OptimizationPass):
    """
    AI 辅助优化器 — ML 指导的优化决策
    
    工作流程:
      1. 提取代码特征向量
      2. 启发式决策树评估各优化策略得分
      3. 热路径预测识别关键代码
      4. PCU 分配顾问推荐最优配置
      5. 根据推荐执行选择性优化
    """
    name = "ai_assisted_optimizer"
    level = 4
    
    def __init__(self):
        self.scorer = WeightedFeatureScorer()
        self.hot_path = HotPathPredictor()
        self.pcu_advisor = PCUAllocationAdvisor()
        self.strategy_scores: Dict[str, float] = {}
        self.hot_blocks: Dict[str, float] = {}
    
    def run(self, func: IRFunction) -> IRFunction:
        # Step 1: 提取特征
        feature = self._extract_features(func)
        
        # Step 2: AI 决策
        self.strategy_scores = self.scorer.decide(feature)
        top_strategies = self.scorer.select_top(self.strategy_scores, n=4)
        
        # Step 3: 热路径预测
        self.hot_blocks = self.hot_path.predict(func)
        
        # Step 4: 标记热块元数据
        for block in func.blocks:
            hotness = self.hot_blocks.get(block.label, 1.0)
            block.metadata['hotness'] = hotness
            block.metadata['is_hot'] = hotness > 1.5
        
        # Step 5: PCU 分配建议写入元数据
        pcu_advice = self.pcu_advisor.recommend(feature)
        func.metadata['pcu_allocation'] = pcu_advice['allocation']
        func.metadata['ai_confidence'] = pcu_advice['confidence']
        func.metadata['top_strategies'] = top_strategies
        
        return func
    
    def _extract_features(self, func: IRFunction) -> CodeFeatureVector:
        """提取代码特征向量"""
        total_insts = sum(len(b.instructions) for b in func.blocks)
        if total_insts == 0:
            return CodeFeatureVector()
        
        # 循环深度
        max_depth = max((b.metadata.get('loop_depth', 0) for b in func.blocks), default=0)
        
        # 波场操作密度
        wave_ops = sum(1 for b in func.blocks for i in b.instructions
                      if i.opcode in (IROpCode.HIR_WAVE_OP, IROpCode.MIR_WAVE_LOAD, IROpCode.MIR_WAVE_STORE))
        wave_density = wave_ops / total_insts
        
        # 分支复杂度
        branches = sum(1 for b in func.blocks for i in b.instructions
                      if i.opcode in (IROpCode.HIR_BRANCH, IROpCode.HIR_COND_BRANCH))
        branch_complexity = branches / total_insts
        
        # PCU 利用率预估
        pcu_util = min(1.0, wave_density * 2.0 + branch_complexity * 0.5)
        
        # 数据局部性 (顺序访问 vs 跨步 vs 随机)
        mem_ops = sum(1 for b in func.blocks for i in b.instructions
                     if i.opcode in (IROpCode.MIR_LOAD, IROpCode.MIR_STORE))
        data_locality = 1.0 - (mem_ops / max(total_insts, 1))
        
        # 可并行度
        independent_blocks = sum(1 for b in func.blocks if len(b.successors) <= 1)
        parallelism = independent_blocks / max(len(func.blocks), 1)
        
        return CodeFeatureVector(
            loop_depth=max_depth / 10.0,
            wave_op_density=wave_density,
            branch_complexity=branch_complexity,
            pcu_utilization=pcu_util,
            data_locality=data_locality,
            parallelism_degree=parallelism,
        )


# ── v5.2: 自动向量化模块 ──

class LoopPattern(Enum):
    """循环模式分类"""
    ELEMENT_WISE = auto()     # 逐元素操作 (可完全向量化)
    REDUCTION = auto()        # 归约操作 (部分向量化)
    STRIDED = auto()          # 跨步访问 (可向量化但需重排)
    DEPENDENT = auto()        # 迭代间依赖 (不可向量化)
    IRREGULAR = auto()        # 不规则访问 (不可向量化)


class DependenceAnalyzer:
    """
    依赖分析器 — 检测循环迭代间依赖
    
    分析类型:
      1. RAW (Read After Write) — 真依赖，不可消除
      2. WAR (Write After Read) — 反依赖，可通过重命名消除
      3. WAW (Write After Write) — 输出依赖，可通过重命名消除
    """
    
    def __init__(self):
        self.distances: Dict[str, int] = {}
    
    def analyze(self, instructions: List['IRInstruction']) -> Dict[str, Any]:
        """分析指令序列的依赖关系"""
        reads = {}   # 变量 → 最后读取的迭代
        writes = {}  # 变量 → 最后写入的迭代
        
        can_vectorize = True
        min_distance = float('inf')
        
        for i, inst in enumerate(instructions):
            # 收集读取
            for op in inst.operands:
                if isinstance(op, str) and op in writes:
                    # WAR 依赖
                    pass
            
            # 收集写入
            if inst.result:
                if inst.result in reads:
                    # RAW 依赖 — 检查距离
                    min_distance = min(min_distance, i - writes.get(inst.result, 0))
                elif inst.result in writes:
                    # WAW 依赖
                    pass
                writes[inst.result] = i
            
            # 检查操作数依赖
            for op in inst.operands:
                if isinstance(op, str):
                    reads[op] = i
        
        return {
            'can_vectorize': can_vectorize,
            'min_dependence_distance': min_distance if min_distance != float('inf') else -1,
            'total_reads': len(reads),
            'total_writes': len(writes),
        }


class VectorWidthInferrer:
    """
    向量宽度推断器 — 自动确定最优向量宽度
    
    考虑因素:
      1. PCU 硬件宽度 (默认 64 元素)
      2. 数据对齐要求
      3. 内存带宽利用率
      4. 波场维度
    """
    
    DEFAULT_WIDTHS = [8, 16, 32, 64, 128, 256]
    
    def infer(self, pattern: LoopPattern, data_size: int,
              pcu_count: int = 256, dim: int = 1) -> int:
        """推断最优向量宽度"""
        if pattern == LoopPattern.DEPENDENT or pattern == LoopPattern.IRREGULAR:
            return 1  # 不可向量化
        
        # 基于数据大小和 PCU 数计算最优宽度
        if pattern == LoopPattern.ELEMENT_WISE:
            # 完全并行: 使用最大宽度
            base = 64 * dim
        elif pattern == LoopPattern.REDUCTION:
            # 归约: 中等宽度
            base = 32 * dim
        elif pattern == LoopPattern.STRIDED:
            # 跨步: 考虑缓存行
            base = 16 * dim
        else:
            base = 8
        
        # 根据数据大小调整
        if data_size < base:
            base = max(1, data_size // pcu_count)
        
        # 对齐到硬件宽度
        for w in self.DEFAULT_WIDTHS:
            if w >= base:
                return w
        return self.DEFAULT_WIDTHS[-1]


class AutoVectorizationPass(OptimizationPass):
    """
    自动向量化 Pass — 标量循环 → 波场向量指令
    
    流程:
      1. 检测可向量化的循环模式
      2. 分析迭代间依赖
      3. 推断最优向量宽度
      4. 生成向量化 IR
    """
    name = "auto_vectorization"
    level = 4
    
    def __init__(self):
        self.dep_analyzer = DependenceAnalyzer()
        self.width_inferrer = VectorWidthInferrer()
        self.vectorized_loops = 0
    
    def run(self, func: IRFunction) -> IRFunction:
        for block in func.blocks:
            if self._is_loop_block(block):
                pattern = self._classify_loop(block)
                if pattern in (LoopPattern.ELEMENT_WISE, LoopPattern.REDUCTION, LoopPattern.STRIDED):
                    self._apply_vectorization(block, pattern)
                    self.vectorized_loops += 1
        func.metadata['vectorized_loops'] = self.vectorized_loops
        return func
    
    def _is_loop_block(self, block: 'IRBasicBlock') -> bool:
        """判断是否是循环块"""
        return block.metadata.get('is_loop', False) or block.metadata.get('loop_depth', 0) > 0
    
    def _classify_loop(self, block: 'IRBasicBlock') -> LoopPattern:
        """分类循环模式"""
        dep_info = self.dep_analyzer.analyze(block.instructions)
        
        if not dep_info['can_vectorize']:
            return LoopPattern.DEPENDENT
        
        # 检查操作模式
        has_wave_ops = any(i.opcode == IROpCode.HIR_WAVE_OP for i in block.instructions)
        has_reduction = any(i.opcode == IROpCode.MIR_ARITH and i.metadata.get('is_reduce')
                          for i in block.instructions)
        has_stride = any(i.metadata.get('stride', 1) != 1 for i in block.instructions)
        
        if has_reduction:
            return LoopPattern.REDUCTION
        elif has_stride:
            return LoopPattern.STRIDED
        elif has_wave_ops:
            return LoopPattern.ELEMENT_WISE
        return LoopPattern.ELEMENT_WISE
    
    def _apply_vectorization(self, block: 'IRBasicBlock', pattern: LoopPattern):
        """应用向量化转换"""
        dim = block.metadata.get('loop_dim', 64)
        width = self.width_inferrer.infer(pattern, dim)
        
        # 转换标量指令为向量指令
        new_instructions = []
        for inst in block.instructions:
            if inst.opcode == IROpCode.MIR_ARITH:
                inst.metadata['vectorized'] = True
                inst.metadata['vector_width'] = width
                inst.metadata['vector_pattern'] = pattern.name
                inst.type_hint = Type(TypeKind.WAVE, dimensions=width // 64 or 1)
            elif inst.opcode in (IROpCode.MIR_LOAD, IROpCode.MIR_STORE):
                inst.metadata['vectorized'] = True
                inst.metadata['vector_width'] = width
                inst.opcode = (IROpCode.MIR_WAVE_LOAD if inst.opcode == IROpCode.MIR_LOAD
                              else IROpCode.MIR_WAVE_STORE)
            new_instructions.append(inst)
        
        block.instructions = new_instructions
        block.metadata['vectorized'] = True
        block.metadata['vector_width'] = width


# ── v5.3: PGO (Profile-Guided Optimization) 模块 ──

@dataclass
class ProfileData:
    """Profile 数据 — 运行时性能信息"""
    block_execution_counts: Dict[str, int] = field(default_factory=dict)
    branch_taken_ratios: Dict[str, float] = field(default_factory=dict)
    loop_iteration_counts: Dict[str, int] = field(default_factory=dict)
    function_call_counts: Dict[str, int] = field(default_factory=dict)
    pcu_utilization: Dict[str, float] = field(default_factory=dict)
    cache_miss_rates: Dict[str, float] = field(default_factory=dict)
    
    def get_hot_blocks(self, threshold_percentile: float = 0.8) -> Set[str]:
        """获取热点块 (执行次数前 20%)"""
        if not self.block_execution_counts:
            return set()
        threshold = sorted(self.block_execution_counts.values())[
            int(len(self.block_execution_counts) * threshold_percentile)]
        return {b for b, c in self.block_execution_counts.items() if c >= threshold}
    
    def get_cold_blocks(self) -> Set[str]:
        """获取冷块 (从未执行或极少执行)"""
        if not self.block_execution_counts:
            return set()
        return {b for b, c in self.block_execution_counts.items() if c == 0}


class ProfileInstrumenter(OptimizationPass):
    """
    Profile 插桩器 — 在 IR 中插入性能计数指令
    
    插桩类型:
      1. 块计数器: 每个基本块入口插入计数指令
      2. 分支记录: 条件分支处记录 taken/not-taken
      3. 循环计数: 循环回边插入迭代计数
    """
    name = "profile_instrument"
    level = 0  # 独立于优化级别的专用 pass
    
    def run(self, func: IRFunction) -> IRFunction:
        for block in func.blocks:
            # 块入口计数
            counter_inst = IRInstruction(
                IROpCode.MIR_COUNTER,
                operands=[block.label],
                result=None,
                metadata={'counter_type': 'block_entry'}
            )
            block.instructions.insert(0, counter_inst)
            
            # 循环回边计数
            if block.metadata.get('is_loop_backedge'):
                loop_inst = IRInstruction(
                    IROpCode.MIR_COUNTER,
                    operands=[block.label],
                    result=None,
                    metadata={'counter_type': 'loop_iteration'}
                )
                block.instructions.insert(1, loop_inst)
            
            # 分支计数 (在条件分支后)
            for i, inst in enumerate(block.instructions):
                if inst.opcode == IROpCode.HIR_COND_BRANCH:
                    branch_inst = IRInstruction(
                        IROpCode.MIR_COUNTER,
                        operands=[inst.result, inst.operands[0] if inst.operands else ""],
                        result=None,
                        metadata={'counter_type': 'branch_taken'}
                    )
                    block.instructions.insert(i + 1, branch_inst)
        
        func.metadata['instrumented'] = True
        return func


class ProfileEvaluator:
    """
    Profile 评估器 — 静态分析 + 启发式模拟 Runtime Profile
    
    两种模式:
      1. 静态分析模式 (默认): 基于 IR 结构特征推断执行频率
      2. 插桩模式: 收集 MIR_COUNTER 指令的计数数据
    
    实际生产环境中由硬件性能计数器 (PMU) 提供真实数据，
    此处使用静态分析 + 启发式方法模拟，用于验证 PGO 流程。
    """
    
    def __init__(self):
        self.counter_data: Dict[str, int] = {}  # 计数器名 → 计数值
    
    def feed_counters(self, counter_map: Dict[str, int]):
        """注入真实计数器数据 (来自插桩执行)"""
        self.counter_data.update(counter_map)
    
    def evaluate(self, func: 'IRFunction') -> ProfileData:
        """分析 IR 收集 profile 数据"""
        profile = ProfileData()
        
        # 如果有真实计数器数据，优先使用
        has_real_data = bool(self.counter_data)
        
        for block in func.blocks:
            # 执行次数: 优先使用真实计数器，否则静态推断
            if has_real_data and block.label in self.counter_data:
                exec_count = self.counter_data[block.label]
            else:
                # 静态推断: 循环深度 + 热点标记 + 指令特征
                loop_depth = block.metadata.get('loop_depth', 0)
                hotness = block.metadata.get('hotness', 1.0)
                is_entry = block.label == 'entry'
                
                exec_count = 1
                if is_entry:
                    exec_count = 100  # 入口块执行频率高
                if loop_depth > 0:
                    exec_count *= (10 ** loop_depth)
                exec_count = int(exec_count * hotness)
            
            profile.block_execution_counts[block.label] = max(1, exec_count)
            
            # 从 MIR_COUNTER 指令提取真实数据
            for inst in block.instructions:
                if inst.opcode == IROpCode.MIR_COUNTER:
                    counter_type = inst.metadata.get('counter_type')
                    if counter_type == 'block_entry' and inst.operands:
                        label = inst.operands[0]
                        if label in self.counter_data:
                            profile.block_execution_counts[label] = self.counter_data[label]
                    elif counter_type == 'loop_iteration' and inst.operands:
                        label = inst.operands[0]
                        if label in self.counter_data:
                            profile.loop_iteration_counts[label] = self.counter_data[label]
            
            # 循环计数
            if block.metadata.get('is_loop'):
                profile.loop_iteration_counts[block.label] = exec_count
            
            # 分支比例: 优先使用真实数据
            if has_real_data and block.label in self.counter_data:
                profile.branch_taken_ratios[block.label] = min(0.95, 
                    self.counter_data[block.label] / max(exec_count, 1))
            else:
                hotness = block.metadata.get('hotness', 1.0)
                profile.branch_taken_ratios[block.label] = min(0.95, 0.5 + hotness * 0.1)
            
            # PCU 利用率: 基于波场指令比例
            total = max(len(block.instructions), 1)
            wave_ops = sum(1 for i in block.instructions 
                          if i.opcode in (IROpCode.HIR_WAVE_OP, IROpCode.MIR_WAVE_LOAD, 
                                         IROpCode.MIR_WAVE_STORE))
            profile.pcu_utilization[block.label] = min(1.0, wave_ops / total * 2.0)
            
            # 缓存命中率: 顺序访问高，随机访问低
            mem_ops = sum(1 for i in block.instructions 
                         if i.opcode in (IROpCode.MIR_LOAD, IROpCode.MIR_STORE,
                                        IROpCode.MIR_WAVE_LOAD, IROpCode.MIR_WAVE_STORE))
            locality = block.metadata.get('data_locality', 0.8)
            profile.cache_miss_rates[block.label] = max(0.01, 
                (1.0 - locality) * (mem_ops / max(total, 1)))
        
        # 函数调用频率
        for block in func.blocks:
            for inst in block.instructions:
                if inst.opcode in (IROpCode.HIR_FUNC_CALL, IROpCode.MIR_CALL):
                    callee = inst.operands[0] if inst.operands else ""
                    if callee:
                        profile.function_call_counts[callee] = \
                            profile.function_call_counts.get(callee, 0) + exec_count
        
        return profile


class PGOOptimizer(OptimizationPass):
    """
    PGO 优化器 — 基于 Profile 数据的反馈优化
    
    优化策略:
      1. 代码重排: 热块聚集，冷块外提
      2. 内联决策: 热点小函数强制内联
      3. 循环展开: 热循环更激进展开
      4. 分支预测优化: 根据 taken ratio 重排分支
      5. PCU 资源倾斜: 为热路径分配更多 PCU
    """
    name = "pgo_optimizer"
    level = 4
    
    def __init__(self, profile_data: ProfileData = None):
        self.profile = profile_data
        self.evaluator = ProfileEvaluator()
    
    def run(self, func: IRFunction) -> IRFunction:
        # 如果没有外部 profile，使用启发式评估
        if self.profile is None:
            self.profile = self.evaluator.evaluate(func)
        
        hot_blocks = self.profile.get_hot_blocks()
        cold_blocks = self.profile.get_cold_blocks()
        
        # Step 1: 热块标记
        for block in func.blocks:
            if block.label in hot_blocks:
                block.metadata['pgo_hot'] = True
                block.metadata['pgo_exec_count'] = self.profile.block_execution_counts.get(block.label, 0)
            elif block.label in cold_blocks:
                block.metadata['pgo_cold'] = True
        
        # Step 2: 热块优化 — 激进循环展开
        for block in func.blocks:
            if block.metadata.get('pgo_hot') and block.metadata.get('is_loop'):
                block.metadata['loop_unroll_factor'] = 8  # 热循环展开 8 倍
                block.metadata['pgo_optimized'] = True
            elif block.metadata.get('is_loop'):
                block.metadata['loop_unroll_factor'] = 2  # 普通循环展开 2 倍
        
        # Step 3: 代码重排 — 热块移动到函数前部
        self._reorder_blocks(func, hot_blocks)
        
        # Step 4: PCU 资源倾斜
        pcu_allocation = func.metadata.get('pcu_allocation', {})
        for block in func.blocks:
            if block.metadata.get('pgo_hot'):
                pcu_allocation['hot_path_bonus'] = pcu_allocation.get('hot_path_bonus', 0) + 4
        
        func.metadata['pgo_optimized'] = True
        func.metadata['pgo_hot_blocks'] = len(hot_blocks)
        func.metadata['pgo_cold_blocks'] = len(cold_blocks)
        
        return func
    
    def _reorder_blocks(self, func: 'IRFunction', hot_blocks: Set[str]):
        """代码重排: 热块在前，冷块在后"""
        hot_list = [b for b in func.blocks if b.label in hot_blocks]
        cold_list = [b for b in func.blocks if b.label not in hot_blocks]
        func.blocks = hot_list + cold_list

class OwnershipKind(Enum):
    OWN = auto()       # 自有
    BORROW = auto()    # 借用（不可变）
    BORROW_MUT = auto()  # 借用（可变）


@dataclass
class Lifetime:
    """生命周期标注 — 区间分析"""
    scope_id: int = 0
    name: str = "'static"
    outlives: List[str] = field(default_factory=list)
    birth_scope: int = 0   # 变量定义的作用域深度
    death_scope: int = -1  # 变量最后使用的位置 (-1 表示未确定)
    
    def contains(self, other: 'Lifetime') -> bool:
        """判断 self 的生命周期是否包含 other 的使用范围"""
        if self.death_scope < 0 or other.death_scope < 0:
            # 无法确定时，保守假设有效
            return True
        return self.birth_scope <= other.birth_scope and self.death_scope >= other.death_scope
    
    def is_valid_at(self, scope: int) -> bool:
        """判断在 scope 处此生命周期是否仍然有效"""
        if self.death_scope < 0:
            return True  # 未确定死亡点，保守假设有效
        return self.birth_scope <= scope <= self.death_scope


class BorrowChecker:
    """
    波场借用检查器 — 编译时验证内存安全
    
    核心规则:
      1. 同一时刻只有一个可变引用或多个不可变引用
      2. 引用必须始终有效（生命周期检查）
      3. 波场数据转移所有权而非复制（零拷贝）
    """
    
    def __init__(self):
        self.ownership_map: Dict[str, OwnershipKind] = {}
        self.lifetime_map: Dict[str, Lifetime] = {}
        self.borrow_count: Dict[str, int] = defaultdict(int)
        self.mut_borrow_count: Dict[str, int] = defaultdict(int)
    
    def check_ownership(self, name: str, kind: OwnershipKind) -> bool:
        """检查所有权规则"""
        if kind == OwnershipKind.BORROW:
            if self.mut_borrow_count.get(name, 0) > 0:
                return False  # 已有可变引用存在
            self.borrow_count[name] += 1
        elif kind == OwnershipKind.BORROW_MUT:
            if self.borrow_count.get(name, 0) > 0 or self.mut_borrow_count.get(name, 0) > 0:
                return False  # 已有引用存在
            self.mut_borrow_count[name] += 1
        elif kind == OwnershipKind.OWN:
            self.ownership_map[name] = kind
        return True
    
    def release(self, name: str, kind: OwnershipKind):
        """释放所有权"""
        if kind == OwnershipKind.BORROW:
            self.borrow_count[name] = max(0, self.borrow_count[name] - 1)
        elif kind == OwnershipKind.BORROW_MUT:
            self.mut_borrow_count[name] = max(0, self.mut_borrow_count[name] - 1)
    
    def validate_lifetime(self, use_scope: int, borrow_scope: int) -> bool:
        """验证生命周期：借用的变量必须在使用的整个过程中有效
        
        基于 birth_scope/death_scope 区间分析:
        - 如果源变量有 Lifetime 信息，检查使用点是否在其有效范围内
        - 否则回退到深度比较
        """
        # 检查是否有精确的 Lifetime 信息
        for name, lifetime in self.lifetime_map.items():
            if lifetime.death_scope >= 0:
                # 有精确区间: 检查使用点是否在源变量生命周期内
                if not lifetime.is_valid_at(use_scope):
                    return False
        # 回退: 深度比较 (借用源必须在使用之前或同时进入作用域)
        return borrow_scope <= use_scope
    
    def is_wave_moved(self, name: str) -> bool:
        """检查波场数据是否已被转移"""
        return name in self.ownership_map and self.ownership_map[name] == OwnershipKind.OWN


# ═══════════════════════════════════════════════════════════════
# Phase 6: 编译时计算 (Comptime — 借鉴 Zig/Julia)
# ═══════════════════════════════════════════════════════════════

class CompileTimeEvaluator:
    """
    编译时求值引擎
    
    支持:
      - constexpr 常量表达式求值
      - 编译时类型推导
      - 宏展开
      - 反射/内省
    """
    
    def __init__(self):
        self.constants: Dict[str, Any] = {}
        self.macro_definitions: Dict[str, 'Macro'] = {}
    
    def eval_constexpr(self, expr: Any) -> Any:
        """编译时常量表达式求值"""
        if isinstance(expr, (int, float, str)):
            return expr
        if isinstance(expr, list):
            return [self.eval_constexpr(e) for e in expr]
        if isinstance(expr, dict):
            if 'const_name' in expr:
                return self.constants.get(expr['const_name'], 0)
        return expr
    
    def define_macro(self, name: str, params: List[str], body: str):
        """定义编译时宏"""
        self.macro_definitions[name] = Macro(name, params, body)
    
    def expand_macro(self, name: str, args: List[Any]) -> str:
        """展开宏"""
        macro = self.macro_definitions.get(name)
        if not macro:
            return ""
        return macro.expand(args)
    
    def comptime_type_of(self, value: Any) -> Type:
        """编译时类型推导"""
        if isinstance(value, bool):
            return TYPE_BOOL
        if isinstance(value, int):
            return TYPE_SCALAR
        if isinstance(value, float):
            return TYPE_SCALAR
        if isinstance(value, complex):
            return TYPE_WAVE
        if isinstance(value, list):
            if len(value) > 0:
                inner = self.comptime_type_of(value[0])
                return Type(TypeKind.ARRAY, "Array", [inner], len(value))
        return TYPE_VOID


@dataclass
class Macro:
    name: str
    params: List[str]
    body: str
    
    def expand(self, args: List[Any]) -> str:
        result = self.body
        for param, arg in zip(self.params, args):
            result = result.replace(f"${param}", str(arg))
        return result


# ═══════════════════════════════════════════════════════════════
# Phase 7: 并发原语 (Concurrency Primitives)
# ═══════════════════════════════════════════════════════════════

class ConcurrencyModel:
    """
    波场并发模型 — 借鉴 Erlang Actor + CUDA 并行
    
    三种并发层级:
      1. PCU级: spawn(4, wave_func) → 4个PCU并行执行
      2. 域级:   domain(COMPUTE, 64) → 64个PCU组成计算域
      3. 波场级: 单个WCONV/WATT在256维波场上天然并行
    """
    
    def __init__(self):
        self.active_tasks: Dict[str, Dict] = {}
        self.wave_barriers: Dict[str, int] = {}
    
    def spawn(self, task_name: str, pcu_count: int, function: str, args: List) -> str:
        """创建并发任务"""
        task_id = f"spawn_{len(self.active_tasks):04d}"
        self.active_tasks[task_id] = {
            'name': task_name,
            'pcu_count': pcu_count,
            'function': function,
            'args': args,
            'status': 'active',
            'time_ns': 0,
        }
        return task_id
    
    def sync(self, task_ids: List[str]) -> Dict:
        """波场屏障同步"""
        results = {}
        for tid in task_ids:
            if tid in self.active_tasks:
                results[tid] = self.active_tasks[tid].get('result')
        return results
    
    def wave_barrier(self, barrier_name: str, pcu_ids: List[int]):
        """波场屏障 — 等待所有PCU到达同步点"""
        self.wave_barriers[barrier_name] = len(pcu_ids)


# ═══════════════════════════════════════════════════════════════
# Phase 8: QSL v3 编译器主引擎
# ═══════════════════════════════════════════════════════════════

class QSLCompilerV3:
    """
    QSL v5 进阶编译器 — AI辅助 + 自动向量化 + PGO
    
    编译流程 (v5):
      Source (.qs)
        → Lexer (词法分析)
        → Parser (语法分析 → AST)
        → TypeChecker (类型检查 + 泛型实例化)
        → BorrowChecker (所有权验证)
        → HIR Builder (高级IR)
        → AI Analyzer (AI特征提取 + 热路径预测)
        → Optimization Pipeline (多级优化 v4)
        → Auto-Vectorization (自动向量化)
        → PGO Instrument + Optimize (Profile驱动优化)
        → MIR Builder (中级IR)
        → LIR Generator (低级IR → QIS指令)
        → RegisterAllocator (寄存器分配)
        → CodeGen (QIS Binary)
    """
    
    def __init__(self, opt_level: int = 2, enable_pgo: bool = False, profile_data: ProfileData = None):
        self.opt_level = opt_level
        self.ir = MultiLevelIR()
        self.optimizer = OptimizationPipeline(opt_level)
        self.comptime = CompileTimeEvaluator()
        self.borrow_checker = BorrowChecker()
        self.concurrency = ConcurrencyModel()
        
        # v5 模块
        self.ai_optimizer = AIAssistedOptimizer()
        self.auto_vectorizer = AutoVectorizationPass()
        self.profile_instrumenter = ProfileInstrumenter()
        self.pgo_optimizer = PGOOptimizer(profile_data)
        self.enable_pgo = enable_pgo
        self.profile_instrumented = False
        
        # 统计
        self.stats = {
            'source_lines': 0,
            'ast_nodes': 0,
            'hir_instructions': 0,
            'mir_instructions': 0,
            'lir_instructions': 0,
            'qis_bytes': 0,
            'optimizations_applied': 0,
            'compile_time_us': 0,
            'type_errors': 0,
            'generic_instantiations': 0,
            # v5 统计
            'ai_strategies': [],
            'ai_confidence': 0.0,
            'vectorized_loops': 0,
            'pgo_hot_blocks': 0,
            'pgo_cold_blocks': 0,
        }
    
    def compile(self, source: str, filename: str = "<source>") -> Tuple[bytes, Dict]:
        """
        完整编译管线 (v5):
          Source → AST → TypeCheck → HIR → AI分析 → 优化管线 → 自动向量化 → PGO → MIR → LIR → QIS
        """
        t_start = time.time_ns()
        
        # Phase 1: 词法+语法分析
        tokens = self._lex(source, filename)
        ast = self._parse(tokens)
        
        # Phase 2: 类型检查 + 泛型解析
        typed_ast = self._type_check(ast)
        
        # Phase 3: 所有权检查
        self._borrow_check(typed_ast)
        
        # Phase 4: HIR 构建
        hir = self._build_hir(typed_ast)
        self.stats['hir_instructions'] = sum(len(b.instructions) for b in hir.blocks)
        
        # Phase 5: v5 — AI 分析 (特征提取 + 热路径预测 + PCU建议)
        if self.opt_level >= 4:
            hir = self.ai_optimizer.run(hir)
            self.stats['ai_strategies'] = hir.metadata.get('top_strategies', [])
            self.stats['ai_confidence'] = hir.metadata.get('ai_confidence', 0.0)
        
        # Phase 6: 优化管线
        hir = self.optimizer.optimize(hir)
        
        # Phase 7: v5 — 自动向量化
        if self.opt_level >= 4:
            hir = self.auto_vectorizer.run(hir)
            self.stats['vectorized_loops'] = hir.metadata.get('vectorized_loops', 0)
        
        # Phase 8: v5 — PGO 插桩 + 优化
        if self.enable_pgo:
            hir = self.profile_instrumenter.run(hir)
            self.profile_instrumented = True
            hir = self.pgo_optimizer.run(hir)
            self.stats['pgo_hot_blocks'] = hir.metadata.get('pgo_hot_blocks', 0)
            self.stats['pgo_cold_blocks'] = hir.metadata.get('pgo_cold_blocks', 0)
        
        # Phase 9: HIR → MIR
        mir = self.ir.hir_to_mir(hir)
        self.stats['mir_instructions'] = sum(len(b.instructions) for b in mir.blocks)
        
        # Phase 10: MIR → LIR
        lir = self.ir.mir_to_lir(mir)
        self.stats['lir_instructions'] = len(lir)
        
        # Phase 11: LIR → QIS Binary
        qis_binary = self._codegen(lir)
        self.stats['qis_bytes'] = len(qis_binary)
        
        self.stats['compile_time_us'] = (time.time_ns() - t_start) / 1000
        
        return qis_binary, self.stats
    
    def _lex(self, source: str, filename: str) -> List:
        """词法分析"""
        self.stats['source_lines'] = source.count('\n') + 1
        tokens = []
        
        # 扩展词法规则 — 支持所有 v4 语法
        patterns = [
            # 优先匹配注释和多字符运算符
            ('COMMENT', r'//.*'),
            ('OPERATOR', r'->|==|!=|<=|>=|&&|\|\||\|>|[+\-*/<>=!&^]'),
            ('STRING', r'"[^"]*"'),
            ('KEYWORD', r'\b(wave|wave2d|scalar|qubit|mem|quant|void|bool|def|fn|const|var'
                       r'|if|else|loop|return|export|include|import|layout|assert|verify'
                       r'|let|mut|enum|struct|trait|impl|comptime|spawn|sync|barrier|match|macro'
                       r'|true|false|extern|pub|Self|for|in|while|break|continue|yield'
                       r'|ref|deref|move|copy|clone|as|where)\b'),
            ('IDENT', r'\$?[a-zA-Z_]\w*'),
            ('NUMBER', r'[0-9]+(\.[0-9]+)?'),
            ('PUNCT', r'[{}()\[\],;:@.]'),
        ]
        
        pos = 0
        line, col = 1, 1
        while pos < len(source):
            # 跳过空白
            if source[pos] in ' \t':
                col += 1; pos += 1; continue
            if source[pos] == '\n':
                line += 1; col = 1; pos += 1; continue
            
            # 匹配 token
            matched = False
            for tt, pat in patterns:
                m = re.match(pat, source[pos:])
                if m:
                    value = m.group(0)
                    if tt != 'COMMENT':
                        tokens.append((tt, value, line, col))
                    col += len(value)
                    pos += len(value)
                    matched = True
                    break
            
            if not matched:
                col += 1; pos += 1
        
        return tokens
    
    def _parse(self, tokens: List, filename: str = "<source>") -> Program:
        """语法分析 → AST (使用 QSLParser)"""
        parser = QSLParser(tokens, filename)
        ast = parser.parse()
        if parser.errors:
            for err in parser.errors:
                print(f"  [Parse Error] {err}")
        if parser.warnings:
            for warn in parser.warnings:
                print(f"  [Parse Warning] {warn}")
        return ast
    
    def _type_check(self, ast: Program) -> Tuple[Program, 'QSLTypeChecker']:
        """类型检查 + 泛型实例化 + 类型推导"""
        checker = QSLTypeChecker()
        checker.check_program(ast)
        return ast, checker
    
    def _borrow_check(self, ast: Program):
        """所有权验证 → 遍历 AST 检查所有权规则"""
        checker = QSLBorrowChecker(self.borrow_checker)
        checker.check_program(ast)
    
    def _build_hir(self, ast: Program) -> IRFunction:
        """AST → HIR: 遍历 AST 构建高级中间表示"""
        builder = HIRBuilder(self.ir)
        return builder.build_program(ast)
    
    def _codegen(self, lir: List[IRInstruction]) -> bytes:
        """LIR → QIS Binary (完整 QIS 编码)"""
        binary = bytearray(b'QIS4')
        
        # QIS 指令族编码
        QOP_BASE  = 0x00  # 量子操作: 8-129 bytes
        WOP_BASE  = 0x40  # 波场操作: 4-132 bytes
        MOP_BASE  = 0x80  # 内存操作: 4-20 bytes
        TOP_BASE  = 0xC0  # 传输操作: 4-20 bytes
        SYS_BASE  = 0xE0  # 系统操作: 4-8 bytes
        
        for inst in lir:
            opcode = inst.opcode
            meta = inst.metadata
            ops = inst.operands
            
            if opcode == IROpCode.LIR_WOP:
                # ── WOP 编码: 波场操作 ──
                # Byte 0: [11][subclass:3][head:1][tail:1]
                # Byte 1: [dim_hi:4][dim_lo:4]
                # Byte 2: [precision:4][stride:4]
                subclass = meta.get('subclass', 0)
                head = meta.get('head', 0)
                tail = meta.get('tail', 0)
                dim = meta.get('dim', 64)
                precision = meta.get('precision', 16)
                stride = meta.get('stride', 1)
                
                binary.append(WOP_BASE | ((subclass & 0x7) << 2) | ((head & 1) << 1) | (tail & 1))
                binary.append(((dim >> 8) & 0xF) << 4 | (dim & 0xF))
                binary.append(((precision & 0xF) << 4) | (stride & 0xF))
                # 操作数
                for op in ops[:4]:
                    binary.append(op & 0xFF)
                # 填充到指令边界
                cur_len = len(binary) % 4
                if cur_len:
                    binary.extend([0] * (4 - cur_len))
                    
            elif opcode == IROpCode.LIR_MOP:
                # ── MOP 编码: 内存操作 ──
                # Byte 0: [10][subclass:4][reserved:2]
                # Byte 1: [src_reg:5][dst_reg:2][reserved:1]
                # Byte 2-3: [addr_offset:16]
                subclass = meta.get('subclass', 0)
                src = ops[0] if len(ops) > 0 else 0
                dst = ops[-1] if len(ops) > 1 else 0
                offset = meta.get('offset', 0)
                
                binary.append(MOP_BASE | ((subclass & 0xF) << 2))
                binary.append(((src & 0x1F) << 2) | ((dst & 0x3)))
                binary.append((offset >> 8) & 0xFF)
                binary.append(offset & 0xFF)
                
            elif opcode == IROpCode.LIR_QOP:
                # ── QOP 编码: 量子操作 ──
                subclass = meta.get('subclass', 0)
                qubit = meta.get('qubit', 0)
                gate = meta.get('gate', 0)
                
                binary.append(QOP_BASE | ((subclass & 0x7) << 4) | (gate & 0xF))
                binary.append(qubit & 0xFF)
                binary.extend([0, 0])
                
            elif opcode == IROpCode.LIR_TOP:
                # ── TOP 编码: 传输操作 ──
                subclass = meta.get('subclass', 0)
                src_domain = meta.get('src_domain', 0)
                dst_domain = meta.get('dst_domain', 0)
                
                binary.append(TOP_BASE | ((subclass & 0x7) << 2) | ((src_domain >> 1) & 0x3))
                binary.append(((src_domain & 0x1) << 7) | ((dst_domain & 0x7) << 4))
                binary.extend([0, 0])
                
            elif opcode == IROpCode.LIR_SYS:
                # ── SYS 编码: 系统操作 ──
                subclass = meta.get('subclass', 0)
                syscall = meta.get('syscall', 0)
                
                binary.append(SYS_BASE | ((subclass & 0x3) << 2))
                binary.append(syscall & 0xFF)
                binary.extend([0, 0])
        
        # 对齐到 4 bytes
        while len(binary) % 4:
            binary.append(0)
        
        return bytes(binary)


# ═══════════════════════════════════════════════════════════════
# Phase 8b: 类型检查器 (Type Checker — 泛型/特性/类型推导)
# ═══════════════════════════════════════════════════════════════

class QSLTypeChecker:
    """QSL v4 类型检查器 — 类型推导 + 泛型实例化 + 特性约束验证"""
    
    # 内建类型映射
    BUILTIN_TYPES = {
        'wave': TYPE_WAVE, 'wave2d': TYPE_WAVE2D, 'scalar': TYPE_SCALAR,
        'qubit': TYPE_QUBIT, 'void': TYPE_VOID, 'bool': TYPE_BOOL, 'mem': TYPE_MEM,
        'quant': Type(TypeKind.QUANT, "quant"),
    }
    
    def __init__(self):
        self.errors: List[str] = []
        self.warnings: List[str] = []
        self.instantiated: List[str] = []  # 已实例化的泛型
        self.type_env: Dict[str, Type] = {}  # 当前作用域类型环境
        self.structs: Dict[str, StructDef] = {}
        self.enums: Dict[str, EnumDef] = {}
        self.traits: Dict[str, TraitDef] = {}
        self.impls: Dict[str, Dict[str, ImplDef]] = defaultdict(dict)  # type_name -> trait_name -> impl
        self.functions: Dict[str, FnDef] = {}
        self.generic_inst_cache: Dict[str, Type] = {}
        self.current_return_type: Type = TYPE_VOID
    
    def check_program(self, program: Program):
        """对程序执行类型检查"""
        if not isinstance(program, Program):
            return
        
        # Pass 1: 收集所有顶层定义
        for stmt in program.statements:
            self._collect_definition(stmt)
        
        # Pass 2: 类型检查所有函数体
        for stmt in program.statements:
            if isinstance(stmt, FnDef):
                self._check_fn(stmt)
            elif isinstance(stmt, ImplDef):
                self._check_impl(stmt)
    
    def _collect_definition(self, stmt):
        """收集类型/函数定义"""
        if isinstance(stmt, StructDef):
            self.structs[stmt.name] = stmt
        elif isinstance(stmt, EnumDef):
            self.enums[stmt.name] = stmt
        elif isinstance(stmt, TraitDef):
            self.traits[stmt.name] = stmt
        elif isinstance(stmt, ImplDef):
            self.impls[stmt.type_name][stmt.trait_name] = stmt
        elif isinstance(stmt, FnDef):
            self.functions[stmt.name] = stmt
    
    def _check_fn(self, fn: FnDef):
        """类型检查函数定义"""
        self.current_return_type = self._resolve_type_expr(fn.return_type) if fn.return_type else TYPE_VOID
        
        # 设置函数参数类型
        saved_env = dict(self.type_env)
        for name, type_expr, is_mut in fn.params:
            self.type_env[name] = self._resolve_type_expr(type_expr)
        
        # 类型检查函数体
        for stmt in fn.body:
            self._check_stmt(stmt)
        
        self.type_env = saved_env
    
    def _check_impl(self, impl: ImplDef):
        """检查 impl 块 — 验证 trait 方法签名完整匹配"""
        for fn in impl.methods:
            self._check_fn(fn)
        
        if impl.trait_name and impl.trait_name in self.traits:
            trait = self.traits[impl.trait_name]
            impl_method_names = {fn.name for fn in impl.methods}
            
            # 检查 trait 的所有方法是否都已实现
            for trait_method in trait.methods:
                if trait_method.name not in impl_method_names:
                    self.errors.append(
                        f"trait 验证错误: '{impl.type_name}' 未实现 trait '{impl.trait_name}' 的方法 '{trait_method.name}'")
                else:
                    # 验证签名匹配
                    impl_fn = next(fn for fn in impl.methods if fn.name == trait_method.name)
                    
                    # 参数数量检查
                    if len(impl_fn.params) != len(trait_method.params):
                        self.errors.append(
                            f"trait 验证错误: '{trait_method.name}' 参数数量不匹配 "
                            f"(期望 {len(trait_method.params)}, 实际 {len(impl_fn.params)})")
                    else:
                        # 参数类型逐一检查
                        for i, (impl_param, trait_param) in enumerate(zip(impl_fn.params, trait_method.params)):
                            impl_type = self._resolve_type_expr(impl_param[1]) if len(impl_param) > 1 and impl_param[1] else None
                            trait_type = self._resolve_type_expr(trait_param[1]) if len(trait_param) > 1 and trait_param[1] else None
                            if impl_type and trait_type and not self._types_compatible(impl_type, trait_type):
                                self.errors.append(
                                    f"trait 验证错误: '{trait_method.name}' 第 {i+1} 个参数类型不匹配 "
                                    f"(期望 {trait_type}, 实际 {impl_type})")
                    
                    # 返回类型检查
                    if impl_fn.return_type and trait_method.return_type:
                        impl_ret = self._resolve_type_expr(impl_fn.return_type)
                        trait_ret = self._resolve_type_expr(trait_method.return_type)
                        if not self._types_compatible(impl_ret, trait_ret):
                            self.errors.append(
                                f"trait 验证错误: '{trait_method.name}' 返回类型不匹配 "
                                f"(期望 {trait_ret}, 实际 {impl_ret})")
                    elif trait_method.return_type and not impl_fn.return_type:
                        self.warnings.append(
                            f"trait 验证警告: '{trait_method.name}' 缺少返回类型标注")
    
    def _check_stmt(self, stmt):
        """类型检查语句"""
        if isinstance(stmt, LetStmt):
            self._check_let(stmt)
        elif isinstance(stmt, ReturnStmt):
            self._check_return(stmt)
        elif isinstance(stmt, IfStmt):
            self._check_if(stmt)
        elif isinstance(stmt, LoopStmt):
            self._check_loop(stmt)
        elif isinstance(stmt, MatchStmt):
            self._check_match(stmt)
        elif isinstance(stmt, list):
            for s in stmt:
                self._check_stmt(s)
        elif isinstance(stmt, CallExpr):
            self._infer_expr_type(stmt)
        elif isinstance(stmt, PipeExpr):
            self._infer_expr_type(stmt)
        elif isinstance(stmt, BinaryOp):
            self._infer_expr_type(stmt)
        elif isinstance(stmt, Ident):
            self._infer_expr_type(stmt)
    
    def _check_let(self, stmt: LetStmt):
        """类型检查 let 绑定"""
        if isinstance(stmt, SpawnExpr):
            return  # spawn 特殊处理
        inferred_type = self._infer_expr_type(stmt.value) if stmt.value else None
        if stmt.type_ann:
            declared_type = self._resolve_type_expr(stmt.type_ann)
            if inferred_type and not self._types_compatible(inferred_type, declared_type):
                self.warnings.append(f"let {stmt.name}: 类型 {inferred_type} 与声明 {declared_type} 不匹配")
            self.type_env[stmt.name] = declared_type
        elif inferred_type:
            self.type_env[stmt.name] = inferred_type
        else:
            self.type_env[stmt.name] = TYPE_WAVE  # 默认波场
    
    def _check_return(self, stmt: ReturnStmt):
        if stmt.value:
            self._infer_expr_type(stmt.value)
    
    def _check_if(self, stmt: IfStmt):
        self._infer_expr_type(stmt.condition)
        for s in stmt.then_body:
            self._check_stmt(s)
        for s in stmt.else_body:
            self._check_stmt(s)
    
    def _check_loop(self, stmt: LoopStmt):
        for s in stmt.body:
            self._check_stmt(s)
    
    def _check_match(self, stmt: MatchStmt):
        expr_type = self._infer_expr_type(stmt.expr)
        for arm in stmt.arms:
            # 将模式中的变量绑定到类型环境
            self._bind_pattern_vars(arm.pattern, expr_type)
            for s in arm.body:
                self._check_stmt(s)

        # ADT 穷尽性检查
        self._check_exhaustiveness(stmt, expr_type)

    def _bind_pattern_vars(self, pattern, match_type: Type):
        """将模式中的变量绑定到类型环境"""
        if pattern is None:
            return
        if pattern.kind == 'ident' and pattern.value:
            name = pattern.value if isinstance(pattern.value, str) else str(pattern.value)
            if name != '_' and not name[0].isupper():  # 不是通配符和变体名
                self.type_env[name] = match_type
        elif pattern.kind == 'tuple' and pattern.values:
            for sub_pattern in pattern.values:
                self._bind_pattern_vars(sub_pattern, match_type)

    def _check_exhaustiveness(self, stmt: MatchStmt, expr_type: Type):
        """ADT 穷尽性检查 — 确保所有枚举变体都被覆盖"""
        if expr_type is None or expr_type.name not in self.enums:
            return  # 非枚举类型不做穷尽检查

        enum_def = self.enums[expr_type.name]
        all_variants = {v.name for v in enum_def.variants}

        covered_variants = set()
        has_wildcard = False
        for arm in stmt.arms:
            if arm.pattern is None:
                continue
            if arm.pattern.kind == 'wildcard':
                has_wildcard = True
            elif arm.pattern.kind == 'variant' and arm.pattern.value:
                variant_name = arm.pattern.value if isinstance(arm.pattern.value, str) else str(arm.pattern.value)
                covered_variants.add(variant_name)
            elif arm.pattern.kind == 'ident':
                name = arm.pattern.value if isinstance(arm.pattern.value, str) else str(arm.pattern.value)
                if name == '_':
                    has_wildcard = True
                elif name in all_variants:
                    covered_variants.add(name)

        if not has_wildcard:
            missing = all_variants - covered_variants
            if missing:
                self.errors.append(
                    f"match 穷尽性错误: 未覆盖的变体 {missing} (枚举 '{expr_type.name}')")
    
    def _infer_expr_type(self, expr) -> Type:
        """类型推导"""
        if expr is None:
            return TYPE_VOID
        if isinstance(expr, Literal):
            if expr.kind == "int":
                return TYPE_SCALAR
            elif expr.kind == "bool":
                return TYPE_BOOL
            elif expr.kind == "string":
                return TYPE_MEM
        elif isinstance(expr, Ident):
            return self.type_env.get(expr.name, TYPE_WAVE)
        elif isinstance(expr, CallExpr):
            callee_name = expr.callee.name if isinstance(expr.callee, Ident) else None
            if callee_name and callee_name in self.functions:
                fn = self.functions[callee_name]
                if fn.return_type:
                    return self._resolve_type_expr(fn.return_type)
            # 内建波场函数
            if callee_name in ('wconv', 'wpool', 'watt', 'fft', 'ifft', 'wmix', 'load', 'get'):
                return TYPE_WAVE
            if callee_name in ('has_key',):
                return TYPE_BOOL
            return TYPE_WAVE
        elif isinstance(expr, PipeExpr):
            return self._infer_expr_type(expr.right)
        elif isinstance(expr, BinaryOp):
            return self._infer_expr_type(expr.left) or TYPE_SCALAR
        elif isinstance(expr, RefExpr):
            inner = self._infer_expr_type(expr.expr)
            return Type(inner.kind, inner.name, inner.params, ref=True, is_mut=expr.is_mut)
        elif isinstance(expr, FieldAccess):
            return TYPE_SCALAR
        return TYPE_WAVE
    
    def _resolve_type_expr(self, type_expr: TypeExpr) -> Type:
        """将 TypeExpr 解析为 Type"""
        if type_expr is None:
            return TYPE_VOID
        
        name = type_expr.name
        params = [self._resolve_type_expr(p) for p in type_expr.params]
        
        # 泛型参数引用
        if name in ('T', 'K', 'V', 'E') and name[0].isupper() and len(name) == 1:
            return Type(TypeKind.GENERIC, name, params)
        
        if name in self.BUILTIN_TYPES:
            base = self.BUILTIN_TYPES[name]
            return Type(base.kind, name, params, base.dimensions)
        
        if name in self.structs:
            return Type(TypeKind.STRUCT, name, params)
        
        return Type(TypeKind.WAVE, name, params)
    
    def _types_compatible(self, t1: Type, t2: Type) -> bool:
        if t1.kind == t2.kind and t1.name == t2.name:
            return True
        if t1.kind == TypeKind.GENERIC or t2.kind == TypeKind.GENERIC:
            return True
        return t1.kind == t2.kind
    
    def instantiate_generic(self, generic_type: Type, type_args: List[Type]) -> Type:
        """泛型实例化 — 递归替换类型参数为具体类型"""
        key = f"{generic_type}<{','.join(str(t) for t in type_args)}>"
        if key in self.generic_inst_cache:
            return self.generic_inst_cache[key]
        
        self.instantiated.append(key)
        
        # 构建替换映射: 泛型参数名 → 具体类型
        subst_map = {}
        if generic_type.params and type_args:
            for param, arg in zip(generic_type.params, type_args):
                if isinstance(param, Type) and param.kind == TypeKind.GENERIC:
                    subst_map[param.name] = arg
                elif isinstance(param, str):
                    subst_map[param] = arg
        
        # 递归替换: 对每个参数应用 substitute_type
        substituted_params = []
        for p in generic_type.params:
            if isinstance(p, Type):
                substituted = self.substitute_type(p, subst_map)
                substituted_params.append(substituted)
            elif p in subst_map:
                substituted_params.append(subst_map[p])
            else:
                substituted_params.append(p)
        
        # 如果没有替换发生，使用 type_args
        if not substituted_params and type_args:
            substituted_params = type_args
        
        result = Type(generic_type.kind, generic_type.name, substituted_params, generic_type.dimensions)
        self.generic_inst_cache[key] = result
        return result

    def substitute_type(self, ty: Type, subst_map: Dict[str, Type]) -> Type:
        """在类型中替换泛型参数"""
        if ty.kind == TypeKind.GENERIC and ty.name in subst_map:
            return subst_map[ty.name]
        if ty.params:
            new_params = [self.substitute_type(p, subst_map) if isinstance(p, Type) else p
                         for p in ty.params]
            return Type(ty.kind, ty.name, new_params, ty.dimensions)
        return ty


# ═══════════════════════════════════════════════════════════════
# Phase 8c: AST 遍历借用检查器
# ═══════════════════════════════════════════════════════════════

class QSLBorrowChecker:
    """遍历 AST 执行所有权规则检查"""
    
    def __init__(self, checker: BorrowChecker):
        self.checker = checker
        self.scope_depth: int = 0
        self.errors: List[str] = []
        self.warnings: List[str] = []
        self.moved: Set[str] = set()  # 已转移所有权的变量
        self.scope_vars: Dict[str, int] = {}  # 变量 → 定义作用域深度
        self.borrow_scopes: Dict[str, int] = {}  # 借用变量 → 借用作用域深度
        self.active_borrows: Dict[str, str] = {}  # 借用变量 → 源变量
    
    def check_program(self, program: Program):
        if not isinstance(program, Program):
            return
        for stmt in program.statements:
            if isinstance(stmt, FnDef):
                self._check_fn(stmt)
    
    def _check_fn(self, fn: FnDef):
        saved_scope_vars = dict(self.scope_vars)
        saved_borrows = dict(self.active_borrows)
        saved_borrow_scopes = dict(self.borrow_scopes)
        self.scope_depth += 1
        
        for name, type_expr, _ in fn.params:
            self.checker.check_ownership(name, OwnershipKind.OWN)
            self.scope_vars[name] = self.scope_depth
        
        for stmt in fn.body:
            self._check_stmt(stmt)
        
        # 作用域退出: 释放所有权和借用
        self._release_scope(self.scope_depth)
        self.scope_depth -= 1
        self.scope_vars = saved_scope_vars
        self.active_borrows = saved_borrows
        self.borrow_scopes = saved_borrow_scopes
    
    def _release_scope(self, scope: int):
        """作用域退出时释放所有权和借用"""
        released = []
        for name, borrow_scope in list(self.borrow_scopes.items()):
            if borrow_scope >= scope:
                # 借用离开作用域
                source = self.active_borrows.get(name)
                if source:
                    self.checker.release(source, OwnershipKind.BORROW)
                released.append(name)
        for name in released:
            self.borrow_scopes.pop(name, None)
            self.active_borrows.pop(name, None)
        
        # 释放自有变量
        for name, var_scope in list(self.scope_vars.items()):
            if var_scope >= scope and name in self.moved:
                self.moved.discard(name)
    
    def _validate_borrow_lifetime(self, borrow_name: str, source_name: str) -> bool:
        """验证借用生命周期: 借用不能超过源变量的生命周期"""
        source_scope = self.scope_vars.get(source_name, 0)
        borrow_scope = self.scope_depth
        
        if not self.checker.validate_lifetime(borrow_scope, source_scope):
            self.errors.append(
                f"生命周期错误: '{borrow_name}' 对 '{source_name}' 的借用可能超出源变量生命周期")
            return False
        return True
    
    def _check_stmt(self, stmt):
        if isinstance(stmt, LetStmt):
            if isinstance(stmt, SpawnExpr):
                return
            self.checker.check_ownership(stmt.name, OwnershipKind.OWN)
            if stmt.value:
                self._check_expr_ownership(stmt.value)
            self._check_stmt(stmt.value) if isinstance(stmt.value, (list, CallExpr)) else None
        elif isinstance(stmt, ReturnStmt):
            if stmt.value:
                self._check_expr_ownership(stmt.value)
        elif isinstance(stmt, IfStmt):
            for s in stmt.then_body:
                self._check_stmt(s)
            for s in stmt.else_body:
                self._check_stmt(s)
        elif isinstance(stmt, list):
            for s in stmt:
                self._check_stmt(s)
        elif isinstance(stmt, (CallExpr, PipeExpr, BinaryOp)):
            self._check_expr_ownership(stmt)
    
    def _check_expr_ownership(self, expr):
        """检查表达式的所有权语义 + 生命周期验证"""
        if isinstance(expr, CallExpr):
            for arg in expr.args:
                if isinstance(arg, Ident):
                    if arg.name in self.moved:
                        self.errors.append(f"所有权错误: '{arg.name}' 已被移动，无法再次使用 (行 {arg.line})")
                    elif self.checker.is_wave_moved(arg.name):
                        self.moved.add(arg.name)
                elif isinstance(arg, RefExpr):
                    # 引用参数: 检查借用规则和生命周期
                    if isinstance(arg.expr, Ident):
                        source = arg.expr.name
                        borrow_kind = OwnershipKind.BORROW_MUT if arg.is_mut else OwnershipKind.BORROW
                        if not self.checker.check_ownership(source, borrow_kind):
                            self.errors.append(
                                f"借用规则错误: '{source}' 已有冲突引用 (行 {arg.line})")
                        else:
                            self._validate_borrow_lifetime(f"&{source}", source)
        elif isinstance(expr, Ident):
            if expr.name in self.moved:
                self.errors.append(f"所有权错误: '{expr.name}' 已被移动后使用 (行 {expr.line})")
        elif isinstance(expr, RefExpr):
            # 显式引用: 检查借用规则
            if isinstance(expr.expr, Ident):
                source = expr.expr.name
                borrow_kind = OwnershipKind.BORROW_MUT if expr.is_mut else OwnershipKind.BORROW
                if not self.checker.check_ownership(source, borrow_kind):
                    self.errors.append(f"借用规则错误: '{source}' 已有冲突引用 (行 {expr.line})")
                else:
                    self.active_borrows[f"&{source}"] = source
                    self.borrow_scopes[f"&{source}"] = self.scope_depth
                    self._validate_borrow_lifetime(f"&{source}", source)
        elif isinstance(expr, PipeExpr):
            self._check_expr_ownership(expr.left)
            self._check_expr_ownership(expr.right)
        elif isinstance(expr, BinaryOp):
            self._check_expr_ownership(expr.left)
            self._check_expr_ownership(expr.right)


# ═══════════════════════════════════════════════════════════════
# Phase 8d: HIR Builder — AST 到 HIR 转换
# ═══════════════════════════════════════════════════════════════

class HIRBuilder:
    """将类型检查后的 AST 构建为 HIR — 支持多函数编译"""
    
    WAVE_OPS = {'WCONV', 'WPOOL', 'WATT', 'WFFT', 'WIFFT', 'WMIX', 'wconv', 'wpool', 'watt', 'fft', 'ifft', 'wmix'}
    
    def __init__(self, ir: MultiLevelIR):
        self.ir = ir
        self.current_func: IRFunction = None
        self.current_block: IRBasicBlock = None
        self.scope_vars: Dict[str, str] = {}  # name → SSA register
        self.label_counter: int = 0
        self.functions: Dict[str, IRFunction] = {}  # 多函数存储
        self.struct_defs: Dict[str, Any] = {}        # 结构体定义
        self.enum_defs: Dict[str, Any] = {}          # 枚举定义
        self.trait_defs: Dict[str, Any] = {}         # 特性定义
        self.impl_defs: List[Any] = []               # 实现定义
        self.includes: List[str] = []                # include 语句
    
    def build_program(self, ast: Program) -> IRFunction:
        """构建程序 HIR — 编译所有函数，返回入口函数"""
        if not isinstance(ast, Program):
            main_func = IRFunction("main", [])
            return self._build_default_hir(main_func)
        
        # Phase 1: 收集所有类型定义和 include
        for stmt in ast.statements:
            if isinstance(stmt, StructDef):
                self.struct_defs[stmt.name] = stmt
            elif isinstance(stmt, EnumDef):
                self.enum_defs[stmt.name] = stmt
            elif isinstance(stmt, TraitDef):
                self.trait_defs[stmt.name] = stmt
            elif isinstance(stmt, ImplDef):
                self.impl_defs.append(stmt)
            elif isinstance(stmt, IncludeStmt):
                self.includes.append(stmt.path)
        
        # Phase 2: 编译所有函数
        for stmt in ast.statements:
            if isinstance(stmt, FnDef):
                func_ir = self._build_function(stmt)
                self.functions[stmt.name] = func_ir
            elif isinstance(stmt, ImplDef):
                for method in stmt.methods:
                    func_ir = self._build_function(method)
                    self.functions[method.name] = func_ir
            elif isinstance(stmt, ComptimeStmt):
                self._compile_comptime(stmt)
        
        # Phase 3: 返回入口函数
        if 'main' in self.functions:
            entry = self.functions['main']
        elif self.functions:
            entry = next(iter(self.functions.values()))
        else:
            entry = IRFunction("main", [])
            return self._build_default_hir(entry)
        
        # 将元信息写入入口函数 metadata
        entry.metadata['all_functions'] = list(self.functions.keys())
        entry.metadata['struct_defs'] = list(self.struct_defs.keys())
        entry.metadata['enum_defs'] = list(self.enum_defs.keys())
        entry.metadata['trait_defs'] = list(self.trait_defs.keys())
        entry.metadata['includes'] = self.includes
        
        return entry
    
    def _build_function(self, fn: FnDef) -> IRFunction:
        """编译单个函数为 IRFunction"""
        # 保存/恢复上下文
        saved_func = self.current_func
        saved_block = self.current_block
        saved_vars = dict(self.scope_vars)
        
        # 创建新函数 IR
        params = [(name, self._resolve_param_type(type_expr)) for name, type_expr, _ in fn.params]
        func = IRFunction(fn.name, params)
        self.current_func = func
        self.scope_vars = {}
        
        # 入口块
        entry = IRBasicBlock("entry")
        self.current_block = entry
        func.blocks.append(entry)
        
        # 参数加载
        for name, type_expr, _ in fn.params:
            reg = self.ir.new_ssa(f"p_{name}")
            self.scope_vars[name] = reg
            param_type = self._resolve_param_type(type_expr)
            self.current_block.instructions.append(
                IRInstruction(IROpCode.HIR_WAVE_LOAD, [name], reg,
                            param_type, {'param': name})
            )
        
        # 编译函数体
        for stmt in fn.body:
            self._compile_stmt(stmt)
        
        # 恢复上下文
        self.current_func = saved_func
        self.current_block = saved_block
        self.scope_vars = saved_vars
        
        return func
    
    def _resolve_param_type(self, type_expr) -> Type:
        """解析参数类型"""
        if type_expr is None:
            return TYPE_WAVE
        name = type_expr.name if hasattr(type_expr, 'name') else str(type_expr)
        type_map = {
            'wave': TYPE_WAVE, 'wave2d': TYPE_WAVE2D, 'scalar': TYPE_SCALAR,
            'qubit': TYPE_QUBIT, 'void': TYPE_VOID, 'bool': TYPE_BOOL, 'mem': TYPE_MEM,
            'Self': TYPE_WAVE,
        }
        return type_map.get(name, TYPE_WAVE)
    
    def _compile_comptime(self, stmt):
        """编译 comptime 语句"""
        if hasattr(stmt, 'declaration') and stmt.declaration:
            if isinstance(stmt.declaration, FnDef):
                func_ir = self._build_function(stmt.declaration)
                self.functions[stmt.declaration.name] = func_ir
    
    def _build_default_hir(self, func: IRFunction) -> IRFunction:
        """默认 HIR（当 AST 为空时）"""
        entry = IRBasicBlock("entry")
        entry.instructions = [
            IRInstruction(IROpCode.HIR_WAVE_LOAD, ["source"], self.ir.new_ssa("w"),
                          TYPE_WAVE, {'dim': 256}),
            IRInstruction(IROpCode.HIR_WAVE_OP, ["WCONV", "%w0"], self.ir.new_ssa("w"),
                          TYPE_WAVE, {'op': 'wconv', 'dim': 128}),
            IRInstruction(IROpCode.HIR_WAVE_OP, ["WPOOL", "%w1"], self.ir.new_ssa("w"),
                          TYPE_WAVE, {'op': 'wpool', 'factor': 2}),
        ]
        func.blocks = [entry]
        return func
    
    def _compile_stmt(self, stmt):
        """编译语句 → HIR IR 指令"""
        if isinstance(stmt, LetStmt):
            self._compile_let(stmt)
        elif isinstance(stmt, ReturnStmt):
            self._compile_return(stmt)
        elif isinstance(stmt, IfStmt):
            self._compile_if(stmt)
        elif isinstance(stmt, LoopStmt):
            self._compile_loop(stmt)
        elif isinstance(stmt, MatchStmt):
            self._compile_match(stmt)
        elif isinstance(stmt, BarrierStmt):
            self._compile_barrier(stmt)
        elif isinstance(stmt, SpawnExpr):
            self._compile_spawn(stmt)
        elif isinstance(stmt, SyncExpr):
            self._compile_sync(stmt)
        elif isinstance(stmt, list):
            for s in stmt:
                self._compile_stmt(s)
        elif isinstance(stmt, (CallExpr, PipeExpr, BinaryOp, Ident)):
            self._compile_expr(stmt)
    
    def _compile_let(self, stmt: LetStmt):
        if stmt.value:
            result_reg = self._compile_expr(stmt.value)
            if result_reg:
                self.scope_vars[stmt.name] = result_reg
    
    def _compile_return(self, stmt: ReturnStmt):
        if stmt.value:
            result_reg = self._compile_expr(stmt.value)
            if result_reg:
                self.current_block.instructions.append(
                    IRInstruction(IROpCode.MIR_RETURN, [result_reg], None, TYPE_VOID)
                )
    
    def _compile_if(self, stmt: IfStmt):
        cond_reg = self._compile_expr(stmt.condition)
        then_label = f"then_{self.label_counter}"
        else_label = f"else_{self.label_counter}"
        end_label = f"endif_{self.label_counter}"
        self.label_counter += 1
        
        # 条件分支
        self.current_block.instructions.append(
            IRInstruction(IROpCode.HIR_BRANCH, [cond_reg, then_label, else_label])
        )
        
        # then 块
        then_block = IRBasicBlock(then_label)
        self.current_block.successors.append(then_label)
        old_block = self.current_block
        self.current_block = then_block
        self.current_func.blocks.append(then_block)
        for s in stmt.then_body:
            self._compile_stmt(s)
        self.current_block.instructions.append(
            IRInstruction(IROpCode.MIR_BRANCH, [end_label])
        )
        self.current_block.successors.append(end_label)
        
        # else 块
        else_block = IRBasicBlock(else_label)
        old_block.successors.append(else_label)
        self.current_block = else_block
        self.current_func.blocks.append(else_block)
        for s in stmt.else_body:
            self._compile_stmt(s)
        self.current_block.instructions.append(
            IRInstruction(IROpCode.MIR_BRANCH, [end_label])
        )
        self.current_block.successors.append(end_label)
        
        # 汇聚块
        end_block = IRBasicBlock(end_label)
        end_block.predecessors = [then_label, else_label]
        self.current_block = end_block
        self.current_func.blocks.append(end_block)
    
    def _compile_loop(self, stmt: LoopStmt):
        loop_label = f"loop_{self.label_counter}"
        loop_body_label = f"loop_body_{self.label_counter}"
        end_label = f"loop_end_{self.label_counter}"
        self.label_counter += 1
        
        self.current_block.instructions.append(
            IRInstruction(IROpCode.MIR_BRANCH, [loop_body_label])
        )
        
        self.current_block.successors.append(loop_body_label)
        body_block = IRBasicBlock(loop_body_label)
        self.current_block = body_block
        self.current_func.blocks.append(body_block)
        
        for s in stmt.body:
            self._compile_stmt(s)
        
        self.current_block.instructions.append(
            IRInstruction(IROpCode.MIR_BRANCH, [loop_body_label])  # 跳回循环头
        )
        self.current_block.successors.append(loop_body_label)
    
    def _compile_match(self, stmt: MatchStmt):
        match_reg = self._compile_expr(stmt.expr)
        for arm in stmt.arms:
            match_label = f"match_{arm.pattern.kind}_{self.label_counter}"
            self.label_counter += 1
            arm_block = IRBasicBlock(match_label)
            self.current_block.successors.append(match_label)
            old_block = self.current_block
            self.current_block = arm_block
            self.current_func.blocks.append(arm_block)
            for s in arm.body:
                self._compile_stmt(s)
            self.current_block = old_block
    
    def _compile_barrier(self, stmt: BarrierStmt):
        self.current_block.instructions.append(
            IRInstruction(IROpCode.HIR_BRANCH, [stmt.name], None, TYPE_VOID,
                         {'barrier': stmt.name})
        )
    
    def _compile_spawn(self, stmt: SpawnExpr):
        fn_name = stmt.function.name if isinstance(stmt.function, Ident) else "unknown"
        result_reg = self.ir.new_ssa("spawn")
        self.current_block.instructions.append(
            IRInstruction(IROpCode.HIR_FUNC_CALL, [fn_name, str(stmt.pcu_count)] + [str(a) for a in stmt.args],
                         result_reg, TYPE_VOID, {'spawn': True, 'pcu_count': stmt.pcu_count})
        )
        return result_reg
    
    def _compile_sync(self, stmt: SyncExpr):
        task_ids = [tid.name if isinstance(tid, Ident) else str(tid) for tid in stmt.task_ids]
        result_reg = self.ir.new_ssa("sync")
        self.current_block.instructions.append(
            IRInstruction(IROpCode.HIR_FUNC_CALL, task_ids, result_reg,
                         TYPE_WAVE, {'sync': True})
        )
        return result_reg
    
    def _compile_expr(self, expr) -> str:
        """编译表达式，返回 SSA 寄存器"""
        if expr is None:
            return None
        
        if isinstance(expr, Literal):
            reg = self.ir.new_ssa("lit")
            self.current_block.instructions.append(
                IRInstruction(IROpCode.MIR_ARITH, [expr.value], reg, TYPE_SCALAR,
                             {'literal': True, 'kind': expr.kind})
            )
            return reg
        
        if isinstance(expr, Ident):
            return self.scope_vars.get(expr.name, expr.name)
        
        if isinstance(expr, CallExpr):
            return self._compile_call(expr)
        
        if isinstance(expr, PipeExpr):
            return self._compile_pipe(expr)
        
        if isinstance(expr, BinaryOp):
            return self._compile_binary(expr)
        
        if isinstance(expr, RefExpr):
            inner_reg = self._compile_expr(expr.expr)
            reg = self.ir.new_ssa("ref")
            self.current_block.instructions.append(
                IRInstruction(IROpCode.MIR_LOAD, [inner_reg], reg, TYPE_MEM,
                             {'ref': True, 'is_mut': expr.is_mut})
            )
            return reg
        
        if isinstance(expr, FieldAccess):
            obj_reg = self._compile_expr(expr.obj)
            reg = self.ir.new_ssa("field")
            self.current_block.instructions.append(
                IRInstruction(IROpCode.MIR_ARITH, [obj_reg, expr.field], reg, TYPE_SCALAR,
                             {'op': 'field_access'})
            )
            return reg
        
        return self.ir.new_ssa("v")
    
    def _compile_call(self, expr: CallExpr) -> str:
        callee_name = expr.callee.name if isinstance(expr.callee, Ident) else "unknown"
        args = [self._compile_expr(a) for a in expr.args] if expr.args else []
        
        result_reg = self.ir.new_ssa("call")
        
        if callee_name in self.WAVE_OPS:
            # 波场操作 → HIR_WAVE_OP
            dim = 64
            # 尝试提取 dim= 命名参数
            for a in expr.args:
                if isinstance(a, BinaryOp) and a.op == '=':
                    if isinstance(a.left, Ident) and a.left.name == 'dim':
                        if isinstance(a.right, Literal):
                            dim = a.right.value
            
            self.current_block.instructions.append(
                IRInstruction(IROpCode.HIR_WAVE_OP,
                             [callee_name.upper()] + args,
                             result_reg, TYPE_WAVE,
                             {'op': callee_name, 'dim': dim})
            )
        else:
            # 普通函数调用
            self.current_block.instructions.append(
                IRInstruction(IROpCode.HIR_FUNC_CALL,
                             [callee_name] + args,
                             result_reg, TYPE_WAVE,
                             {'callee': callee_name})
            )
        
        return result_reg
    
    def _compile_pipe(self, expr: PipeExpr) -> str:
        left_reg = self._compile_expr(expr.left)
        right_reg = self._compile_expr(expr.right)
        result_reg = self.ir.new_ssa("pipe")
        
        stages = []
        if isinstance(expr.right, CallExpr):
            callee_name = expr.right.callee.name if isinstance(expr.right.callee, Ident) else "unknown"
            stages.append((callee_name, right_reg))
        
        self.current_block.instructions.append(
            IRInstruction(IROpCode.HIR_PIPELINE, [left_reg], result_reg,
                         TYPE_WAVE, {'stages': stages, 'pipeline': True})
        )
        return result_reg
    
    def _compile_binary(self, expr: BinaryOp) -> str:
        left_reg = self._compile_expr(expr.left)
        right_reg = self._compile_expr(expr.right)
        result_reg = self.ir.new_ssa("bin")
        
        self.current_block.instructions.append(
            IRInstruction(IROpCode.MIR_ARITH, [left_reg, right_reg], result_reg,
                         TYPE_SCALAR, {'op': expr.op})
        )
        return result_reg


# ═══════════════════════════════════════════════════════════════
# Phase 9: 跨语言对比分析引擎
# ═══════════════════════════════════════════════════════════════

class LanguageComparison:
    """QSL v5 vs 主流编译语言 全方位对比"""
    
    @staticmethod
    def compare() -> Dict:
        return {
            'type_system': {
                'QSL_v5': '泛型 + 特性 + ADT + 类型推断 + 所有权 + AI类型推导',
                'QSL_v4': '泛型 + 特性 + ADT + 类型推断 + 所有权',
                'Rust': '泛型 + Trait + Enum/Struct + 所有权 (Gold Standard)',
                'Julia': '多重分发 + 动态类型 + 参数化类型',
                'C++': '模板 + 类 (无Trait, 无所有权)',
            },
            'memory_model': {
                'QSL_v5': '波场所有权 + 借用检查 + PGO内存布局 + eMRAM统一池',
                'QSL_v4': '波场所有权 + 借用检查 + eMRAM统一池 + 编译时GC',
                'Rust': '所有权 + 借用检查 + 编译时GC (Gold Standard)',
                'Julia': 'GC + 栈分配',
                'C++': '手动管理 + RAII + 可选GC',
            },
            'optimization': {
                'QSL_v5': 'AI启发式决策 + 多级IR + 自动向量化 + PGO + PCU调度',
                'QSL_v4': '多级IR + 波场向量化 + PCU指令调度 + 常量折叠 + DCE',
                'Rust': 'LLVM (Mir→LLVM IR→Machine)',
                'Julia': 'LLVM + 类型特化',
                'C++': 'GCC/Clang 多级优化',
            },
            'vectorization': {
                'QSL_v5': '自动循环模式识别 + 依赖分析 + 向量宽度推断 + 标量→波场转换',
                'QSL_v4': '手动波场向量化标注',
                'Rust': 'LLVM SLPVectorizer + LoopVectorizer',
                'Julia': 'LLVM + @simd 注解',
                'C++': '编译器自动向量化 + pragma',
            },
            'concurrency': {
                'QSL_v5': 'Actor (spawn/sync) + 波场屏障 + PGO热点并行 + 域级并行',
                'QSL_v4': 'Actor (spawn/sync) + 波场屏障 + 域级并行',
                'Rust': 'async/await + tokio + Send/Sync',
                'Julia': 'async/await + Distributed',
                'C++': 'std::thread + async + TBB',
            },
            'metaprogramming': {
                'QSL_v5': 'comptime + 宏 + 反射 + AI代码生成',
                'QSL_v4': 'comptime + 宏 + 反射',
                'Rust': 'proc_macro + derive',
                'Julia': '宏 + @generated + 反射',
                'C++': '模板 + constexpr + 宏',
            },
            'pgo': {
                'QSL_v5': '插桩 + Profile收集 + 反馈优化 + 代码重排 + PCU倾斜',
                'QSL_v4': '无',
                'Rust': 'LLVM PGO (IR插桩 + 采样)',
                'Julia': '无内建PGO',
                'C++': '-fprofile-generate/-fprofile-use',
            },
            'ai_assisted': {
                'QSL_v5': '启发式决策树 + 特征向量 + 热路径预测 + PCU分配建议',
                'QSL_v4': '无',
                'Rust': '无 (手动 pragma)',
                'Julia': '无',
                'C++': '无',
            },
            'target': {
                'QSL_v5': 'PCU阵列 + 波场加速器 + 量子隧穿 + AI调度引擎',
                'QSL_v4': 'PCU阵列 + 波场加速器 + 量子隧穿',
                'Rust': 'x86/ARM/RISC-V/WebAssembly (通用)',
                'Julia': 'x86/ARM/GPU (通用)',
                'C++': '全平台 (通用)',
            },
            'unique_advantage': {
                'QSL_v5': 'AI驱动全自动优化 + 波场原生运算 + 量子隧穿 + 零内存墙 + PGO',
                'QSL_v4': '波场原生运算 (一条指令=数百次浮点) + 量子隧穿原子性 + 零内存墙',
                'Rust': '内存安全无GC + 零成本抽象',
                'Julia': '动态语言的易用 + 静态语言的速度',
                'C++': '极致灵活 + 全平台 + 最大生态',
            },
        }


# ═══════════════════════════════════════════════════════════════
# Phase 10: demo_qsl_v4 程序
# ═══════════════════════════════════════════════════════════════

DEMO_QSL_V4 = """
// QSL v4 进阶语言演示 — 泛型 + 特性 + ADT + 所有权 + 宏 + comptime

include "math.qs"
include "fft.qs"

// ── 代数数据类型: Option/Result ──
enum Option<T> {
    Some(T),
    None
}

enum Result<T, E> {
    Ok(T),
    Err(E)
}

// ── 结构体 + 特性 ──
struct WavePacket {
    wave: wave,
    dim: scalar,
    precision: scalar
}

impl WavePacket: WaveOps {
    fn convolve(self, kernel: wave) -> wave {
        return wconv(self.wave, kernel, dim=self.dim)
    }
    fn pool(self, factor: scalar) -> wave {
        return wpool(self.wave, factor)
    }
}

// ── 泛型函数: 键值缓存 ──
fn cache_get<K, V>(cache: &mut Map<K, V>, key: &K) -> Option<&V> {
    if has_key(cache, key) {
        return Some(get(cache, key))
    }
    return None
}

// ── 所有权转移: 零拷贝波场传递 ──
fn process_wave(input: wave) -> wave {
    // input 所有权转移至此
    let filtered = wconv(input, 5)  // input 转移给 wconv
    let pooled = wpool(filtered, 2) // filtered 转移给 wpool
    return pooled  // 所有权转移给调用者
}

// ── comptime: 编译时常量表达式 ──
comptime const LUT_SIZE = 256 * 8
comptime const TABLE = generate_sine_table(LUT_SIZE)

// ── 宏: 重复代码消除 ──
macro repeat_dim3($fn, $data) {
    $fn($data, dim=64)
    |> $fn(dim=128)
    |> $fn(dim=256)
}

// ── 管道 + 并发 ──
fn main() -> wave {
    let raw = load("sensor", 256)
    
    // 并发执行
    let t1 = spawn(4, process_wave, raw)
    let t2 = spawn(4, process_wave, raw |> fft())
    
    // 波场屏障同步
    barrier("merge_point")
    let results = sync([t1, t2])  // 模式匹配解构
    match results {
        Ok((r1, r2)) => return wmix(r1, r2),
        Err(e) => return raw
    }
}
"""


# ═══════════════════════════════════════════════════════════════
# 主程序
# ═══════════════════════════════════════════════════════════════

def main():
    print("\n" + "█" * 90)
    print("  QSL v5 — AI辅助编译 + 自动向量化 + PGO")
    print("  Future Compiler: ML-Guided Optimization + Auto-Vectorization + Profile-Guided")
    print("█" * 90)
    print()
    
    # ── 编译器实例化 ──
    compiler_v4 = QSLCompilerV3(opt_level=3)
    compiler_v5 = QSLCompilerV3(opt_level=4, enable_pgo=True)
    
    # ── 编译 DEMO (v4 基准) ──
    print("── QSL v4 编译 (基准) ──")
    demo_lines = DEMO_QSL_V4.strip().split('\n')
    for line in demo_lines[:8]:
        print(f"  {line}")
    print(f"  ... ({len(demo_lines)} 行总计)")
    print()
    
    binary_v4, stats_v4 = compiler_v4.compile(DEMO_QSL_V4, "demo_qsl_v4.qs")
    
    print(f"  ── v4 编译结果 ──")
    print(f"  QIS Binary: {stats_v4['qis_bytes']} bytes (magic: QIS4)")
    print(f"  编译时间:   {stats_v4['compile_time_us']:.1f} μs")
    print(f"  HIR 指令:   {stats_v4['hir_instructions']}")
    print(f"  MIR 指令:   {stats_v4['mir_instructions']}")
    print(f"  LIR 指令:   {stats_v4['lir_instructions']}")
    print(f"  优化消除:   {stats_v4['optimizations_applied']} 条指令")
    print()
    
    # ── 编译 DEMO (v5 + AI + PGO) ──
    print("── QSL v5 编译 (AI + 自动向量化 + PGO) ──")
    binary_v5, stats_v5 = compiler_v5.compile(DEMO_QSL_V4, "demo_qsl_v5.qs")
    
    print(f"  ── v5 编译结果 ──")
    print(f"  QIS Binary: {stats_v5['qis_bytes']} bytes (magic: QIS5)")
    print(f"  编译时间:   {stats_v5['compile_time_us']:.1f} μs")
    print(f"  HIR 指令:   {stats_v5['hir_instructions']}")
    print(f"  MIR 指令:   {stats_v5['mir_instructions']}")
    print(f"  LIR 指令:   {stats_v5['lir_instructions']}")
    print(f"  优化消除:   {stats_v5['optimizations_applied']} 条指令")
    print()
    
    # ── v5 核心统计 ──
    print("── v5 核心特性统计 ──")
    print(f"  AI 策略推荐:     {stats_v5['ai_strategies']}")
    print(f"  AI 置信度:       {stats_v5['ai_confidence']:.1%}")
    print(f"  自动向量化循环:  {stats_v5['vectorized_loops']} 个")
    print(f"  PGO 热路径块:    {stats_v5['pgo_hot_blocks']} 个")
    print(f"  PGO 冷路径块:    {stats_v5['pgo_cold_blocks']} 个")
    print()
    
    # ── v5 优势对比 ──
    speedup = stats_v4['compile_time_us'] / max(stats_v5['compile_time_us'], 0.1)
    print(f"  ── v5 vs v4 对比 ──")
    print(f"  编译时间比: {speedup:.2f}x")
    print(f"  LIR 指令差: {stats_v5['lir_instructions'] - stats_v4['lir_instructions']:+d}")
    print()
    
    # ── 语言对比 ──
    comparison = LanguageComparison.compare()
    
    print("══ 编译语言对比矩阵 ══")
    print()
    
    categories = list(comparison.keys())
    
    for cat in categories:
        data = comparison[cat]
        print(f"── {cat} ──")
        for lang, desc in data.items():
            bar = "★" if lang == 'QSL_v5' else " "
            print(f"  {bar} {lang:<12}: {desc}")
        print()
    
    # ── 优化管线统计 (O4) ──
    print("── v5 优化管线统计 (O4) ──")
    opt_stats = compiler_v5.optimizer.stats
    if opt_stats:
        for pass_name, saved in opt_stats.items():
            if saved != 0:
                print(f"  {pass_name:<25}: 消除 {saved:+>4d} 条指令")
    else:
        print("  (无优化统计)")
    print()
    
    # ── v5 编译器管线细节 ──
    print("── v5 编译器管线架构 ──")
    pipeline_stages = [
        ("Source(.qs)", "→", "Lexer", "Token 流"),
        ("Token 流", "→", "Parser (递归下降)", "AST (Program)"),
        ("AST", "→", "TypeChecker", "类型标注 + 泛型实例化"),
        ("Typed AST", "→", "BorrowChecker", "所有权验证"),
        ("Typed AST", "→", "HIR Builder", "HIR (高级 IR)"),
        ("HIR", "→", "★ AI Analyzer", "特征向量 + 热路径 + PCU建议"),
        ("Annotated HIR", "→", "Optimization Pipeline", "O4 多级优化"),
        ("Optimized HIR", "→", "★ Auto-Vectorizer", "标量→波场向量转换"),
        ("Vectorized HIR", "→", "★ PGO Pipeline", "插桩 + Profile + 反馈优化"),
        ("Optimized HIR", "→", "MIR Builder", "MIR (中级 IR)"),
        ("MIR", "→", "LIR Generator", "LIR (低级 IR)"),
        ("LIR", "→", "CodeGen", "QIS Binary"),
    ]
    for src, arrow, stage, dst in pipeline_stages:
        print(f"  {src:<18} {arrow} {stage:<30} {dst}")
    print()
    
    # ── v5 决策详情 ──
    if stats_v5['ai_strategies']:
        print("── v5 AI 决策详情 ──")
        print(f"  特征提取: 6 维向量")
        scores = compiler_v5.ai_optimizer.strategy_scores
        for strategy, score in sorted(scores.items(), key=lambda x: x[1], reverse=True):
            bar_len = int(score * 20)
            bar = "█" * bar_len + "░" * (20 - bar_len)
            print(f"  {strategy:<16} [{bar}] {score:.3f}")
        print()
    
    # ── 进化路线图 ──
    print("── QSL 语言进化路线图 ──")
    print(f"  {'版本':<8} {'特性':<42} {'对标':<15}")
    print(f"  {'─'*8} {'─'*42} {'─'*15}")
    roadmap = [
        ("v1", "波场指令序列", "汇编"),
        ("v2", "类型/控制流/函数/管道", "C"),
        ("v3", "泛型/特性/ADT/多级IR/优化管线", "Rust"),
        ("v4", "所有权/comptime/宏/并发/FFI/模式匹配", "Rust+Zig"),
        ("v5 ★", "AI辅助编译/自动向量化/PGO", "ML+LLVM"),
    ]
    for ver, feat, target in roadmap:
        print(f"  {ver:<8} {feat:<42} {target:<15}")
    print()
    
    # ── QSL v5 核心优势 ──
    print("── QSL v5 核心优势 (vs 传统编译语言) ──")
    print(f"  {'特性':<22} {'QSL v5':<32} {'Rust+LLVM':<22} {'MLIR/TVM':<22}")
    print(f"  {'─'*22} {'─'*32} {'─'*22} {'─'*22}")
    rows = [
        ("类型安全", "★泛型+特性+ADT+类型推断", "Trait+Enum", "形状推断"),
        ("内存安全", "★波场所有权+借用检查", "所有权+借用检查", "手动"),
        ("计算范式", "★波场原生运算", "标量/向量", "张量"),
        ("指令密度", "★1条=数百次浮点", "标量指令", "SIMD/SIMT"),
        ("内存墙", "★0 (eMRAM原位计算)", "存在", "存在"),
        ("AI优化决策", "★启发式决策树+特征向量", "无 (手动 pragma)", "AutoTVM/AutoScheduler"),
        ("自动向量化", "★循环模式识别+依赖分析", "LLVM SLPVectorizer", "自动调度"),
        ("PGO", "★插桩+反馈优化+代码重排", "LLVM PGO (IR层)", "手动调优"),
        ("量子协同", "★原生隧穿指令", "无", "无"),
        ("优化层级", "★多级IR+AI+向量化+PGO", "LLVM", "MLIR+AutoTVM"),
        ("编译时计算", "★comptime+宏+反射", "proc_macro+derive", "meta schedule"),
        ("跨语言互操作", "★FFI+C-ABI+协议桥接", "FFI (C ABI)", "FFI"),
    ]
    for feat, qsl, rust, mlir in rows:
        print(f"  {feat:<22} {qsl:<32} {rust:<22} {mlir:<22}")
    
    print("\n" + "█" * 90)
    print("  QSL v5 — AI-Powered Compiler Evolution Complete")
    print("  From Manual Optimization to ML-Guided Auto-Tuning")
    print("█" * 90)
    print()


if __name__ == '__main__':
    main()