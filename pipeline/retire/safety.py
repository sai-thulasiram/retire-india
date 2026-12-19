"""Safety pillar: registered crime per lakh people in the town's district (NCRB).

NCRB publishes city-level tables only for 19 metros, so every town uses its
district's figures. Indicators average 2023 and 2024 (the 2022 district layer
has misaligned columns for several heads, so it is not used).

  violent_rate   murder + rape + kidnapping & abduction + robbery, per lakh
  property_rate  theft + burglary, per lakh

Population base is Census 2011 (the latest district census), so fast-growing
districts look worse than they are. Registered crime also depends on how
readily people report and police register cases. The site says both.

Split districts. Over 140 districts were created after the 2011 census, and NCRB counts crime for
today's boundaries. Dividing the shrunken parent's crimes by its undivided 2011 population would
understate its rate, and the new district has no 2011 population at all. So crimes and people are
always taken over the same ground, a "unit" (data/manual/district_units.csv):
  own       the district was not split: its own crimes and population
  regrouped every district carved from the same 2011 districts, added back together
  recount   Andhra Pradesh: 2011 population officially re-counted for the 26 districts of 2022
  state     Delhi: all its districts together

Two steps:
  prepare  (needs the district layer + boundaries; run once, or after adding towns)
           writes ncrb_district_crime.csv, town_district.csv and district_units.csv in data/manual/
  indicators (used by every build) reads those three CSVs only
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from . import config

HEADS = {  # metric -> field per year in the NCRB district layer
    "murder":     {"2023": "mdroff23",    "2024": "totmdr24"},
    "rape":       {"2023": "rape23",      "2024": "rape24"},
    "kidnapping": {"2023": "totkidabd23", "2024": "totkidabd24"},
    "robbery":    {"2023": "robbery23",   "2024": "robb24"},
    "theft":      {"2023": "tottheft23",  "2024": "tottheft24"},
    "burglary":   {"2023": "totburg23",   "2024": "totburg24"},
}
VIOLENT = ["murder", "rape", "kidnapping", "robbery"]
PROPERTY = ["theft", "burglary"]
YEARS = ["2023", "2024"]
UNIT_MIN_SHARE = 0.10          # a new district belongs to a 2011 district that held at least this share of it
DELHI_POP_2011 = 16_787_941    # Census 2011, NCT of Delhi
DELHI_NOTE = ("Whole of Delhi. NCRB's district file holds about 91% of the murders in Delhi's official total, "
              "so these rates are minimums")


# --------------------------------------------------------------------------- prepare
def _topo_to_shapes(topo: dict):
    """Minimal TopoJSON (quantized) decoder -> [(properties, shapely geometry)]."""
    from shapely.geometry import MultiPolygon, Polygon

    sx, sy = topo["transform"]["scale"]
    tx, ty = topo["transform"]["translate"]
    arcs = []
    for arc in topo["arcs"]:
        x = y = 0
        pts = []
        for dx, dy in arc:
            x += dx; y += dy
            pts.append((x * sx + tx, y * sy + ty))
        arcs.append(pts)

    def ring(idx):
        out = []
        for i in idx:
            a = arcs[i] if i >= 0 else arcs[~i][::-1]
            out.extend(a if not out else a[1:])
        return out

    shapes = []
    for g in next(iter(topo["objects"].values()))["geometries"]:
        if g["type"] == "Polygon":
            geom = Polygon(ring(g["arcs"][0]), [ring(r) for r in g["arcs"][1:]])
        elif g["type"] == "MultiPolygon":
            geom = MultiPolygon([Polygon(ring(p[0]), [ring(r) for r in p[1:]]) for p in g["arcs"]])
        else:
            continue
        shapes.append((g.get("properties", {}), geom.buffer(0)))
    return shapes


def overlaps(new_shapes, old_shapes) -> list[tuple[int, int, float]]:
    """(district today, 2011 census code, share of today's district lying in that 2011 district)."""
    from shapely.strtree import STRtree

    tree, rows = STRtree([g for _, g in old_shapes]), []
    for props, g in new_shapes:
        for i in tree.query(g):
            share = g.intersection(old_shapes[i][1]).area / g.area
            if share > 0:
                rows.append((props["lgd_dist"], old_shapes[i][0], share))
    return rows


def build_units(districts: pd.DataFrame, links, census: dict, recount: dict) -> pd.DataFrame:
    """districts: lgd_dist, district, state, census2011 (empty for districts formed after 2011).
    Only districts formed after 2011 are linked by overlap, to every 2011 district holding at least
    UNIT_MIN_SHARE of them. Older ones keep their own census code: small overlaps between two old
    districts are drawing differences between the two maps, not transfers."""
    parent: dict = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            x = parent[x]
        return x

    by_new: dict = {}
    for lgd, code, share in links:
        if share >= UNIT_MIN_SHARE:
            by_new.setdefault(lgd, []).append(code)
    rest = districts[~districts.lgd_dist.isin(recount) & (districts.state != "Delhi")]
    for r in rest.itertuples():
        codes = [int(r.census2011)] if pd.notna(r.census2011) else by_new.get(r.lgd_dist, [])
        find(("new", r.lgd_dist))
        for c in codes:
            parent[find(("new", r.lgd_dist))] = find(("old", c))
    groups: dict = {}
    for x in list(parent):
        g = groups.setdefault(find(x), {"new": [], "old": []})
        g[x[0]].append(x[1])
    name = dict(zip(districts.lgd_dist, districts.district))
    rows = []

    def add(ids, pop, method):
        ids = sorted(ids)
        label = "Delhi" if method == "state" else " + ".join(sorted(name[i] for i in ids))
        rows.extend({"lgd_dist": i, "unit": ids[0], "unit_name": label, "pop_2011": pop, "method": method} for i in ids)

    for g in groups.values():
        known = g["old"] and all(c in census for c in g["old"])
        if g["new"]:
            add(g["new"], sum(census[c] for c in g["old"]) if known else None, "own" if len(g["new"]) == 1 else "regrouped")
    for lgd, pop in recount.items():
        add([lgd], pop, "recount")
    delhi = districts[districts.state == "Delhi"]
    if len(delhi):
        add(list(delhi.lgd_dist), DELHI_POP_2011, "state")
    return pd.DataFrame(rows).astype({"pop_2011": "Int64"}).sort_values("lgd_dist")


def prepare(atlas_dir: str | Path, towns: pd.DataFrame, maps_dir: str | Path) -> None:
    """Build the two CSVs from a local copy of the district data.

    atlas_dir must hold data/processed/crimes_wide.csv, data/processed/population.csv
    and web/public/geo/india_districts.topo.json (layout of github.com/hahaharshil/india-crime-atlas,
    which compiles NCRB's district layers from Esri India Living Atlas).
    """
    import shapefile   # pyshp
    from shapely.geometry import Point, shape
    from shapely.strtree import STRtree

    atlas = Path(atlas_dir)
    wide = pd.read_csv(atlas / "data/processed/crimes_wide.csv", low_memory=False)
    pop = pd.read_csv(atlas / "data/processed/population.csv")
    keep = ["lgd_dist", "lgd_state", "district", "state"]
    cols = {f"ipc__{f}": f"{m}_{y}" for m, ys in HEADS.items() for y, f in ys.items()}
    df = wide[keep + list(cols)].rename(columns=cols)
    df = df.merge(pop[["lgd_dist", "pop_total", "pop_status"]], on="lgd_dist", how="left")
    config.MANUAL.mkdir(parents=True, exist_ok=True)
    df.to_csv(config.MANUAL / "ncrb_district_crime.csv", index=False)

    census = pd.read_csv(atlas / "data/raw/census2011/india-districts-census-2011.csv")
    census = dict(zip(census["District code"], census["Population"]))
    recount = pd.read_csv(config.MANUAL / "ap_district_pop_2011.csv")
    old = [(int(r.record["censuscode"]), shape(r.shape.__geo_interface__).buffer(0))
           for r in shapefile.Reader(str(Path(maps_dir) / "Districts/Census_2011/2011_Dist.shp")).iterShapeRecords()]

    shapes = _topo_to_shapes(json.loads((atlas / "web/public/geo/india_districts.topo.json").read_text()))
    units = build_units(pop[["lgd_dist", "district", "state", "census2011"]], overlaps(shapes, old), census,
                        dict(zip(recount.lgd_dist, recount.pop_2011)))
    units.to_csv(config.MANUAL / "district_units.csv", index=False)

    tree = STRtree([s for _, s in shapes])
    rows = []
    for t in towns.itertuples():
        p = Point(t.lon, t.lat)
        hits = [i for i in tree.query(p) if shapes[i][1].contains(p)]
        if not hits:  # town centre on a coastline or border sliver: nearest district within ~5 km
            i = tree.nearest(p)
            if shapes[i][1].distance(p) > 0.05:
                continue
            hits = [i]
        props = shapes[hits[0]][0]
        rows.append({"cpcb_name": t.cpcb_name, "lgd_dist": props["lgd_dist"],
                     "district": props.get("dist"), "district_state": props.get("state")})
    pd.DataFrame(rows).to_csv(config.MANUAL / "town_district.csv", index=False)
    print(f"safety: {len(df)} districts, {len(rows)}/{len(towns)} towns placed in a district")


# --------------------------------------------------------------------------- build
def indicators(towns: pd.DataFrame) -> pd.DataFrame:
    crime_f, map_f, unit_f = (config.MANUAL / f for f in
                              ("ncrb_district_crime.csv", "town_district.csv", "district_units.csv"))
    if not (crime_f.exists() and map_f.exists() and unit_f.exists()):
        return pd.DataFrame()
    counts = [f"{m}_{y}" for m in HEADS for y in YEARS]
    units = pd.read_csv(unit_f)
    crime = units.merge(pd.read_csv(crime_f)[["lgd_dist", *counts]], on="lgd_dist", how="left")
    # A district formed between 2023 and 2024 has no 2023 count: those cases are in its parent's, inside the unit.
    total = crime.groupby("unit")[counts].sum(min_count=1)
    info = units.drop_duplicates("unit").set_index("unit")[["unit_name", "pop_2011", "method"]]
    df = (towns[["id", "cpcb_name"]].merge(pd.read_csv(map_f), on="cpcb_name")
          .merge(units[["lgd_dist", "unit"]], on="lgd_dist")
          .merge(info.join(total), left_on="unit", right_index=True))
    lakh = df.pop_2011.astype("float64") / 1e5     # no 2011 population -> no rate, never a guess
    avg = lambda ms: sum(df[f"{m}_{y}"] for m in ms for y in YEARS) / len(YEARS)
    violent = (avg(VIOLENT) / lakh).round(1)

    def note(r):
        if pd.isna(violent[r.Index]):
            return "No matching Census 2011 population or crime count, so no rate"
        if r.method == "state":
            return DELHI_NOTE
        if r.method == "regrouped":
            return "Split since the 2011 census, so crimes and population are added up over the original area"
        return None

    out = pd.DataFrame({
        "id": df.id,
        "district": df.unit_name,
        "violent_rate": violent,
        "property_rate": (avg(PROPERTY) / lakh).round(1),
        "murder_rate": (avg(["murder"]) / lakh).round(2),
        "crime_pop_2011": df.pop_2011,
        "safety_note": [note(r) for r in df.itertuples()],
    })
    return out.set_index("id")
