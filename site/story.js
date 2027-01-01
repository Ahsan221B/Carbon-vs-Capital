// The story with the moving circles. One canvas, six scenes, and the scroll position picks the scene.
window.story = (D, L, {nf}) => {
  const box = document.getElementById('scene'), cv = box.querySelector('canvas'), names = document.getElementById('labels')
  const ctx = cv.getContext('2d'), steps = [...document.querySelectorAll('#steps li')], calm = matchMedia('(prefers-reduced-motion:reduce)')
  const P = D.plants, N = P.length, size = P.map(p => Math.sqrt(p[5][4] / 1e6)), listed = new Set(D.companies.map(c => c.n))
  const top = L.big.map(n => D.companies.find(c => c.n === n)), short = {'American Electric Power Company Inc': 'American Electric', 'Constellation Energy Corp': 'Constellation', 'Berkshire Hathaway Inc': 'Berkshire', 'NextEra Energy Inc': 'NextEra'}
  const say = c => short[c.n] || c.n.replace(/ (Corp|Inc|Co|Energy Corp|Energy Inc)$/, ''), mt = c => (c.y[4][0] + c.y[4][1]) / 1e6

  // Official totals of 2025, from the same file as the rest of the page
  const year = D.months.filter(r => r[0].startsWith('2025')), add = f => year.reduce((s, r) => s + f(r), 0) / 1e6
  const all = add(r => r[2] + r[3] + r[4] + r[5]), kinds = D.groups.map((_, k) => add(r => r[1] === k ? r[2] + r[3] + r[4] + r[5] : 0))
  const owners = [add(r => r[2] + r[3]), add(r => r[4]), add(r => r[5])], shown = P.reduce((s, p) => s + p[5][4], 0) / 1e6
  const fill = {
    all: nf(all), shown: nf(shown / all * 100), n: nf(P.filter(p => p[5][4] > 0).length), power: nf(kinds[0] / all * 100), oil: nf(kinds[1] / all * 100),
    listed: nf(owners[0] / all * 100), unknown: nf(owners[2] / all * 100), eight: nf(top.reduce((s, c) => s + mt(c), 0) / owners[0] * 100),
  }
  document.querySelectorAll('#story [data-v]').forEach(e => e.textContent = fill[e.dataset.v])

  let W = 0, H = 0, scene = -1, from, to, t0 = 0, run = 0, colours
  const hex = v => { const s = getComputedStyle(document.documentElement).getPropertyValue(v).trim().slice(1), h = s.length === 3 ? [...s].map(c => c + c).join('') : s; return [0, 2, 4].map(i => parseInt(h.slice(i, i + 2), 16)) }
  const paint = () => colours = {hot: hex('--hot'), cool: hex('--cool'), ink: hex('--ink')}

  // Places round heaps in rows and takes the number of columns that gives the largest circles.
  // Each heap gets at least enough width for its label
  const grid = (radius, room) => {
    const least = W < 560 ? 86 : 128, gap = 14; let best = {k: 0}
    for (let cols = 1; cols <= radius.length; cols++) {
      const rows = []; radius.forEach((_, i) => (rows[Math.floor(i / cols)] ??= []).push(i))
      const fits = k => rows.every(q => q.reduce((t, i) => t + Math.max(least, 2 * k * radius[i]) + gap, 0) <= W) && rows.reduce((t, q) => t + 2 * k * Math.max(...q.map(i => radius[i])) + room, 0) <= H - 8
      let lo = 0, hi = 30; for (let n = 0; n < 24; n++) { const m = (lo + hi) / 2; fits(m) ? lo = m : hi = m }
      if (lo > best.k) best = {k: lo, rows}
    }
    const {k, rows} = best, at = [], foot = []; let y = (H - rows.reduce((t, q) => t + 2 * k * Math.max(...q.map(i => radius[i])) + room, 0)) / 2
    for (const q of rows) {
      const h = Math.max(...q.map(i => radius[i])) * k, wide = q.map(i => Math.max(least, 2 * k * radius[i]) + gap); let x = (W - wide.reduce((t, v) => t + v, 0)) / 2
      q.forEach((i, j) => { at[i] = [x + wide[j] / 2, y + 2 * h - radius[i] * k]; foot[i] = y + 2 * h; x += wide[j] })
      y += 2 * h + room
    }
    return {k, at, foot}
  }
  // A scene gives each circle x, y, radius, how orange it is and how visible it is
  const heap = (set, labels, hot) => {
    const g = grid(set.radius, 56)
    return {dots: P.map((p, i) => { const q = set.at[i]; return q ? [g.at[q[0]][0] + q[1] * g.k, g.at[q[0]][1] + q[2] * g.k, size[i] * g.k, hot(i), 1] : null }),
      text: labels.map((t, j) => [g.at[j][0], g.foot[j] + 4, ...t])}
  }
  const map = hot => () => { const k = Math.min(W / 975, H / 610), x = (W - 975 * k) / 2, y = (H - 610 * k) / 2; return {dots: P.map((p, i) => size[i] ? [x + p[2] * k, y + p[3] * k, size[i] * 4.5 * k, hot(i), 1] : null), text: []} }
  const orange = i => listed.has(P[i][4]) ? 1 : 0
  const order = top.map((c, i) => i).sort((a, b) => (top[b].y[4][3] ?? -1) - (top[a].y[4][3] ?? -1)), peak = top[order[0]].y[4][3]
  const lift = () => {
    const narrow = W < 560, n = order.length, col = (W - 16) / n, k = Math.min((col - 4) / (2 * Math.max(...L.company.radius)), 5), base = H - (narrow ? 66 : 58), head = 2 * k * L.company.radius[0] + 34
    const at = [], text = [], lines = []
    order.forEach((c, j) => {
      const v = top[c].y[4][3], x = 8 + col * (j + .5), r = L.company.radius[c] * k, y = base - r - 2 - (v ?? 0) / peak * (base - head); at[c] = [x, y]
      if (v != null) lines.push([x, y + r, base]); text.push([x, y - r - 27, '', v == null ? 'no value' : nf(v)], [x, base + 6 + (narrow && j % 2 ? 22 : 0), say(top[c]), ''])
    })
    return {dots: P.map((p, i) => { const q = L.company.at[i]; return q ? [at[q[0]][0] + q[1] * k, at[q[0]][1] + q[2] * k, size[i] * k, top[q[0]].y[4][3] == null ? 0 : 1, 1] : null }), text, lines, base}
  }
  const scenes = [map(() => 0), () => heap(L.kind, D.groups.map((g, k) => [g, nf(kinds[k]) + ' Mt']), () => 0),
    () => heap(L.owner, [['Listed companies', nf(owners[0]) + ' Mt'], ['Not listed', nf(owners[1]) + ' Mt'], ['Owner unknown', nf(owners[2]) + ' Mt']], orange),
    () => heap(L.company, top.map(c => [say(c), nf(mt(c)) + ' Mt']), () => 1), lift, map(orange)]

  const now = new Float32Array(N * 5), ease = t => t < .5 ? 4 * t * t * t : 1 - (2 - 2 * t) ** 3 / 2
  let goal = null, base = 0
  const draw = t => {
    ctx.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0); ctx.clearRect(0, 0, W, H)
    if (goal.lines) { ctx.globalAlpha = Math.min(1, t / 1400); ctx.strokeStyle = `rgb(${colours.ink})`; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(4, goal.base); ctx.lineTo(W - 4, goal.base); ctx.stroke(); ctx.lineWidth = 1.5; ctx.setLineDash([2, 5]); ctx.beginPath(); for (const [x, a, b] of goal.lines) { ctx.moveTo(x, a); ctx.lineTo(x, b) } ctx.stroke(); ctx.setLineDash([]) }
    let busy = false
    for (let i = 0; i < N; i++) {
      const o = i * 5, g = goal.dots[i], wait = calm.matches ? 0 : P[i][2] * .55, u = calm.matches ? 1 : Math.max(0, Math.min(1, (t - wait) / 1100)), e = ease(u); if (u < 1) busy = true
      const end = g || [from[o], from[o + 1], 0, from[o + 3], 0]
      for (let j = 0; j < 5; j++) now[o + j] = from[o + j] + (end[j] - from[o + j]) * e
      if (!calm.matches) now[o + 1] -= Math.sin(u * Math.PI) * 26
      if (now[o + 4] < .02 || now[o + 2] < .1) continue
      const h = now[o + 3], c = colours.cool.map((v, j) => Math.round(v + (colours.hot[j] - v) * h))
      ctx.globalAlpha = now[o + 4]; ctx.beginPath(); ctx.arc(now[o], now[o + 1], now[o + 2], 0, 6.2832); ctx.fillStyle = `rgba(${c},.82)`; ctx.fill()
      if (now[o + 2] > 1.6) { ctx.strokeStyle = `rgba(${colours.ink},.7)`; ctx.lineWidth = .9; ctx.stroke() }
    }
    return busy
  }
  const tick = s => { const busy = draw(s - t0); run = busy ? requestAnimationFrame(tick) : 0 }
  const go = k => {
    if (k === scene) return
    scene = k; steps.forEach((s, i) => s.classList.toggle('on', i === k)); from = now.slice(); goal = scenes[k](); t0 = performance.now()
    names.innerHTML = goal.text.map(([x, y, a, b]) => `<div style="left:${x}px;top:${y}px">${a ? `<b>${a}</b>` : ''}${b ? `<span>${b}</span>` : ''}</div>`).join('')
    if (!run) run = requestAnimationFrame(tick)
  }
  const fit = () => {
    const w = box.clientWidth, h = box.clientHeight; if (!w || (w === W && h === H)) return
    W = w; H = h; cv.width = w * devicePixelRatio; cv.height = h * devicePixelRatio; paint(); const k = Math.max(0, scene); scene = -1; go(k)
  }
  new ResizeObserver(fit).observe(box)
  new MutationObserver(() => { paint(); if (!run && goal) draw(9e9) }).observe(document.documentElement, {attributeFilter: ['data-theme']})
  const see = new IntersectionObserver(es => es.forEach(e => e.isIntersecting && W && go(steps.indexOf(e.target))), {rootMargin: innerWidth < 941 ? '-72% 0px -20% 0px' : '-50% 0px -48% 0px'})
  steps.forEach(s => see.observe(s)); fit()
}
