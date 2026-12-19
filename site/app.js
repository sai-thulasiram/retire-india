{
/* RetireWhere (retirewhere.in): client. All scoring with user weights happens here, from data/towns.json. */
const REPO = 'https://github.com/sai-thulasiram/retire-india';
const MONTHS = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
const PILLARS = {
  air:        {label:'Clean air',          what:'Average AQI, days a year above 200 ("Poor" or worse) and the worst month, from CPCB daily bulletins. A town needs at least 6 months of readings within a 12-month window. Normally that is the latest 12 months; for monitors that report patchily or have stopped, it is their most recent well-covered year (within the last 4 years), shown with its dates.'},
  safety:     {label:'Safety',             what:'Police-registered crime per lakh people in the town\'s district, NCRB 2023 and 2024: violent crime (murder, rape, kidnapping, robbery) and property crime (theft, burglary). Census 2011 population base.'},
  crowding:   {label:'Less crowded',       what:'Interim: city population from GeoNames (smaller scores higher). Will be replaced by satellite population density.'},
  healthcare: {label:'Healthcare nearby',  what:'Hospitals mapped in OpenStreetMap within 15 km and 30 km of the town centre, and the distance to the nearest one. OpenStreetMap coverage varies by town; accreditation (NABH) and PM-JAY lists come next.'},
  airport:    {label:'Airport nearby',     what:'Straight-line distance to the nearest airport with scheduled flights, and to the nearest major hub airport, from OurAirports. Road distance is longer, especially in hills.'},
  climate:    {label:'Comfortable climate',what:'From 2024-2025 daily weather (Open-Meteo): days a year at 38 °C or hotter, days when it feels like 40 °C or more (humid heat), and nights at 8 °C or colder.'},
  cost:       {label:'Lower cost',         what:'Monthly budget range for a retired couple: rent, food, utilities, help, transport, health insurance. Each figure carries its source and date.'},
};
const REGION = {
  'North':['Delhi','Haryana','Punjab','Chandigarh','Himachal Pradesh','Jammu and Kashmir','Ladakh','Uttarakhand','Uttar Pradesh','Rajasthan'],
  'South':['Karnataka','Kerala','Tamil Nadu','Andhra Pradesh','Telangana','Puducherry'],
  'East':['West Bengal','Odisha','Bihar','Jharkhand'],
  'West':['Maharashtra','Gujarat','Goa','Dadra and Nagar Haveli and Daman and Diu'],
  'Central':['Madhya Pradesh','Chhattisgarh'],
  'North-East':['Assam','Meghalaya','Mizoram','Manipur','Nagaland','Tripura','Arunachal Pradesh','Sikkim'],
};
const regionOf = s => Object.keys(REGION).find(r => REGION[r].includes(s)) || '';

const $ = s => document.querySelector(s);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt = n => n == null ? '–' : Number(n).toLocaleString('en-IN');
const lakh = n => n >= 1e5 ? (n/1e5).toLocaleString('en-IN',{maximumFractionDigits:1}) + ' lakh' : fmt(n);
const store = {get(k,d){try{const v=localStorage.getItem(k);return v?JSON.parse(v):d}catch{return d}}, set(k,v){try{localStorage.setItem(k,JSON.stringify(v))}catch{}}};

let DATA, TOWNS = [], AVAIL = [], LIVE = [];
const S = {
  weights: Object.assign({air:2, safety:2, healthcare:2, airport:2, crowding:2, climate:2, cost:2}, store.get('rm.weights', {})),
  q:'', maxAqi:220, size:0, maxAir:0, regions:new Set(), compare: store.get('rm.compare', []), hot:null,
};
let map, mapReady = false, popup;

/* ---------- scoring ---------- */
const pscore = (t,p) => t.pillars[p] ? t.pillars[p].score : null;
const complete = t => LIVE.every(p => pscore(t,p) != null);
const missingLive = t => LIVE.filter(p => pscore(t,p) == null);
// Only towns with every live measure get an overall score: a town is never ranked on less evidence.
function overall(t){
  if (!complete(t)) return null;
  let num=0, den=0;
  for (const p of LIVE){ const w=S.weights[p]; if (w>0){ num+=pscore(t,p)*w; den+=w; } }
  return den ? Math.round(num/den) : null;
}
function filtered(){
  const q = S.q.trim().toLowerCase();
  return TOWNS.filter(t =>
    (!q || t.name.toLowerCase().includes(q) || (t.state||'').toLowerCase().includes(q)) &&
    (S.maxAqi >= 220 || t.pillars.air.mean_aqi <= S.maxAqi) &&
    (!S.size || (t.pillars.crowding.population != null && t.pillars.crowding.population < S.size)) &&
    (!S.maxAir || (t.pillars.airport && t.pillars.airport.km <= S.maxAir)) &&
    (!S.regions.size || S.regions.has(regionOf(t.state)))
  ).map(t => ({t, o: overall(t)})).sort((a,b) => (b.o??-1) - (a.o??-1) || a.t.name.localeCompare(b.t.name));
}

/* ---------- finder ---------- */
function renderWeights(){
  const soon = Object.keys(PILLARS).filter(p => !LIVE.includes(p));
  $('#weights').innerHTML = LIVE.map(p => { const w = S.weights[p]; return `<div class="w">
      <label for="w-${p}">${esc(PILLARS[p].label)}</label><output id="wo-${p}">${['Ignore','Low','Medium','High','Top'][w]}</output>
      <input id="w-${p}" type="range" min="0" max="4" step="1" value="${w}" data-p="${p}"></div>`; }).join('')
    + (soon.length ? `<p class="soon">Coming next: ${soon.map(p => esc(PILLARS[p].label.toLowerCase())).join(', ')}.</p>` : '');
}
function renderList(){
  const rows = filtered(), ranked = rows.filter(r => r.o != null), partial = rows.filter(r => r.o == null);
  $('#count').textContent = `${ranked.length} ranked towns match` + (partial.length ? ` · ${partial.length} with missing data listed below` : '');
  const row = ({t,o}, i) => `<li><a class="row" data-id="${esc(t.id)}" href="/town/${esc(t.id)}/">
      <span class="rank">${o != null ? i+1 : ''}</span>
      <span><strong>${esc(t.name)}</strong><small>${esc(t.state||'State not confirmed')} · AQI ${fmt(t.pillars.air.mean_aqi)}${t.pillars.air.stale ? ' (to ' + esc((t.pillars.air.window_end||'').slice(0,7)) + ')' : ''}${t.pillars.airport ? ' · airport ' + fmt(t.pillars.airport.km) + ' km' : ''}${o == null ? ' · missing ' + esc(missingLive(t).map(p => PILLARS[p].label.toLowerCase()).join(', ')) : ''}</small></span>
      <span class="score ${o == null ? 'na' : ''}" aria-label="${o == null ? 'Not ranked: missing data' : 'Score ' + o}">${o ?? '–'}</span></a></li>`;
  $('#list').innerHTML = (ranked.map(row).join('')
    || '<li class="muted" style="padding:1rem 0">No ranked town meets every must-have. Try relaxing the AQI limit, airport distance or town size.</li>')
    + (partial.length ? `<li class="listsep">Not enough data to rank (${partial.length})</li>` + partial.map(row).join('') : '');
  updateMap(rows);
}
function announce(msg){ const sr=$('#sr'); sr.textContent=''; setTimeout(()=>sr.textContent=msg, 50); }

/* ---------- retirement profiles (presets for the sliders) ---------- */
const PROFILES = {
  'Balanced':           {air:2, safety:2, healthcare:2, airport:2, crowding:2, climate:2, cost:2},
  'Clean air & quiet':  {air:4, safety:2, healthcare:2, airport:1, crowding:4, climate:2, cost:2},
  'Healthcare first':   {air:2, safety:2, healthcare:4, airport:2, crowding:1, climate:2, cost:2},
  'Safe & peaceful':    {air:3, safety:4, healthcare:2, airport:1, crowding:3, climate:2, cost:2},
  'Close to an airport':{air:2, safety:2, healthcare:3, airport:4, crowding:1, climate:2, cost:2},
  'Returning NRI':      {air:2, safety:3, healthcare:3, airport:4, crowding:2, climate:2, cost:1},
};
function applyProfile(name){
  Object.assign(S.weights, PROFILES[name]); store.set('rm.weights', S.weights); store.set('rm.profile', name);
  renderWeights(); renderProfiles(); renderList(); announce(`${name} profile applied. ${$('#count').textContent}`); track('profile', {name});
}
function renderProfiles(){
  const cur = store.get('rm.profile', '');
  $('#profiles').innerHTML = Object.keys(PROFILES).map(n => `<button class="chip" type="button" data-profile="${esc(n)}" aria-pressed="${n === cur}">${esc(n)}</button>`).join('');
}

/* ---------- map ---------- */
const phone = () => matchMedia('(max-width:900px)').matches;
// Never pass large camera padding: MapLibre keeps it and then skips tiles. Instead widen the bounds
// so India lands in the part of the map not covered by the panel (desktop) or bottom sheet (phone).
const INDIA = [68, 6.5, 97.5, 36.5];
function viewBounds(){
  let [w,s,e,n] = INDIA;
  const el = $('#map'), W = el.clientWidth || innerWidth, H = el.clientHeight || innerHeight;
  return [[w,s],[e,n]];
}
const camOffset = () => [0,0];
const fitIndia = () => mapReady && map.fitBounds(viewBounds(), {padding:20, duration:400});
const BLANK = {version:8, sources:{}, layers:[{id:'bg', type:'background', paint:{'background-color':'#10161d'}}]};
function initMap(){
  if (!window.maplibregl){ $('#mapNote').hidden=false; $('#mapNote').textContent='The map library could not load. The ranked list still works.'; return; }
  // Towns are drawn as soon as the style is in ('style.load'), not after base tiles ('load'):
  // India-wide vector tiles are 0.5-1.4 MB each and can take 10-20 s on slow connections.
  // Fall back to a plain background only if the style itself cannot be fetched.
  let fellBack = false, styled = false;
  const note = msg => { $('#mapNote').hidden = !msg; $('#mapNote').textContent = msg || ''; };
  const make = style => {
    map = new maplibregl.Map({container:'map', style, bounds:viewBounds(), fitBoundsOptions:{padding:20}, attributionControl:{compact:true}});
    map.addControl(new maplibregl.NavigationControl({showCompass:false}), 'top-right');
    map.once('style.load', () => { styled = true; onLoad(); });
    map.once('idle', () => { if (!fellBack) note(''); });
    map.on('error', () => { if (styled || fellBack) return; fellBack = true; map.remove(); fallback(); });
  };
  const fallback = () => { note('Base map unavailable, so towns are drawn on a plain background. Zoom and click still work.'); make(BLANK); };
  make('https://tiles.openfreemap.org/styles/dark');
  setTimeout(() => { if (!styled && !fellBack){ fellBack = true; try{ map.remove() }catch{} fallback(); } }, 12000);
  setTimeout(() => { if (styled && !fellBack && !map.loaded()) note('Loading the base map…'); }, 2500);
  window.__blank = () => fellBack;
}
function onLoad(){
  mapReady = true;
  map.resize(); map.fitBounds(viewBounds(), {padding:20, duration:0});
  // Draw no political boundaries: India's must follow Survey of India data, which these tiles do not.
  for (const l of map.getStyle().layers || []) if (/boundary|admin/i.test(l.id)) map.removeLayer(l.id);
  map.addSource('towns', {type:'geojson', data:{type:'FeatureCollection', features:[]}});
  map.addLayer({id:'towns', type:'circle', source:'towns', paint:{
    'circle-radius':['interpolate',['linear'],['zoom'],4,['interpolate',['linear'],['get','rank'],0,9,1,4],8,12],
    'circle-color':['case',['get','ranked'],['interpolate',['linear'],['get','score'],0,'#f0a030',50,'#6b7f99',100,'#61c0bf'],'rgba(0,0,0,0)'],
    'circle-stroke-color':['case',['get','ranked'],'#12161b','#9aa7b4'],'circle-stroke-width':['case',['get','ranked'],1,1.5], 'circle-opacity':.95}});
  map.addLayer({id:'hot', type:'circle', source:'towns', filter:['==',['get','id'],''], paint:{
    'circle-radius':13,'circle-color':'rgba(0,0,0,0)','circle-stroke-color':'#ffffff','circle-stroke-width':2.5}});
  popup = new maplibregl.Popup({closeButton:false, offset:12});
  map.on('mousemove','towns', e => { map.getCanvas().style.cursor='pointer'; const f=e.features[0].properties;
    popup.setLngLat(e.lngLat).setHTML(`<strong>${esc(f.name)}</strong><br>${f.ranked ? 'Score ' + esc(f.score) : 'Not ranked: missing data'} · AQI ${esc(f.aqi)}`).addTo(map); });
  map.on('mouseleave','towns', () => { map.getCanvas().style.cursor=''; popup.remove(); });
  map.on('click','towns', e => { location.href = '/town/' + e.features[0].properties.id + '/'; });
  if (window.__blank && window.__blank()) refLabels();
  renderList();
}
function refLabels(){
  // No base map: label the 14 most populous towns so people can orient themselves.
  [...TOWNS].sort((a,b) => b.pillars.crowding.population - a.pillars.crowding.population).slice(0,14).forEach(t => {
    const el = document.createElement('span'); el.className = 'reflabel'; el.textContent = t.name;
    new maplibregl.Marker({element:el, anchor:'left', offset:[9,0]}).setLngLat([t.lon,t.lat]).addTo(map);
  });
}
function updateMap(rows){
  if (!mapReady) return;
  const n = Math.max(rows.length-1, 1);
  map.getSource('towns').setData({type:'FeatureCollection', features: rows.map(({t,o},i) => ({type:'Feature',
    geometry:{type:'Point', coordinates:[t.lon,t.lat]},
    properties:{id:t.id, name:t.name, score:o ?? 0, ranked: o != null, aqi:t.pillars.air.mean_aqi, rank:i/n}}))});
}
function setHot(id){
  S.hot = id;
  document.querySelectorAll('.row.hot').forEach(r=>r.classList.remove('hot'));
  if (id) document.querySelector(`.row[data-id="${CSS.escape(id)}"]`)?.classList.add('hot');
  if (mapReady) map.setFilter('hot', ['==',['get','id'], id || '']);
}

/* ---------- town page ---------- */
const CAT = [[50,'#2e9e5b','Good'],[100,'#8cc63f','Satisfactory'],[200,'#e6c200','Moderate'],[300,'#f28c28','Poor'],[400,'#e0402a','Very poor'],[500,'#a51d1d','Severe']];
const cat = v => CAT.find(c => v <= c[0]) || CAT[5];
function townPage(id){
  const t = TOWNS.find(x => x.id === id);
  const el = $('#view-town');
  if (!t){ el.innerHTML = `<a class="back" href="#map">← Back to all towns</a><h1>Town not found</h1>`; return; }
  const o = overall(t), a = t.pillars.air, c = t.pillars.crowding;
  const missing = Object.keys(PILLARS).filter(p => !t.pillars[p]);
  const inCmp = S.compare.includes(t.id);
  el.innerHTML = `
    <a class="back" href="#map">← Back to all towns</a>
    <div class="townhead">
      <div><h1>${esc(t.name)}</h1><p class="muted" style="margin:.3rem 0 0">${esc(t.state || 'State not confirmed')}${t.state ? ' · ' + esc(regionOf(t.state)) + ' India' : ''}</p></div>
      <div class="overall">${o ?? '–'}<small>overall, with your weights</small></div>
    </div>
    <div class="actions">
      <button class="btn ${inCmp?'':'primary'}" id="cmpBtn" type="button">${inCmp ? 'Remove from compare' : 'Add to compare'}</button>
      <a class="btn" href="#map" id="onMap">Show on map</a>
      <a class="btn" href="${REPO}/issues/new?title=${encodeURIComponent('Correction: ' + t.name)}">Report a correction</a>
    </div>
    <div class="grid2">
      <div class="card"><h2 style="margin-top:0">Scores</h2><div class="bars">${Object.entries(PILLARS).map(([p,m]) => {
        const s = pscore(t,p); return s==null
          ? `<div class="bar na"><span>${esc(m.label)}</span><span class="t"></span><b class="muted">–</b></div>`
          : `<div class="bar"><span>${esc(m.label)}</span><span class="t"><i style="width:${s}%"></i></span><b>${s}</b></div>`; }).join('')}</div>
        <p class="muted" style="font-size:.85rem;margin:.8rem 0 0">100 = best of the ${TOWNS.length} towns listed.${missing.length ? ' Not yet scored here: ' + missing.map(p=>PILLARS[p].label.toLowerCase()).join(', ') + '.' : ''}</p></div>
      <div class="card"><h2 style="margin-top:0">Air quality by month <span class="tag">measured</span></h2>
        <div class="fig" id="airFig" role="img" aria-label="Average AQI for each month in ${esc(t.name)}"></div>
        <p class="muted" style="font-size:.85rem;margin:.4rem 0 0">Monthly average of CPCB daily AQI, ${esc(DATA.meta.air.profile_years)} years to ${esc(DATA.meta.air.window_end)}. Colours follow the CPCB AQI categories.</p></div>
    </div>
    <div class="grid2">
      <div><h2>Air facts</h2><table class="facts"><tbody>
        <tr><th>Average AQI, latest 12 months</th><td class="n">${fmt(a.mean_aqi)} <span class="tag">${esc(cat(a.mean_aqi)[2])}</span></td></tr>
        <tr><th>Days a year above AQI 200</th><td class="n">${fmt(a.bad_days)}</td></tr>
        <tr><th>Worst month (3-year average)</th><td class="n">${a.worst_month ? MONTHS[a.worst_month-1] : '–'}, AQI ${fmt(a.worst_month_aqi)}</td></tr>
        <tr><th>Days with a reading</th><td class="n">${fmt(a.coverage_days)} of 365</td></tr>
        <tr><th>Period</th><td class="n">${esc(DATA.meta.air.window_start)} to ${esc(DATA.meta.air.window_end)}</td></tr>
      </tbody></table><p class="muted" style="font-size:.85rem">Source: <a href="${esc(DATA.meta.sources.air.url)}">${esc(DATA.meta.sources.air.name)}</a>. Most towns have one monitor.</p></div>
      <div><h2>Town size</h2><table class="facts"><tbody>
        <tr><th>Population (city)</th><td class="n">${lakh(c.population)}</td></tr>
        <tr><th>Coordinates</th><td class="n">${t.lat.toFixed(3)}, ${t.lon.toFixed(3)}</td></tr>
      </tbody></table><p class="muted" style="font-size:.85rem">Source: <a href="${esc(DATA.meta.sources.geo.url)}">GeoNames</a>. A stand-in for crowding until density data is added.</p></div>
    </div>
    ${safetyBlock(t)}
    <div class="grid2">${healthBlock(t)}${airportBlock(t)}</div>
    ${climateBlock(t)}
    <h2>Cost of living</h2>
    <div class="gap">Monthly budgets are being collected town by town. We show a gap rather than an estimate. <a href="#method">How this will be measured</a>.</div>
    <h2>Similar towns</h2>
    <div class="chips">${similar(t).map(s => `<a class="chip" href="#town-${esc(s.id)}">${esc(s.name)}</a>`).join('')}</div>`;
  $('#cmpBtn').onclick = () => { toggleCompare(t.id); townPage(id); };
  $('#onMap').onclick = () => { setTimeout(() => { setHot(t.id); if (mapReady) map.flyTo({center:[t.lon,t.lat], zoom:7, offset:camOffset()}); }, 50); };
  drawAir(a.monthly);
  if (t.pillars.climate) drawTemp(t.pillars.climate.tmax_monthly, t.pillars.climate.tmin_monthly);
  track('town_view', {town: t.name, state: t.state || ''});
  document.title = `${t.name}: retire there? · RetireWhere`;
}
function safetyBlock(t){
  const z = t.pillars.safety;
  if (!z) return `<h2>Safety</h2><div class="gap">This town could not be placed in an NCRB district yet.</div>`;
  if (z.violent_rate == null) return `<h2>Safety <span class="tag">registered crime</span></h2><div class="gap">${esc(z.note)} (${esc(z.district)} district). We show a gap rather than borrow another district's rate.</div>`;
  const nat = med('violent_rate'), natP = med('property_rate');
  return `<h2>Safety <span class="tag">registered crime</span></h2>
    <div class="grid2" style="margin-top:0"><div><table class="facts"><tbody>
      <tr><th>District</th><td class="n">${esc(z.district)}</td></tr>
      <tr><th>Violent crime per lakh a year<br><small class="muted">murder, rape, kidnapping, robbery</small></th><td class="n">${fmt(z.violent_rate)} <span class="tag">median town ${fmt(nat)}</span></td></tr>
      <tr><th>Property crime per lakh a year<br><small class="muted">theft, burglary</small></th><td class="n">${fmt(z.property_rate)} <span class="tag">median town ${fmt(natP)}</span></td></tr>
      <tr><th>Murders per lakh a year</th><td class="n">${fmt(z.murder_rate)}</td></tr>
      <tr><th>Years</th><td class="n">${esc(z.years)} average</td></tr>
    </tbody></table></div>
    <div class="muted" style="font-size:.9rem"><p style="margin-top:0">These are cases <strong>registered</strong> by police across the whole district, not the town alone. Districts where people report readily and police register every complaint can look worse than places where crime goes unreported.</p>
    <p>Rates use Census 2011 population, so fast-growing districts look worse than they are. Source: <a href="${esc(DATA.meta.sources.safety.url)}">NCRB Crime in India</a>.</p></div></div>`;
}
function climateBlock(t){
  const c = t.pillars.climate;
  if (!c) return `<h2>Climate</h2><div class="gap">Weather history for this town is being collected. Until then this town is ranked without it.</div>`;
  return `<h2>Climate <span class="tag">2024-2025 weather</span></h2>
    <div class="grid2" style="margin-top:0"><div><table class="facts"><tbody>
      <tr><th>Days a year at 38 °C or hotter</th><td class="n">${fmt(c.hot_days)}</td></tr>
      <tr><th>Days that feel like 40 °C or more<br><small class="muted">heat plus humidity</small></th><td class="n">${fmt(c.heat_stress_days)}</td></tr>
      <tr><th>Nights at 8 °C or colder</th><td class="n">${fmt(c.cold_nights)}</td></tr>
      <tr><th>Rain a year</th><td class="n">${fmt(c.rain_mm)} mm</td></tr>
    </tbody></table><p class="note">Source: <a href="https://open-meteo.com/">Open-Meteo</a> historical weather, ${esc(c.period || '2024-2025')}. Two recent years, so one unusual year can shift the numbers.</p></div>
    <div class="card"><h3 style="margin:0">Average daily <span style="color:#f0a030">high</span> and <span style="color:#61c0bf">low</span> by month</h3><div class="fig" id="tempFig" role="img" aria-label="Monthly average high and low temperature in ${esc(t.name)}"></div></div></div>`;
}
let tempRO;
function drawTemp(hi, lo){
  const box = $('#tempFig'); if (!box || !hi) return;
  const draw = () => {
    if (box.clientWidth < 120) return;
    const W = box.clientWidth, H = box.clientHeight, L = 30, B = 24, T = 10;
    const all = [...hi, ...lo].filter(v => v != null), mn = Math.floor(Math.min(0, ...all) / 10) * 10, mx = Math.ceil(Math.max(40, ...all) / 10) * 10;
    const x = i => L + (W - L - 10) * (i + .5) / 12, y = v => T + (H - T - B) * (1 - (v - mn) / (mx - mn));
    const line = (vs, col) => `<polyline fill="none" stroke="${col}" stroke-width="2" points="${vs.map((v,i) => v == null ? '' : x(i) + ',' + y(v)).join(' ')}"/>` +
      vs.map((v,i) => v == null ? '' : `<circle cx="${x(i)}" cy="${y(v)}" r="3" fill="${col}"><title>${MONTHS[i]}: ${v} °C</title></circle>`).join('');
    const ticks = []; for (let v = mn; v <= mx; v += 10) ticks.push(v);
    box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" aria-hidden="true">
      ${ticks.map(v => `<line x1="${L}" x2="${W}" y1="${y(v)}" y2="${y(v)}" stroke="currentColor" stroke-opacity=".15"/><text x="${L-6}" y="${y(v)+4}" text-anchor="end" font-size="11" fill="currentColor">${v}°</text>`).join('')}
      ${mx >= 38 ? `<line x1="${L}" x2="${W}" y1="${y(38)}" y2="${y(38)}" stroke="#f0a030" stroke-dasharray="4 4"/><text x="${W-4}" y="${y(38)-4}" text-anchor="end" font-size="11" fill="#f0a030">38°</text>` : ''}
      ${line(hi, '#f0a030')}${line(lo, '#61c0bf')}
      ${MONTHS.map((m,i) => `<text x="${x(i)}" y="${H-6}" text-anchor="middle" font-size="11" fill="currentColor">${W < 420 ? m[0] : m}</text>`).join('')}
    </svg>`;
  };
  tempRO?.disconnect(); tempRO = new ResizeObserver(draw); tempRO.observe(box);
}
function healthBlock(t){
  const h = t.pillars.healthcare;
  if (!h) return `<div><h2>Healthcare</h2><div class="gap">Hospital data for this town is being collected from OpenStreetMap. Until then this town is ranked without it.</div></div>`;
  return `<div><h2>Healthcare <span class="tag">mapped hospitals</span></h2><table class="facts"><tbody>
      <tr><th>Hospitals within 15 km</th><td class="n">${fmt(h.hospitals_15km)}</td></tr>
      <tr><th>Hospitals within 30 km</th><td class="n">${fmt(h.hospitals_30km)}</td></tr>
      <tr><th>Nearest hospital</th><td class="n">${h.nearest_km == null ? '–' : fmt(h.nearest_km) + ' km'}</td></tr>
    </tbody></table>
    ${h.nearby && h.nearby.length ? `<p class="note" style="margin:.6rem 0 .2rem">Nearest named hospitals</p><ul class="note" style="margin:0;padding-left:1.1rem">${h.nearby.slice(0,6).map(x => `<li>${esc(x.name)} · ${fmt(x.km)} km</li>`).join('')}</ul>` : ''}
    <p class="note">Hospitals mapped in <a href="https://www.openstreetmap.org/">OpenStreetMap</a>${h.as_of ? ', collected ' + esc(h.as_of) : ''}. Coverage varies by town; this counts facilities, not quality.</p></div>`;
}
function airportBlock(t){
  const a = t.pillars.airport;
  if (!a) return '';
  return `<div><h2>Airport <span class="tag">straight-line</span></h2><table class="facts"><tbody>
      <tr><th>Nearest airport with flights</th><td class="n">${fmt(a.km)} km<br><small class="muted">${esc(a.name)} (${esc(a.iata)})</small></td></tr>
      <tr><th>Nearest major airport</th><td class="n">${a.major_km == null ? '–' : fmt(a.major_km) + ' km'}<br><small class="muted">${esc(a.major_name || '')}${a.major_iata ? ' (' + esc(a.major_iata) + ')' : ''}</small></td></tr>
    </tbody></table>
    <p class="note">Distances are in a straight line from the town centre; by road they are longer. Source: <a href="https://ourairports.com/countries/IN/">OurAirports</a>, airports with scheduled flights.</p></div>`;
}
function med(k){ const v = TOWNS.map(t => t.pillars.safety && t.pillars.safety[k]).filter(x => x != null).sort((a,b)=>a-b); return v.length ? v[Math.floor(v.length/2)] : null; }
function similar(t){
  // Compare on the scores both towns have (data fills in at different times), at least three.
  const ps = AVAIL.filter(p => pscore(t,p) != null);
  return TOWNS.filter(x => x.id !== t.id)
    .map(x => { const sh = ps.filter(p => pscore(x,p) != null); return {x, n: sh.length, d: sh.reduce((s,p) => s + (pscore(x,p)-pscore(t,p))**2, 0) / Math.max(sh.length,1)}; })
    .filter(r => r.n >= Math.min(3, ps.length)).sort((a,b) => a.d-b.d).slice(0,5).map(r => r.x);
}
let airRO;
function drawAir(vals){
  const box = $('#airFig'); if (!box) return;
  const draw = () => {
    if (box.clientWidth < 120) return;
    const W = box.clientWidth, H = box.clientHeight, L = 34, B = 24, T = 8, max = Math.max(150, ...vals.filter(v=>v!=null)) * 1.1;
    const bw = (W-L-6)/12, y = v => T + (H-T-B) * (1 - v/max);
    const ticks = [50,100,200,300].filter(v => v < max);
    box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" aria-hidden="true">
      ${ticks.map(v => `<line x1="${L}" x2="${W}" y1="${y(v)}" y2="${y(v)}" stroke="currentColor" stroke-opacity=".15"/><text x="${L-6}" y="${y(v)+4}" text-anchor="end" font-size="11" fill="currentColor" opacity=".7">${v}</text>`).join('')}
      ${vals.map((v,i) => v==null ? '' : `<rect x="${L+i*bw+bw*.15}" y="${y(v)}" width="${bw*.7}" height="${H-B-y(v)}" rx="3" fill="${cat(v)[1]}"><title>${MONTHS[i]}: AQI ${v}</title></rect>`).join('')}
      ${vals.map((v,i) => `<text x="${L+i*bw+bw/2}" y="${H-6}" text-anchor="middle" font-size="11" fill="currentColor" opacity=".75">${W<420 ? MONTHS[i][0] : MONTHS[i]}</text>`).join('')}
    </svg>`;
  };
  airRO?.disconnect(); airRO = new ResizeObserver(draw); airRO.observe(box);
}

/* ---------- compare ---------- */
function toggleCompare(id){
  track('compare_toggle', {town: id});
  const i = S.compare.indexOf(id);
  if (i >= 0) S.compare.splice(i,1); else { if (S.compare.length >= 3) S.compare.shift(); S.compare.push(id); }
  store.set('rm.compare', S.compare); $('#cmpCount').textContent = S.compare.length;
}
function comparePage(){
  const el = $('#view-compare'), ts = S.compare.map(id => TOWNS.find(t => t.id===id)).filter(Boolean);
  if (!ts.length){ el.innerHTML = `<h1>Compare towns</h1><p class="lead">Add up to three towns from their pages to see them side by side.</p><a class="btn primary" href="#map">Find towns</a>`; return; }
  if (location.hash.slice(1) !== 'compare/' + ts.map(t => t.id).join('/')) history.replaceState(null, '', '#compare/' + ts.map(t => t.id).join('/'));
  const rows = [
    ['Overall (your weights)', t => overall(t), 'max'],
    ...AVAIL.map(p => [PILLARS[p].label + ' score', t => pscore(t,p), 'max']),
    ['Average AQI', t => t.pillars.air.mean_aqi, 'min'],
    ['Days above AQI 200', t => t.pillars.air.bad_days, 'min'],
    ['Worst month AQI', t => t.pillars.air.worst_month_aqi, 'min'],
    ['Violent crime per lakh (district)', t => t.pillars.safety && t.pillars.safety.violent_rate, 'min'],
    ['Property crime per lakh (district)', t => t.pillars.safety && t.pillars.safety.property_rate, 'min'],
    ['Nearest airport (km)', t => t.pillars.airport && t.pillars.airport.km, 'min'],
    ['Nearest major airport (km)', t => t.pillars.airport && t.pillars.airport.major_km, 'min'],
    ['Hospitals within 15 km', t => t.pillars.healthcare && t.pillars.healthcare.hospitals_15km, 'max'],
    ['Days at 38 °C or hotter', t => t.pillars.climate && t.pillars.climate.hot_days, 'min'],
    ['Days feeling 40 °C or more', t => t.pillars.climate && t.pillars.climate.heat_stress_days, 'min'],
    ['Population', t => t.pillars.crowding.population, 'min', lakh],
  ];
  const share = location.origin + '/#compare/' + ts.map(t => t.id).join('/');
  el.innerHTML = `<h1>Compare towns</h1><p class="lead">Best value in each row is highlighted. Scores use your current weights. Towns missing a measure show no overall score.</p>
    <div class="actions"><button class="btn primary" id="copyCmp" type="button">Copy link to this comparison</button><span class="note" id="copyMsg" role="status"></span></div>
    <div class="scroll"><table class="cmp"><thead><tr><th></th>${ts.map(t => `<th><a href="/town/${esc(t.id)}/">${esc(t.name)}</a><br><button class="link" data-rm="${esc(t.id)}" type="button">Remove</button></th>`).join('')}</tr></thead>
    <tbody>${rows.map(([label,f,best,show]) => { const vs = ts.map(f), ok = vs.filter(v=>v!=null), b = ok.length>1 ? (best==='max'?Math.max(...ok):Math.min(...ok)) : null;
      return `<tr><td>${esc(label)}</td>${vs.map(v => `<td class="${v!=null && v===b?'best':''}">${v==null?'–':(show?show(v):fmt(v))}</td>`).join('')}</tr>`; }).join('')}</tbody></table></div>`;
  el.querySelectorAll('[data-rm]').forEach(b => b.onclick = () => { toggleCompare(b.dataset.rm); comparePage(); });
  $('#copyCmp').onclick = async () => { try { await navigator.clipboard.writeText(share); $('#copyMsg').textContent = 'Link copied: ' + share; }
    catch { $('#copyMsg').textContent = share; } track('compare_share', {towns: ts.length}); };
}

/* ---------- method ---------- */
function methodPage(){
  $('#methodPillars').innerHTML = Object.entries(PILLARS).map(([p,m]) => `<h3>${esc(m.label)} ${AVAIL.includes(p) ? '<span class="tag">live</span>' : '<span class="tag">being added</span>'}</h3><p>${esc(m.what)}</p>`).join('');
  $('#sources').innerHTML = Object.values(DATA.meta.sources).map(s => `<li><a href="${esc(s.url)}">${esc(s.name)}</a> <span class="muted">(${esc(s.licence)})</span></li>`).join('');
  $('#buildInfo').textContent = `Data built ${DATA.meta.generated}. Air window ${DATA.meta.air.window_start} to ${DATA.meta.air.window_end}. ${DATA.meta.town_count} towns scored; ${DATA.meta.review_count} more are waiting for a location check.`;
}

/* ---------- analytics (only if a gtag snippet was injected at deploy) ---------- */
function track(name, params){ try { if (window.gtag) window.gtag('event', name, params || {}); } catch {} }

/* ---------- routing ---------- */
function route(){
  const h = location.hash.slice(1) || 'map';
  if (h.startsWith('town-')) { location.replace('/town/' + h.slice(5) + '/'); return; }
  if (h.startsWith('compare/')) {   // shareable: #compare/mysuru/coimbatore/udupi
    const ids = h.split('/').slice(1).filter(id => TOWNS.some(t => t.id === id)).slice(0,3);
    if (ids.length) { S.compare = ids; store.set('rm.compare', ids); $('#cmpCount').textContent = ids.length; }
  }
  const view = h.startsWith('compare') ? 'compare' : (['map','method'].includes(h) ? h : 'map');
  for (const v of ['map','town','compare','method']) $('#view-'+v).hidden = v !== view;
  document.querySelectorAll('.nav a').forEach(a => a.dataset.view===view ? a.setAttribute('aria-current','page') : a.removeAttribute('aria-current'));
  document.title = 'RetireWhere: where to retire in India';
  if (view === 'compare') comparePage();
  if (view === 'method') methodPage();
  if (view === 'map' && mapReady) setTimeout(() => map.resize(), 0);
  track('page_view', {page_location: location.href, page_title: document.title});
  if (view !== 'map') scrollTo(0,0);
}

/* ---------- events ---------- */
function bind(){
  $('#profiles').addEventListener('click', e => { const n = e.target.dataset.profile; if (n) applyProfile(n); });
  $('#weights').addEventListener('input', e => { const p=e.target.dataset.p; if(!p) return; S.weights[p]=+e.target.value; store.set('rm.profile',''); document.querySelectorAll('[data-profile]').forEach(b=>b.setAttribute('aria-pressed','false'));
    $('#wo-'+p).textContent=['Ignore','Low','Medium','High','Top'][S.weights[p]]; store.set('rm.weights',S.weights); renderList(); announce($('#count').textContent + ', ranking updated'); });
  $('#weights').addEventListener('change', e => { if (e.target.dataset.p) track('weight_change', {pillar: e.target.dataset.p, value: +e.target.value}); });
  $('#resetW').onclick = () => { for (const p in S.weights) S.weights[p]=2; store.set('rm.weights',S.weights); renderWeights(); renderList(); announce('Weights reset'); };
  $('#q').addEventListener('input', e => { S.q=e.target.value; renderList(); });
  $('#maxAqi').addEventListener('input', e => { S.maxAqi=+e.target.value; $('#maxAqiOut').textContent = S.maxAqi>=220?'any':S.maxAqi; renderList(); });
  $('#size').addEventListener('change', e => { S.size=+e.target.value; renderList(); announce($('#count').textContent); });
  $('#maxAir').addEventListener('change', e => { S.maxAir=+e.target.value; renderList(); announce($('#count').textContent); });
  $('#regions').innerHTML = Object.keys(REGION).map(r => `<button class="chip" type="button" aria-pressed="false" data-r="${r}">${r}</button>`).join('');
  $('#regions').addEventListener('click', e => { const r=e.target.dataset.r; if(!r) return; S.regions.has(r)?S.regions.delete(r):S.regions.add(r);
    e.target.setAttribute('aria-pressed', S.regions.has(r)); renderList(); announce($('#count').textContent); });
  $('#list').addEventListener('mouseover', e => { const b=e.target.closest('.row'); if (b && b.dataset.id!==S.hot) setHot(b.dataset.id); });
  const sheet = full => { $('#panel').dataset.state = full ? 'full' : 'peek'; $('#sheetToggle').setAttribute('aria-expanded', full);
    $('#sheetLabel').textContent = full ? 'Show more map' : 'Show the ranked list'; if (!full) $('#panel').scrollTop = 0; setTimeout(fitIndia, 50); };
  $('#sheetToggle').onclick = () => sheet($('#panel').dataset.state !== 'full');
  const hdr = () => document.documentElement.style.setProperty('--hdr', document.querySelector('.strip').offsetHeight + 'px');
  hdr(); addEventListener('resize', hdr);
  new ResizeObserver(() => mapReady && map.resize()).observe($('#map'));
  addEventListener('hashchange', route);
}

async function start(){
  $('#count').textContent = 'Loading towns…';
  try {
    const r = await fetch('data/towns.json'); DATA = await r.json();
  } catch (e) { $('#count').textContent = 'Could not load town data. Please refresh.'; return; }
  TOWNS = DATA.towns;
  document.querySelector('.panel .eyebrow').textContent = `${TOWNS.length} towns · measured data, updated ${DATA.meta.generated}`;
  AVAIL = Object.keys(PILLARS).filter(p => TOWNS.some(t => pscore(t,p) != null));
  LIVE = DATA.meta.live_pillars || AVAIL;
  S.compare = S.compare.filter(id => TOWNS.some(t => t.id===id));
  $('#cmpCount').textContent = S.compare.length;
  if (matchMedia('(max-width:900px)').matches) $('#wbox').open = false;
  renderWeights(); renderProfiles(); bind(); renderList(); initMap(); route();
}
start();
}
