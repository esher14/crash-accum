/* 폭락장 적립: 매도일 판정 (브라우저용). backtest.py 의 peak_before · mubae_exit 를 그대로 옮긴 것.
 * 무매 계산은 engine.js(무매 백테스터 엔진 사본)를 쓴다. 결과가 Python과 같은지 test_live_js.py 로 검증한다. */
(function (root) {
  'use strict';
  const PEAK_LOOKBACK = 252, MUBAE_PRINCIPAL = 20000;

  // 에피소드 시작일 직전 252거래일 중 종가 최고일(이후 분할을 반영한 같은 기준 가격으로 비교)
  function peakBefore(bars, start) {
    const i0 = bars.findIndex((b) => b.date >= start);
    if (i0 < 0) return null;
    const lo = Math.max(0, i0 - PEAK_LOOKBACK);
    let factor = 1;
    const adj = {};
    for (let i = i0; i >= lo; i--) {
      adj[i] = bars[i].close / factor;
      if (bars[i].split !== 1) factor *= bars[i].split;
    }
    let best = i0;
    if (i0 > lo) { best = lo; for (let i = lo + 1; i < i0; i++) if (adj[i] > adj[best]) best = i; }
    return { date: bars[best].date, close: bars[best].close, lookback: i0 - lo };
  }

  // 전고점일에 무매를 시작해 계속 돌렸을 때, start 이후(당일 포함) 처음 끝나는 사이클
  function mubaeExit(bars, ticker, n, peakDate, start) {
    const res = root.MubaeEngine.run({ ticker, n, principal: MUBAE_PRINCIPAL, start: peakDate }, bars);
    const byDate = new Map(res.daily.map((d) => [d.date, d]));
    const early = res.cycles.filter((c) => c.end < start).length;
    for (const c of res.cycles) {
      if (c.end >= start) {
        const d = byDate.get(c.end);
        const lim = d.fills.find((f) => f.side === 'sell' && f.type === '지정가');
        const other = d.fills.some((f) => f.side === 'sell' && (f.type === 'MOC' || f.type === 'LOC'));
        const price = lim && !other ? lim.price : d.close;
        return { ended: true, exitDate: c.end, exitPrice: price, exitHow: price !== d.close ? '지정가' : '종가',
          cycleStart: c.start, cycleRetPct: c.retPct, earlyCycles: early, res };
      }
    }
    const last = res.daily[res.daily.length - 1];
    return { ended: false, exitDate: null, exitPrice: null, exitHow: '', earlyCycles: early, res,
      cycleStart: res.stats.openCycle ? res.stats.openCycle.start : null,
      simDate: last ? last.date : null, mode: last ? last.mode : null, T: last ? last.T : null,
      avg: last ? last.avg : null, close: last ? last.close : null, shares: last ? last.shares : null,
      next: res.nextOrders };
  }

  // 한 종목 상태: 고점과 매도 판정
  function tickerState(bars, ticker, n, start) {
    const pk = peakBefore(bars, start);
    if (!pk) return null;
    return Object.assign({ peakDate: pk.date, peakClose: pk.close }, mubaeExit(bars, ticker, n, pk.date, start));
  }

  root.CrashSim = { peakBefore, mubaeExit, tickerState };
})(typeof window !== 'undefined' ? window : globalThis);
