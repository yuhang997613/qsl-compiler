"""test_qsl_pc.py - debug QSL PC tracking"""
import sys
sys.path.insert(0, r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer')

from qsl_compiler_v2 import QSLCompilerV2, Lexer, Parser, FuncCallStmt, ConstDecl
import qsl_compiler_v2 as qm

src = open(r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer\test_branch.qs', encoding='utf-8').read()
lex = Lexer(src)
tokens = lex.tokenize()
parser = Parser(tokens)
prog = parser.parse_program()

# 手工模拟 _pass2_codegen pass 2a
c = QSLCompilerV2()
c.label_addrs = {}
c._current_pc = 0
print("Pass 2a:")
for i, stmt in enumerate(prog.stmts):
    if isinstance(stmt, ConstDecl):
        c.label_addrs[stmt.name] = c._current_pc
        print(f"  [{i:2d}] LABEL {stmt.name} @ PC=0x{c._current_pc:04x} ({c._current_pc})")
        continue
    nbytes = c._estimate_stmt_size(stmt)
    print(f"  [{i:2d}] stmt type={type(stmt).__name__} size={nbytes} -> PC was {c._current_pc}, will be {c._current_pc + nbytes}")
    c._current_pc += nbytes

print(f"\nFinal PC after pass 2a: {c._current_pc}")
print(f"Label addrs: {c.label_addrs}")
