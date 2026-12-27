"""Static, crawlable pages generated from towns.json.

  /town/<id>/    one page per town: every number with source and date, inline SVG charts,
                 strengths and watch-outs derived only from the data (no generated prose)
  /state/<id>/   towns in a state, ranked with equal weights
  /towns/        index of every town and state
  /sitemap.xml, /404.html

The map homepage is untouched; its list and markers link to these pages.
"""
from __future__ import annotations

import html
import json
import math
import re
import statistics
from pathlib import Path

from . import config

SITE = config.SITE_DATA.parent
BASE = "https://retirewhere.in"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
LABEL = {"air": "Clean air", "safety": "Safety", "healthcare": "Healthcare nearby", "airport": "Airport nearby",
         "crowding": "Less crowded", "climate": "Comfortable climate", "cost": "Lower cost"}
CAT = [(50, "#2e9e5b", "Good"), (100, "#8cc63f", "Satisfactory"), (200, "#e6c200", "Moderate"),
       (300, "#f28c28", "Poor"), (400, "#e0402a", "Very poor"), (500, "#a51d1d", "Severe")]

e = lambda v: html.escape("" if v is None else str(v), quote=True)


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")


def cat(v):
    return next((c for c in CAT if v <= c[0]), CAT[-1])


def num(v, d=0):
    if v is None:
        return "–"
    v = round(float(v), d)
    return f"{v:,.{d}f}" if d else f"{int(v):,}"


def lakh(n):
    return f"{n / 1e5:.1f} lakh" if n and n >= 1e5 else num(n)


# ------------------------------------------------------------------ scoring helpers
def overall(t, live):
    s = [t["pillars"][p]["score"] for p in live if t["pillars"].get(p) and t["pillars"][p].get("score") is not None]
    return round(sum(s) / len(s)) if len(s) == len(live) and live else None


def similar(t, towns, live, k=5):
    mine = {p: t["pillars"][p]["score"] for p in live if t["pillars"].get(p) and t["pillars"][p].get("score") is not None}
    out = []
    for x in towns:
        if x["id"] == t["id"]:
            continue
        sh = [p for p in mine if x["pillars"].get(p) and x["pillars"][p].get("score") is not None]
        if len(sh) >= min(3, len(mine)):
            out.append((sum((x["pillars"][p]["score"] - mine[p]) ** 2 for p in sh) / len(sh), x))
    return [x for _, x in sorted(out, key=lambda r: r[0])[:k]]


def area(s):
    """"Guntur district", "Delhi", or "the Hapur + Ghaziabad districts" for a district put back together."""
    d = s["district"]
    return f"the {d} districts" if " + " in d else d if d == "Delhi" else f"{d} district"


def medians(towns):
    vals = lambda f: [v for v in (f(t) for t in towns) if v is not None]
    g = lambda p, k: (lambda t: (t["pillars"].get(p) or {}).get(k))
    return {
        "violent": statistics.median(vals(g("safety", "violent_rate")) or [0]),
        "property": statistics.median(vals(g("safety", "property_rate")) or [0]),
        "aqi": statistics.median(vals(g("air", "mean_aqi")) or [0]),
    }


