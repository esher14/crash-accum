"""하루 예산 상향 분석 (개인용, backtest.py의 함수를 그대로 씀).

질문: 적립이 가장 길었던 에피소드에서도 총 투입이 13,860달러(55달러 x 252일)를 넘지 않으려면
하루 예산을 얼마까지 올릴 수 있나.

- 에피소드별·종목별 매수일 수는 예산과 무관하다(무매 사이클 종료일이 정함).
- 비율별 '1달러/일당 투입액' = sum(비중 x 매수일 수). 최장 에피소드의 값으로 13,860을 나눈다.
- 겹치는 에피소드(앞 적립이 안 끝났는데 새 에피소드 시작)는 동시에 돈이 묶이므로 날짜별 합산 최대치도 본다.
실행: python budget_analysis.py
"""
import statistics as st
from collections import defaultdict

import backtest as bt

TOTAL = bt.DAILY_USD * bt.BUY_DAYS  # 13,860


def main():
    bars_by_t = {t: bt.pdata.load(t, refresh=False) for t in bt.TICKERS}
    fg = bt.load_fg(False)
    common_first = max(bs[0].date for bs in bars_by_t.values())
    eps = [e for e in bt.find_episodes(fg) if e["start"] >= common_first]
    dates_all = {t: [b.date for b in bars_by_t[t]] for t in bt.TICKERS}

    # 1) 예산 1달러 기준 종목별 매수일과 기간
    bt.DAILY_USD = 1.0
    info = {}  # (n, ep, t) -> (buy_days, start, end_date)
    exits_by = {}
    for n in bt.SPLITS_N:
        for e in eps:
            exits = {}
            for t in bt.TICKERS:
                pk, _ = bt.peak_before(bars_by_t[t], e["start"])
                exits[t] = bt.mubae_exit(bars_by_t[t], t, n, pk, e["start"])
            exits_by[(n, e["start"])] = exits
            for t, w in (("TQQQ", 1.0), ("SOXL", 0.0)):
                r = bt.run_accum(bars_by_t, e["start"], w, exits)
                p = r["per"][t]
                info[(n, e["start"], t)] = (p["buy_days"], e["start"], p["end_date"])

    print("== 종목별 매수일 수(무매 사이클 종료까지) ==")
    for n in bt.SPLITS_N:
        print(f"[{n}분할] " + ", ".join(
            f"{e['start']} T{info[(n, e['start'], 'TQQQ')][0]}/S{info[(n, e['start'], 'SOXL')][0]}" for e in eps))

    results = {}
    for n in bt.SPLITS_N:
        print(f"\n== {n}분할 ==")
        for w, lab in bt.RATIOS:
            wt = {"TQQQ": w, "SOXL": 1 - w}
            # 단일 에피소드 최장
            per_ep = {e["start"]: sum(wt[t] * info[(n, e["start"], t)][0] for t in bt.TICKERS) for e in eps}
            worst_ep = max(per_ep, key=per_ep.get)
            L = per_ep[worst_ep]
            # 겹침: 날짜별로 진행 중인 에피소드의 누적 투입 합(1달러 기준)
            conc = defaultdict(float)
            for e in eps:
                for t in bt.TICKERS:
                    if wt[t] <= 0:
                        continue
                    bd, s, end = info[(n, e["start"], t)]
                    k = 0
                    for d in dates_all[t]:
                        if d < s:
                            continue
                        if d >= end:  # 매도일에는 매수하지 않고 원금이 돌아옴
                            break
                        k += 1
                        if k <= bt.BUY_DAYS:
                            pass
                        conc[d] += wt[t] * min(k, bt.BUY_DAYS)
            cd = max(conc, key=conc.get)
            C = conc[cd]
            results[(n, lab)] = (L, worst_ep, C, cd)
            print(f"{lab:>5}: 최장 에피소드 {worst_ep} {L:6.1f}일분 -> 하루 최대 ${TOTAL / L:,.0f} | "
                  f"겹침 포함 최대 묶임 {C:6.1f}일분({cd}) -> 하루 최대 ${TOTAL / C:,.0f}")

    # 2) 후보 예산으로 다시 돌려 투입률·수익 확인
    print("\n== 후보 예산으로 재실행(중앙값) ==")
    for daily in (55.0, 80.0, 90.0, 100.0, 110.0):
        bt.DAILY_USD = daily
        for n in bt.SPLITS_N:
            line = []
            for w, lab in bt.RATIOS:
                deps, profs, rets = [], [], []
                for e in eps:
                    r = bt.run_accum(bars_by_t, e["start"], w, exits_by[(n, e["start"])])
                    deps.append(r["deposited"])
                    profs.append(r["final"] - r["deposited"])
                    rets.append(r["ret"])
                line.append(f"{lab} 투입 중앙 ${st.median(deps):,.0f}(최대 ${max(deps):,.0f}) "
                            f"수익 ${st.median(profs):,.0f} {st.median(rets) * 100:+.1f}%")
            print(f"${daily:.0f}/{n}분할: " + " | ".join(line))


if __name__ == "__main__":
    main()
