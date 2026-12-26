"""Rebuild static/countries.json: facts about each country for the Places map's tooltip, keyed
as the map's countries are (ISO 3166-1 numeric code, else the map's name).

Sources, read at build time only:
- GeoNames (https://www.geonames.org, CC BY 4.0): codes, capital and its coordinates, area,
  currency, calling code, the 10 biggest cities.
- Wikidata (CC0): latest population, nominal GDP, HDI, Wikipedia and Wikivoyage articles;
  each country's official languages.
- Glottolog (https://glottolog.org, CC BY 4.0): the languages spoken in each country, and how
  endangered each is; all but the country's official ones make its minority and indigenous
  languages.
- The CIA World Factbook (public domain), discontinued February 2026; its final edition from
  the factbook/factbook.json mirror: languages, industries, religions, government and more.
- UN Tourism, via Our World in Data (CC BY 4.0): international tourist arrivals, and tourism's
  direct share of GDP.
- The tz database's zone.tab (this machine's): each country's time zone, the one nearest its
  capital.

Run: uv run python geo/build_countries.py
"""
import csv
import html
import io
import json
import math
import re
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zoneinfo
from collections import defaultdict
from pathlib import Path

GEONAMES = "https://download.geonames.org/export/dump/"
FACTBOOK = "https://codeload.github.com/factbook/factbook.json/tar.gz/refs/heads/master"
WIKIDATA = "https://query.wikidata.org/sparql"
OWID = "https://ourworldindata.org/grapher/{}.csv?v=1&csvType=full&useColumnShortNames=true"
GLOTTOLOG = "https://raw.githubusercontent.com/glottolog/glottolog-cldf/v5.4/cldf/"
UA = "country-facts-build/1.0 (offline data build)"
ROOT = Path(__file__).resolve().parent.parent
MAP = ROOT / "static" / "vendor" / "countries-50m.json"
OUT = ROOT / "static" / "countries.json"

# Map features with no ISO numeric code, keyed by name: the country whose facts they show.
BY_NAME = {"Kosovo": "XK", "N. Cyprus": "CY", "Somaliland": "SO",
           "Indian Ocean Ter.": "CX", "Siachen Glacier": "IN"}
MINORITY_LIMIT = 40  # minority languages per country; the tooltip says how many more
# Countries missing from zone.tab
ZONE = {"XK": "Europe/Belgrade"}


def fetch(url, accept=None, tries=4):
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(
        {"Accept": accept} if accept else {})})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code != 429 or tries <= 1:
            raise
        wait = int(e.headers.get("Retry-After") or 65)
        print(f"rate limited; retrying in {wait}s")
        time.sleep(wait)
        return fetch(url, accept, tries - 1)


def geonames_countries():
    out = {}
    for line in fetch(GEONAMES + "countryInfo.txt").decode().splitlines():
        if line.startswith("#"):
            continue
        f = line.split("\t")
        out[f[0]] = {"iso2": f[0], "iso3": f[1], "numeric": f[2].zfill(3), "fips": f[3],
                     "name": f[4], "capital": f[5], "area_km2": float(f[6] or 0) or None,
                     "tld": f[9], "currency": f[11] and f"{f[11]} ({f[10]})".strip(),
                     "currency_code": f[10],
                     "phone": f[12] and "+" + f[12].lstrip("+")}
    return out


def geonames_cities():
    """The 10 biggest places per country, and each capital's coordinates."""
    with zipfile.ZipFile(io.BytesIO(fetch(GEONAMES + "cities15000.zip"))) as z:
        text = z.read("cities15000.txt").decode()
    by_cc, capital = defaultdict(list), {}
    for line in text.splitlines():
        f = line.split("\t")
        name, lat, lon, code, cc, pop = f[1], float(f[4]), float(f[5]), f[7], f[8], int(f[14] or 0)
        by_cc[cc].append((pop, name))
        if code == "PPLC" and (cc not in capital or pop > capital[cc][2]):
            capital[cc] = (lat, lon, pop)
    top = {cc: [{"name": n, "population": p} for p, n in sorted(rows, reverse=True)[:10]]
           for cc, rows in by_cc.items()}
    return top, {cc: (round(la, 4), round(lo, 4)) for cc, (la, lo, _) in capital.items()}


