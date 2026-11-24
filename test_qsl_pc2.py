"""test_qsl_pc2.py - detailed PC debug"""
import sys
sys.path.insert(0, r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer')

from qsl_compiler_v2 import QSLCompilerV2, Lexer, Parser

src = open(r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer\test_branch.qs', encoding='utf-8').read()
lex = Lexer(src)
tokens = lex.tokenize()
parser = Parser(tokens)
prog = parser.parse_program()

c = QSLCompilerV2()
c.label_addrs = {}
c._current_pc = 0

# Pass 2a
for i, stmt in enumerate(prog.stmts):
    if isinstance(stmt, __import__('qsl_compiler_v2').ConstDecl):
        c.label_addrs[stmt.name] = c._current_pc
        continue
    nbytes = c._estimate_stmt_size(stmt)
    c._current_pc += nbytes

print(f"Label addrs (pass 2a): {c.label_addrs}")
print(f"Final PC (pass 2a): {c._current_pc}")

# Pass 2b: simulate _gen_call_with_target PC tracking
c._current_pc = 0
print("\nPass 2b simulation:")
for i, stmt in enumerate(prog.stmts):
    if isinstance(stmt, __import__('qsl_compiler_v2').ConstDecl):
        continue
    call = stmt.call
    if isinstance(call, __import__('qsl_compiler_v2').CallExpr):
        name = call.name
    elif isinstance(call, __import__('qsl_compiler_v2').IdentExpr):
        name = call.value
    else:
        continue

    start_pc = c._current_pc
    if name in ('jmp', 'beq', 'bne', 'jal'):
        # 4 bytes
        nargs_idx = {'jmp': 0, 'beq': 2, 'bne': 2, 'jal': 1}[name]
        arg = call.args[nargs_idx] if nargs_idx < len(call.args) else None
        label_name = arg.value if hasattr(arg, 'value') else '?'
        label_pc = c.label_addrs.get(label_name, 0)
        cur_after = c._current_pc + 4
        offset = (label_pc - cur_after) // 4
        print(f"  [{i:2d}] {name}: PC=0x{start_pc:04x}, cur_after=0x{cur_after:04x}, label={label_name}=0x{label_pc:04x}, offset={offset}")
        c._current_pc += 4
    else:
        nbytes = 1 if name in ('halt', 'nop', 'noop', 'sys', 'sync', 'nuke', 'dump') else 4
        print(f"  [{i:2d}] {name}: PC=0x{start_pc:04x}, +{nbytes}")
        c._current_pc += nbytes

print(f"\nFinal PC (pass 2b): {c._current_pc}")
