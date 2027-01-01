// Adds what the story and the state pages of the website need: site/places.json.
// Run it after build.mjs: node build_places.mjs
import fs from 'fs'
import {merge, feature} from 'topojson-client'
import * as ts from 'topojson-simplify'
import {geoContains, geoPath} from 'd3-geo'
import {packSiblings, packEnclose} from 'd3-hierarchy'

const read = f => JSON.parse(fs.readFileSync(new URL(f, import.meta.url)))
const data = read('../site/data.json'), raw = read('export.json').plants, atlas = 'node_modules/us-atlas/'

// The state of each source. Small gaps at the coast are closed by trying points around it
const states = feature(read(atlas + 'states-10m.json'), 'states').features
const names = states.map(f => f.properties.name).sort()
const place = new Map()
for (const r of raw.r) {
  const row = Object.fromEntries(raw.c.map((c, i) => [c, r[i]]))
  if (!place.has(row.k)) place.set(row.k, [row.n, row.lo, row.la, row.s])
}
const find = (lo, la) => {
  for (const d of [0, .05, .15]) for (let a = 0; a < (d ? 8 : 1); a++) {
    const p = [lo + d * Math.cos(a * Math.PI / 4), la + d * Math.sin(a * Math.PI / 4)], f = states.find(s => geoContains(s, p))
    if (f) return names.indexOf(f.properties.name)
  }
  return -1
}
const where = [...place.values()]
if (where.length !== data.plants.length || where.some((w, i) => w[0] !== data.plants[i][0])) throw Error('the order of the plants changed')
const state = where.map(w => find(w[1], w[2]))

// Shapes of the states in the same projection as the map
let us = read(atlas + 'states-albers-10m.json')
us = ts.simplify(ts.presimplify(us), 1.2)
const path = geoPath().digits(0), shape = {}
for (const g of us.objects.states.geometries) shape[g.properties.name] = path(merge(us, [g]))

// Heaps of circles for the story. The area of a circle is its emissions in 2025
const size = data.plants.map(p => Math.sqrt(p[5][4] / 1e6)), GAP = .22
const big = data.companies.slice().sort((a, b) => b.y[4][0] + b.y[4][1] - a.y[4][0] - a.y[4][1]).slice(0, 8).map(c => c.n)
const listed = new Set(data.companies.map(c => c.n))
const heaps = key => {
  const out = Array(size.length).fill(0), radius = []
  const groups = new Map()
  size.forEach((s, i) => { const k = key(i); if (s > 0 && k >= 0) groups.set(k, [...groups.get(k) || [], i]) })
  for (const [k, ids] of groups) {
    const c = ids.sort((a, b) => size[b] - size[a]).map(i => ({i, r: size[i] + GAP})), e = packEnclose(packSiblings(c))
    radius[k] = +e.r.toFixed(1)
    for (const q of c) out[q.i] = [k, +(q.x - e.x).toFixed(1), +(q.y - e.y).toFixed(1)]
  }
  return {at: out, radius}
}
const owner = i => listed.has(data.plants[i][4]) ? 0 : data.plants[i][4] === 'No listed owner' ? 1 : 2
// A field and its pipelines have the same name in the source
const pipes = where.map((w, i) => w[3] === 'oil-and-gas-transport' ? i : -1).filter(i => i >= 0)
const out = {
  states: names.map(n => [n, shape[n]]), state, pipes, big,
  kind: heaps(i => data.plants[i][1]), owner: heaps(owner), company: heaps(i => big.indexOf(data.plants[i][4])),
}
const text = JSON.stringify(out)
fs.writeFileSync(new URL('../site/places.json', import.meta.url), text)
console.log(text.length, 'sources without a state', state.filter(s => s < 0).length, big, out.kind.radius, out.owner.radius, out.company.radius)
