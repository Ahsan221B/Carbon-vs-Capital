// Turns the export of the Snowflake views and the US map into site/data.json.
// Run it with: npm install && node build.mjs
import fs from 'fs'; import * as tc from 'topojson-client'; import * as ts from 'topojson-simplify'; import {geoAlbersUsa,geoPath} from 'd3-geo'
const d=JSON.parse(fs.readFileSync(new URL('export.json',import.meta.url))), R=k=>d[k].r.map(r=>Object.fromEntries(d[k].c.map((c,i)=>[c,r[i]])))
let us=JSON.parse(fs.readFileSync(new URL('node_modules/us-atlas/states-albers-10m.json',import.meta.url))); us=ts.simplify(ts.presimplify(us),1.2)
const p=geoPath().digits(0), map={nation:p(tc.merge(us,us.objects.states.geometries)),states:p(tc.mesh(us,us.objects.states,(a,b)=>a!==b))}
const proj=geoAlbersUsa().scale(1300).translate([487.5,305])
const G={'electricity-generation':'Power','oil-and-gas-production':'Oil and gas','oil-and-gas-transport':'Oil and gas','oil-and-gas-refining':'Oil and gas','coal-mining':'Coal mining','chemicals':'Chemicals','other-chemicals':'Chemicals','petrochemical-steam-cracking':'Chemicals','iron-and-steel':'Metals','other-metals':'Metals','aluminum':'Metals','copper-mining':'Metals','iron-mining':'Metals','cement':'Cement, lime, glass','lime':'Cement, lime, glass','glass':'Cement, lime, glass'}
const groups=[...new Set(Object.values(G))], n=(x,k=0)=>x==null?null:+(+x).toFixed(k)
const m={}; for(const r of R('monthly')){const k=r.m+'|'+G[r.s]; m[k]??=[r.m.slice(0,7),groups.indexOf(G[r.s]),0,0,0,0]; m[k][2]+=+r.rep; m[k][3]+=+r.ass; m[k][r.o===-1?5:4]+=+r.un}
const pl={}; let lost=0; for(const r of R('plants')){let q=pl[r.k]; if(!q){const xy=proj([r.lo,r.la]); if(!xy){lost++;continue} q=pl[r.k]=[r.n,groups.indexOf(G[r.s]),n(xy[0],1),n(xy[1],1),r.w,[0,0,0,0,0]]} q[5][r.y-2021]=n(r.e); if(r.y===2025)q[4]=r.w}
const mk=Object.fromEntries(R('market').map(r=>[r.company_id+'|'+r.emissions_year,r])), co={}
for(const r of R('league')){const q=co[r.company_id]??={t:r.ticker,n:r.company_name,s:r.sector_name,f:r.scope_fit,y:[]}; const k=mk[r.company_id+'|'+r.year], ok=k&&k.price_status==='ok'
 q.y[r.year-2021]=[n(r.emissions_reported_tco2e),n(r.emissions_assumed_tco2e),n(r.emissions_change,4),n(r.carbon_intensity,1),n(r.sector_percentile,3),r.sector_peers,r.intensity_status,ok?n(k.next_year_return,2):null,ok?n(k.next_year_volatility,2):null,n(r.revenue_usd/1e9,2),r.plants]}
const nm=new Map(R('company').filter(c=>c.is_listed).map((c)=>[c.company_name,c.company_id]));const S=R('status')[0], out={status:{release:S.climate_trace_release,emissions:S.emissions_until.slice(0,7),prices:S.prices_until,loaded:S.loaded_at_utc.slice(0,10)},groups,map,
 months:Object.values(m).map(r=>[r[0],r[1],...r.slice(2).map(x=>Math.round(x))]), plants:Object.values(pl), sources:R('plants_all')[4].n, companies:Object.values(co),
 comparison:R('comparison').map(r=>[r.year,n(r.portfolio_intensity,1),n(r.benchmark_intensity,1),n(r.difference,4),n(r.portfolio_covered_pct,1),n(r.benchmark_covered_pct,1)]),
 sectors:R('psector').map(r=>[r.portfolio_name[1]==='y'?'b':'p',r.year,r.sector_name,r.companies,n(r.weight,4),n(r.contribution,1),n(r.sector_intensity,1)]),
 holdings:R('holding').filter(r=>r.contribution!=null).map(r=>[r.portfolio_name[1]==='y'?'b':'p',r.year,r.ticker,r.company_name,n(r.weight,4),n(r.contribution,1),n(r.contribution_share,4)])}
const j=JSON.stringify(out); fs.writeFileSync(new URL('../site/data.json',import.meta.url),j); console.log(j.length,'lost',lost,out.plants.length,JSON.stringify(map).length,out.months.length,out.companies.length)
