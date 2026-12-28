// Fantasy scoring engine. Works in the browser and in node.
(function (root) {
  // 17 hitters: 2 each C/1B/2B/SS/3B, 5 OF, 2 FLEX (any hitter)
  const HITTER_SLOTS = ['C','C','1B','1B','2B','2B','SS','SS','3B','3B','OF','OF','OF','OF','OF','FLEX','FLEX'];
  const SP_SLOTS = 4, RP_SLOTS = 4;
  const AB_MIN = 250, AB_MIN_AVG = 0.250;

  // A hitter's own batting average, as the league scores it: under 250 AB he counts as .250.
  function playerAvg(h) { return h.AB < AB_MIN ? AB_MIN_AVG : Math.round((h.H / h.AB) * 1000) / 1000; }
  function hitterPoints(h) {
    const singles = h.H - h['2B'] - h['3B'] - h.HR;
    const parts = {
      '1B': singles * 1, '2B': h['2B'] * 2, '3B': h['3B'] * 3, 'HR': h.HR * 4,
      'RBI': h.RBI * 2, 'BB': h.BB * 1, 'R': h.R * 2, 'E': h.E * -5,
      'AVG': Math.round(playerAvg(h) * 1000),
    };
    let total = 0; for (const k in parts) total += parts[k];
    return { total, parts, singles };
  }
  // Hits used for the team average: under 250 AB the player counts as a .250 hitter.
  function avgHits(h) { return h.AB < AB_MIN ? h.AB * AB_MIN_AVG : h.H; }

  function pitcherPoints(p) {
    const winVal = p.role === 'SP' ? 50 : 30;
    const parts = { W: p.W * winVal, SV: p.SV * 20, L: p.L * -10, E: p.E * -5 };
    let total = 0; for (const k in parts) total += parts[k];
    return { total, parts };
  }

  function eligible(h, slot) {
    if (slot === 'FLEX') return true;
    return h.el.includes(slot);
  }

  // Rectangular Hungarian (rows <= cols), minimizes cost. Returns col for each row.
  function hungarian(cost) {
    const n = cost.length, m = cost[0].length, INF = 1e18;
    const u = new Array(n + 1).fill(0), v = new Array(m + 1).fill(0);
    const p = new Array(m + 1).fill(0), way = new Array(m + 1).fill(0);
    for (let i = 1; i <= n; i++) {
      p[0] = i; let j0 = 0;
      const minv = new Array(m + 1).fill(INF), used = new Array(m + 1).fill(false);
      do {
        used[j0] = true; const i0 = p[j0]; let delta = INF, j1 = 0;
        for (let j = 1; j <= m; j++) if (!used[j]) {
          const cur = cost[i0 - 1][j - 1] - u[i0] - v[j];
          if (cur < minv[j]) { minv[j] = cur; way[j] = j0; }
          if (minv[j] < delta) { delta = minv[j]; j1 = j; }
        }
        for (let j = 0; j <= m; j++) {
          if (used[j]) { u[p[j]] += delta; v[j] -= delta; } else minv[j] -= delta;
        }
        j0 = j1;
      } while (p[j0] !== 0);
      do { const j1 = way[j0]; p[j0] = p[j1]; j0 = j1; } while (j0);
    }
    const ans = new Array(n).fill(-1);
    for (let j = 1; j <= m; j++) if (p[j]) ans[p[j] - 1] = j - 1;
    return ans;
  }

  function assignHitters(pool, weights) {
    const S = HITTER_SLOTS, nS = S.length, nP = pool.length;
    const BIG = 1e9, EMPTY = 1e7;
    // columns: players, then one "empty" column per slot
    const cost = S.map((slot, si) => {
      const row = pool.map((pl, pi) => eligible(pl.h, slot) ? -weights[pi] : BIG);
      for (let k = 0; k < nS; k++) row.push(k === si ? EMPTY : BIG);
      return row;
    });
    const a = hungarian(cost);
    return S.map((slot, si) => ({ slot, player: a[si] < nP ? pool[a[si]] : null }));
  }

  function scoreHitterLineup(lineup) {
    let counting = 0, AB = 0, H = 0, Hreal = 0;
    for (const s of lineup) if (s.player) {
      const h = s.player.h; counting += hitterPoints(h).total;
      AB += h.AB; H += avgHits(h); Hreal += h.H;
    }
    const avg = AB ? H / AB : 0;
    const avgPts = Math.round(avg * 1000);
    return { counting, AB, H, Hreal, avg, avgPts, total: counting + avgPts };
  }

  function bestHitters(pool) {
    if (!pool.length) return { lineup: HITTER_SLOTS.map(slot => ({ slot, player: null })), ...scoreHitterLineup([]) };
    const base = pool.map(p => hitterPoints(p.h).total);
    let r = 0.25, T = 9000, best = null;
    for (let it = 0; it < 12; it++) {
      const w = pool.map((p, i) => base[i] + 1000 * (avgHits(p.h) - r * p.h.AB) / T);
      const lineup = assignHitters(pool, w);
      const sc = scoreHitterLineup(lineup);
      if (!best || sc.total > best.total) best = { lineup, ...sc };
      if (!sc.AB || (Math.abs(sc.avg - r) < 1e-7 && Math.abs(sc.AB - T) < 1)) break;
      r = sc.avg; T = sc.AB;
    }
    // local improvement: try swapping each starter with each bench player
    let improved = true, guard = 0;
    while (improved && guard++ < 50) {
      improved = false;
      const used = new Set(best.lineup.filter(s => s.player).map(s => s.player.id));
      const bench = pool.filter(p => !used.has(p.id));
      for (let si = 0; si < best.lineup.length && !improved; si++) {
        for (const b of bench) {
          if (!eligible(b.h, best.lineup[si].slot)) continue;
          const trial = best.lineup.map((s, k) => k === si ? { slot: s.slot, player: b } : s);
          const sc = scoreHitterLineup(trial);
          if (sc.total > best.total + 1e-9) { best = { lineup: trial, ...sc }; improved = true; break; }
        }
      }
    }
    return best;
  }

  function bestPitchers(pool, role, n) {
    return pool.filter(p => p.p.role === role)
      .map(p => ({ player: p, pts: pitcherPoints(p.p).total }))
      .sort((a, b) => b.pts - a.pts || b.player.p.IP - a.player.p.IP).slice(0, n);
  }

  function scoreManager(players, teamCodes) {
    const set = new Set(teamCodes);
    const mine = players.filter(p => set.has(p.t));
    const hit = bestHitters(mine.filter(p => p.h));
    const pit = mine.filter(p => p.p);
    const sp = bestPitchers(pit, 'SP', SP_SLOTS), rp = bestPitchers(pit, 'RP', RP_SLOTS);
    const spPts = sp.reduce((a, x) => a + x.pts, 0), rpPts = rp.reduce((a, x) => a + x.pts, 0);
    return { hit, sp, rp, spPts, rpPts, total: hit.total + spPts + rpPts, poolSize: mine.length };
  }

  const api = { HITTER_SLOTS, hitterPoints, playerAvg, pitcherPoints, avgHits, scoreManager, bestHitters, eligible };
  if (typeof module !== 'undefined') module.exports = api; else root.Engine = api;
})(this);
