from __future__ import annotations
import subprocess, sys, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENG = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "qis_virt_lab"))

RENDERER = ROOT / "target" / "debug" / "qcviz-render.exe"
WSHADER = ROOT / "target" / "debug" / "wshader.exe"
QSLCEXE = ROOT / "target" / "release" / "qslc.exe"
OUT = ENG / "out"
NL = chr(10)

def tag(s):
    return chr(60) + s + chr(62)

def run(cmd, timeout=90):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout, cwd=str(ROOT))
    return r.returncode, (r.stdout or "") + (r.stderr or "")

def decode_ops(qis2):
    from weave_summer_os.qsl.qis_loader import QISLoader
    prog = QISLoader.decode(str(qis2))
    wave_set = ("Qq","Qft","Qwt","Qent","Wconv","Watt","Wpool","Wnorm","Msp","Mrt",
                "Mac","Mma","Ttc","Ttm","Ttq","Barrier","Nop","Hlt")
    ops = []
    for ins in prog.instructions:
        name = str(ins).split()[0]
        if name == "Barrier":
            ops.append(("BARRIER", 0, -1, 0, "sys"))
        elif name.upper() in ("HLT", "NOP"):
            # NOP rows are graphics-dialect placeholders (qslc golden-corpus
            # contract) and HLT is the terminator: nothing to visualize.
            continue
        else:
            kind = "wave" if name in wave_set else "hybrid"
            ops.append((name.upper(), 0, -1, 0, kind))
    return ops, len(prog.instructions)

def run_truecore_qis2(qis2):
    from encodelab import load_qis2_words
    from truecore import TrueCore
    words = load_qis2_words(str(qis2))
    return TrueCore(engine="qis_top").run_words(words)

def run_truecore_circ(circ):
    from truecore import TrueCore
    return TrueCore(engine="qis_top").run_words(circ.to_chain("c").words())

def spec_text(title, results, ops):
    lines = ["title " + title, "qubits 2"]
    lines += ["result " + r for r in results]
    for (n, q, ctl, imm, k) in ops:
        lines.append("op %s %d 0 %d %d %s" % (n, q, ctl, imm, k))
    return NL.join(lines) + NL

def render(oid, title, results, ops):
    d = OUT / oid
    d.mkdir(parents=True, exist_ok=True)
    spec = d / "circuit.spec.txt"
    spec.write_text(spec_text(title, results, ops), encoding="utf-8")
    svg = d / "circuit.svg"
    rc, out = run([str(RENDERER), str(spec), str(svg)], timeout=60)
    if rc != 0 or not svg.exists():
        raise RuntimeError("render failed: " + out[-300:])
    h = [tag("html"), tag("body"), tag("h3") + title + tag("/h3"),
         svg.read_text(encoding="utf-8"),
         tag("p") + "qsl_viz_engine | qcviz-rs svg" + tag("/p"), tag("/body"), tag("/html")]
    (d / "viewer.html").write_text(NL.join(h), encoding="utf-8")
    return {"id": oid, "title": title, "ops": len(ops), "results": results, "svg": str(svg)}