# ------------------------------------------------------------------ data-derived notes
def notes(t, med):
    P, good, watch = t["pillars"], [], []
    a = P["air"]
    if a["mean_aqi"] is not None:
        if a.get("stale"):
            watch.append(f"Air readings here end {a.get('window_end')}: the monitor has reported patchily or stopped, so newer conditions may differ.")
        if a["mean_aqi"] <= 60:
            good.append(f"Clean air for most of the year: average AQI {num(a['mean_aqi'])} ({cat(a['mean_aqi'])[2]}).")
        if a["bad_days"] is not None and a["bad_days"] <= 3:
            good.append("Almost no days of poor air (AQI above 200) in the latest 12 months.")
        if a["bad_days"] is not None and a["bad_days"] > 30:
            wm = MONTHS[int(a["worst_month"]) - 1] if a.get("worst_month") else "its worst month"
            watch.append(f"Air is “Poor” or worse on about {num(a['bad_days'])} days a year, worst in {wm} (average AQI {num(a['worst_month_aqi'])}).")
        elif a["mean_aqi"] > 100:
            watch.append(f"Average AQI is {num(a['mean_aqi'])} ({cat(a['mean_aqi'])[2]}), above the median town ({num(med['aqi'])}).")
    dr = a.get("drivers") or {}
    if dr.get("days", 0) >= 60 and (dr.get("pm10") or 0) >= 0.7:
        watch.append(f"Most of its {num(dr['days'])} days of “Moderate” or worse air in 3 years were driven by dust (PM10).")
    s = P.get("safety")
    if s and s.get("violent_rate") is not None and med["violent"]:
        if s["violent_rate"] <= 0.7 * med["violent"]:
            good.append(f"Registered violent crime in {area(s)} is well below the median town ({num(s['violent_rate'], 1)} vs {num(med['violent'], 1)} per lakh a year).")
        elif s["violent_rate"] >= 1.3 * med["violent"]:
            watch.append(f"Registered violent crime in {area(s)} is above the median town ({num(s['violent_rate'], 1)} vs {num(med['violent'], 1)} per lakh a year).")
    ap = P.get("airport")
    if ap:
        if ap["km"] <= 30:
            good.append(f"Airport with scheduled flights about {num(ap['km'])} km away ({ap['name']}).")
        elif ap["km"] > 100:
            watch.append(f"Nearest airport with scheduled flights is about {num(ap['km'])} km away in a straight line ({ap['name']}).")
    pop = P["crowding"]["population"]
    if pop and pop < 2e5:
        good.append(f"Small town of about {lakh(pop)} people.")
    elif pop and pop > 2e6:
        watch.append(f"Large city of about {lakh(pop)} people: expect traffic and crowding.")
    c = P.get("climate")
    if c:
        if c["hot_days"] <= 5 and c["heat_stress_days"] <= 10:
            good.append("Rarely gets dangerously hot (38 °C or a 40 °C feels-like).")
        if c["hot_days"] > 30:
            watch.append(f"About {num(c['hot_days'])} days a year reach 38 °C or more.")
        if c["heat_stress_days"] > 30:
            watch.append(f"About {num(c['heat_stress_days'])} days a year feel like 40 °C or more because of heat and humidity.")
        if c["cold_nights"] > 30:
            watch.append(f"About {num(c['cold_nights'])} nights a year drop to 8 °C or below.")
    h = P.get("healthcare")
    if h:
        if h["hospitals_15km"] >= 20:
            good.append(f"{num(h['hospitals_15km'])} hospitals mapped within 15 km.")
        if (h.get("nearest_km") or 0) > 10:
            watch.append(f"Nearest mapped hospital is about {num(h['nearest_km'])} km away.")
    missing = [LABEL[p].lower() for p in ["safety", "healthcare", "climate", "cost"] if not P.get(p) or P[p].get("score") is None]
    if missing:
        watch.append("Not yet known here: " + ", ".join(missing) + ". We show gaps rather than estimates.")
    return good, watch


# ------------------------------------------------------------------ inline charts
def aqi_svg(vals):
    W, H, L, B, T = 600, 200, 34, 24, 8
    vs = [v for v in vals if v is not None]
    mx = max([150] + vs) * 1.1
    bw = (W - L - 6) / 12
    y = lambda v: T + (H - T - B) * (1 - v / mx)
    out = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="Average AQI by month">']
    for v in [50, 100, 200, 300]:
        if v < mx:
            out.append(f'<line x1="{L}" x2="{W}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="#2c3743"/>'
                       f'<text x="{L-6}" y="{y(v)+4:.1f}" text-anchor="end" font-size="11" fill="#9aa7b4">{v}</text>')
    for i, v in enumerate(vals):
        if v is not None:
            out.append(f'<rect x="{L+i*bw+bw*.15:.1f}" y="{y(v):.1f}" width="{bw*.7:.1f}" height="{H-B-y(v):.1f}" rx="3" fill="{cat(v)[1]}"><title>{MONTHS[i]}: AQI {v}</title></rect>')
        out.append(f'<text x="{L+i*bw+bw/2:.1f}" y="{H-6}" text-anchor="middle" font-size="11" fill="#9aa7b4">{MONTHS[i]}</text>')
    return "".join(out) + "</svg>"


