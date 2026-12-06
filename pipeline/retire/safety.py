"""Safety pillar: registered crime per lakh people in the town's district (NCRB).

NCRB publishes city-level tables only for 19 metros, so every town uses its
district's figures. Indicators average 2023 and 2024 (the 2022 district layer
has misaligned columns for several heads, so it is not used).

  violent_rate   murder + rape + kidnapping & abduction + robbery, per lakh
  property_rate  theft + burglary, per lakh

Population base is Census 2011 (the latest district census), so fast-growing
districts look worse than they are. Registered crime also depends on how
readily people report and police register cases. The site says both.

Two steps:
  prepare  (needs the district layer + boundaries; run once, or after adding towns)
           writes data/manual/ncrb_district_crime.csv and data/manual/town_district.csv
  indicators (used by every build) reads those two CSVs only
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


def prepare(atlas_dir: str | Path, towns: pd.DataFrame) -> None:
    """Build the two CSVs from a local copy of the district data.

    atlas_dir must hold data/processed/crimes_wide.csv, data/processed/population.csv
    and web/public/geo/india_districts.topo.json (layout of github.com/hahaharshil/india-crime-atlas,
    which compiles NCRB's district layers from Esri India Living Atlas).
    """
    from shapely.geometry import Point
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

    shapes = _topo_to_shapes(json.loads((atlas / "web/public/geo/india_districts.topo.json").read_text()))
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
    crime_f, map_f = config.MANUAL / "ncrb_district_crime.csv", config.MANUAL / "town_district.csv"
    if not (crime_f.exists() and map_f.exists()):
        return pd.DataFrame()
    crime = pd.read_csv(crime_f)
    ok = (crime.pop_status == "ok") & (crime.pop_total > 0)
    crime.loc[~ok, "pop_total"] = float("nan")   # no Census 2011 base -> no rate, never a guess
    links = pd.read_csv(map_f)
    df = towns[["id", "cpcb_name"]].merge(links, on="cpcb_name").merge(
        crime.drop(columns=["district", "state"]), on="lgd_dist")
    lakh = df.pop_total / 1e5
    avg = lambda ms: sum(df[f"{m}_{y}"] for m in ms for y in YEARS) / len(YEARS)
    out = pd.DataFrame({
        "id": df.id,
        "district": df.district,
        "violent_rate": (avg(VIOLENT) / lakh).round(1),
        "property_rate": (avg(PROPERTY) / lakh).round(1),
        "murder_rate": (avg(["murder"]) / lakh).round(2),
        "crime_pop_2011": df.pop_total,
        "safety_note": df.pop_total.isna().map({True: "District formed after Census 2011: no population base for a rate yet", False: None}),
    })
    return out.set_index("id")
