"""
run_e2e_v3.py — iverilog v3 E2E 仿真 (23 指令)
集成到 verify_all.py 的 v3 验证步骤
"""
from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))
import subprocess
import sys
from pathlib import Path

ROOT = _Path(__file__).resolve().parents[1]


def main():
    print("=" * 60)
    print("  iverilog E2E 仿真 v3 (23 指令 + 5 域耦合)")
    print("=" * 60)
    print()

    # 检查 iverilog 可用性
    try:
        r = subprocess.run(["iverilog", "-V"],
                           capture_output=True, text=True, timeout=10)
        if r.returncode != 0:
            print(f"  ✗ iverilog 不可用: {r.stderr}")
            return 1
        first_line = r.stdout.splitlines()[0] if r.stdout else "iverilog"
        print(f"  iverilog: {first_line}")
    except FileNotFoundError:
        print("  ✗ iverilog 未安装, 跳过 E2E 仿真")
        return 1
    except Exception as e:
        print(f"  ✗ iverilog 调用失败: {e}")
        return 1

    # 编译 testbench
    print("\n  [1/2] 编译 23 指令 E2E testbench...")
    r = subprocess.run(
        ["iverilog", "-o", "tb_pcu_v3_e2e.vvp", "-g2012", "-I.",
         "tb_pcu_v3_e2e_23inst.v",
         "qis_pcu_v3.v", "qtm_photonic.v", "qtm_thermal.v", "qtm_electromagnetic.v"],
        capture_output=True, text=True, timeout=60,
        cwd=str(ROOT),
    )
    if r.returncode != 0:
        print(f"  ✗ 编译失败: {r.stderr[-500:]}")
        return 1
    print("  ✓ 编译完成 (tb_pcu_v3_e2e.vvp)")

    # 运行仿真
    print("\n  [2/2] 运行 E2E 仿真...")
    log_path = ROOT / "sim_e2e_23inst.log"
    with open(log_path, "w", encoding="utf-8", errors="replace") as f:
        r = subprocess.run(
            ["vvp", "tb_pcu_v3_e2e.vvp"],
            stdout=f, stderr=subprocess.STDOUT, timeout=60,
            cwd=str(ROOT),
        )
    if r.returncode != 0:
        print(f"  ✗ 仿真失败")
        return 1

    # 检查结果
    with open(log_path, "r", encoding="utf-8", errors="replace") as f:
        log_text = f.read()
    if "23 指令 E2E 验证通过" in log_text:
        print("  ✓ 23 指令 E2E 验证通过")
        # 提取关键数据
        for line in log_text.splitlines():
            if any(k in line for k in ["编码指令数", "12 步 FSM 循环", "max_e_h_pairs",
                                         "max_temperature", "PCU_ID", "TASK_DOMAIN"]):
                print(f"    {line.strip()}")
    else:
        print("  ✗ 23 指令验证未通过")
        return 1

    print()
    print("=" * 60)
    print("  ✓ iverilog v3 E2E 仿真通过 (23/23)")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