def temp_svg(hi, lo):
    W, H, L, B, T = 600, 200, 30, 24, 10
    allv = [v for v in hi + lo if v is not None]
    mn, mx = math.floor(min([0] + allv) / 10) * 10, math.ceil(max([40] + allv) / 10) * 10
    x = lambda i: L + (W - L - 10) * (i + .5) / 12
    y = lambda v: T + (H - T - B) * (1 - (v - mn) / (mx - mn))
    out = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="Average daily high and low by month">']
    for v in range(mn, mx + 1, 10):
        out.append(f'<line x1="{L}" x2="{W}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="#2c3743"/><text x="{L-6}" y="{y(v)+4:.1f}" text-anchor="end" font-size="11" fill="#9aa7b4">{v}°</text>')
    out.append(f'<line x1="{L}" x2="{W}" y1="{y(38):.1f}" y2="{y(38):.1f}" stroke="#f0a030" stroke-dasharray="4 4"/>')
    for vs, col in ((hi, "#f0a030"), (lo, "#61c0bf")):
        pts = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(vs) if v is not None)
        out.append(f'<polyline fill="none" stroke="{col}" stroke-width="2" points="{pts}"/>')
    out += [f'<text x="{x(i):.1f}" y="{H-6}" text-anchor="middle" font-size="11" fill="#9aa7b4">{m}</text>' for i, m in enumerate(MONTHS)]
    return "".join(out) + "</svg>"


# ------------------------------------------------------------------ page shell
def shell(title, desc, path, body, jsonld=None, extra_head=""):
    ld = f'<script type="application/ld+json">{json.dumps(jsonld, ensure_ascii=False)}</script>' if jsonld else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{BASE}{path}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{BASE}{path}">
<meta property="og:type" content="website">
<meta name="theme-color" content="#3ea3a6">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='7' fill='%2312161b'/%3E%3Ccircle cx='16' cy='14' r='6' fill='none' stroke='%2361c0bf' stroke-width='3'/%3E%3Cpath d='M16 20v7' stroke='%2361c0bf' stroke-width='3' stroke-linecap='round'/%3E%3C/svg%3E">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap">
<link rel="stylesheet" href="/styles.css">
{ld}{extra_head}
</head>
<body>
<header class="strip">
  <a class="brand" href="/#map" aria-label="RetireWhere, home">RETIREWHERE<span>.IN</span></a>
  <nav class="nav" aria-label="Main"><a href="/#map">Map</a><a href="/#compare">Compare</a><a href="/towns/">All towns</a><a href="/#method">Method</a></nav>
