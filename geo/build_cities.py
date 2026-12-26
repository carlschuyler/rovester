"""Rebuild geo/cities.tsv.gz from GeoNames (https://www.geonames.org, CC BY 4.0): every place
of 1000 or more people, with its region and country. Run: uv run python geo/build_cities.py"""
import gzip
import io
import urllib.request
import zipfile
from pathlib import Path

DUMP = "https://download.geonames.org/export/dump/"
OUT = Path(__file__).with_name("cities.tsv.gz")


def fetch(name):
    with urllib.request.urlopen(DUMP + name) as r:
        return r.read()


def main():
    admin = {}
    for line in fetch("admin1CodesASCII.txt").decode().splitlines():
        code, name, *_ = line.split("\t")
        admin[code] = name
    countries = {}
    for line in fetch("countryInfo.txt").decode().splitlines():
        if not line.startswith("#"):
            f = line.split("\t")
            countries[f[0]] = f[4]
    with zipfile.ZipFile(io.BytesIO(fetch("cities1000.zip"))) as z:
        text = z.read("cities1000.txt").decode()
    rows = []
    for line in text.splitlines():
        f = line.split("\t")
        name, ascii_, lat, lon, cc, a1, pop = f[1], f[2], f[4], f[5], f[8], f[10], f[14]
        rows.append((name, ascii_ if ascii_ != name else "", admin.get(f"{cc}.{a1}", ""),
                     countries.get(cc, cc), f"{float(lat):.4f}", f"{float(lon):.4f}",
                     pop or "0"))
    rows.sort(key=lambda r: -int(r[6]))
    with gzip.open(OUT, "wt", encoding="utf-8", compresslevel=9) as out:
        out.write("name\tascii\tregion\tcountry\tlat\tlon\tpopulation\n")
        for r in rows:
            out.write("\t".join(x.replace("\t", " ") for x in r) + "\n")
    print(f"{len(rows)} places to {OUT}")


if __name__ == "__main__":
    main()
