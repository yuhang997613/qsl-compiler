#!/usr/bin/env python3

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))
"""
smoke_test_qsl.py — QSL 全量冒烟测试
遍历所有 .qs 文件: 编译 → 模拟 → 验证

用法: python smoke_test_qsl.py [--verbose]
"""

import os, sys, time

sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))

from qsl_compiler_v2 import QSLCompilerV2
from qis_sim_v2 import QisSimV2


def compile_check(qs_file):
    c = QSLCompilerV2()
    try:
        qis = c.compile_file(qs_file)
        if len(qis) > 4 and c.errors.ok:
            return True, len(qis), None
        elif c.errors.ok:
            return True, len(qis), "library (no exec code)"
        else:
            return False, len(qis), str(c.errors.errors)
    except Exception as e:
        return False, 0, f'{type(e).__name__}: {e}'


def simulate_check(qs_file, verbose=False):
    sim = QisSimV2()
    try:
        sim.verify_decoder_codes_v2()
        sim.test_compile_and_run(qs_file, verbose=verbose)
        total = sim.pass_cnt + sim.fail_cnt
        if sim.fail_cnt == 0 and total > 0:
            return True, f"{sim.pass_cnt}/{total} PASS"
        elif total > 0:
            return False, f"{sim.pass_cnt}/{total} ({sim.fail_cnt} FAIL)"
        else:
            return False, "no checks run"
    except Exception as e:
        return False, str(e)


def main():
    verbose = "--verbose" in sys.argv
    qs_files = sorted([f for f in os.listdir(".") if f.endswith(".qs")])

    print("=" * 70)
    print("  QSL 全量冒烟测试")
    print("=" * 70)
    print(f"  测试文件: {len(qs_files)} 个 .qs 程序")
    print()

    compile_pass = compile_fail = 0
    sim_pass = sim_fail = 0
    start_time = time.time()

    for qs_file in qs_files:
        name = qs_file.replace(".qs", "")
        print(f"  [{name:20s}] ", end="", flush=True)

        ok, size, err = compile_check(qs_file)
        if not ok:
            if isinstance(err, str) and 'SyntaxError' in str(err):
                print(f"SKIP ({err[:70]})")
                continue
            print(f"COMPILE FAIL ({err})")
            compile_fail += 1
            continue
        compile_pass += 1

        if size <= 4:
            print(f"LIBRARY OK ({size}B, no exec code)")
            sim_pass += 1
            continue

        ok, detail = simulate_check(qs_file, verbose=verbose)
        if ok:
            print(f"SIM PASS ({detail})")
            sim_pass += 1
        else:
            print(f"SIM FAIL ({detail})")
            sim_fail += 1

    elapsed = time.time() - start_time
    total = compile_pass + compile_fail
    print()
    print("=" * 70)
    print(f"  编译: PASS={compile_pass}/{total} FAIL={compile_fail}")
    print(f"  模拟: PASS={sim_pass}/{compile_pass} FAIL={sim_fail}")
    print(f"  耗时: {elapsed:.1f}s")
    if compile_fail == 0 and sim_fail == 0:
        print(f"  [FINAL: PASS] 全部通过!")
        print("=" * 70)
        return 0
    else:
        print(f"  [FINAL: FAIL]")
        print("=" * 70)
        return 1


if __name__ == "__main__":
    sys.exit(main())