</header>
<main class="page">
{body}
<p class="note" style="margin-top:2.5rem">Information, not medical, financial or legal advice. <a href="/#method">How we score</a> · <a href="https://github.com/sai-thulasiram/retire-india/issues/new">Report a correction</a></p>
</main>
<script>
// Keep the shared "compare" list (same storage as the map page) and page analytics.
if(window.gtag)gtag('event','page_view',{{page_location:location.href,page_title:document.title}});
(function(){{
  var b=document.getElementById('cmpBtn'); if(!b) return;
  var id=b.dataset.id, k='rm.compare', get=function(){{try{{return JSON.parse(localStorage.getItem(k))||[]}}catch(e){{return []}}}};
  var paint=function(){{var on=get().indexOf(id)>=0; b.textContent=on?'Remove from compare':'Add to compare'; b.classList.toggle('primary',!on);}};
  b.addEventListener('click',function(){{var c=get(), i=c.indexOf(id); if(i>=0)c.splice(i,1); else {{c.push(id); if(c.length>3)c.shift();}} try{{localStorage.setItem(k,JSON.stringify(c))}}catch(e){{}} paint(); if(window.gtag)gtag('event','compare_toggle',{{town:id}});}});
  paint();
}})();
</script>
</body>
</html>
"""


def bar(label, s):
    if s is None:
        return f'<div class="bar na"><span>{e(label)}</span><span class="t"></span><b class="muted">–</b></div>'
    return f'<div class="bar"><span>{e(label)}</span><span class="t"><i style="width:{int(s)}%"></i></span><b>{int(s)}</b></div>'


def facts(rows):
    return '<table class="facts"><tbody>' + "".join(f"<tr><th>{k}</th><td class=\"n\">{v}</td></tr>" for k, v in rows) + "</tbody></table>"


# ------------------------------------------------------------------ town page
DRIVER_TEXT = {
    "pm10": ("Coarse dust (PM10)", "usually road and construction dust, or dust blown in from dry land"),
    "pm25": ("Fine particles (PM2.5)", "usually smoke from vehicles, burning and industry"),
    "o3": ("Ozone", "forms in sunlight from vehicle and industrial gases, highest on hot afternoons"),
}


def breathing_section(a, meta):
    dr = a.get("drivers") or {}
    years = meta["air"]["profile_years"]
    lead = (f"<p>Over the {years} years to {e(a.get('window_end') or meta['air']['window_end'])}, this town had "
            f"<strong>{num(dr.get('days', 0))} days</strong> of “Moderate” or worse air (AQI above 100). "
            "That is the level at which CPCB says people with asthma, lung or heart disease may feel breathing discomfort.</p>")
    if dr.get("pm10") is None:
        body = lead + "<p>That is too few days to say reliably which pollutant causes them.</p>" if dr.get("days") else             "<p>No days with a named main pollutant are on record for this monitor.</p>"
    else:
        rows = [(f"{DRIVER_TEXT[k][0]}<br><small class='muted'>{DRIVER_TEXT[k][1]}</small>", f"{round(dr[k] * 100)}% of those days")
                for k in sorted(DRIVER_TEXT, key=lambda k: -(dr.get(k) or 0)) if dr.get(k)]
        months = ", ".join(MONTHS[m - 1] for m in dr.get("months") or [])
        body = lead + "<p>The main pollutant named on those days:</p>" + facts(rows) + \
            (f"<p>Most of these days fall in {months}.</p>" if months else "") + \
            '<p class="note">Some days name two pollutants, so the shares can add up to more than 100%.</p>'
    return (f'<h2>Breathing and allergies <span class="tag">measured</span></h2>{body}'
            '<div class="gap">Pollen: no pollen measurements are published for Indian towns, so we can’t show pollen. '
            'People with pollen allergies should ask local doctors about flowering seasons.</div>'
            f'<p class="note">Source: CPCB daily bulletins (main pollutant of the day). Days filled from station data carry no '
            'pollutant and are left out. Information, not medical advice.</p>')


def town_page(t, towns, meta, med):
    P, live = t["pillars"], meta["live_pillars"]
    o = overall(t, live)
    st, st_id = t.get("state"), slug(t.get("state") or "")
    a, cr = P["air"], P["crowding"]
    good, watch = notes(t, med)
    missing_live = [LABEL[p] for p in live if not P.get(p) or P[p].get("score") is None]

    head = f"""<nav class="note" aria-label="Breadcrumb"><a href="/towns/">All towns</a>{f' › <a href="/state/{st_id}/">{e(st)}</a>' if st else ''} › {e(t['name'])}</nav>