def wikidata():
    """(ISO2 -> facts, ISO2 -> Glottocodes of its official languages), in one query: Wikidata
    rate-limits hard at times."""
    query = """
    SELECT ?iso ?prop ?value ?when ?wiki ?voyage ?official WHERE {
      {
        ?c wdt:P297 ?iso .
        OPTIONAL { ?wiki schema:about ?c ; schema:isPartOf <https://en.wikipedia.org/> . }
        OPTIONAL { ?voyage schema:about ?c ; schema:isPartOf <https://en.wikivoyage.org/> . }
        OPTIONAL {
          VALUES (?prop ?p ?ps ?pq) { ("population" p:P1082 ps:P1082 pq:P585)
                                      ("gdp" p:P2131 ps:P2131 pq:P585)
                                      ("hdi" p:P1081 ps:P1081 pq:P585) }
          ?c ?p ?st . ?st ?ps ?value .
          OPTIONAL { ?st ?pq ?when . }
          ?st wikibase:rank ?rank . FILTER(?rank != wikibase:DeprecatedRank)
        }
      } UNION { ?c wdt:P297 ?iso ; wdt:P37 ?ol . ?ol wdt:P1394 ?official . }
    }"""
    url = WIKIDATA + "?" + urllib.parse.urlencode({"query": query, "format": "json"})
    rows = json.loads(fetch(url, "application/sparql-results+json"))["results"]["bindings"]
    out, official = defaultdict(dict), defaultdict(set)
    for r in rows:
        if "official" in r:
            official[r["iso"]["value"].upper()].add(r["official"]["value"])
            continue
        d = out[r["iso"]["value"].upper()]
        if "wiki" in r:
            d["wikipedia"] = r["wiki"]["value"]
        if "voyage" in r:
            d["wikivoyage"] = r["voyage"]["value"]
        if "prop" in r:
            when = r.get("when", {}).get("value", "")
            key, val = r["prop"]["value"], float(r["value"]["value"])
            if when >= d.get(key, ("", 0))[0]:
                d[key] = (when, val)
    for d in out.values():
        for key in ("population", "gdp", "hdi"):
            if key in d:
                when, val = d[key]
                d[key] = {"value": round(val, 3) if key == "hdi" else int(val),
                          "year": when[:4] or None}
    return out, official


# Glottolog's endangerment levels, least endangered first
AES = ["not endangered", "threatened", "shifting", "moribund", "nearly extinct", "extinct"]
# Language-level entries that aren't someone's language
NOT_LANGUAGES = {"Artificial_Language", "Speech_Register", "Unattested"}


def minority_languages(official):
    """ISO2 -> {languages: [{name, status, glottocode}], more}: the languages Glottolog places
    in the country, but not its official ones; least endangered first, extinct last."""
    def table(name):
        return csv.DictReader(io.StringIO(fetch(GLOTTOLOG + name).decode()))

    status, category = {}, {}
    for v in table("values.csv"):
        if v["Parameter_ID"] == "aes":
            status[v["Language_ID"]] = AES[int(v["Value"]) - 1]
        elif v["Parameter_ID"] == "category":
            category[v["Language_ID"]] = v["Value"]
    by_cc = defaultdict(list)
    for lang in table("languages.csv"):
        code = lang["Glottocode"]
        if lang["Level"] != "language" or category.get(code) in NOT_LANGUAGES:
            continue
        for cc in filter(None, lang["Countries"].split(";")):
            if code not in official.get(cc, ()):
                by_cc[cc].append({"name": lang["Name"], "status": status.get(code),
                                  "glottocode": code})
    out = {}
    for cc, langs in by_cc.items():
        langs.sort(key=lambda x: (AES.index(x["status"]) if x["status"] else len(AES),
                                  x["name"].casefold()))
        out[cc] = {"languages": langs[:MINORITY_LIMIT],
                   "more": max(0, len(langs) - MINORITY_LIMIT)}
    return out


def owid_series(chart, column):
    """ISO3 -> {year: value} from an Our World in Data chart."""
    out = defaultdict(dict)
    for r in csv.DictReader(io.StringIO(fetch(OWID.format(chart)).decode())):
        if r["code"] and not r["code"].startswith("OWID_") and r[column]:
            out[r["code"]][int(r["year"])] = float(r[column])
    return out


def tourism():
    """ISO3 -> latest tourist arrivals (and 2019's, when the latest is from the pandemic or
    before) and tourism's direct share of GDP."""
    arrivals = owid_series("international-tourist-arrivals-by-region-of-origin",
                           "in_tour_arrivals_trips_total_overnight_vis_tourists")
    share = owid_series("tourism-gdp-proportion-of-total-gdp", "tourism_share_gdp")
    out = defaultdict(dict)
    for iso3, years in arrivals.items():
        y = max(years)
        out[iso3]["arrivals"] = {"value": int(years[y]), "year": str(y)}
        if y <= 2021 and 2019 in years:
            out[iso3]["arrivals_2019"] = int(years[2019])
    for iso3, years in share.items():
        y = max(years)
        out[iso3]["gdp_share"] = {"value": round(years[y], 1), "year": str(y)}
    return out


