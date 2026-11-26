"""실제로 무매를 오래전부터 돌리던 사람의 사이클은 전고점 무렵 어디서 새로 시작되나 (가정 검증).

에피소드·종목·분할마다, 전고점 이전 500거래일 안의 여러 날(2거래일 간격)에 무매를 시작했다고 보고 엔진을 그대로 돌린다.
각 출발점에서 (1) 에피소드 시작일에 진행 중인 사이클이 언제 시작됐는지(전고점 대비 거래일),
(2) 에피소드 시작일 이후 처음 끝나는 사이클 종료일(= 적립분 매도일)을 구해,
'전고점일 시작' 가정과 '전고점 다음 거래일 시작' 가정의 매도일과 각각 몇 %가 일치하는지 본다.
실행: python origin_reality.py   (결과: output/origin_reality.csv)
"""
import statistics as st
from collections import Counter

import backtest as bt
from engine_copy.engine import Config, run

LOOKBACK, STEP = 500, 2
LIVE_START = "2026-11-20"


def cycle_at(bars, t, n, origin, ep_start, end):
    res = run(Config(ticker=t, n=n, principal=bt.MUBAE_PRINCIPAL, start=origin, end=end), bars, keep_daily=False)
    exit_c = next((c for c in res.cycles if c["end"] >= ep_start), None)
    # 에피소드 시작일에 진행 중이던 사이클의 시작일: 시작일 이전에 끝난 마지막 사이클 다음 날(첫 매수일)
    if exit_c:
        cstart = exit_c["start"]
    else:
        prev = [c for c in res.cycles if c["end"] < ep_start]
        if prev:  # 직전 사이클 종료 다음 거래일이 새 사이클 첫 매수일
            ds = [x.date for x in bars]
            cstart = ds[ds.index(prev[-1]["end"]) + 1]
        else:
            cstart = origin
    return cstart, exit_c["end"] if exit_c else None


def main():
    bars = {t: bt.pdata.load(t, refresh=False) for t in bt.TICKERS}
    fg = bt.load_fg(False)
    first = max(b[0].date for b in bars.values())
    eps = [e["start"] for e in bt.find_episodes(fg) if e["start"] >= first]
    if LIVE_START not in eps:
        eps.append(LIVE_START)
    rows, agg = [], {"peak": 0, "peak1": 0, "tot": 0}
    off_hist = Counter()
    print("에피소드     종목 분할 | 출발점 수 | 매도일 일치: 전고점일 / 다음날 | 진행 중 사이클 시작(전고점 대비 거래일) 상위")
    for s in eps:
        for t in bt.TICKERS:
            b = bars[t]
            dates = [x.date for x in b]
            pk, _ = bt.peak_before(b, s)
            ip = dates.index(pk)
            i_end = min(len(b) - 1, dates.index(next(d for d in dates if d >= s)) + 600)
            end = dates[i_end]
            for n in bt.SPLITS_N:
                ex_pk = bt.mubae_exit(b, t, n, pk, s)["exit_date"]
                ex_p1 = bt.mubae_exit(b, t, n, dates[ip + 1], s)["exit_date"] if dates[ip + 1] < s else None
                origins = [dates[i] for i in range(max(0, ip - LOOKBACK), ip, STEP)]
                exits, offs = [], []
                for o in origins:
                    cs, ex = cycle_at(b, t, n, o, s, end)
                    exits.append(ex)
                    if isinstance(cs, str):
                        offs.append(dates.index(cs) - ip)
                    rows.append({"episode": s, "ticker": t, "n": n, "origin": o, "cycle_start": cs if isinstance(cs, str) else "", "exit": ex or "미종료",
                                 "same_peak": ex == ex_pk, "same_peak1": ex == ex_p1})
                k = len(origins)
                m_pk = sum(e == ex_pk for e in exits) / k
                m_p1 = sum(e == ex_p1 for e in exits) / k
                if s != LIVE_START:
                    agg["peak"] += m_pk * k; agg["peak1"] += m_p1 * k; agg["tot"] += k
                for v in offs:
                    off_hist[max(-30, min(30, v))] += 1
                top = Counter(offs).most_common(3)
                tops = ", ".join(f"{v:+d}일 {c/k*100:.0f}%" for v, c in top)
                mode_ex = Counter(exits).most_common(1)[0]
                print(f"{s} {t} {n:>3} | {k:>3} | {m_pk*100:4.0f}% / {m_p1*100:4.0f}%  (최빈 매도일 {mode_ex[0] or '미종료'} {mode_ex[1]/k*100:.0f}%, 전고점 {ex_pk}, 다음날 {ex_p1}) | {tops}")
    print(f"\n전체(진행 중 제외): 매도일 일치율 전고점일 시작 {agg['peak']/agg['tot']*100:.1f}% · 다음 거래일 시작 {agg['peak1']/agg['tot']*100:.1f}%  (출발점 {agg['tot']}개)")
    tot = sum(off_hist.values())
    print("\n진행 중 사이클의 시작일 분포 (전고점 대비 거래일, ±30 밖은 끝값에 합침)")
    for v in sorted(off_hist):
        if off_hist[v] / tot >= 0.01:
            print(f"  {v:+3d}: {off_hist[v]/tot*100:5.1f}%")
    bt.write_csv(bt.OUT / "origin_reality.csv", rows)


if __name__ == "__main__":
    main()
