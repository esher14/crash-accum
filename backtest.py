"""
TQQQ·SOXL 폭락장 적립 백테스트 (무매 사이클 종료 시 매도)

시작: CNN 공포탐욕지수 10 미만 첫날. 직전 10 미만 날에서 45일(달력)을 넘겨 다시 10 미만이면 새 에피소드.
매수: 하루 55달러 x 252거래일. 종목별 현금에 예산을 비율대로 더하고, 그날 종가로 정수 주를 산다(남은 현금 이월).
매도(다수 출발점, 2026-11-26부터): 폭락 전 전고점(에피소드 시작일 직전 252거래일 최고 종가일) 이전 500거래일 안의
      여러 날(2거래일 간격, 약 250개)에 같은 종목 무매를 시작한 사람들을 모두 돌려,
      에피소드 시작일 이후 그중 절반 넘게 사이클이 끝난 첫날 종가에 그 종목 적립분을 전량 매도한다.
      (--peak-exit: 이전 규칙. 전고점일에 무매를 시작했다고 보고 시작일 이후 처음 끝나는 사이클 종료일에 매도,
       매도가는 그날 무매가 지정가로만 끝났으면 지정가, 아니면 종가.)
      매도 뒤에는 그 종목 적립을 멈추고 남은 예산은 쓰지 않는다(투입금에서 빠짐).
무매: 저장소 엔진의 복사본(engine_copy/). 20분할·40분할, 목표수익률은 종목 기본값(TQQQ 15%, SOXL 20%).
수수료·세금·배당·환율 제외. 모든 금액은 USD.

실행: python backtest.py            (가격은 data/ 캐시 사용, 없으면 받음)
      python backtest.py --refresh  (가격·공포탐욕지수 새로 받기)
"""
from __future__ import annotations

import csv
import html
import io
import json
import math
import re
import statistics
import sys
import urllib.request
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from engine_copy import data as pdata  # noqa: E402
from engine_copy.engine import Config, run  # noqa: E402

DAILY_USD = 55.0
BUY_DAYS = 252
FG_THRESHOLD = 10
EPISODE_GAP_DAYS = 45
PEAK_LOOKBACK = 252             # 전고점을 찾는 기간(에피소드 시작일 직전 거래일 수)
SPLITS_N = [20, 40]
RATIOS = [(1.0, "10:0"), (0.7, "7:3"), (0.6, "6:4"), (0.5, "5:5"), (0.0, "0:10")]
TICKERS = ["TQQQ", "SOXL"]
MUBAE_PRINCIPAL = 20000.0       # 무매 원금(사이클 종료일 판정용, 수량 반올림 영향만 있음)
FG_URL = "https://raw.githubusercontent.com/whit3rabbit/fear-greed-data/main/fear-greed.csv"
FG_CACHE = HERE / "data" / "fear-greed.csv"
OUT = HERE / "output"

# 이전 세션 분류(경계/주요)와 이름. 계산에는 쓰지 않음.
BORDER_MIN_FG, BORDER_MAX_DAYS = 9, 3
EPISODE_NAMES = {
    "2011-03-17": "동일본 대지진", "2011-06-03": "유럽 재정위기·미 부채한도", "2015-06-29": "그리스 디폴트 우려",
    "2016-01-20": "중국 증시·유가 급락", "2018-02-08": "변동성 쇼크", "2018-10-10": "금리 인상·무역전쟁",
    "2020-03-05": "코로나19", "2021-07-19": "델타 변이", "2021-09-30": "헝다·부채한도",
    "2022-05-09": "인플레이션·긴축", "2025-04-04": "상호관세",
}


