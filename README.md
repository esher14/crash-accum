# 폭락장 적립 백테스트 · 실전 기록

사이트: https://esher14.github.io/crash-accum/ (백테스트) · https://esher14.github.io/crash-accum/tracker.html (실전 기록)

CNN 공포탐욕지수가 10 미만으로 떨어진 날부터 TQQQ·SOXL을 하루 예산만큼 적립하고, 폭락 전 고점에서 시작한 무한매수법 시뮬레이션의 사이클이 끝날 때 적립분을 매도하는 전략의 백테스트와 실전 기록 사이트입니다. 무한매수법 V4 백테스터(별도 저장소)와 독립적으로 운영합니다. 무한매수법 규칙은 라오어 님 원문([일반모드](https://cafe.naver.com/infinitebuying/79263), [소진후 리버스모드](https://cafe.naver.com/infinitebuying/79264))을 참고하세요.

## 사이트 (`viz/`, GitHub Pages)
- `index.html`: 백테스트 결과(에피소드별 비교·상세, 하루 예산별). 데이터는 `viz.json`, `data/b<예산>.json`.
- `tracker.html`: 실전 기록. 매수·매도 기록은 브라우저 저장소(백업 파일로 옮기기). 매도 신호는 브라우저에서 바로 계산.
- `engine.js`: 무매 엔진(무한매수법 V4 백테스터의 `app/engine.js` 사본, 2026-11-26). `crash-sim.js`: 고점·매도일 판정.
- `prices/`: GitHub Actions가 평일마다 갱신하는 가격·공포탐욕지수.

## 계산 (Python, 표준 라이브러리만)
- `backtest.py`: 백테스트 본체. `python backtest.py` (`--refresh`로 데이터 새로 받기).
- `build_budgets.py`: 하루 예산($55~150)별 결과를 `viz/data/`로. `backtest.py` 다음에 실행.
- `budget_analysis.py`, `start_sensitivity.py`: 예산 상한, 시작일 민감도 분석.
- `origin_sensitivity.py`: 무매 시뮬 출발점(전고점 ±1~10거래일, 20·60·120거래일 전)에 따른 매도일·수익률 민감도.
- `compare_rules.py`: 매도 규칙 비교(전고점일 시작 vs 다수 출발점).
- `origin_reality.py`: 전고점 전 500거래일 안 여러 날(2일 간격)에 무매를 시작한 경우 실제 사이클 시작·매도일 분포와 '전고점일/다음날 시작' 가정의 일치율.
- `scripts/fetch_data.py`: 사이트용 데이터 갱신(Actions가 실행).
- `test_live_js.py`: 사이트의 매도일 판정이 Python과 같은지 검증(Edge 헤드리스). 엔진을 바꾸면 실행.
- `live_update.py`: 예전 아티팩트용 상태 계산(사이트 이전 뒤에는 쓰지 않음).
- `engine_copy/`: 무매 엔진 Python 사본(2026-11-26). `data/`: 가격·지수 캐시.