<div class="townhead"><div><h1>Retiring in {e(t['name'])}</h1><p class="muted" style="margin:.3rem 0 0">{e(st or 'State not confirmed')}</p></div>
<div class="overall">{o if o is not None else '–'}<small>{'overall, equal weights' if o is not None else 'not ranked: missing ' + e(', '.join(missing_live).lower())}</small></div></div>
<div class="actions"><button class="btn" id="cmpBtn" data-id="{e(t['id'])}" type="button">Add to compare</button>
<a class="btn" href="/#map">Explore on the map</a><a class="btn" href="/#compare">Open compare</a></div>"""

    scores = "".join(bar(LABEL[p], (P.get(p) or {}).get("score")) for p in ["air", "safety", "healthcare", "airport", "crowding", "climate", "cost"])
    summary = f"""<div class="grid2"><div class="card"><h2>Scores</h2><div class="bars">{scores}</div>
<p class="note" style="margin-bottom:0">0–100. Air, airport, climate, healthcare and town size use fixed benchmarks; safety is compared with the other towns. Data coverage: {round((t.get('coverage') or 0) * 100)}% of live measures.</p></div>
<div class="card"><h2>Why consider {e(t['name'])}</h2>{'<ul>' + ''.join(f'<li>{e(x)}</li>' for x in good) + '</ul>' if good else '<p class="muted">No standout strengths in the data we have so far.</p>'}
<h2>What to watch out for</h2>{'<ul>' + ''.join(f'<li>{e(x)}</li>' for x in watch) + '</ul>' if watch else '<p class="muted">Nothing flagged in the data we have so far.</p>'}</div></div>"""

    src2 = meta["sources"]["air_recent"]
    station_note = (f"; {num(a['station_days'])} days after {e(meta['air']['archive_end'])} from <a href=\"{e(src2['url'])}\">{e(src2['name'])}</a>"
                    if a.get("station_days") else "")
    air = f"""<h2>Air quality <span class="tag">measured</span></h2><div class="grid2" style="margin-top:0"><div>{facts([
        ("Average AQI, latest 12 months", f"{num(a['mean_aqi'])} <span class='tag'>{cat(a['mean_aqi'])[2]}</span>"),
        ("Days a year above AQI 200", num(a['bad_days'])),
        ("Worst month (3-year average)", f"{MONTHS[int(a['worst_month'])-1] if a.get('worst_month') else '–'}, AQI {num(a['worst_month_aqi'])}"),
        ("Days with a reading", f"{num(a['coverage_days'])} of 365"),
        ("Period", f"{e(a.get('window_start') or meta['air']['window_start'])} to {e(a.get('window_end') or meta['air']['window_end'])}" + (" <span class='tag'>older readings</span>" if a.get('stale') else ""))])}
