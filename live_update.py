"""실전 적립 기록용 상태 계산 (개인용, 무매 저장소·공개 사이트와 무관).

최신 가격·공포탐욕지수를 받아, 실전 에피소드 시작일 직전 고점에서 무매를 규칙대로 시뮬레이션하고
종목별로 사이클이 끝났는지(= 적립분 매도 신호) 계산한다. 결과는 live_state.json.
Claude가 이 파일을 '적립 기록' 아티팩트 저장소의 state/market 문서에 넣는다.

실행: python live_update.py --start 2026-11-20 --n 20
      (--no-refresh: 캐시만 사용)
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone

import backtest as bt
from engine_copy.engine import Config, run


def ticker_state(bars, t, n, start):
    pk, _ = bt.peak_before(bars, start)
    pk_close = next(b.close for b in bars if b.date == pk)
    ex = bt.mubae_exit(bars, t, n, pk, start)
    cfg = Config(ticker=t, n=n, principal=bt.MUBAE_PRINCIPAL, start=pk)
    res = run(cfg, bars, keep_daily=True)
    last = res.daily[-1] if res.daily else None
    tgt = cfg.target_pct()
    s = {
        "peak_date": pk, "peak_close": round(pk_close, 2), "target_pct": tgt,
        "ended": bool(ex["exit_date"]), "exit_date": ex["exit_date"], "exit_price": ex["exit_price"],
        "exit_how": ex["exit_how"], "cycle_start": ex["cycle_start"], "early_cycles": ex["early_cycles"],
    }
    if last and not s["ended"]:
        s.update({
            "sim_date": last["date"], "mode": last["mode"], "T": round(last["T"], 2),
            "avg": round(last["avg"], 4), "shares": last["shares"],
            # 일반 모드에서 다음 거래일 지정가 매도가(평단 × (1+목표)). 이 가격에 닿으면 사이클 종료 가능.
            "limit_sell": round(last["avg"] * (1 + tgt / 100.0), 2) if last["avg"] and last["mode"] == "NORMAL" else None,
            "last_close": round(last["close"], 2),
            "events": last["events"],
        })
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", required=True, help="실전 에피소드 시작일 YYYY-MM-DD")
    ap.add_argument("--n", type=int, default=20, help="무매 분할(20 또는 40)")
    ap.add_argument("--no-refresh", action="store_true")
    a = ap.parse_args()
    refresh = not a.no_refresh

    bars = {t: bt.pdata.load(t, refresh=refresh) for t in bt.TICKERS}
    fg = bt.load_fg(refresh)
    out = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "start": a.start, "n": a.n,
        "closes": {}, "fg": [{"date": d, "value": round(v, 1)} for d, v in fg if d >= a.start or d >= fg[-15][0]],
        "tickers": {},
    }
    for t in bt.TICKERS:
        b = bars[t]
        out["closes"][t] = [{"date": x.date, "close": round(x.close, 2)} for x in b if x.date >= a.start]
        out["last_date"] = b[-1].date
        out["tickers"][t] = ticker_state(b, t, a.n, a.start)
    path = bt.HERE / "live_state.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for t, s in out["tickers"].items():
        if s["ended"]:
            print(f"{t}: 사이클 종료 {s['exit_date']} @ {s['exit_price']} ({s['exit_how']}) -> 적립분 매도")
        else:
            print(f"{t}: 진행 중 (고점 {s['peak_date']}, {s.get('mode')} T={s.get('T')}, 지정가 {s.get('limit_sell')})")
    print("저장:", path)


if __name__ == "__main__":
    main()
