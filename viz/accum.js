/* 폭락장 적립: 하루 예산별 적립 결과 계산 (브라우저용). backtest.py 의 run_accum · run_fixed · 비율별 요약을 그대로 옮긴 것.
 * 매도일은 viz.json 의 exits(다수 출발점 판정, 예산과 무관)를 쓰고, 매도가는 그날 종가.
 * 결과가 Python과 같은지 test_accum_js.py 로 검증한다. */
(function (root) {
  'use strict';
  const BUY_DAYS = 252, HOLD = 504, TICKERS = ['TQQQ', 'SOXL'];
  // TQQQ:SOXL 10:0 ~ 0:10, 1 단위 (backtest.py RATIOS 와 같은 순서·값)
  const RATIOS = Array.from({ length: 11 }, (_, i) => [(10 - i) / 10, `${10 - i}:${i}`]);
  const r2 = (x) => Math.round(x * 100) / 100, r6 = (x) => Math.round(x * 1e6) / 1e6;
  const median = (a) => { if (!a.length) return null; const s = a.slice().sort((x, y) => x - y), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
  const firstIdx = (bars, d) => { let lo = 0, hi = bars.length; while (lo < hi) { const m = (lo + hi) >> 1; if (bars[m].date < d) lo = m + 1; else hi = m; } return lo; };
  const weightsOf = (w) => ({ TQQQ: w, SOXL: 1.0 - w });

  // 한 에피소드·한 비율. exits[t] = { date, price } 또는 null(미종료)
  function runAccum(barsByT, start, w, exits, daily) {
    const weight = weightsOf(w), out = {};
    for (const t of TICKERS) {
      if (weight[t] <= 0) continue;
      const bars = barsByT[t], i0 = firstIdx(bars, start), ex = exits[t];
      let shares = 0, cash = 0, deposited = 0, buyDays = 0, lowRet = 0, sold = false, sellDate = null, last = null;
      const path = new Map();
      for (let i = i0, k = 1; i < bars.length; i++, k++) {
        const b = bars[i]; last = b;
        if (k > 1 && b.split !== 1 && shares) shares = Math.floor(shares * b.split + 1e-9);
        if (ex && b.date === ex.date) {
          cash += shares * ex.price; shares = 0; sold = true; sellDate = b.date;
          path.set(b.date, [cash, deposited]);
          break;
        }
        if (k <= BUY_DAYS) {
          cash += daily * weight[t]; deposited += daily * weight[t]; buyDays += 1;
          const q = b.close > 0 ? Math.floor(cash / b.close + 1e-9) : 0;
          if (q > 0) { cash -= q * b.close; shares += q; }
        }
        const val = shares * b.close + cash;
        path.set(b.date, [val, deposited]);
        if (deposited > 0) lowRet = Math.min(lowRet, val / deposited - 1);
      }
      const final = last ? shares * last.close + cash : 0;
      const endDate = sellDate || (last && last.date);
      let days = 0; for (let i = i0; i < bars.length && bars[i].date <= endDate; i++) days++;
      out[t] = { deposited, buyDays, final, sold, sellDate: sellDate || '', days, lowRet, path };
    }
    const ts = Object.keys(out);
    const dep = ts.reduce((s, t) => s + out[t].deposited, 0), fin = ts.reduce((s, t) => s + out[t].final, 0);
    // 종목 합산 일별 경로: 먼저 판 종목은 판 뒤 현금으로 그대로 둔다
    const dates = [...new Set(ts.flatMap((t) => [...out[t].path.keys()]))].sort();
    const lastv = Object.fromEntries(ts.map((t) => [t, [0, 0]]));
    const combined = dates.map((d) => { for (const t of ts) { const v = out[t].path.get(d); if (v) lastv[t] = v; }
      return [d, ts.reduce((s, t) => s + lastv[t][0], 0), ts.reduce((s, t) => s + lastv[t][1], 0)]; });
    return { per: out, deposited: dep, final: fin, ret: dep ? fin / dep - 1 : null, allSold: ts.every((t) => out[t].sold), path: combined };
  }

  // 비교용 504일 보유(252거래일 적립, 504거래일째 평가, 매도 없음). 504일이 안 차면 마지막 날 평가.
  // cap(원금)이 있으면 종목별로 원금 × 비중까지만 넣는다(마지막 날은 남은 만큼만).
  function runFixed(barsByT, start, w, daily, cap) {
    const weight = weightsOf(w);
    let dep = 0, fin = 0, full = true;
    for (const t of TICKERS) {
      if (weight[t] <= 0) continue;
      const bars = barsByT[t], i0 = firstIdx(bars, start), i1 = Math.min(bars.length, i0 + HOLD);
      full = full && i1 - i0 === HOLD;
      const capT = cap > 0 ? cap * weight[t] : Infinity;
      let shares = 0, cash = 0, depT = 0;
      for (let i = i0, k = 1; i < i1; i++, k++) {
        const b = bars[i];
        if (k > 1 && b.split !== 1 && shares) shares = Math.floor(shares * b.split + 1e-9);
        const add = Math.min(daily * weight[t], capT - depT);
        if (k <= BUY_DAYS && add > 1e-9) {
          cash += add; dep += add; depT += add;
          const q = b.close > 0 ? Math.floor(cash / b.close + 1e-9) : 0;
          if (q > 0) { cash -= q * b.close; shares += q; }
        }
      }
      fin += shares * bars[i1 - 1].close + cash;
    }
    return { deposited: dep, final: fin, full };
  }

  // viz.json(episodes, exits)과 가격으로 예산 하나의 rows · summary · 에피소드별 경로를 만든다
  function compute(viz, barsByT, daily, cap) {
    const rows = [], paths = {};
    for (const e of viz.episodes) {
      const pos = new Map(e.dates.map((d, i) => [d, i]));
      paths[e.start] = {};
      for (const n of Object.keys(e.exits)) {
        const exits = {};
        for (const t of TICKERS) {
          const x = e.exits[n][t], bars = barsByT[t];
          exits[t] = x && x.exit ? { date: x.exit, price: bars[firstIdx(bars, x.exit)].close } : null;
        }
        paths[e.start][n] = {};
        for (const [w, lab] of RATIOS) {
          const r = runAccum(barsByT, e.start, w, exits, daily);
          paths[e.start][n][lab] = r.path.filter((p) => pos.has(p[0])).map(([d, v, dp]) => [pos.get(d), r2(v), r2(dp)]);
          const fx = runFixed(barsByT, e.start, w, daily, cap);
          const row = { episode: e.start, kind: e.kind, name: e.name, min_fg: e.min_fg, days_below: e.days_below, n: Number(n), ratio: lab,
            deposited: r2(r.deposited), final: r2(r.final), ret: r.ret == null ? null : r6(r.ret), all_sold: r.allSold,
            profit: r2(r.final - r.deposited),
            fixed504_deposited: r2(fx.deposited), fixed504_profit: r2(fx.final - fx.deposited),
            fixed504_ret: r6(fx.final / fx.deposited - 1), fixed504_full: fx.full };
          for (const t of TICKERS) {
            const p = r.per[t];
            row[`${t}_sell_date`] = p ? (p.sellDate || '보유 중') : '';
            row[`${t}_days`] = p ? p.days : '';
            row[`${t}_buy_days`] = p ? p.buyDays : '';
            row[`${t}_ret`] = p && p.deposited ? r6(p.final / p.deposited - 1) : '';
            row[`${t}_low_ret`] = p ? r6(p.lowRet) : '';
          }
          rows.push(row);
        }
      }
    }
    // 비율별 요약: 주요 에피소드, 매도까지 끝난 것만
    const summary = [];
    const ns = [...new Set(rows.map((r) => r.n))];
    for (const n of ns) for (const [, lab] of RATIOS) {
      const m = rows.filter((r) => r.n === n && r.ratio === lab && r.kind === '주요');
      const done = m.filter((r) => r.all_sold), rets = done.map((r) => r.ret);
      const days = done.map((r) => Math.max(...TICKERS.filter((t) => r[`${t}_days`] !== '').map((t) => r[`${t}_days`])));
      const lows = m.map((r) => Math.min(...TICKERS.filter((t) => r[`${t}_low_ret`] !== '').map((t) => r[`${t}_low_ret`])));
      const fdone = m.filter((r) => r.fixed504_full);
      summary.push({ n, ratio: lab, episodes: m.length, completed: done.length,
        median_deposited: median(done.map((r) => r.deposited)), median_profit: median(done.map((r) => r.profit)),
        fixed504_n: fdone.length,
        fixed504_median_ret: median(fdone.map((r) => r.fixed504_ret)), fixed504_median_profit: median(fdone.map((r) => r.fixed504_profit)),
        profit: rets.filter((x) => x > 0).length,
        median_ret: median(rets), min_ret: rets.length ? Math.min(...rets) : null, max_ret: rets.length ? Math.max(...rets) : null,
        median_days: median(days), max_days: days.length ? Math.max(...days) : null,
        worst_low: lows.length ? Math.min(...lows) : null });
    }
    return { daily, cap: cap > 0 ? cap : null, rows, summary, paths };
  }

  root.CrashAccum = { compute, runAccum, runFixed };
})(typeof window !== 'undefined' ? window : globalThis);