def factbook():
    """FIPS code (lower case) -> the country's Factbook profile."""
    out = {}
    with tarfile.open(fileobj=io.BytesIO(fetch(FACTBOOK)), mode="r:gz") as t:
        for m in t.getmembers():
            p = Path(m.name)
            if m.isfile() and p.suffix == ".json" and len(p.parts) == 3 and len(p.stem) == 2:
                out[p.stem] = json.load(t.extractfile(m))
    return out


def clean(text):
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or "")).replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def shorten(s, n=220):
    return s if not s or len(s) <= n else s[:n].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def note(profile, *path):
    for k in path:
        profile = (profile or {}).get(k)
    n = clean(profile.get("note")) if isinstance(profile, dict) else ""
    return re.sub(r"^note\s*\d*\s*:?\s*", "", n, flags=re.IGNORECASE) or None


def text(profile, *path):
    for k in path:
        if not isinstance(profile, dict) or k not in profile:
            return None
        profile = profile[k]
    return clean(profile.get("text")) if isinstance(profile, dict) else None


def split_top(s, at=",;"):
    """Split at commas and semicolons (or the given characters) outside parentheses."""
    parts, depth, cur = [], 0, ""
    for ch in s:
        depth += ch == "("
        depth -= ch == ")"
        if ch in at and depth == 0:
            parts.append(cur.strip())
            cur = ""
        else:
            cur += ch
    return [p for p in parts + [cur.strip()] if p]


EST = re.compile(r"\s*\((?:\d{4}|[^)]*\best\.?)[^)]*\)\s*$")


def shares(s, limit):
    """'Spanish (official) 94.6%, English 2.4% (2020 est.)' -> [{name, percent}]. Text after a
    semicolon is a remark on the list, not more of it ('...; English is the subsidiary
    official language'): kept whole, as {name, percent: None, remark: True}, after the list."""
    if not s:
        return []
    s = re.split(r"\bnote\s*:|\(\d{4}[^)]*\)", s, flags=re.IGNORECASE)[0].strip()
    main, *rest = split_top(EST.sub("", s), ";") or [""]
    remarks = [re.sub(r"^note\s*-\s*", "", clean(x), flags=re.IGNORECASE) for x in rest]
    out = []
    for part in split_top(main):
        m = re.search(r"(<?\s*\d+(?:\.\d+)?)%", part)
        name = clean(part.replace(m.group(0), " ")) if m else part
        name = name.removeprefix("note:").strip()
        if name and not name.lower().startswith(("note", "data ")):
            out.append({"name": name, "percent": m and m.group(1).replace(" ", "")})
    return out[:limit] + [{"name": x, "percent": None, "remark": True} for x in remarks if x]


def items(s, limit):
    return [clean(p) for p in split_top(EST.sub("", s or ""))][:limit]


def factbook_facts(p):
    if not p:
        return {}
    pas, gov, geo, eco = "People and Society", "Government", "Geography", "Economy"
    gdp_ppp = (p.get(eco, {}).get("Real GDP (purchasing power parity)") or {})
    ppp = next((clean(v["text"]) for k, v in gdp_ppp.items()
                if isinstance(v, dict) and "text" in v), None)
    gdp_pc = (p.get(eco, {}).get("Real GDP per capita") or {})
    ppp_pc = next((clean(v["text"]) for k, v in gdp_pc.items()
                   if isinstance(v, dict) and "text" in v), None)
    lang = (text(p, pas, "Languages", "Languages") or text(p, pas, "Languages")), \
        (note(p, pas, "Languages", "Languages") or note(p, pas, "Languages"))
    facts = {
        "languages": shares(lang[0], 30),
        "languages_note": lang[1],
        "industries": items(text(p, eco, "Industries"), 5),
        "religions": shares(text(p, pas, "Religions"), 6),
        "ethnic_groups": shares(text(p, pas, "Ethnic groups"), 6),
        "government": text(p, gov, "Government type"),
        "independence": text(p, gov, "Independence"),
        "national_holiday": text(p, gov, "National holiday"),
        "median_age": text(p, pas, "Median age", "total"),
        "life_expectancy": text(p, pas, "Life expectancy at birth", "total population"),
        "literacy": text(p, pas, "Literacy", "total population"),
        "urban_share": text(p, pas, "Urbanization", "urban population"),
        "gdp_ppp": ppp,
        "gdp_ppp_per_capita": ppp_pc,
        "climate": shorten(text(p, geo, "Climate")),
        "terrain": shorten(text(p, geo, "Terrain")),
        "natural_hazards": shorten(text(p, geo, "Natural hazards")),
        "capital_coords": text(p, gov, "Capital", "geographic coordinates"),
        "electricity_access": text(p, "Energy", "Electricity access", "electrification - total population"),
    }
    return {k: v for k, v in facts.items() if v}


