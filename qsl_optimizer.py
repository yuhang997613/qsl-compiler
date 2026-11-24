# =============================================================================
# QSL 优化器 — 多Pass优化流水线 (v1.0)
# =============================================================================
# 功能:
#   - CFG (Control Flow Graph) 构造与分析
#   - 常量折叠 (Constant Folding)
#   - 死代码消除 (Dead Code Elimination)
#   - 指令调度 (Instruction Scheduling)
#   - 公共子表达式消除 (CSE)
# =============================================================================

from dataclasses import dataclass, field
from typing import List, Dict, Set, Optional, Tuple
from enum import Enum, auto
import struct
from collections import defaultdict


# ═══════════════════════════════════════════════════════════════
# Phase 1: 中间表示定义
# ═══════════════════════════════════════════════════════════════

class IROp(Enum):
    """IR 操作码"""
    # QOP
    QWT = auto()
    LOAD = auto()
    QQ = auto()
    QFT = auto()
    FFT = auto()
    IFFT = auto()
    QRD = auto()
    ENERGY = auto()
    PHASE = auto()
    SIN = auto()
    COS = auto()
    EXP = auto()
    QRD_HIGH = auto()
    SQRT = auto()
    LOG2 = auto()
    NORM = auto()
    CONJ = auto()
    ABS = auto()
    RECIP = auto()

    # WOP
    WCONV = auto()
    WATT = auto()
    WPOOL = auto()
    WMIX = auto()

    # MOP
    MRT = auto()
    MQX = auto()
    MMV = auto()
    MCL = auto()
    WCONV2D = auto()
    WPOOL2D = auto()
    WNORM2D = auto()
    MCPY = auto()
    JMP = auto()
    BR = auto()
    LABEL = auto()

    # TOP
    TTC = auto()
    TMR = auto()
    TQC = auto()
    SYS = auto()

    # Meta
    STORE = auto()
    NOOP = auto()
    HALT = auto()


@dataclass
class IROperand:
    """IR 操作数"""
    kind: str = "imm"          # "imm", "reg", "wave", "mem"
    value: int = 0
    name: str = ""
    dim: int = 64
    width: int = 8


@dataclass
class IRInst:
    """单条 IR 指令"""
    op: IROp
    dest: Optional[str] = None
    src1: Optional[IROperand] = None
    src2: Optional[IROperand] = None
    imm: int = 0
    dim: int = 64
    metadata: Dict = field(default_factory=dict)
    byte_size: int = 0
    is_dead: bool = False
    is_constant: bool = False
    constant_value: Optional[int] = None

    def copy(self) -> 'IRInst':
        return IRInst(
            op=self.op, dest=self.dest, src1=self.src1,
            src2=self.src2, imm=self.imm, dim=self.dim,
            metadata=dict(self.metadata), byte_size=self.byte_size,
            is_dead=self.is_dead, is_constant=self.is_constant,
            constant_value=self.constant_value
        )


@dataclass
class BasicBlock:
    """基本块"""
    label: str = ""
    instructions: List[IRInst] = field(default_factory=list)
    predecessors: List[int] = field(default_factory=list)
    successors: List[int] = field(default_factory=list)
    is_entry: bool = False
    is_exit: bool = False
    loop_depth: int = 0

    def __len__(self):
        return len(self.instructions)


@dataclass
class CFG:
    """控制流图"""
    blocks: List[BasicBlock] = field(default_factory=list)
    entry_idx: int = 0
    exit_idx: int = -1

    @property
    def entry(self) -> BasicBlock:
        return self.blocks[self.entry_idx] if self.blocks else None

    @property
    def exit(self) -> BasicBlock:
        return self.blocks[self.exit_idx] if self.exit_idx >= 0 and self.blocks else None

    def add_block(self, label: str = "") -> int:
        idx = len(self.blocks)
        self.blocks.append(BasicBlock(label=label or f"BB{idx}"))
        return idx

    def total_insts(self) -> int:
        return sum(len(b) for b in self.blocks)


# ═══════════════════════════════════════════════════════════════
# Phase 2: IR 构建器 — 从 QIS 指令列表构建 IR
# ═══════════════════════════════════════════════════════════════

