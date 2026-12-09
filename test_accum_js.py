"""백테스트 사이트의 하루 예산별 계산(viz/accum.js)이 backtest.py와 같은지 검증.
Microsoft Edge 헤드리스로 JS를 실행한다.  실행: python test_accum_js.py
비교: 하루 예산 여러 개(원금 없음·있음)에서 모든 에피소드 × 20·40분할 × 다섯 비율의 결과와 비율별 요약, 적립 경로.
Python 쪽은 backtest.py 의 run_accum · run_fixed 와 main() 의 요약 계산을 그대로 쓴다.
"""
import html
import json
import re
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

import backtest as bt

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
HERE = Path(__file__).resolve().parent
# (하루 예산, 원금). 원금이 있으면 504일 보유 비교를 원금까지만 매수
BUDGETS = [(10, None), (20, None), (30, None), (50, None), (70, None), (100, None), (250, None), (1000, None), (12340, None),
           (50, 13860), (60, 13860), (100, 13860), (150, 13860), (100, 5000), (1000, 7777)]


def py_result(viz, bars, daily, cap=None):
    bt.DAILY_USD = float(daily)
    rows, paths = [], {}
    for e in viz["episodes"]:
        pos = {d: i for i, d in enumerate(e["dates"])}
        for n, ex_n in e["exits"].items():
            exits = {}
            for t in bt.TICKERS:
                x = ex_n[t]
                price = next((b.close for b in bars[t] if b.date == x["exit"]), None) if x["exit"] else None
                exits[t] = {"exit_date": x["exit"], "exit_price": price}
            for w, lab in bt.RATIOS:
                r = bt.run_accum(bars, e["start"], w, exits)
                paths[(e["start"], n, lab)] = [[pos[d], round(v, 2), round(dp, 2)] for d, v, dp in r["path"]]
                fx = bt.run_fixed(bars, e["start"], w, cap=cap)
                row = {"episode": e["start"], "kind": e["kind"], "n": int(n), "ratio": lab,
                       "deposited": round(r["deposited"], 2), "final": round(r["final"], 2),
                       "ret": None if r["ret"] is None else round(r["ret"], 6), "all_sold": r["all_sold"],
                       "profit": round(r["final"] - r["deposited"], 2),
                       "fixed504_deposited": round(fx["deposited"], 2), "fixed504_profit": round(fx["final"] - fx["deposited"], 2),
                       "fixed504_ret": round(fx["final"] / fx["deposited"] - 1, 6), "fixed504_full": fx["full"]}
                for t in bt.TICKERS:
                    p = r["per"].get(t)
                    row[f"{t}_sell_date"] = (p["sell_date"] or "보유 중") if p else ""
                    row[f"{t}_days"] = p["days"] if p else ""
                    row[f"{t}_buy_days"] = p["buy_days"] if p else ""
                    row[f"{t}_low_ret"] = round(p["low_ret"], 6) if p else ""
                rows.append(row)
    summ = []
    for n in bt.SPLITS_N:
        for _, lab in bt.RATIOS:
            m = [r for r in rows if r["n"] == n and r["ratio"] == lab and r["kind"] == "주요"]
            done = [r for r in m if r["all_sold"]]
            rets = [r["ret"] for r in done]
            days = [max(int(r[f"{t}_days"]) for t in bt.TICKERS if r[f"{t}_days"] != "") for r in done]
            lows = [min(float(r[f"{t}_low_ret"]) for t in bt.TICKERS if r[f"{t}_low_ret"] != "") for r in m]
            fdone = [r for r in m if r["fixed504_full"]]
            med = lambda a: statistics.median(a) if a else None  # noqa: E731
            summ.append({"n": n, "ratio": lab, "completed": len(done), "median_deposited": med([r["deposited"] for r in done]),
                         "median_profit": med([r["profit"] for r in done]), "fixed504_n": len(fdone),
                         "fixed504_median_ret": med([r["fixed504_ret"] for r in fdone]),
                         "fixed504_median_profit": med([r["fixed504_profit"] for r in fdone]),
                         "profit": sum(1 for x in rets if x > 0), "median_ret": med(rets),
                         "min_ret": min(rets) if rets else None, "max_ret": max(rets) if rets else None,
                         "median_days": med(days), "max_days": max(days) if days else None,
                         "worst_low": min(lows) if lows else None})
    bt.DAILY_USD = 55.0
    return rows, summ, paths