<p class="note">Source: <a href="{e(meta['sources']['air']['url'])}">{e(meta['sources']['air']['name'])}</a>{station_note}. Most towns have one monitor.{" This monitor has reported patchily or stopped recently, so these are its latest 12 months with at least 6 months of readings." if a.get('stale') else ""}</p></div>
<div class="card"><h3 style="margin:0">Average AQI by month</h3>{aqi_svg(a['monthly'] or [None]*12)}</div></div>"""

    breathing = breathing_section(a, meta)
    s = P.get("safety")
    if s and s.get("violent_rate") is not None:
        safety = f"""<h2>Safety <span class="tag">registered crime</span></h2>{facts([
            ("Area covered", e(area(s)[0].upper() + area(s)[1:])),
            ("Violent crime per lakh a year (murder, rape, kidnapping, robbery)", f"{num(s['violent_rate'],1)} <span class='tag'>median town {num(med['violent'],1)}</span>"),
            ("Property crime per lakh a year (theft, burglary)", f"{num(s['property_rate'],1)} <span class='tag'>median town {num(med['property'],1)}</span>"),
            ("Murders per lakh a year", num(s['murder_rate'], 2)), ("Years", "2023–2024 average")])}
{f'<p class="note"><strong>{e(s["note"])}.</strong></p>' if s.get('note') else ''}
<p class="note">Cases registered by police across the whole area, not the town alone, from <a href="{e(meta['sources']['safety']['url'])}">NCRB Crime in India</a>. Places where people report readily can look worse than places where crime goes unreported. Rates use Census 2011 population.</p>"""
    elif s:
        safety = f'<h2>Safety</h2><div class="gap">{e(s.get("note"))} ({e(s.get("district"))} district). We show a gap rather than borrow another district\'s rate.</div>'
    else:
        safety = '<h2>Safety</h2><div class="gap">This town could not be placed in an NCRB district yet.</div>'

    h = P.get("healthcare")
    if h:
        near = "".join(f"<li>{e(x['name'])} · {num(x['km'],1)} km</li>" for x in (h.get("nearby") or [])[:6])
        health = f"""<div><h2>Healthcare <span class="tag">mapped hospitals</span></h2>{facts([
            ("Hospitals within 15 km", num(h['hospitals_15km'])), ("Hospitals within 30 km", num(h['hospitals_30km'])),
            ("Nearest hospital", f"{num(h['nearest_km'],1)} km" if h.get('nearest_km') is not None else "–")])}
{'<p class="note" style="margin-bottom:.2rem">Nearest named hospitals</p><ul class="note" style="margin:0">' + near + '</ul>' if near else ''}
<p class="note">Hospitals mapped in <a href="https://www.openstreetmap.org/">OpenStreetMap</a>{', collected ' + e(h.get('as_of')) if h.get('as_of') else ''}. Coverage varies by town; this counts facilities, not quality.</p></div>"""
    else:
        health = '<div><h2>Healthcare</h2><div class="gap">Hospital data for this town is being collected from OpenStreetMap.</div></div>'

    ap = P.get("airport")
    airport = f"""<div><h2>Airport <span class="tag">straight-line</span></h2>{facts([
        ("Nearest airport with flights", f"{num(ap['km'])} km<br><small class='muted'>{e(ap['name'])} ({e(ap['iata'])})</small>"),
        ("Nearest major airport", f"{num(ap['major_km'])} km<br><small class='muted'>{e(ap['major_name'])} ({e(ap['major_iata'])})</small>")])}
<p class="note">Straight line from the town centre; road distance is longer. Source: <a href="https://ourairports.com/countries/IN/">OurAirports</a>.</p></div>""" if ap else ""

    c = P.get("climate")
    if c:
        climate = f"""<h2>Climate <span class="tag">2024–2025 weather</span></h2><div class="grid2" style="margin-top:0"><div>{facts([
            ("Days a year at 38 °C or hotter", num(c['hot_days'])), ("Days that feel like 40 °C or more", num(c['heat_stress_days'])),
            ("Nights at 8 °C or colder", num(c['cold_nights'])), ("Rain a year", f"{num(c['rain_mm'])} mm")])}
<p class="note">Source: <a href="https://open-meteo.com/">Open-Meteo</a> historical weather. Two recent years, so one unusual year can shift the numbers.</p></div>
<div class="card"><h3 style="margin:0">Average daily <span style="color:#f0a030">high</span> and <span style="color:#61c0bf">low</span></h3>{temp_svg(c['tmax_monthly'], c['tmin_monthly'])}</div></div>"""
    else:
        climate = '<h2>Climate</h2><div class="gap">Weather history for this town is being collected.</div>'

    size = f"""<h2>Town size</h2>{facts([("Population (city)", lakh(cr['population'])), ("Coordinates", f"{t['lat']:.3f}, {t['lon']:.3f}")])}