class IRBuilder:
    """从 QIS 指令列表构建 IR + CFG"""

    OP_MAP = {
        'QWT': IROp.QWT, 'LOAD': IROp.LOAD,
        'QQ': IROp.QQ, 'QFT': IROp.QFT, 'FFT': IROp.FFT, 'IFFT': IROp.IFFT,
        'QRD': IROp.QRD, 'ENERGY': IROp.ENERGY, 'PHASE': IROp.PHASE,
        'SIN': IROp.SIN, 'COS': IROp.COS, 'EXP': IROp.EXP,
        'QRD_HIGH': IROp.QRD_HIGH, 'SQRT': IROp.SQRT, 'LOG2': IROp.LOG2,
        'NORM': IROp.NORM, 'CONJ': IROp.CONJ, 'ABS': IROp.ABS, 'RECIP': IROp.RECIP,
        'WCONV': IROp.WCONV, 'WATT': IROp.WATT, 'WPOOL': IROp.WPOOL, 'WMIX': IROp.WMIX,
        'MRT': IROp.MRT, 'MQX': IROp.MQX, 'MMV': IROp.MMV, 'MCL': IROp.MCL,
        'WCONV2D': IROp.WCONV2D, 'WPOOL2D': IROp.WPOOL2D, 'WNORM2D': IROp.WNORM2D,
        'MCPY': IROp.MCPY, 'TTC': IROp.TTC, 'TMR': IROp.TMR, 'TQC': IROp.TQC,
        'JMP': IROp.JMP, 'BR': IROp.BR, 'LABEL': IROp.LABEL,
        'STORE': IROp.STORE, 'NOOP': IROp.NOOP, 'HALT': IROp.HALT,
    }

    SYS_NAMES = {0: 'NOOP', 1: 'SYNC', 2: 'NUKE', 3: 'DUMP', 4: 'HALT',
                 5: 'ASSERT', 6: 'VERIFY', 7: 'STAT', 8: 'CONFIG',
                 9: 'POWER', 10: 'RESET', 11: 'DEBUG', 12: 'BARRIER_WR',
                 13: 'BARRIER_RD', 14: 'CLOCK_LO', 15: 'CLOCK_HI'}

    def __init__(self):
        self.ir: List[IRInst] = []
        self.var_map: Dict[str, int] = {}
        self.var_gen: int = 1
        self.labels: Dict[str, int] = {}
        self.pending_branches: List[Tuple[int, str]] = []

    def _new_var(self) -> str:
        v = f"r{self.var_gen}"
        self.var_gen += 1
        return v

    def build_from_disasm(self, decoded: List[Dict]) -> CFG:
        self.ir.clear()
        self.labels.clear()
        self.pending_branches.clear()
        self.var_gen = 1

        for entry in decoded:
            name = entry.get('name', 'UNKNOWN')
            family = entry.get('family', -1)
            subclass = entry.get('subclass', 0)
            size = entry.get('size', 0)
            raw = entry.get('raw', b'')
            imm = 0

            if name.startswith('SYS') and 'sys_op' in entry:
                sys_name = self.SYS_NAMES.get(entry['sys_op'], name)
            else:
                sys_name = name

            if name == 'LABEL':
                self.labels[entry.get('label_name', '')] = len(self.ir)
                self.ir.append(IRInst(op=IROp.LABEL, dest=entry.get('label_name', ''),
                                       byte_size=size, imm=0, metadata={'raw': raw}))
                continue

            op = self.OP_MAP.get(name, IROp.NOOP)

            if op == IROp.SYS and sys_name in self.OP_MAP:
                op = self.OP_MAP[sys_name]

            inst = IRInst(op=op, dest=self._new_var(), imm=imm, byte_size=size,
                          metadata={'raw': raw})
            self.ir.append(inst)

        return self._build_cfg()

    def _build_cfg(self) -> CFG:
        """从 IR 列表构建控制流图"""
        cfg = CFG()
        if not self.ir:
            cfg.add_block("entry")
            return cfg

        leaders = {0}
        for i, inst in enumerate(self.ir):
            if inst.op in (IROp.LABEL,):
                if i > 0:
                    leaders.add(i)
            if inst.op in (IROp.JMP, IROp.BR, IROp.HALT):
                if i + 1 < len(self.ir):
                    leaders.add(i + 1)
            if i > 0 and self.ir[i-1].op in (IROp.JMP, IROp.HALT):
                leaders.add(i)

        leaders_sorted = sorted(leaders)
        blocks = []
        for i, lead in enumerate(leaders_sorted):
            end = leaders_sorted[i+1] if i+1 < len(leaders_sorted) else len(self.ir)
            bb = BasicBlock(label=f"BB{i}", instructions=list(self.ir[lead:end]))
            if lead == 0:
                bb.is_entry = True
            blocks.append(bb)

        # link successors/predecessors
        if blocks:
            blocks[-1].is_exit = True
            for i, bb in enumerate(blocks):
                last = bb.instructions[-1] if bb.instructions else None
                if last and last.op == IROp.HALT:
                    bb.is_exit = True
                if i + 1 < len(blocks):
                    if last and last.op not in (IROp.JMP, IROp.HALT):
                        bb.successors.append(i + 1)
                    elif last and last.op == IROp.JMP:
                        # unconditional jump to next block
                        bb.successors.append(i + 1)
                if i < len(blocks) - 1:
                    blocks[i+1].predecessors.append(i)
                elif last and last.op not in (IROp.JMP, IROp.HALT):
                    blocks[i].predecessors.append(i - 1) if i > 0 else None

        cfg.blocks = blocks
        cfg.exit_idx = len(blocks) - 1
        return cfg