def same(a, b):
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return abs(a - b) <= 0.011 + 1e-6 * abs(a)
    return a == b


def main():
    viz = json.loads((HERE / "viz" / "viz.json").read_text(encoding="utf-8"))
    bars = {t: [b for b in bt.pdata.load(t, refresh=False) if b.date <= viz["last_dates"][t]] for t in bt.TICKERS}
    csv = {t: (bt.pdata.DATA_DIR / f"{t}.csv").read_text(encoding="utf-8") for t in bt.TICKERS}
    js_src = (HERE / "viz" / "rules.js").read_text(encoding="utf-8") + "\n" + (HERE / "viz" / "engine.js").read_text(encoding="utf-8") + "\n" + (HERE / "viz" / "accum.js").read_text(encoding="utf-8")
    page = f"""<!doctype html><meta charset="utf-8"><pre id="out">pending</pre>
<script>{js_src}</script>
<script>
const CSV = {json.dumps(csv)}, VIZ = {json.dumps(viz, ensure_ascii=False)}, BUDGETS = {json.dumps(BUDGETS)};
const B = {{}}; for (const t in CSV) B[t] = MubaeEngine.parseCSV(CSV[t]).filter((b) => b.date <= VIZ.last_dates[t]);
try {{
  const t0 = performance.now();
  const res = BUDGETS.map(([b, c]) => CrashAccum.compute(VIZ, B, b, c));
  document.getElementById('out').textContent = JSON.stringify({{ ms: (performance.now() - t0) / BUDGETS.length, res }});
}} catch (e) {{ document.getElementById('out').textContent = 'ERROR ' + e.stack; }}
</script>"""
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "t.html"
        p.write_text(page, encoding="utf-8")
        out = subprocess.run([EDGE, "--headless", "--disable-gpu", f"--user-data-dir={td}\\prof", "--dump-dom", p.as_uri()],
                             capture_output=True, text=True, encoding="utf-8", timeout=600).stdout
    m = re.search(r'<pre id="out">(.*?)</pre>', out, re.S)
    txt = html.unescape(m.group(1)) if m else out[:500]
    if not txt.startswith("{"):
        print("JS 실행 실패:", txt[:2000])
        raise SystemExit(1)
    js = json.loads(txt)
    fails = checks = 0
    for b, jr in zip(BUDGETS, js["res"]):
        rows, summ, paths = py_result(viz, bars, *b)
        for a, c in zip(rows, jr["rows"]):
            for k, v in a.items():
                checks += 1
                if not same(v, c.get(k)):
                    fails += 1
                    if fails <= 20:
                        print("FAIL row", b, a["episode"], a["n"], a["ratio"], k, v, c.get(k))
        for a, c in zip(summ, jr["summary"]):
            for k, v in a.items():
                checks += 1
                if not (v is None and c.get(k) is None) and not same(v, c.get(k)):
                    fails += 1
                    if fails <= 20:
                        print("FAIL summary", b, a["n"], a["ratio"], k, v, c.get(k))
        for (s, n, lab), pp in paths.items():
            checks += 1
            jp = jr["paths"][s][n][lab]
            if len(pp) != len(jp) or any(x[0] != y[0] or not same(x[1], y[1]) or not same(x[2], y[2]) for x, y in zip(pp, jp)):
                fails += 1
                if fails <= 20:
                    print("FAIL path", b, s, n, lab)
        if len(rows) != len(jr["rows"]):
            fails += 1
            print("FAIL 행 수", b, len(rows), len(jr["rows"]))
    print(f"예산 {len(BUDGETS)}개 · 비교 {checks}건:", "모두 일치" if not fails else f"{fails}건 불일치",
          f"· 브라우저 계산 {js['ms']:.0f}ms/예산")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
