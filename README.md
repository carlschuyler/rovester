# Rovester

[![Live demo](https://img.shields.io/badge/demo-live-brightgreen)](https://carlschuyler.com/go/rovester)
![License: MIT](https://img.shields.io/badge/license-MIT-blue)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL | SQLite](https://img.shields.io/badge/PostgreSQL%20%7C%20SQLite-4169E1?logo=postgresql&logoColor=white)

A personal travel companion, styled like a retro terminal. It does two things:

- **Plans trips.** Each plan is an itinerary on a timeline beside a map, with day trips, a note
  on each place, and your own pins. Each plan also has a chat for brainstorming it.
- **Keeps the places you've been**, from countries down to single sites, with dated trips, on a
  world map. Hover over a country for its facts: local time, sunrise and sunset, population,
  currency and exchange rate, languages and more.

The app has no AI of its own. An AI assistant (or anything that can make HTTP requests) does the
planning and writes the results into the chat and onto the map through Rovester's API. Family
and friends can follow along as guests.

The demo gives each visitor a copy of their own, with a made-up plan (a month in Italy, to learn
Italian) and made-up places.

## Motivation

To plan trips in one place, instead of juggling map apps, rental car sites, hotel booking sites
and the rest.

## History

It started in December 2026 as a tracker of places visited, and became a trip planner within
the month: plans with a chat and an itinerary view, then guests, then country facts on the map.

## Fun facts

The country facts draw partly on the final edition of the CIA World Factbook, which was
discontinued in February 2026.

## More

- [Developers](docs/DEVELOPERS.md): running it, tests, configuration, deploying
- [API](docs/API.md): how an assistant or script reads and writes plans, chats and places
- [Data](docs/DATA.md): where the place names, country facts and maps come from
- [License](LICENSE) (MIT) and [third-party notices](THIRD-PARTY-NOTICES.md)
