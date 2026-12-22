"""evo_property_data.py: makes eifel_property.json, the houses, businesses and crew buildings people can own (2026-12-22).

By hand, once per world file: python evo_property_data.py [eifel_world.json] [eifel_property.json]
Everything comes from the world file (OpenStreetMap): streets, buildings, fuel stations and garages. The map has no house
numbers, so a house is a "plot" on a real street, never the address of real people. Only places next to road that was
really driven in the game are used, and every row has a spot on that road ("g") for the GPS. Ids stay the same when the
file is made again: they come from the map's own ids and the plot's position. A row:
  {"id", "k": "house" | "fuel" | "garage" | "hq", "t": 0-2 (houses: how close to the Ring), "n": name, "v": village,
   "x", "z", "g": [x, z], "ids": the world's own ids (fuel stations)}
Stdlib only.
"""
import json
import math
import sys

PLOT_M = 45                             # one plot per this many metres of street
SIDE_M = 16                             # a plot lies this far beside the road
HOME_CLASSES = (4, 5, 6, 7)             # village streets
MERGE_M = 60                            # the same fuel station twice on the map
RING = (3000.0, 5000.0)                 # Nürburg village
TIER_KM = (2.2, 4.5)                    # nearer than this to the Ring = tier 2, tier 1; the rest = tier 0
GARAGES = ("garage", "parts shop", "car dealer")        # = evo_condition.GARAGE_KINDS
HQ = ("hotel", "guest house", "restaurant", "pub", "bar", "cafe", "museum")


def _dist(ax, az, bx, bz):
    return math.hypot(ax - bx, az - bz)


def _along(pts, first, step):
    """Points every `step` metres along a line, the first one at `first`: (x, z, direction)."""
    left, out = first, []
    for (ax, az), (bx, bz) in zip(pts, pts[1:]):
        n = _dist(ax, az, bx, bz)
        while n > 0 and left <= n:
            out.append((ax + (bx - ax) * left / n, az + (bz - az) * left / n, ((bx - ax) / n, (bz - az) / n)))
            left += step
        left -= n
    return out


def build(world, R):
    """The rows. world = evo_world.World, R = evo_rp (place_spot, on_driven_road)."""
    def village(x, z):
        return min(world.places, key=lambda p: _dist(p["x"], p["z"], x, z))["name"]

    out, used, count = [], [], {}
    # houses
    for r in world.roads:
        if not r.get("name") or r["c"] not in HOME_CLASSES or r["sp"] > 50 or "parkplatz" in r["name"].lower():
            continue
        for i, (x, z, d) in enumerate(_along(r["pts"], PLOT_M / 2.0, PLOT_M)):
            if not R.on_driven_road(world, x, z) or any(_dist(x, z, a, b) < PLOT_M * 0.8 for a, b in used):
                continue
            side = 1 if i % 2 else -1
            used.append((x, z))
            out.append({"k": "house", "r": r["id"], "s": r["name"], "v": village(x, z), "g": [round(x, 1), round(z, 1)],
                        "x": round(x - d[1] * SIDE_M * side, 1), "z": round(z + d[0] * SIDE_M * side, 1)})
    out.sort(key=lambda h: (h["v"], h["s"], h["g"][0], h["g"][1]))
    for h in out:
        key = (h["v"], h["s"])
        count[key] = count.get(key, 0) + 1
        km = _dist(h["x"], h["z"], *RING) / 1000.0
        h.update(id=f"H{int(round(h['g'][0]))}_{int(round(h['g'][1]))}".replace("-", "m"), n=f"{h['s']}, plot {count[key]}",
                 t=2 if km < TIER_KM[0] else 1 if km < TIER_KM[1] else 0)
        del h["s"], h["r"]

    def spot(x, z, m=60):
        s = R.place_spot(world, x, z, m)
        return None if s is None else [round(s[0], 1), round(s[1], 1)]

    # fuel stations: rows of one station are merged
    names = {}

    def name(text, v):
        names[(text, v)] = names.get((text, v), 0) + 1
        return text if names[(text, v)] == 1 else f"{text} {names[(text, v)]}"
    fuel = []
    for f in world.fuel:
        hit = next((g for g in fuel if _dist(g["x"], g["z"], f["x"], f["z"]) <= MERGE_M), None)
        if hit:
            hit["ids"].append(str(f["id"]))
            continue
        g = spot(f["x"], f["z"])
        if g:
            fuel.append({"id": "B" + str(f["id"]), "k": "fuel", "t": 0, "n": name("Fuel station", f["village"]), "v": f["village"],
                         "x": f["x"], "z": f["z"], "g": g, "ids": [str(f["id"])]})
    rows = []
    for p in world.pois:
        k = "garage" if p["kind"] in GARAGES else "hq" if p["kind"] in HQ else None
        g = spot(p["x"], p["z"], 60 if k == "garage" else 90) if k else None
        if g:
            street = p["label"].split(", ", 1)[1] if ", " in p["label"] else ""
            text = p["kind"].capitalize() + (f", {street}" if street else "")
            rows.append({"id": ("B" if k == "garage" else "Q") + str(p["id"]), "k": k, "t": 0, "n": name(text, p["village"]),
                         "v": p["village"], "x": p["x"], "z": p["z"], "g": g, "ids": [str(p["id"])]})
    return out + fuel + rows


def main(argv):
    import evo_rp
    import evo_world
    src, dst = (argv + ["eifel_world.json", "eifel_property.json"][len(argv):])[:2]
    rows = build(evo_world.load_world(src), evo_rp)
    if len({r["id"] for r in rows}) != len(rows):
        sys.exit("two places with one id")
    with open(dst, "w", encoding="utf-8", newline="\n") as f:
        f.write('{"attribution": "Map data (c) OpenStreetMap contributors, ODbL", "places": [\n')
        f.write(",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":"), sort_keys=True) for r in rows))
        f.write("\n]}\n")
    kinds = {}
    for r in rows:
        kinds[(r["k"], r["t"])] = kinds.get((r["k"], r["t"]), 0) + 1
    print(len(rows), "places", kinds)


if __name__ == "__main__":
    main(sys.argv[1:])