# ----------------------------------------------------------------------------- 데이터
def load_fg(refresh: bool):
    if refresh or not FG_CACHE.exists():
        req = urllib.request.Request(FG_URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            text = r.read().decode("utf-8")
        FG_CACHE.parent.mkdir(exist_ok=True)
        FG_CACHE.write_text(text, encoding="utf-8")
    rows = {}
    for x in csv.DictReader(io.StringIO(FG_CACHE.read_text(encoding="utf-8"))):
        x = {k.strip(): v for k, v in x.items()}
        try:
            rows[x["Date"].strip()[:10]] = float(x["Fear Greed"])
        except (ValueError, KeyError, TypeError):
            pass
    return sorted(rows.items())


def find_episodes(fg):
    eps, prev = [], None
    for d, v in fg:
        if v >= FG_THRESHOLD:
            continue
        dd = date.fromisoformat(d)
        if prev is None or (dd - prev).days > EPISODE_GAP_DAYS:
            eps.append({"start": d, "min_fg": v, "days_below": 0})
        e = eps[-1]
        e["min_fg"] = min(e["min_fg"], v)
        e["days_below"] += 1
        prev = dd
    for e in eps:
        e["kind"] = "경계" if round(e["min_fg"]) >= BORDER_MIN_FG and e["days_below"] <= BORDER_MAX_DAYS else "주요"
        e["name"] = EPISODE_NAMES.get(e["start"], "")
    return eps


# ----------------------------------------------------------------------------- 무매 기준 매도일
def peak_before(bars, start):
    """에피소드 시작일 직전 PEAK_LOOKBACK 거래일 중 종가 최고일. 분할 전후를 비교하려고 분할 복원 가격으로 본다."""
    i0 = next(i for i, b in enumerate(bars) if b.date >= start)
    lo = max(0, i0 - PEAK_LOOKBACK)
    # 이후 분할을 반영한 '비교용' 종가(같은 기준)
    factor, adj = 1.0, {}
    for i in range(i0, lo - 1, -1):
        adj[i] = bars[i].close / factor
        if bars[i].split != 1.0:
            factor *= bars[i].split
    best = max(range(lo, i0), key=lambda i: adj[i]) if i0 > lo else i0
    return bars[best].date, i0 - lo


def mubae_exit(bars, ticker, n, peak_date, ep_start):
    """전고점일에 무매를 시작해 계속 돌렸을 때, ep_start 이후(당일 포함) 처음 끝나는 사이클의 종료일과 매도가."""
    res = run(Config(ticker=ticker, n=n, principal=MUBAE_PRINCIPAL, start=peak_date), bars, keep_daily=True)
    by_date = {d["date"]: d for d in res.daily}
    first_start = res.cycles[0]["start"] if res.cycles else (res.daily[0]["date"] if res.daily else None)
    early = [c for c in res.cycles if c["end"] < ep_start]
    for c in res.cycles:
        if c["end"] >= ep_start:
            d = by_date[c["end"]]
            ev = d["events"]
            m = re.search(r"지정가매도 \d+@([\d.]+)", ev)
            price = float(m.group(1)) if m and "MOC매도" not in ev and "LOC매도" not in ev else d["close"]
            return {"exit_date": c["end"], "exit_price": price, "exit_how": "지정가" if price != d["close"] else "종가",
                    "cycle_start": c["start"], "cycle_ret_pct": c["ret_pct"], "cycle_maxT": c["max_T"],
                    "early_cycles": len(early), "mubae_first": first_start}
    return {"exit_date": None, "exit_price": None, "exit_how": "", "cycle_start": res.cycles[-1]["end"] if res.cycles else first_start,
            "cycle_ret_pct": None, "cycle_maxT": None, "early_cycles": len(early), "mubae_first": first_start}


ORIGIN_LOOKBACK, ORIGIN_STEP = 500, 2   # 다수 출발점: 전고점 전 500거래일 안, 2거래일 간격(약 250개)
EXIT_RULE = "consensus"                  # "consensus"(다수 출발점) 또는 "peak"(전고점일 시작, 이전 규칙)
_CONSENSUS_CACHE = {}


def consensus_exit(bars, ticker, n, peak_date, ep_start):
    """전고점 전 500거래일 안 여러 날(2거래일 간격)에 무매를 시작한 사람들을 모두 돌려,
    ep_start 이후 그중 절반 넘게 사이클이 끝난 첫날을 매도일로 본다. 매도가는 그날 종가.
    대표 사이클 정보는 바로 그날 사이클이 끝난 출발점 중 전고점에 가장 가까운 것에서 가져온다."""
    key = (ticker, n, peak_date, ep_start, bars[-1].date)
    if key in _CONSENSUS_CACHE:
        return _CONSENSUS_CACHE[key]
    dates = [b.date for b in bars]
    ip = dates.index(peak_date)
    origins = [dates[i] for i in range(max(0, ip - ORIGIN_LOOKBACK), ip, ORIGIN_STEP)]
    i_ep = next(i for i, d in enumerate(dates) if d >= ep_start)
    end = dates[min(len(dates) - 1, i_ep + 600)]
    found = []   # (origin, exit_cycle or None, early count)
    for o in origins:
        res = run(Config(ticker=ticker, n=n, principal=MUBAE_PRINCIPAL, start=o, end=end), bars, keep_daily=False)
        c = next((c for c in res.cycles if c["end"] >= ep_start), None)
        found.append((o, c, sum(1 for x in res.cycles if x["end"] < ep_start)))
    total = len(found)
    ends = sorted(c["end"] for _, c, _ in found if c)
    sell, cnt = None, 0
    for d in dates[i_ep:]:
        while cnt < len(ends) and ends[cnt] <= d:
            cnt += 1
        if cnt * 2 > total:
            sell = d
            break
    ended_now = sum(1 for _, c, _ in found if c and c["end"] <= dates[-1])
    if sell:
        rep = [f for f in found if f[1] and f[1]["end"] == sell][-1]
        c = rep[1]
        out = {"exit_date": sell, "exit_price": bars[dates.index(sell)].close, "exit_how": "종가",
               "cycle_start": c["start"], "cycle_ret_pct": c["ret_pct"], "cycle_maxT": c["max_T"],
               "early_cycles": rep[2], "mubae_first": rep[0],
               "origins": total, "agree": cnt / total, "same_day": sum(1 for _, x, _ in found if x and x["end"] == sell) / total}
    else:
        out = {"exit_date": None, "exit_price": None, "exit_how": "", "cycle_start": None, "cycle_ret_pct": None,
               "cycle_maxT": None, "early_cycles": None, "mubae_first": None,
               "origins": total, "agree": ended_now / total, "same_day": None}
    _CONSENSUS_CACHE[key] = out
    return out


def sell_rule(bars, ticker, n, peak_date, ep_start):
    if EXIT_RULE == "peak":
        return mubae_exit(bars, ticker, n, peak_date, ep_start)
    return consensus_exit(bars, ticker, n, peak_date, ep_start)


# ----------------------------------------------------------------------------- 적립
def run_accum(bars_by_t, start, w, exits):
    """한 에피소드·한 비율. exits[t] = mubae_exit 결과."""
    weight = {"TQQQ": w, "SOXL": 1.0 - w}
    out = {}
    for t in TICKERS:
        if weight[t] <= 0:
            continue
        bars = bars_by_t[t]
        idx = [i for i, b in enumerate(bars) if b.date >= start]
        ex = exits[t]
        shares, cash, deposited, cost, buy_days = 0, 0.0, 0.0, 0.0, 0
        peak_val, mdd, low_ret = 0.0, 0.0, 0.0
        sold, proceeds, sell_date, sell_price = False, 0.0, None, None
        last = None
        path = {}
        for k, i in enumerate(idx, start=1):
            b = bars[i]
            last = b
            if k > 1 and b.split != 1.0 and shares:
                shares = int(math.floor(shares * b.split + 1e-9))
            if ex["exit_date"] and b.date == ex["exit_date"]:
                # 매도일: 무매와 함께 전량 매도(그날 적립 매수는 하지 않음)
                proceeds = shares * ex["exit_price"]
                cash += proceeds
                sell_date, sell_price, shares, sold = b.date, ex["exit_price"], 0, True
                path[b.date] = (cash, deposited)
                break
            if k <= BUY_DAYS:
                cash += DAILY_USD * weight[t]
                deposited += DAILY_USD * weight[t]
                buy_days += 1
                q = math.floor(cash / b.close + 1e-9) if b.close > 0 else 0
                if q > 0:
                    cash -= q * b.close
                    cost += q * b.close
                    shares += q
            val = shares * b.close + cash
            path[b.date] = (val, deposited)
            peak_val = max(peak_val, val)
            if peak_val > 0:
                mdd = min(mdd, val / peak_val - 1)
            if deposited > 0:
                low_ret = min(low_ret, val / deposited - 1)
        final = shares * last.close + cash if last else 0.0
        days_held = len([i for i in idx if bars[i].date <= (sell_date or last.date)])
        out[t] = {"deposited": deposited, "buy_days": buy_days, "final": final, "sold": sold,
                  "sell_date": sell_date or "", "sell_price": sell_price, "days": days_held,
                  "end_date": sell_date or last.date, "shares_left": shares, "mdd": mdd, "low_ret": low_ret,
                  "path": path}
    dep = sum(o["deposited"] for o in out.values())
    fin = sum(o["final"] for o in out.values())
    # 종목 합산 일별 경로: 먼저 판 종목은 판 뒤 현금으로 그대로 둔다
    dates = sorted(set().union(*(o["path"].keys() for o in out.values())))
    lastv = {t: (0.0, 0.0) for t in out}
    combined = []
    for d in dates:
        for t, o in out.items():
            if d in o["path"]:
                lastv[t] = o["path"][d]
        combined.append((d, sum(v[0] for v in lastv.values()), sum(v[1] for v in lastv.values())))
    return {"per": out, "deposited": dep, "final": fin, "ret": fin / dep - 1 if dep else None,
            "all_sold": all(o["sold"] for o in out.values()), "path": combined}


def run_fixed(bars_by_t, start, w, hold=504):
    """비교용: 이전 방식(252거래일 적립, 504거래일째 평가, 매도 없음). 504일이 안 차면 마지막 날 평가."""
    weight = {"TQQQ": w, "SOXL": 1.0 - w}
    dep = fin = 0.0
    full = True
    for t in TICKERS:
        if weight[t] <= 0:
            continue
        bars = bars_by_t[t]
        idx = [i for i, b in enumerate(bars) if b.date >= start][:hold]
        full = full and len(idx) == hold
        shares, cash = 0, 0.0
        for k, i in enumerate(idx, start=1):
            b = bars[i]
            if k > 1 and b.split != 1.0 and shares:
                shares = int(math.floor(shares * b.split + 1e-9))
            if k <= BUY_DAYS:
                cash += DAILY_USD * weight[t]
                dep += DAILY_USD * weight[t]
                q = math.floor(cash / b.close + 1e-9) if b.close > 0 else 0
                if q > 0:
                    cash -= q * b.close
                    shares += q
        fin += shares * bars[idx[-1]].close + cash
    return {"deposited": dep, "final": fin, "full": full}


# ----------------------------------------------------------------------------- 리포트
def pct(x, d=1):
    return "" if x is None else f"{x * 100:+.{d}f}%"


def money(x):
    return "" if x is None else f"${x:,.0f}"


def write_csv(path, rows):
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main():
    global EXIT_RULE
    refresh = "--refresh" in sys.argv
    if "--peak-exit" in sys.argv:
        EXIT_RULE = "peak"
    bars_by_t = {t: pdata.load(t, refresh=refresh) for t in TICKERS}
    for t, bs in bars_by_t.items():
        print(f"{t}: {bs[0].date} ~ {bs[-1].date} ({len(bs)}행)")
    fg = load_fg(refresh)
    print(f"공포탐욕지수: {fg[0][0]} ~ {fg[-1][0]}")
    common_first = max(bs[0].date for bs in bars_by_t.values())
    eps = [e for e in find_episodes(fg) if e["start"] >= common_first]
    print(f"에피소드 {len(eps)}개: " + ", ".join(e["start"] for e in eps))

    # 차트용: 분할을 소급 반영한 연속 종가(비교·지수화 용도)
    adj = {}
    for t, bs in bars_by_t.items():
        f, a = 1.0, {}
        for b in reversed(bs):
            a[b.date] = b.close / f
            if b.split != 1.0:
                f *= b.split
        adj[t] = a
    viz_eps = []

    ep_rows, exit_rows = [], []
    for e in eps:
        exits_by_n = {}
        paths = {}
        for n in SPLITS_N:
            exits = {}
            for t in TICKERS:
                pk, look = peak_before(bars_by_t[t], e["start"])
                ex = dict(sell_rule(bars_by_t[t], t, n, pk, e["start"]))
                ex.update(peak_date=pk, lookback=look)
                exits[t] = ex
                exit_rows.append({"episode": e["start"], "n": n, "ticker": t, "peak_date": pk, "lookback_days": look,
                                  "mubae_first_buy": ex["mubae_first"], "cycles_ended_before_episode": ex["early_cycles"],
                                  "exit_cycle_start": ex["cycle_start"], "exit_date": ex["exit_date"] or "(미종료)",
                                  "exit_price": ex["exit_price"], "exit_how": ex["exit_how"],
                                  "mubae_cycle_ret_pct": None if ex["cycle_ret_pct"] is None else round(ex["cycle_ret_pct"], 2),
                                  "mubae_cycle_maxT": ex["cycle_maxT"],
                                  "origins": ex.get("origins", ""), "agree_on_exit": None if ex.get("agree") is None else round(ex["agree"], 3),
                                  "same_day_share": None if ex.get("same_day") is None else round(ex["same_day"], 3)})
            exits_by_n[n] = exits
            for w, lab in RATIOS:
                r = run_accum(bars_by_t, e["start"], w, exits)
                paths.setdefault(str(n), {})[lab] = r["path"]
                row = {"episode": e["start"], "kind": e["kind"], "name": e["name"], "min_fg": round(e["min_fg"], 2),
                       "days_below": e["days_below"], "n": n, "ratio": lab,
                       "deposited": round(r["deposited"], 2), "final": round(r["final"], 2),
                       "ret": None if r["ret"] is None else round(r["ret"], 6), "all_sold": r["all_sold"],
                       "profit": round(r["final"] - r["deposited"], 2)}
                fx = run_fixed(bars_by_t, e["start"], w)
                row.update(fixed504_deposited=round(fx["deposited"], 2), fixed504_profit=round(fx["final"] - fx["deposited"], 2),
                           fixed504_ret=round(fx["final"] / fx["deposited"] - 1, 6), fixed504_full=fx["full"])
                for t in TICKERS:
                    p = r["per"].get(t)
                    row[f"{t}_sell_date"] = (p["sell_date"] or "(보유 중)") if p else ""
                    row[f"{t}_days"] = p["days"] if p else ""
                    row[f"{t}_buy_days"] = p["buy_days"] if p else ""
                    row[f"{t}_ret"] = round(p["final"] / p["deposited"] - 1, 6) if p and p["deposited"] else ""
                    row[f"{t}_low_ret"] = round(p["low_ret"], 6) if p else ""
                ep_rows.append(row)
        # 차트용 에피소드 묶음: 전고점일(이른 쪽)부터 마지막 매도일까지 가격, 비율별 일별 평가금·투입금
        peaks = [ex["peak_date"] for ex_n in exits_by_n.values() for ex in ex_n.values()]
        ends = [p[-1][0] for pn in paths.values() for p in pn.values()]
        d0, d1 = min(peaks), max(ends)
        dates = [b.date for b in bars_by_t["TQQQ"] if d0 <= b.date <= d1]
        pos = {d: i for i, d in enumerate(dates)}
        viz_eps.append({
            "start": e["start"], "kind": e["kind"], "name": e["name"], "min_fg": round(e["min_fg"], 2),
            "days_below": e["days_below"], "dates": dates,
            "price": {t: [round(adj[t].get(d, float("nan")), 4) for d in dates] for t in TICKERS},
            "exits": {str(n): {t: {"peak": ex["peak_date"], "exit": ex["exit_date"], "cycle_start": ex["cycle_start"],
                                   "early": ex["early_cycles"], "cycle_ret": None if ex["cycle_ret_pct"] is None else round(ex["cycle_ret_pct"], 2),
                                   "maxT": None if ex["cycle_maxT"] is None else round(ex["cycle_maxT"], 2),
                                   "agree": None if ex.get("agree") is None else round(ex["agree"], 3),
                                   "same_day": None if ex.get("same_day") is None else round(ex["same_day"], 3),
                                   "origins": ex.get("origins")}
                               for t, ex in ex_n.items()} for n, ex_n in exits_by_n.items()},
            "paths": {n: {lab: [[pos[d], round(v, 2), round(dp, 2)] for d, v, dp in p] for lab, p in pn.items()}
                      for n, pn in paths.items()},
        })

    # 비율별 요약: 주요 에피소드, 매도까지 끝난 것만
    sum_rows = []
    for n in SPLITS_N:
        for _, lab in RATIOS:
            m = [r for r in ep_rows if r["n"] == n and r["ratio"] == lab and r["kind"] == "주요"]
            done = [r for r in m if r["all_sold"]]
            rets = [r["ret"] for r in done]
            days = []
            for r in done:
                days.append(max(int(r[f"{t}_days"]) for t in TICKERS if r[f"{t}_days"] != ""))
            lows = [min(float(r[f"{t}_low_ret"]) for t in TICKERS if r[f"{t}_low_ret"] != "") for r in m]
            fdone = [r for r in m if r["fixed504_full"]]
            sum_rows.append({"n": n, "ratio": lab, "episodes": len(m), "completed": len(done),
                             "median_deposited": statistics.median([r["deposited"] for r in done]) if done else None,
                             "median_profit": statistics.median([r["profit"] for r in done]) if done else None,
                             "fixed504_n": len(fdone),
                             "fixed504_median_ret": statistics.median([r["fixed504_ret"] for r in fdone]) if fdone else None,
                             "fixed504_median_profit": statistics.median([r["fixed504_profit"] for r in fdone]) if fdone else None,
                             "profit": sum(1 for x in rets if x > 0),
                             "median_ret": statistics.median(rets) if rets else None,
                             "min_ret": min(rets) if rets else None, "max_ret": max(rets) if rets else None,
                             "median_days": statistics.median(days) if days else None,
                             "max_days": max(days) if days else None,
                             "worst_low": min(lows) if lows else None})

    OUT.mkdir(exist_ok=True)
    write_csv(OUT / "episode_results.csv", ep_rows)
    write_csv(OUT / "mubae_exits.csv", exit_rows)
    write_csv(OUT / "ratio_summary.csv", sum_rows)
    viz = {"generated": date.today().isoformat(), "last_dates": {t: bs[-1].date for t, bs in bars_by_t.items()},
           "fg_first": fg[0][0], "summary": sum_rows, "rows": ep_rows, "episodes": viz_eps}
    (OUT / "viz.json").write_text(json.dumps(viz, ensure_ascii=False, separators=(",", ":")).replace("NaN", "null"), encoding="utf-8")
    build_report(eps, ep_rows, exit_rows, sum_rows, fg[0][0], {t: bs[-1].date for t, bs in bars_by_t.items()})
    print("저장:", OUT)


def build_report(eps, ep_rows, exit_rows, sum_rows, fg_first, last_dates):
    E = html.escape
    def table(head, rows):
        return ("<div class=wrap><table><thead><tr>" + "".join(f"<th>{E(h)}</th>" for h in head) + "</tr></thead><tbody>"
                + "".join("<tr>" + "".join(f"<td>{E(str(c))}</td>" for c in r) + "</tr>" for r in rows) + "</tbody></table></div>")

    parts = []
    for n in SPLITS_N:
        rows = [[s["ratio"], f"{s['completed']} / {s['episodes']}", f"{s['profit']} / {s['completed']}",
                 pct(s["median_ret"]), pct(s["min_ret"]), pct(s["max_ret"]),
                 "" if s["median_days"] is None else f"{s['median_days']:.0f}", s["max_days"] or "", pct(s["worst_low"]),
                 money(s["median_deposited"]), money(s["median_profit"]),
                 pct(s["fixed504_median_ret"]), money(s["fixed504_median_profit"]), s["fixed504_n"]]
                for s in sum_rows if s["n"] == n]
        parts.append(f"<h3>{n}분할</h3>" + table(
            ["비율 (TQQQ:SOXL)", "매도 완료 / 주요", "수익 / 완료", "수익률 중앙값", "최저", "최고",
             "보유 거래일 중앙값", "최장", "적립 중 최저 수익률", "투입금 중앙값", "수익금 중앙값",
             "[비교] 504일 보유 수익률 중앙값", "[비교] 수익금 중앙값", "[비교] 표본"], rows))
    summary = "".join(parts)

    ex_tbl = table(["에피소드", "분할", "종목", "전고점일", "무매 첫 매수", "폭락 전 끝난 사이클", "기준 사이클 시작",
                    "매도일", "매도가", "방식", "무매 사이클 수익률", "최대 T"],
                   [[r["episode"], r["n"], r["ticker"], r["peak_date"] + ("" if r["lookback_days"] >= PEAK_LOOKBACK else f" (앞 {r['lookback_days']}일만)"),
                     r["mubae_first_buy"], r["cycles_ended_before_episode"], r["exit_cycle_start"], r["exit_date"],
                     "" if r["exit_price"] is None else f"${r['exit_price']:,.2f}", r["exit_how"],
                     "" if r["mubae_cycle_ret_pct"] is None else f"{r['mubae_cycle_ret_pct']:+.1f}%",
                     "" if r["mubae_cycle_maxT"] is None else f"{r['mubae_cycle_maxT']:.1f}"] for r in exit_rows])

    ep_tbl = table(["에피소드", "구분", "원인", "최저 지수", "분할", "비율", "투입금", "최종 금액", "수익률",
                    "TQQQ 매도일", "TQQQ 거래일", "SOXL 매도일", "SOXL 거래일"],
                   [[r["episode"], r["kind"], r["name"], r["min_fg"], r["n"], r["ratio"], money(r["deposited"]),
                     money(r["final"]), pct(r["ret"]) + ("" if r["all_sold"] else " (평가)"),
                     r["TQQQ_sell_date"], r["TQQQ_days"], r["SOXL_sell_date"], r["SOXL_days"]] for r in ep_rows])

    doc = f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>폭락장 적립 백테스트</title>
<style>
:root{{--bg:#fafaf9;--panel:#fff;--ink:#1c1917;--muted:#57534e;--line:#e7e5e4}}
@media (prefers-color-scheme:dark){{:root{{--bg:#151413;--panel:#1d1c1a;--ink:#f5f5f4;--muted:#a8a29e;--line:#34312e}}}}
body{{background:var(--bg);color:var(--ink);font-family:-apple-system,'Segoe UI','Malgun Gothic',sans-serif;max-width:1300px;margin:24px auto;padding:0 16px;line-height:1.55}}
h1{{font-size:22px}} h2{{font-size:18px;margin-top:34px}} h3{{font-size:15px;margin:18px 0 4px}}
.wrap{{overflow-x:auto}} table{{border-collapse:collapse;font-size:12.5px;width:100%;background:var(--panel)}}
th,td{{border:1px solid var(--line);padding:4px 7px;text-align:right;white-space:nowrap}} th{{color:var(--muted);font-weight:600}}
td:first-child{{text-align:left}} .note{{font-size:13.5px;color:var(--muted)}} li{{margin:3px 0}}
</style></head><body>
<h1>폭락장 적립 백테스트: 무매 사이클 종료 시 매도</h1>
<ul class=note>
<li>시작: CNN 공포탐욕지수 10 미만 첫날. 직전 10 미만 날에서 {EPISODE_GAP_DAYS}일(달력)을 넘겨 다시 10 미만이면 새 에피소드.</li>
<li>매수: 하루 ${DAILY_USD:.0f} x {BUY_DAYS}거래일(최대 ${DAILY_USD*BUY_DAYS:,.0f}). 종목별 현금에 비율대로 더하고 종가로 정수 주 매수, 남은 현금 이월.</li>
<li>매도: 에피소드 시작일 직전 {PEAK_LOOKBACK}거래일 중 종가가 가장 높던 날(전고점일)에 같은 종목 무매를 새로 시작했다고 보고,
에피소드 시작일 이후 처음 끝나는 무매 사이클 종료일에 그 종목 적립분 전량 매도. 그날 무매가 지정가로만 끝났으면 같은 지정가, 아니면 종가로 판다.
매도일에는 적립 매수를 하지 않고, 이후 그 종목 적립을 멈춘다. 남은 예산은 투입금에 넣지 않는다.</li>
<li>수익률 = 최종 금액 / 실제 투입금 - 1. 아직 무매 사이클이 끝나지 않은 경우 마지막 종가로 평가하고 "(평가)"로 표시.</li>
<li>무매: 20·40분할, 목표수익률 TQQQ 15%, SOXL 20%, 수수료 0. 수수료·세금·배당·이자·환율 제외.</li>
</ul>
<h2>비율별 요약 (주요 에피소드, 매도까지 끝난 것만)</h2>{summary}
<p class=note>[비교]는 이전 방식(매도 없이 252거래일 적립, 504거래일째 평가)이며 504거래일이 다 찬 주요 에피소드만 셉니다.
무매 기준 매도는 사이클이 일찍 끝나 적립 예산의 일부만 투입되는 경우가 많으므로 수익률과 수익금을 함께 보세요.</p>
<p class=note>"적립 중 최저 수익률"은 매도 완료 여부와 관계없이 주요 에피소드 전체에서 종목별 평가금/투입금이 가장 낮았던 값입니다.</p>
<h2>무매 기준 매도일</h2>{ex_tbl}
<h2>에피소드별 결과</h2>{ep_tbl}
<h2>한계</h2>
<ul class=note>
<li>"전고점"은 직전 {PEAK_LOOKBACK}거래일 최고 종가일로 기계적으로 정했다. 실제로 무매를 시작했을 날과 다를 수 있고, 시작일이 하루만 달라도 사이클 종료일이 크게 바뀔 수 있다.</li>
<li>전고점일에 시작한 무매가 폭락 전에 이미 사이클을 끝낸 경우("폭락 전 끝난 사이클"이 1 이상)는 이어서 돌린 다음 사이클을 기준으로 삼았다.</li>
<li>공포탐욕지수는 {fg_first}부터이며, 초기 값은 지수 공개 전 기간을 사후 계산한 값일 수 있다. 에피소드끼리 기간이 겹쳐 독립 표본이 아니다.</li>
<li>가격 데이터 마지막 날: {", ".join(f"{t} {d}" for t, d in last_dates.items())}. 과거 결과는 앞으로의 수익을 보장하지 않는다.</li>
</ul></body></html>"""
    (OUT / "report.html").write_text(doc, encoding="utf-8")


if __name__ == "__main__":
    main()
