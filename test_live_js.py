"""기록 사이트의 매도일 판정(viz/crash-sim.js + viz/engine.js)이 backtest.py와 같은지 검증.
Microsoft Edge 헤드리스로 JS를 실행한다.  실행: python test_live_js.py
비교: 모든 에피소드(기준 10·15) × 20·40분할 × TQQQ·SOXL, 그리고 2026-11-20 시작.
"""
import html
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import backtest as bt

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
HERE = Path(__file__).resolve().parent


def main():
    bars = {t: bt.pdata.load(t, refresh=False) for t in bt.TICKERS}
    fg = bt.load_fg(False)
    first = max(b[0].date for b in bars.values())
    starts = set()
    for th in (10, 15):
        bt.FG_THRESHOLD = th
        starts |= {e["start"] for e in bt.find_episodes(fg) if e["start"] >= first}
    bt.FG_THRESHOLD = 10
    starts.add("2026-11-20")
    cases = [(s, n, t, m) for m in ("peak", "consensus") for s in sorted(starts) for n in bt.SPLITS_N for t in bt.TICKERS]

    py = []
    for s, n, t, m in cases:
        pk, _ = bt.peak_before(bars[t], s)
        ex = (bt.mubae_exit if m == "peak" else bt.consensus_exit)(bars[t], t, n, pk, s)
        d = {"peak": pk, "exit": ex["exit_date"], "price": round(ex["exit_price"], 4) if ex["exit_price"] else None,
             "cstart": ex["cycle_start"], "early": ex["early_cycles"]}
        if m == "consensus":
            d["agree"] = round(ex["agree"], 4)
        py.append(d)

    csv = {t: (bt.pdata.DATA_DIR / f"{t}.csv").read_text(encoding="utf-8") for t in bt.TICKERS}
    js_src = (HERE / "viz" / "engine.js").read_text(encoding="utf-8") + "\n" + (HERE / "viz" / "crash-sim.js").read_text(encoding="utf-8")
    page = f"""<!doctype html><meta charset="utf-8"><pre id="out">pending</pre>
<script>{js_src}</script>
<script>
const CSV = {json.dumps(csv)};
const CASES = {json.dumps(cases)};
const B = {{}}; for (const t in CSV) B[t] = MubaeEngine.parseCSV(CSV[t]);
try {{
  const res = CASES.map(([s, n, t, m]) => {{ const r = CrashSim.tickerState(B[t], t, n, s, m);
    const o = {{ peak: r.peakDate, exit: r.exitDate, price: r.exitPrice == null ? null : Math.round(r.exitPrice * 1e4) / 1e4,
      cstart: r.cycleStart, early: r.earlyCycles ?? null }};
    if (m === "consensus") o.agree = Math.round(r.agree * 1e4) / 1e4;
    return o; }});
  document.getElementById('out').textContent = JSON.stringify(res);
}} catch (e) {{ document.getElementById('out').textContent = 'ERROR ' + e.stack; }}
</script>"""
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "t.html"
        p.write_text(page, encoding="utf-8")
        out = subprocess.run([EDGE, "--headless", "--disable-gpu", f"--user-data-dir={td}\\prof", "--dump-dom", p.as_uri()],
                             capture_output=True, text=True, encoding="utf-8", timeout=900).stdout
    m = re.search(r'<pre id="out">(.*?)</pre>', out, re.S)
    txt = html.unescape(m.group(1)) if m else out[:500]
    if not txt.startswith("["):
        print("JS 실행 실패:", txt[:2000])
        raise SystemExit(1)
    js = json.loads(txt)
    fails = 0
    for c, a, b in zip(cases, py, js):
        if a["exit"] is None:
            # 진행 중인 사이클: Python은 직전 사이클 종료일, JS는 실제 첫 매수일을 시작일로 적는다(정의 차이)
            a, b = {k: v for k, v in a.items() if k != "cstart"}, {k: v for k, v in b.items() if k != "cstart"}
        diff = {k: (a[k], b[k]) for k in a if a[k] != b[k] and not (isinstance(a[k], float) and b[k] is not None and abs(a[k] - b[k]) < 1e-3)}
        if diff:
            fails += 1
            print("FAIL", c, diff)
    print(f"{len(cases)}건 중", "모두 일치" if not fails else f"{fails}건 불일치")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
