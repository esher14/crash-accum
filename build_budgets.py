"""하루 예산별 결과를 미리 계산해 아티팩트용 파일로 저장 (개인용).

backtest.py의 main()을 예산만 바꿔 여러 번 돌린다. 예산마다 output/budgets/b<예산>/ 에 평소 결과물이 생기고,
아티팩트가 읽는 viz/data/b<예산>.json (rows, summary, 에피소드별 적립 경로)을 만든다.
에피소드 정보(날짜·가격·무매 종료일)는 예산과 무관하므로 viz/viz.json(기본 $55) 하나만 쓴다.
실행: python build_budgets.py   (먼저 python backtest.py 로 viz.json을 갱신해 두기)
"""
import json
import shutil

import backtest as bt

BUDGETS = [55, 60, 70, 80, 90, 100, 110, 120, 130, 140, 150]
VIZ_DATA = bt.HERE / "viz" / "data"


def main():
    VIZ_DATA.mkdir(parents=True, exist_ok=True)
    out0 = bt.OUT
    for b in BUDGETS:
        bt.DAILY_USD = float(b)
        bt.OUT = out0 / "budgets" / f"b{b}"
        bt.OUT.mkdir(parents=True, exist_ok=True)
        print(f"\n===== 하루 ${b} =====")
        bt.main()
        v = json.loads((bt.OUT / "viz.json").read_text(encoding="utf-8"))
        slim = {"daily": b, "rows": v["rows"], "summary": v["summary"],
                "paths": {e["start"]: e["paths"] for e in v["episodes"]}}
        (VIZ_DATA / f"b{b}.json").write_text(json.dumps(slim, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    bt.OUT, bt.DAILY_USD = out0, 55.0
    # 기본 $55 결과를 아티팩트·사이트 기본 파일로
    shutil.copyfile(out0 / "budgets" / "b55" / "viz.json", bt.HERE / "viz" / "viz.json")
    print("저장:", VIZ_DATA)


if __name__ == "__main__":
    main()
