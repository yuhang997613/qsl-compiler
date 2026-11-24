from __future__ import annotations
import json, sys
from pathlib import Path
from qsl_viz_engine.util import OUT, ENG, ROOT
from qsl_viz_engine.process import process_source

def demo():
    reports = []
    cases = [
        (str(ENG / "samples" / "vs.hlsl"), "vertex", "VSMain", "shader_vs"),
        (str(ROOT / "os_kernel_b.qs"), "-", "-", "qs_os_kernel"),
        (str(ROOT / "os_kernel_b.qis2"), "-", "-", "qis_os_kernel"),
        ("builtin:wave", "-", "-", "builtin_wave"),
    ]
    for src, st, en, oid in cases:
        try:
            rep = process_source(src, st, en, oid)
            print("[engine]", oid, "->", rep["backend"][:60])
            reports.append(rep)
        except Exception as e:
            print("[engine]", oid, "FAILED:", e)
            reports.append({"id": oid, "status": "FAILED", "error": str(e)})
    return reports

def single(args):
    src = None
    stage = "vertex"
    oid = "src"
    i = 0
    while i < len(args):
        if args[i] == "--source" and i + 1 < len(args):
            src = args[i + 1]
            i += 2
        elif args[i] == "--stage" and i + 1 < len(args):
            stage = args[i + 1]
            i += 2
        elif args[i] == "--id" and i + 1 < len(args):
            oid = args[i + 1]
            i += 2
        else:
            i += 1
    if src is None:
        print("usage: engine.py --demo | --source SRC [--stage s] [--id n]")
        sys.exit(1)
    return [process_source(src, stage, "main", oid)]

def main():
    args = sys.argv[1:]
    OUT.mkdir(parents=True, exist_ok=True)
    reports = demo() if "--demo" in args else single(args)
    (OUT / "engine_report.json").write_text(
        json.dumps(reports, ensure_ascii=False, indent=2), encoding="utf-8")
    ok = sum(1 for r in reports if r.get("status") == "OK")
    print("ENGINE runs=%d ok=%d" % (len(reports), ok))
    print("report:", OUT / "engine_report.json")
    print("QCVIZ-ENGINE-OK" if ok == len(reports) and ok > 0 else "QCVIZ-ENGINE-FAIL")
    sys.exit(0 if ok == len(reports) else 1)

if __name__ == "__main__":
    main()