# ═══════════════════════════════════════════════════════════════
# Phase 3: 优化 Pass 基类
# ═══════════════════════════════════════════════════════════════

class OptimizationPass:
    name: str = "base"

    def run(self, cfg: CFG) -> Tuple[CFG, int]:
        """返回 (优化后CFG, 消除指令数)"""
        return cfg, 0


# ═══════════════════════════════════════════════════════════════
# Phase 4: 常量折叠
# ═══════════════════════════════════════════════════════════════

class ConstantFoldingPass(OptimizationPass):
    """编译时常量计算"""

    name = "const_fold"

    FOLDABLE_OPS = {IROp.QWT, IROp.QQ, IROp.QFT, IROp.FFT, IROp.IFFT,
                    IROp.SQRT, IROp.LOG2, IROp.NORM, IROp.ABS, IROp.RECIP}

    CONSTANT_VALUES: Dict[str, int] = {}

    def __init__(self):
        self.CONSTANT_VALUES = {}

    def run(self, cfg: CFG) -> Tuple[CFG, int]:
        eliminated = 0

        for bb in cfg.blocks:
            new_insts = []
            for inst in bb.instructions:
                if inst.op == IROp.LOAD and inst.src1 and inst.src1.kind == "imm":
                    if inst.dest:
                        self.CONSTANT_VALUES[inst.dest] = inst.src1.value
                    inst.is_constant = True
                    inst.constant_value = inst.src1.value
                elif inst.op == IROp.STORE:
                    pass
                elif inst.op in self.FOLDABLE_OPS:
                    if inst.src1 and inst.src1.kind == "imm" and inst.src2 and inst.src2.kind == "imm":
                        result = self._eval(inst.op, inst.src1.value, inst.src2.value, inst.imm)
                        if result is not None:
                            if inst.dest:
                                self.CONSTANT_VALUES[inst.dest] = result
                            inst.is_constant = True
                            inst.constant_value = result
                new_insts.append(inst)
            bb.instructions = new_insts

        return cfg, eliminated

    def _eval(self, op: IROp, a: int, b: int, imm: int) -> Optional[int]:
        if op == IROp.SQRT:
            if a >= 0:
                return int(a ** 0.5) & 0xFFFF
        elif op == IROp.LOG2:
            if a > 0:
                return (a.bit_length() - 1) & 0xFFFF
        elif op == IROp.NORM:
            return ((a * 255) // max(1, a + b + 1)) & 0xFFFF
        elif op == IROp.ABS:
            return (abs(a) & 0xFFFF)
        elif op == IROp.RECIP:
            return (65536 // max(1, a)) & 0xFFFF
        elif op == IROp.QQ:
            return ((a + b) & 0xFFFF)
        elif op == IROp.QFT:
            return ((a * b) >> 8) & 0xFFFF
        return None


# ═══════════════════════════════════════════════════════════════
# Phase 5: 死代码消除
# ═══════════════════════════════════════════════════════════════

class DeadCodeEliminationPass(OptimizationPass):
    """消除未使用的指令"""

    name = "dce"

    def run(self, cfg: CFG) -> Tuple[CFG, int]:
        live_vars: Set[str] = set()
        changed = True
        iteration = 0

        while changed and iteration < 5:
            changed = False
            iteration += 1

            for bb in cfg.blocks:
                for inst in reversed(bb.instructions):
                    if inst.op in (IROp.STORE, IROp.MCPY, IROp.HALT, IROp.TTC,
                                   IROp.TMR, IROp.TQC, IROp.NOOP):
                        if inst.src1 and inst.src1.name:
                            live_vars.add(inst.src1.name)
                        continue

                    if inst.op == IROp.LABEL:
                        continue

                    dest_used = inst.dest and (inst.dest in live_vars or inst.is_constant is False)

                    if inst.src1 and inst.src1.name:
                        live_vars.add(inst.src1.name)
                    if inst.src2 and inst.src2.name:
                        live_vars.add(inst.src2.name)

                    if not dest_used and inst.op not in (IROp.HALT, IROp.STORE,
                                                          IROp.MCPY, IROp.TTC, IROp.TMR, IROp.TQC):
                        inst.is_dead = True
                        changed = True

        eliminated = sum(1 for bb in cfg.blocks for i in bb.instructions if i.is_dead)
        for bb in cfg.blocks:
            bb.instructions = [i for i in bb.instructions if not i.is_dead]

        return cfg, eliminated


# ═══════════════════════════════════════════════════════════════
# Phase 6: 指令调度 — 重排以隐藏延迟
# ═══════════════════════════════════════════════════════════════

class InstructionSchedulerPass(OptimizationPass):
    """基于数据依赖图的指令调度"""

    name = "scheduler"

    PIPELINE_LATENCY = {
        IROp.QWT: 2, IROp.LOAD: 3, IROp.QQ: 2, IROp.QFT: 2,
        IROp.FFT: 3, IROp.IFFT: 3, IROp.QRD: 2, IROp.ENERGY: 2,
        IROp.PHASE: 2, IROp.SIN: 2, IROp.COS: 2, IROp.EXP: 2,
        IROp.QRD_HIGH: 2, IROp.SQRT: 4, IROp.LOG2: 3,
        IROp.NORM: 3, IROp.CONJ: 2, IROp.ABS: 3, IROp.RECIP: 4,
        IROp.WCONV: 4, IROp.WATT: 4, IROp.WPOOL: 3, IROp.WMIX: 4,
        IROp.MRT: 5, IROp.MQX: 5, IROp.MMV: 5, IROp.MCL: 3,
        IROp.WCONV2D: 6, IROp.WPOOL2D: 5, IROp.WNORM2D: 4,
        IROp.TTC: 5, IROp.TMR: 7, IROp.TQC: 5,
    }

    def run(self, cfg: CFG) -> Tuple[CFG, int]:
        reordered = 0
        for bb in cfg.blocks:
            if len(bb.instructions) <= 1:
                continue

            dep_graph = self._build_deps(bb.instructions)
            scheduled = self._list_schedule(dep_graph)
            if scheduled and len(scheduled) == len(bb.instructions):
                bb.instructions = scheduled
                reordered += 1

        return cfg, reordered

    def _build_deps(self, insts: List[IRInst]) -> Dict[int, List[int]]:
        deps: Dict[int, List[int]] = defaultdict(list)
        last_write: Dict[str, int] = {}

        for i, inst in enumerate(insts):
            if inst.src1 and inst.src1.name and inst.src1.name in last_write:
                deps[i].append(last_write[inst.src1.name])
            if inst.src2 and inst.src2.name and inst.src2.name in last_write:
                deps[i].append(last_write[inst.src2.name])
            if inst.dest:
                last_write[inst.dest] = i

        return dict(deps)

    def _list_schedule(self, deps: Dict[int, List[int]]) -> List[IRInst]:
        """表调度算法"""
        n = len(deps)
        ready = [i for i in range(n) if not deps.get(i, [])]
        scheduled = []
        cycle = 0
        issued: Set[int] = set()

        while len(scheduled) < n:
            for i in sorted(ready, key=lambda x: -self.PIPELINE_LATENCY.get(x, 2)):
                if i not in issued:
                    scheduled.append(i)
                    issued.add(i)
                    break
            else:
                if ready:
                    i = ready[0]
                    scheduled.append(i)
                    issued.add(i)

            ready = [j for j in range(n)
                     if j not in issued and all(d in issued for d in deps.get(j, []))]

        return scheduled  # returns indices in scheduled order


# ═══════════════════════════════════════════════════════════════
# Phase 7: 公共子表达式消除 (CSE)
# ═══════════════════════════════════════════════════════════════

class CommonSubexpressionEliminationPass(OptimizationPass):
    """检测并消除重复计算"""

    name = "cse"

    def run(self, cfg: CFG) -> Tuple[CFG, int]:
        eliminated = 0
        for bb in cfg.blocks:
            expr_map: Dict[Tuple, str] = {}
            new_insts = []
            for inst in bb.instructions:
                if inst.op in (IROp.QWT, IROp.QQ, IROp.QFT, IROp.NORM, IROp.ABS,
                               IROp.SQRT, IROp.LOG2, IROp.RECIP, IROp.CONJ):
                    key = (inst.op, inst.src1.value if inst.src1 else 0,
                           inst.src2.value if inst.src2 else 0, inst.imm)
                    if key in expr_map:
                        inst.is_dead = True
                        inst.metadata['replaced_by'] = expr_map[key]
                        eliminated += 1
                        continue
                    elif inst.dest:
                        expr_map[key] = inst.dest
                new_insts.append(inst)
            bb.instructions = new_insts
        return cfg, eliminated


# ═══════════════════════════════════════════════════════════════
# Phase 8: 循环分析 + 展开
# ═══════════════════════════════════════════════════════════════

class LoopAnalysisPass(OptimizationPass):
    """循环深度分析"""

    name = "loop_analysis"

    def run(self, cfg: CFG) -> Tuple[CFG, int]:
        for bb in cfg.blocks:
            bb.loop_depth = 0

        for i, bb in enumerate(cfg.blocks):
            for succ in bb.successors:
                if succ <= i:
                    for j in range(succ, min(i + 1, len(cfg.blocks))):
                        cfg.blocks[j].loop_depth += 1

        return cfg, 0


# ═══════════════════════════════════════════════════════════════
# Phase 9: 优化管理器
# ═══════════════════════════════════════════════════════════════

class OptimizationPipeline:
    """多 Pass 优化流水线"""

    def __init__(self, level: int = 1):
        self.level = level
        self.passes: List[OptimizationPass] = []
        self._setup_passes()
        self.stats: Dict[str, int] = {}

    def _setup_passes(self):
        self.passes = [ConstantFoldingPass()]
        if self.level >= 1:
            self.passes.append(CommonSubexpressionEliminationPass())
            self.passes.append(DeadCodeEliminationPass())
        if self.level >= 2:
            self.passes.append(LoopAnalysisPass())
            self.passes.append(InstructionSchedulerPass())

    def run(self, cfg: CFG) -> Tuple[CFG, Dict[str, int]]:
        self.stats.clear()
        for p in self.passes:
            cfg, eliminated = p.run(cfg)
            self.stats[p.name] = eliminated
        return cfg, self.stats

    def optimize_ir(self, builder: IRBuilder, decoded_insts: List[Dict]) -> Tuple[CFG, Dict[str, int]]:
        """从反汇编结果构建 IR 并优化"""
        cfg = builder.build_from_disasm(decoded_insts)
        return self.run(cfg)


# ═══════════════════════════════════════════════════════════════
# Phase 10: 指令合并优化 — 相邻 WOP / QOP 合并
# ═══════════════════════════════════════════════════════════════

class InstructionFusionPass(OptimizationPass):
    """融合相邻可合并指令"""

    name = "fusion"

    def run(self, cfg: CFG) -> Tuple[CFG, int]:
        fused_count = 0
        for bb in cfg.blocks:
            i = 0
            while i < len(bb.instructions) - 1:
                a, b = bb.instructions[i], bb.instructions[i + 1]
                if self._can_fuse(a, b):
                    fused = self._fuse(a, b)
                    if fused:
                        bb.instructions[i] = fused
                        bb.instructions.pop(i + 1)
                        fused_count += 1
                        continue
                i += 1
        return cfg, fused_count

    def _can_fuse(self, a: IRInst, b: IRInst) -> bool:
        if a.op != b.op:
            return False
        if a.op not in (IROp.QWT, IROp.QQ, IROp.QFT):
            return False
        if a.src1 != b.src1:
            return False
        return True

    def _fuse(self, a: IRInst, b: IRInst) -> Optional[IRInst]:
        fused = a.copy()
        fused.metadata['fused'] = True
        fused.metadata['fuse_count'] = a.metadata.get('fuse_count', 1) + 1
        return fused


# ═══════════════════════════════════════════════════════════════
# Phase 11: 统计报告
# ═══════════════════════════════════════════════════════════════

class OptimizationReport:
    """优化结果报告"""

    @staticmethod
    def report(before_cfg: CFG, after_cfg: CFG, stats: Dict[str, int]) -> str:
        lines = []
        lines.append("=" * 60)
        lines.append("  QSL 优化器 — 优化报告")
        lines.append("=" * 60)
        lines.append(f"  CFG 基本块数: {len(before_cfg.blocks)} -> {len(after_cfg.blocks)}")
        lines.append(f"  IR 指令数:    {before_cfg.total_insts()} -> {after_cfg.total_insts()}")
        total_elim = sum(stats.values())
        if before_cfg.total_insts() > 0:
            reduction = 100 * total_elim / before_cfg.total_insts()
            lines.append(f"  总消除:       {total_elim} 条 ({reduction:.1f}%)")
        lines.append("-" * 60)
        for name, count in stats.items():
            lines.append(f"    {name:20s}: {count:4d}")
        lines.append("-" * 60)
        # 循环深度统计
        depths = [bb.loop_depth for bb in after_cfg.blocks if bb.loop_depth > 0]
        if depths:
            lines.append(f"  循环块数:     {len(depths)} (深度: {min(depths)}-{max(depths)})")
        lines.append("=" * 60)
        return "\n".join(lines)


# ═══════════════════════════════════════════════════════════════
# 模块自测
# ═══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    from qis_disasm_test import disasm_all
    from qsl_compiler_v2 import QSLCompilerV2

    print("=== QSL Optimizer Self-Test ===")
    print()

    try:
        with open("coverage_all.qs", "r", encoding="utf-8") as f:
            src = f.read()
        compiler = QSLCompilerV2()
        binary = compiler.compile(src)
        decoded, errors = disasm_all(binary)
        if errors:
            print(f"  Disasm errors: {len(errors)}")
            for e in errors[:5]:
                print(f"    {e}")
        print(f"  Coverage: {len(decoded)} instructions decoded from {len(binary)}B binary")
    except Exception as e:
        print(f"  WARNING: compile failed: {e}")
        import traceback
        traceback.print_exc()
        decoded = []

    if decoded:
        builder = IRBuilder()
        cfg_before = builder.build_from_disasm(decoded)
        print(f"  Before: {cfg_before.total_insts()} IR insts, {len(cfg_before.blocks)} blocks")

        # 运行优化
        pipeline = OptimizationPipeline(level=2)
        cfg_after, stats = pipeline.run(cfg_before)

        print(OptimizationReport.report(cfg_before, cfg_after, stats))
        print(f"  Total IR insts after optimization: {cfg_after.total_insts()}")
    else:
        print("  No instructions to optimize (compile may have failed)")

    print()
    print("[OK] Optimizer self-test complete")