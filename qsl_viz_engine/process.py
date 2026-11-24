from __future__ import annotations
from pathlib import Path
import re
from qsl_viz_engine.util import run, decode_ops, run_truecore_qis2, run_truecore_circ, render


def qsl_ops(qsl_text):
    """QSL 源码 -> viz ops (函数调用名面, 不含控制流关键字)."""
    skip = {"let", "if", "else", "return", "main", "fn", "loop", "while", "for"}
    names = []
    for m in re.finditer(r"([A-Za-z_][A-Za-z0-9_]*)\s*\(", qsl_text):
        nm = m.group(1)
        if nm not in skip:
            names.append(nm)
    ops = []
    seen = set()
    for nm in names:
        if nm in seen:
            continue
        seen.add(nm)
        up = nm.upper()
        kind = "sys" if up == "BARRIER" else "wave"
        ops.append((up, 0, -1, 0, kind))
    return ops
from qsl_viz_engine.util import WSHADER, QSLCEXE, OUT

def handle_builtin(name, oid):
    from circuits import kuramoto_wave_circuit, core18_circuit
    circ = {"wave": kuramoto_wave_circuit(seed=7), "core18": core18_circuit()}.get(name)
    if circ is None:
        raise SystemExit("unknown builtin: " + name)
    ops = [("BARRIER", 0, -1, 0, "sys") if o.name == "BARRIER"
           else (o.name, 0, -1, o.imm, "wave") for o in circ.ops]
    res = run_truecore_circ(circ)
    results = ["rtl_cycles=%d" % res.get("cycles", 0), "rtl_halted=%d" % res.get("halted", 0)]
    title = "builtin " + name + " (" + str(len(ops)) + " ops)"
    return title, results, ops, "builtin:" + name

def handle_qis2(qis2, oid):
    ops, n_inst = decode_ops(qis2)
    res = run_truecore_qis2(qis2)
    results = ["rtl_cycles=%d" % res.get("cycles", 0), "rtl_halted=%d" % res.get("halted", 0),
               "insts=%d" % n_inst]
    return ops, results

def process_source(source, stage, entry, oid):
    report = {"source": source, "backend": None}
    tmp = OUT / "_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    if source.startswith("builtin:"):
        title, results, ops, backend = handle_builtin(source.split(":", 1)[1], oid)
        report["backend"] = backend
    elif source.endswith(".hlsl") or source.endswith(".fx"):
        qsl_p = tmp / (oid + ".qs")
        qis2 = tmp / (oid + ".qis2")
        rc, out = run([str(WSHADER), source, "--stage", stage, "--entry", entry,
                       "--qsl", str(qsl_p), "--qis", str(qis2)], timeout=120)
        title = "HLSL " + stage + " " + entry
        if rc == 0 and qis2.exists() and qis2.stat().st_size > 0:
            okline = next((ln for ln in reversed(out.splitlines())
                           if "WSHADER-OK" in ln),
                          (out.strip().splitlines()[-1] if out.strip() else ""))
            report["backend"] = "weave-shader " + okline.strip()
            ops, results = handle_qis2(qis2, oid)
        else:
            # QSL->QIS 失败: 透出 weave-shader 打印的内部 qslc 诊断 (不再静默吞掉)
            lines = (out or "").splitlines()
            idx = next((i for i, ln in enumerate(lines) if "QSL->QIS compile failed" in ln), None)
            if idx is not None:
                detail = " ".join(ln.strip() for ln in lines[idx:idx + 6])
            else:
                detail = " ".join(ln.strip() for ln in lines[-3:])
            report["qsl_error"] = (detail or "rc=%d qis missing" % rc)[:400]
            # 回退 QSL-only 生成并可视化 QSL 操作面 (原因记录在 qsl_error)
            rc2, out2 = run([str(WSHADER), source, "--stage", stage, "--entry", entry,
                             "--qsl-only", "--qsl", str(qsl_p)], timeout=120)
            if rc2 != 0 or not qsl_p.exists():
                raise RuntimeError("weave-shader failed both paths: " + (out + out2)[-500:])
            report["backend"] = "weave-shader(qsl-only) " + out2.strip().splitlines()[-1]
            ops = qsl_ops(qsl_p.read_text(encoding="utf-8"))
            results = ["rtl=n-a (qsl-only hlsl path)"]
    elif source.endswith(".qs"):
        if not QSLCEXE.exists():
            raise RuntimeError("qslc missing; rebuild it first")
        qis2 = tmp / (oid + ".qis2")
        rc, out = run([str(QSLCEXE), "compile", source, "-o", str(qis2)], timeout=60)
        if rc != 0:
            raise RuntimeError("qslc failed: " + out[-300:])
        report["backend"] = "qslc"
        title = "QSL " + Path(source).name
        ops, results = handle_qis2(qis2, oid)
    elif source.endswith(".qis2"):
        title = "QIS2 " + Path(source).name
        report["backend"] = "qis2 loader"
        ops, results = handle_qis2(Path(source), oid)
    else:
        raise SystemExit("unsupported source: " + source)
    report["artifacts"] = render(oid, title, results, ops)
    report["status"] = "OK"
    return report