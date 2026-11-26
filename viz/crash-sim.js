/* 폭락장 적립: 매도일 판정 (브라우저용). backtest.py 의 peak_before · mubae_exit · consensus_exit 를 그대로 옮긴 것.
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

  // 다수 출발점 매도 판정 (backtest.py consensus_exit 와 같음)
  // 전고점 전 500거래일 안 2거래일 간격 출발점마다 무매를 돌려, start 이후 절반 넘게 사이클이 끝난 첫날 종가에 매도
  const ORIGIN_LOOKBACK = 500, ORIGIN_STEP = 2;
  const med = (a) => { if (!a.length) return null; const s = a.slice().sort((x, y) => x - y), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
  function consensusExit(bars, ticker, n, peakDate, start) {
    const dates = bars.map((b) => b.date);
    const ip = dates.indexOf(peakDate);
    const iEp = dates.findIndex((d) => d >= start);
    const end = dates[Math.min(dates.length - 1, iEp + 600)];
    const found = [];
    for (let i = Math.max(0, ip - ORIGIN_LOOKBACK); i < ip; i += ORIGIN_STEP) {
      const o = dates[i];
      const res = root.MubaeEngine.run({ ticker, n, principal: MUBAE_PRINCIPAL, start: o, end }, bars);
      const c = res.cycles.find((x) => x.end >= start) || null;
      found.push({ origin: o, cycle: c, early: res.cycles.filter((x) => x.end < start).length, res });
    }
    const total = found.length;
    const ends = found.filter((f) => f.cycle).map((f) => f.cycle.end).sort();
    let sell = null, cnt = 0;
    for (let i = iEp; i < dates.length; i++) {
      while (cnt < ends.length && ends[cnt] <= dates[i]) cnt++;
      if (cnt * 2 > total) { sell = dates[i]; break; }
    }
    const base = { origins: total, method: 'consensus' };
    if (sell) {
      const reps = found.filter((f) => f.cycle && f.cycle.end === sell), rep = reps[reps.length - 1];
      return Object.assign(base, { ended: true, exitDate: sell, exitPrice: bars[dates.indexOf(sell)].close, exitHow: '종가',
        cycleStart: rep.cycle.start, cycleRetPct: rep.cycle.retPct, earlyCycles: rep.early, firstBuy: rep.origin,
        agree: cnt / total, sameDay: reps.length / total });
    }
    // 진행 중: 아직 안 끝난 출발점들의 현재 상태 요약
    const open = found.filter((f) => !f.cycle);
    const lasts = open.map((f) => ({ last: f.res.daily[f.res.daily.length - 1], next: f.res.nextOrders, cs: f.res.stats.openCycle ? f.res.stats.openCycle.start : null }));
    const rev = lasts.filter((x) => x.last && x.last.mode === 'REVERSE').length;
    const lims = lasts.map((x) => x.next && x.next.limitSell && x.next.limitSell[1] > 0 ? x.next.limitSell[0] : null).filter((v) => v != null);
    const cs = {}; for (const x of lasts) if (x.cs) cs[x.cs] = (cs[x.cs] || 0) + 1;
    const csTop = Object.entries(cs).sort((a, b) => b[1] - a[1])[0];
    const last = lasts.length ? lasts[0].last : null;
    return Object.assign(base, { ended: false, exitDate: null, exitPrice: null, exitHow: '', agree: (total - open.length) / total,
      openCount: open.length, reverseShare: open.length ? rev / open.length : null,
      medianT: med(lasts.map((x) => x.last && x.last.T).filter((v) => v != null)),
      medianAvg: med(lasts.map((x) => x.last && x.last.avg).filter((v) => v)),
      limitMin: lims.length ? Math.min(...lims) : null, limitMed: med(lims), limitCount: lims.length,
      cycleStart: csTop ? csTop[0] : null, cycleStartShare: csTop ? csTop[1] / open.length : null,
      simDate: last ? last.date : null, close: last ? last.close : null });
  }

  // 한 종목 상태: 고점과 매도 판정 (method 'consensus' 기본, 'peak' 는 이전 규칙)
  function tickerState(bars, ticker, n, start, method) {
    const pk = peakBefore(bars, start);
    if (!pk) return null;
    const r = method === 'peak' ? mubaeExit(bars, ticker, n, pk.date, start) : consensusExit(bars, ticker, n, pk.date, start);
    return Object.assign({ peakDate: pk.date, peakClose: pk.close }, r);
  }

  root.CrashSim = { peakBefore, mubaeExit, consensusExit, tickerState };
})(typeof window !== 'undefined' ? window : globalThis);
