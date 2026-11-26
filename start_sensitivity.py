"""시작일 민감도 (개인용): 시작일을 앞뒤 거래일로 옮겨도 결과가 얼마나 바뀌나.
매도일(무매 사이클 종료)은 그대로 두고 적립 시작만 옮긴다. 기준선 대비 수익률 차이(%p)와 수익금 비율.
또 기준값을 10 대신 8·12·15로 바꾸면 에피소드 목록이 어떻게 달라지는지 본다.
실행: python start_sensitivity.py
"""
import statistics as st

import backtest as bt

OFFSETS = [-10, -5, -3, -1, 1, 3, 5, 10]


def main():
    bars = {t: bt.pdata.load(t, refresh=False) for t in bt.TICKERS}
    fg = bt.load_fg(False)
    first = max(b[0].date for b in bars.values())
    eps = [e for e in bt.find_episodes(fg) if e["start"] >= first]
    dates = [b.date for b in bars["TQQQ"]]

    for n in bt.SPLITS_N:
        for w, lab in [(1.0, "10:0"), (0.7, "7:3"), (0.5, "5:5")]:
            diffs = {o: [] for o in OFFSETS}
            pr = {o: [] for o in OFFSETS}
            for e in eps:
                ex = {}
                for t in bt.TICKERS:
                    pk, _ = bt.peak_before(bars[t], e["start"])
                    ex[t] = bt.mubae_exit(bars[t], t, n, pk, e["start"])
                base = bt.run_accum(bars, e["start"], w, ex)
                i0 = next(i for i, d in enumerate(dates) if d >= e["start"])
                for o in OFFSETS:
                    s = dates[max(0, i0 + o)]
                    # 시작을 늦춰 매도일 이후가 되면 적립 없음 -> 제외
                    if any(ex[t]["exit_date"] and s >= ex[t]["exit_date"] for t in bt.TICKERS if (w if t == "TQQQ" else 1 - w) > 0):
                        continue
                    r = bt.run_accum(bars, s, w, ex)
                    if r["ret"] is None or base["ret"] is None:
                        continue
                    diffs[o].append((r["ret"] - base["ret"]) * 100)
                    pr[o].append(r["final"] - r["deposited"] - (base["final"] - base["deposited"]))
            print(f"[{n}분할 {lab}] 시작일 이동 -> 수익률 차이 %p (중앙값 / 절댓값 중앙값 / 최소~최대), 수익금 차이 중앙값")
            for o in OFFSETS:
                d = diffs[o]
                if not d:
                    continue
                print(f"  {o:+3d}일: {st.median(d):+5.1f} / {st.median([abs(x) for x in d]):4.1f} / {min(d):+6.1f}~{max(d):+6.1f}  "
                      f"수익금 {st.median(pr[o]):+7.0f}$  (n={len(d)})")

    print("\n== 기준값별 에피소드 ==")
    for th in (8, 10, 12, 15):
        bt.FG_THRESHOLD = th
        es = [e["start"] for e in bt.find_episodes(fg) if e["start"] >= first]
        print(f"< {th}: {len(es)}개  " + ", ".join(es))
    bt.FG_THRESHOLD = 10


if __name__ == "__main__":
    main()
