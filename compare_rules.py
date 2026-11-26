"""매도 규칙 비교: 전고점일 시작(이전) vs 다수 출발점(새 규칙). 하루 $55, 기준 10 에피소드.
실행: python compare_rules.py   (결과: output/compare_rules.csv)
"""
import statistics as st

import backtest as bt


def main():
    bars = {t: bt.pdata.load(t, refresh=False) for t in bt.TICKERS}
    fg = bt.load_fg(False)
    first = max(b[0].date for b in bars.values())
    eps = [e for e in bt.find_episodes(fg) if e["start"] >= first]
    rows = []
    for e in eps:
        s = e["start"]
        for n in bt.SPLITS_N:
            old, new = {}, {}
            for t in bt.TICKERS:
                pk, _ = bt.peak_before(bars[t], s)
                old[t] = bt.mubae_exit(bars[t], t, n, pk, s)
                new[t] = bt.consensus_exit(bars[t], t, n, pk, s)
            for w, lab in bt.RATIOS:
                a = bt.run_accum(bars, s, w, old)
                b = bt.run_accum(bars, s, w, new)
                rows.append({"episode": s, "kind": e["kind"], "n": n, "ratio": lab,
                             "TQQQ_old": old["TQQQ"]["exit_date"] or "미종료", "TQQQ_new": new["TQQQ"]["exit_date"] or "미종료",
                             "TQQQ_agree": round(new["TQQQ"]["agree"], 2),
                             "SOXL_old": old["SOXL"]["exit_date"] or "미종료", "SOXL_new": new["SOXL"]["exit_date"] or "미종료",
                             "SOXL_agree": round(new["SOXL"]["agree"], 2),
                             "ret_old": a["ret"], "ret_new": b["ret"], "profit_old": a["final"] - a["deposited"], "profit_new": b["final"] - b["deposited"],
                             "sold_old": a["all_sold"], "sold_new": b["all_sold"], "dep_old": a["deposited"], "dep_new": b["deposited"]})
    bt.write_csv(bt.OUT / "compare_rules.csv", rows)

    print("에피소드     분할 | TQQQ 매도일 이전→새 (합의) | SOXL 매도일 이전→새 (합의) | 7:3 수익률 이전→새")
    for r in rows:
        if r["ratio"] != "7:3":
            continue
        f = lambda o, nw: o if o == nw else f"{o}→{nw}"
        print(f"{r['episode']} {r['n']:>3} | {f(r['TQQQ_old'], r['TQQQ_new']):<23} ({r['TQQQ_agree']*100:3.0f}%) | "
              f"{f(r['SOXL_old'], r['SOXL_new']):<23} ({r['SOXL_agree']*100:3.0f}%) | {r['ret_old']*100:6.1f}% → {r['ret_new']*100:6.1f}%")
    print("\n비율별 요약 (주요 에피소드, 둘 다 매도 끝난 것): 수익률 중앙값 / 최저 / 최고 / 수익 에피소드 수, 수익금 중앙값")
    for n in bt.SPLITS_N:
        for _, lab in bt.RATIOS:
            m = [r for r in rows if r["n"] == n and r["ratio"] == lab and r["kind"] == "주요"]
            for k in ("old", "new"):
                d = [r for r in m if r[f"sold_{k}"]]
                rets = [r[f"ret_{k}"] for r in d]
                print(f"  {n}분할 {lab:<4} {'이전' if k == 'old' else '새  '}: {st.median(rets)*100:+6.1f}% / {min(rets)*100:+6.1f}% / {max(rets)*100:+6.1f}% / "
                      f"{sum(x > 0 for x in rets)}/{len(rets)} · 수익금 {st.median([r[f'profit_{k}'] for r in d]):+5.0f}$ · 투입금 {st.median([r[f'dep_{k}'] for r in d]):5.0f}$")


if __name__ == "__main__":
    main()
