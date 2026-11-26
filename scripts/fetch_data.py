"""기록 사이트(viz/tracker.html)용 데이터 갱신. GitHub Actions가 평일 매일 실행한다.

Yahoo Finance 일봉(TQQQ·SOXL)과 CNN 공포탐욕지수(whit3rabbit/fear-greed-data)를 받아
viz/prices/<티커>.csv, viz/prices/fg.json, viz/prices/meta.json 을 쓴다.
받기에 실패하면 저장소에 커밋된 data/ 캐시로 대신한다.
"""
import json
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import backtest as bt  # noqa: E402

OUT = ROOT / "viz" / "prices"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    meta = {"last_date": {}, "failed": []}
    for t in bt.TICKERS:
        try:
            bars = bt.pdata.load(t, refresh=True)
            if len(bars) < 1000:
                raise ValueError(f"데이터가 너무 적습니다({len(bars)}행)")
        except Exception as e:  # 실패하면 캐시로 계속
            meta["failed"].append(t)
            print(f"::warning::{t} 갱신 실패, 캐시 사용: {e}")
            bars = bt.pdata.load(t, refresh=False)
        shutil.copyfile(bt.pdata.DATA_DIR / f"{t}.csv", OUT / f"{t}.csv")
        meta["last_date"][t] = bars[-1].date
        print(f"{t}: {len(bars)}행, 마지막 {bars[-1].date}")
    try:
        fg = bt.load_fg(True)
    except Exception as e:
        meta["failed"].append("FG")
        print(f"::warning::공포탐욕지수 갱신 실패, 캐시 사용: {e}")
        fg = bt.load_fg(False)
    (OUT / "fg.json").write_text(json.dumps([[d, round(v, 2)] for d, v in fg], separators=(",", ":")), encoding="utf-8")
    meta["last_date"]["FG"] = fg[-1][0]
    print(f"공포탐욕지수: {len(fg)}행, 마지막 {fg[-1][0]} = {fg[-1][1]:.1f}")
    kst = datetime.now(timezone.utc) + timedelta(hours=9)
    meta["updated_at"] = kst.strftime("%Y-%m-%d %H:%M KST")
    (OUT / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
