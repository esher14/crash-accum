"""무매 시뮬 출발점 민감도: 전고점일 대신 다른 날에 무매를 시작했다고 보면 적립분 매도일·수익률이 얼마나 바뀌나.

대상: 기준 10 에피소드 전체 + 진행 중인 2026-11-20 시작분. 20·40분할, 적립 비율 7:3(수익률 비교용).
출발점: 전고점일 기준 ±1, ±3, ±5, ±10거래일, 그리고 20·60·120거래일 전.
출발점이 에피소드 시작일 이후가 되는 경우는 뺀다.
실행: python origin_sensitivity.py   (결과: output/origin_sensitivity.csv, 화면 요약)
"""
import csv
import statistics as st

import backtest as bt
from engine_copy.engine import Config, run

OFFSETS = [-120, -60, -20, -10, -5, -3, -1, 1, 3, 5, 10]
RATIO = (0.7, "7:3")
LIVE_START = "2026-11-20"


def shifted(bars, peak, off):
    i = next(k for k, b in enumerate(bars) if b.date == peak) + off
    return bars[i].date if 0 <= i < len(bars) else None


def main():
    bars = {t: bt.pdata.load(t, refresh=False) for t in bt.TICKERS}
    fg = bt.load_fg(False)
    first = max(b[0].date for b in bars.values())
    eps = [e for e in bt.find_episodes(fg) if e["start"] >= first]
    if not any(e["start"] == LIVE_START for e in eps):
        eps.append({"start": LIVE_START, "kind": "진행 중", "name": "실전(11/20)"})
    w, lab = RATIO
    rows = []
    for e in eps:
        s = e["start"]
        for n in bt.SPLITS_N:
            base_ex, peaks = {}, {}
            for t in bt.TICKERS:
                peaks[t], _ = bt.peak_before(bars[t], s)
                base_ex[t] = bt.mubae_exit(bars[t], t, n, peaks[t], s)
            base = bt.run_accum(bars, s, w, base_ex)
            for off in OFFSETS:
                ex, ok = {}, True
                for t in bt.TICKERS:
                    o = shifted(bars[t], peaks[t], off)
                    if o is None or o >= s:
                        ok = False
                        break
                    ex[t] = bt.mubae_exit(bars[t], t, n, o, s)
                if not ok:
                    continue
                r = bt.run_accum(bars, s, w, ex)
                for t in bt.TICKERS:
                    rows.append({
                        "episode": s, "kind": e.get("kind", ""), "n": n, "ticker": t, "offset": off,
                        "early_base": base_ex[t]["early_cycles"],
                        "exit_base": base_ex[t]["exit_date"] or "미종료", "exit_alt": ex[t]["exit_date"] or "미종료",
                        "same": (base_ex[t]["exit_date"] == ex[t]["exit_date"]),
                        "ret_diff_pp": round((r["ret"] - base["ret"]) * 100, 2) if r["ret"] is not None and base["ret"] is not None else None,
                    })
    out = bt.OUT / "origin_sensitivity.csv"
    bt.write_csv(out, rows)

    # 에피소드 × 분할 요약
    print("에피소드     분할 | 폭락전 끝난 사이클(T/S) | 매도일 같은 비율(T/S) | 바뀐 경우 7:3 수익률 차이 %p (중앙값 | 최소~최대)")
    groups = {"있음": [], "없음": []}
    for e in eps:
        for n in bt.SPLITS_N:
            rs = [x for x in rows if x["episode"] == e["start"] and x["n"] == n]
            if not rs:
                continue
            per = {t: [x for x in rs if x["ticker"] == t] for t in bt.TICKERS}
            early = {t: per[t][0]["early_base"] for t in bt.TICKERS}
            same = {t: sum(x["same"] for x in per[t]) / len(per[t]) for t in bt.TICKERS}
            # 조합(출발점)별로 어느 한 종목이라도 바뀌었으면 수익률 차이를 본다
            combos = {}
            for x in rs:
                combos.setdefault(x["offset"], []).append(x)
            diffs = [c[0]["ret_diff_pp"] for c in combos.values() if not all(y["same"] for y in c) and c[0]["ret_diff_pp"] is not None]
            g = "있음" if any(early.values()) else "없음"
            groups[g].append({"same_all": [y["same"] for y in rs], "diffs": diffs, "combos": len(combos),
                              "changed": sum(1 for c in combos.values() if not all(y["same"] for y in c))})
            d = f"{st.median(diffs):+6.1f} | {min(diffs):+6.1f}~{max(diffs):+6.1f}" if diffs else "     -  (모두 같음)"
            print(f"{e['start']} {n:>3} | {early['TQQQ']}/{early['SOXL']:<22} | {same['TQQQ']*100:4.0f}% / {same['SOXL']*100:4.0f}%{'':9}| {d}")

    print("\n== 그룹 비교 (기준 10 에피소드 + 11/20, 20·40분할 합산) ==")
    for g, items in groups.items():
        sa = [v for it in items for v in it["same_all"]]
        df = [v for it in items for v in it["diffs"]]
        ch = sum(it["changed"] for it in items); tot = sum(it["combos"] for it in items)
        print(f"폭락 전 끝난 사이클 {g}: 에피소드×분할 {len(items)}개 · 종목별 매도일 같은 비율 {sum(sa)/len(sa)*100:.0f}% · "
              f"출발점 조합 중 매도일 바뀐 비율 {ch}/{tot}" +
              (f" · 바뀐 경우 수익률 차이 중앙값 {st.median(df):+.1f}%p, 절댓값 중앙값 {st.median([abs(v) for v in df]):.1f}%p, 범위 {min(df):+.1f}~{max(df):+.1f}%p" if df else ""))

    # 오프셋별 (같은 비율)
    print("\n== 출발점별 매도일 같은 비율 (종목 기준) ==")
    for off in OFFSETS:
        xs = [x for x in rows if x["offset"] == off]
        if xs:
            print(f"{off:+4d}거래일: {sum(x['same'] for x in xs)/len(xs)*100:4.0f}%  (n={len(xs)})")

    # 진행 중 에피소드 현재 상태
    print(f"\n== 진행 중({LIVE_START}) 출발점별 현재 시뮬 상태 ==")
    for n in bt.SPLITS_N:
        for t in bt.TICKERS:
            pk, _ = bt.peak_before(bars[t], LIVE_START)
            print(f"[{t} {n}분할] 전고점 {pk}")
            for off in [0] + OFFSETS:
                o = pk if off == 0 else shifted(bars[t], pk, off)
                if o is None or o >= LIVE_START:
                    continue
                ex = bt.mubae_exit(bars[t], t, n, o, LIVE_START)
                cfg = Config(ticker=t, n=n, principal=bt.MUBAE_PRINCIPAL, start=o)
                res = run(cfg, bars[t], keep_daily=True)
                last = res.daily[-1]
                if ex["exit_date"]:
                    stt = f"종료 {ex['exit_date']} @ {ex['exit_price']:.2f}"
                else:
                    lim = f"지정가 {last['avg'] * (1 + cfg.target_pct() / 100):.2f}" if last["mode"] == "NORMAL" else "리버스"
                    stt = f"{last['mode']:<7} T={last['T']:6.2f} 평단 {last['avg']:7.2f} (종가 {last['close']:.2f}, {last['close']/last['avg']-1:+.0%}) {lim}"
                print(f"  {'기준' if off == 0 else f'{off:+d}':>5} {o}  폭락전 끝난 {ex['early_cycles']}회 · {stt}")
    print("\n저장:", out)


if __name__ == "__main__":
    main()
