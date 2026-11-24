"""test_qsl_parser.py - debug QSL parser"""
import sys, time
sys.path.insert(0, r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer')

from qsl_compiler_v2 import Lexer, Parser

src = open(r'c:\Users\lenovo\WorkBuddy\Claw\brain\WeaveSummer\test_branch.qs', encoding='utf-8').read()
lex = Lexer(src)
tokens = lex.tokenize()

parser = Parser(tokens)
prog = parser.parse_program()
print(f"Stmts: {len(prog.stmts)}")
for i, s in enumerate(prog.stmts):
    print(f"  [{i}] {type(s).__name__}: ", end='')
    if isinstance(s, FuncCallStmt := __import__('qsl_compiler_v2').FuncCallStmt):
        c = s.call
        if hasattr(c, 'name'):
            print(f"call={c.name}, args={[a.value if hasattr(a, 'value') else a for a in c.args]}")
        else:
            print(f"call={c}")
    elif isinstance(s, __import__('qsl_compiler_v2').ConstDecl):
        print(f"name={s.name}")
    else:
        print(s)