def dms(s):
    """'41 54 N, 12 29 E' -> (41.9, 12.4833)"""
    m = re.match(r"(\d+) (\d+) ([NS]), (\d+) (\d+) ([EW])", s or "")
    if not m:
        return None
    a, b, ns, c, d, ew = m.groups()
    return (round((int(a) + int(b) / 60) * (1 if ns == "N" else -1), 4),
            round((int(c) + int(d) / 60) * (1 if ew == "E" else -1), 4))


def zones():
    """ISO2 -> [(lat, lon, zone)] from zone.tab."""
    path = next(Path(d) / "zone.tab" for d in zoneinfo.TZPATH if (Path(d) / "zone.tab").is_file())

    def coord(s, deg):
        sign = -1 if s[0] == "-" else 1
        s = s[1:]
        return sign * (int(s[:deg]) + int(s[deg:deg + 2]) / 60 + int(s[deg + 2:deg + 4] or 0) / 3600)

    out = defaultdict(list)
    for line in path.read_text().splitlines():
        if line.startswith("#"):
            continue
        cc, co, tz = line.split("\t")[:3]
        m = re.match(r"([+-]\d+)([+-]\d+)$", co)
        lat, lon = m.groups()
        out[cc].append((coord(lat, 2), coord(lon, 3), tz))
    return out


def nearest_zone(cands, at):
    if not cands:
        return None
    if not at:
        return cands[0][2]
    return min(cands, key=lambda c: math.hypot(c[0] - at[0], (c[1] - at[1])
                                                * math.cos(math.radians(at[0]))))[2]


def main():
    def step(name, fn, *args):
        print(f"{name}…", flush=True)
        return fn(*args)

    gn = step("GeoNames countries", geonames_countries)
    top, capitals = step("GeoNames cities", geonames_cities)
    wd, official = step("Wikidata", wikidata)
    minority = step("Glottolog", minority_languages, official)
    trips = step("UN Tourism", tourism)
    fb = step("Factbook", factbook)
    tz = zones()
    world = json.loads(MAP.read_text())
    out = {}
    for g in world["objects"]["countries"]["geometries"]:
        name = g["properties"]["name"]
        key = g.get("id") or name
        cc = BY_NAME.get(name) or next((c for c, v in gn.items() if v["numeric"] == g.get("id")), None)
        if not cc:
            print(f"no country for {key} {name}")
            continue
        c = gn[cc]
        facts = factbook_facts(fb.get(c["fips"].lower()))
        cap = capitals.get(cc) or dms(facts.pop("capital_coords", None))
        facts.pop("capital_coords", None)
        d = {"name": c["name"], "iso2": cc, "iso3": c["iso3"], "capital": c["capital"] or None,
             "capital_at": cap, "timezone": nearest_zone(tz.get(cc, []), cap) or ZONE.get(cc),
             "area_km2": c["area_km2"], "currency": c["currency"] or None,
             "currency_code": c["currency_code"] or None,
             "phone": c["phone"] or None, "tld": c["tld"] or None,
             "cities": top.get(cc, []), **wd.get(cc, {}), **facts,
             "minority_languages": minority.get(cc, {}).get("languages"),
             "minority_more": minority.get(cc, {}).get("more"),
             "tourism": trips.get(c["iso3"])}
        out[key] = {k: v for k, v in d.items() if v not in (None, [], "")}
    # Currencies by ISO2, so the page can find the visitor's own from their locale's region
    currencies = {cc: c["currency_code"] for cc, c in gn.items() if c["currency_code"]}
    out = {"countries": out, "currencies": currencies}
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":"), sort_keys=True))
    print(f"{len(out['countries'])} countries to {OUT} ({OUT.stat().st_size // 1024} KiB)")


if __name__ == "__main__":
    main()
