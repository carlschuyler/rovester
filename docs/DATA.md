# Data

Everything but exchange rates is a local copy: no network is needed at runtime for names, facts
or maps. Rebuild commands run in the project's environment. Licenses are in
[THIRD-PARTY-NOTICES.md](../THIRD-PARTY-NOTICES.md).

## Place names

`geo/cities.tsv.gz`: places of 1000 or more people, from [GeoNames](https://www.geonames.org/)
(CC BY 4.0). Names you type for pins are looked up here. Rebuild:

    python geo/build_cities.py

## Country facts

`static/countries.json`, shown when hovering a country on the Places map: the time there and
yours, sunrise and sunset at its capital, population, GDP, currency, the 10 biggest cities,
languages (including minority and indigenous ones), industries, tourism, people, government,
land, and links. Rebuild:

    python geo/build_countries.py

Sources: GeoNames (CC BY 4.0), Wikidata (CC0), Glottolog (CC BY 4.0), UN Tourism via Our World
in Data (CC BY 4.0), the final edition of the CIA World Factbook (public domain; read from the
factbook/factbook.json mirror) and the tz database. The Factbook gives language shares only for
some countries, and none split native from non-native speakers.

## Exchange rates

The one thing fetched at runtime: `GET /api/rates` gets them from ExchangeRate-API's open access
(no key, updated daily) and keeps them in memory for 3 hours. If it can't, the tooltip says so.

## World map

`static/vendor/countries-50m.json` (world-atlas 2.0.2, from Natural Earth, public domain), drawn
with `static/vendor/topojson-client.min.js` (topojson-client 3.1.0, ISC).
