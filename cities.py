"""Looking up cities by name, offline: geo/cities.tsv.gz (from GeoNames, CC BY 4.0; rebuilt by
geo/build_cities.py), loaded on first use. Rows are sorted biggest first."""
import gzip
import math
import threading
import unicodedata
from pathlib import Path

DATA = Path(__file__).parent / "geo" / "cities.tsv.gz"
_rows = None
_lock = threading.Lock()


def fold(s):
    """Lower case without accents, so "san gimignano" finds "San Gimignano"."""
    return "".join(c for c in unicodedata.normalize("NFKD", s.casefold())
                   if not unicodedata.combining(c))


def _load():
    global _rows
    with _lock:
        if _rows is None:
            rows = []
            with gzip.open(DATA, "rt", encoding="utf-8") as f:
                next(f)
                for line in f:
                    name, ascii_, region, country, lat, lon, pop = line.rstrip("\n").split("\t")
                    keys = {fold(name), fold(ascii_ or name)}
                    rows.append((tuple(keys), name, region, country, float(lat), float(lon),
                                 int(pop)))
            _rows = rows
    return _rows


def _km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    h = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 12742 * math.asin(math.sqrt(h))


NEAR_KM = 400


def search(query, limit=8, near=None):
    """Places whose name starts with query: exact names first; then, given near (lat, lon),
    those within NEAR_KM of it; then bigger before smaller."""
    q = fold(query.strip())
    if not q:
        return []
    found = []
    for keys, name, region, country, lat, lon, pop in _load():
        if any(k.startswith(q) for k in keys):
            close = near is not None and _km(near[0], near[1], lat, lon) <= NEAR_KM
            found.append(((q not in keys, not close), name, region, country, lat, lon))
            if len(found) >= 500:
                break
    found.sort(key=lambda f: f[0])  # stable: bigger first within each rank
    return [{"name": n, "region": r, "country": c, "lat": la, "lon": lo}
            for _, n, r, c, la, lo in found[:limit]]