<p class="note">Source: <a href="https://www.geonames.org/">GeoNames</a>. A stand-in for crowding until density data is added.</p>"""

    sims = similar(t, towns, live)
    simhtml = '<h2>Similar towns</h2><div class="chips">' + "".join(f'<a class="chip" href="/town/{e(x["id"])}/">{e(x["name"])}</a>' for x in sims) + "</div>" if sims else ""
    same_state = [x for x in towns if x.get("state") == st and x["id"] != t["id"]][:12] if st else []
    statehtml = (f'<h2>Other towns in {e(st)}</h2><div class="chips">' + "".join(f'<a class="chip" href="/town/{e(x["id"])}/">{e(x["name"])}</a>' for x in same_state) + "</div>") if same_state else ""

    body = head + summary + air + breathing + safety + f'<div class="grid2">{health}{airport}</div>' + climate + \
        '<h2>Cost of living</h2><div class="gap">Monthly budgets are being collected town by town. We show a gap rather than an estimate.</div>' + \
        size + simhtml + statehtml

    desc_bits = [f"average AQI {num(a['mean_aqi'])} ({cat(a['mean_aqi'])[2].lower()})"]
    if s and s.get("violent_rate") is not None:
        desc_bits.append(f"{num(s['violent_rate'],1)} violent crimes per lakh in {area(s)}")
    if ap:
        desc_bits.append(f"airport {num(ap['km'])} km")
    desc = f"Is {t['name']}{', ' + st if st else ''} a good place to retire? " + (lambda x: x[:1].upper() + x[1:])("; ".join(desc_bits)) + ". Every number with its source and date."
    title = f"Retiring in {t['name']}{', ' + st if st else ''}: air, safety, healthcare | RetireWhere"
    crumbs = [{"@type": "ListItem", "position": 1, "name": "All towns", "item": f"{BASE}/towns/"}]
    if st:
        crumbs.append({"@type": "ListItem", "position": 2, "name": st, "item": f"{BASE}/state/{st_id}/"})
    crumbs.append({"@type": "ListItem", "position": len(crumbs) + 1, "name": t["name"], "item": f"{BASE}/town/{t['id']}/"})
    ld = [{"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": crumbs},
          {"@context": "https://schema.org", "@type": "Place", "name": t["name"],
           "address": {"@type": "PostalAddress", "addressRegion": st or "", "addressCountry": "IN"},
           "geo": {"@type": "GeoCoordinates", "latitude": t["lat"], "longitude": t["lon"]}}]
    return shell(title, desc, f"/town/{t['id']}/", body, ld)


# ------------------------------------------------------------------ state and index pages
def ranked(ts, live):
    r = [(overall(t, live), t) for t in ts]
    return sorted([x for x in r if x[0] is not None], key=lambda x: -x[0]), [t for o, t in r if o is None]


def town_table(rows, live):
    head = "<tr><th>#</th><th>Town</th><th>Overall</th>" + "".join(f"<th>{e(LABEL[p])}</th>" for p in live) + "<th>Avg AQI</th><th>Airport km</th></tr>"
    body = ""
    for i, (o, t) in enumerate(rows, 1):
        P = t["pillars"]
        body += (f"<tr><td>{i}</td><td><a href=\"/town/{e(t['id'])}/\">{e(t['name'])}</a></td><td>{o}</td>"
                 + "".join(f"<td>{(P.get(p) or {}).get('score', '–')}</td>" for p in live)
                 + f"<td>{num(P['air']['mean_aqi'])}</td><td>{num((P.get('airport') or {}).get('km'))}</td></tr>")
    return f'<div class="scroll"><table class="cmp"><thead>{head}</thead><tbody>{body}</tbody></table></div>'


def state_page(st, ts, meta):
    live = meta["live_pillars"]
    rows, partial = ranked(ts, live)
    n = f"{len(ts)} town" + ("" if len(ts) == 1 else "s")
    body = (f'<nav class="note"><a href="/towns/">All towns</a> › {e(st)}</nav><h1>Best places to retire in {e(st)}</h1>'
            f'<p class="lead">{n} in {e(st)} with measured data, ranked with equal weights on {e(", ".join(LABEL[p].lower() for p in live))}. '
            f'Change the weights on the <a href="/#map">map</a>.</p>' + town_table(rows, live))
    if partial:
        body += '<h2>Not enough data to rank yet</h2><div class="chips">' + "".join(f'<a class="chip" href="/town/{e(t["id"])}/">{e(t["name"])}</a>' for t in partial) + "</div>"
    title = f"Best places to retire in {st}: {n} compared | RetireWhere"
    desc = f"{n} in {st} ranked for retirement on measured air quality, registered crime, healthcare, climate, airport distance and town size, with sources."
    return shell(title, desc, f"/state/{slug(st)}/", body)


def index_page(towns, meta):
    live = meta["live_pillars"]
    rows, partial = ranked(towns, live)
    states = sorted({t["state"] for t in towns if t.get("state")})
    body = ('<h1>Places to retire in India: all towns</h1>'
            f'<p class="lead">{len(towns)} towns with measured data, ranked with equal weights. Towns missing a measure are listed separately and never ranked on less evidence.</p>'
            '<h2>By state</h2><div class="chips">' + "".join(f'<a class="chip" href="/state/{slug(s)}/">{e(s)}</a>' for s in states) + "</div>"
            '<h2>All ranked towns</h2>' + town_table(rows, live))
    if partial:
        body += '<h2>Not enough data to rank yet</h2><div class="chips">' + "".join(f'<a class="chip" href="/town/{e(t["id"])}/">{e(t["name"])}</a>' for t in partial) + "</div>"
    return shell(f"Best places to retire in India: {len(towns)} towns compared | RetireWhere",
                 "Every Indian town on RetireWhere, ranked for retirement on measured data, with state guides.", "/towns/", body)


def not_found_page():
    body = ('<h1>Page not found</h1><p class="lead">This address does not exist, or the town has been renamed or removed.</p>'
            '<div class="actions"><a class="btn primary" href="/#map">Open the map</a><a class="btn" href="/towns/">All towns</a></div>')
    return shell("Page not found | RetireWhere", "This page does not exist.", "/", body,
                 extra_head='<meta name="robots" content="noindex">').replace(f'<link rel="canonical" href="{BASE}/">\n', "")


def build_all() -> int:
    data = json.loads((config.SITE_DATA / "towns.json").read_text())
    towns, meta = data["towns"], data["meta"]
    med = medians(towns)
    import shutil
    for d in ("town", "state", "towns"):   # regenerate from scratch so renamed or removed towns leave nothing behind
        if (SITE / d).exists():
            shutil.rmtree(SITE / d)
    urls = ["/", "/towns/"]
    for t in towns:
        p = SITE / "town" / t["id"]
        p.mkdir(parents=True, exist_ok=True)
        (p / "index.html").write_text(town_page(t, towns, meta, med))
        urls.append(f"/town/{t['id']}/")
    by_state = {}
    for t in towns:
        if t.get("state"):
            by_state.setdefault(t["state"], []).append(t)
    for st, ts in by_state.items():
        p = SITE / "state" / slug(st)
        p.mkdir(parents=True, exist_ok=True)
        (p / "index.html").write_text(state_page(st, ts, meta))
        urls.append(f"/state/{slug(st)}/")
    (SITE / "towns").mkdir(exist_ok=True)
    (SITE / "towns" / "index.html").write_text(index_page(towns, meta))
    (SITE / "404.html").write_text(not_found_page())
    today = meta["generated"]   # the date the data last changed, not the build date (build.keep_date_if_unchanged)
    sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    sm += [f"  <url><loc>{BASE}{u}</loc><lastmod>{today}</lastmod></url>" for u in urls]
    (SITE / "sitemap.xml").write_text("\n".join(sm + ["</urlset>", ""]))
    return len(urls)
