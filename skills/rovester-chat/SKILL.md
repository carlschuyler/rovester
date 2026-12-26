---
name: rovester-chat
description: Read and write the user's Rovester travel chat and places - post trip plans, findings and questions to the chat page, read the notes the user typed there, and read or add places they've visited. Use when the user is planning or riffing on a trip and wants the results in Rovester, or asks what they wrote in it.
---

# Rovester chat

Rovester is the user's travel web app. Its chat page has no LLM: you do the planning here, and
post what you produce to it. Open chat pages show your messages as they arrive.

Needs two environment variables (ask the user if either is missing; never print the token):

- `ROVESTER_URL`: where the app runs, e.g. `http://127.0.0.1:8004` (the app takes the next free
  port if that one is busy, so check its "Listening on" line).
- `ROVESTER_TOKEN`: an API token, made with `rovester token <user>` (the script in the rovester repo).

Every request sends `Authorization: Bearer $ROVESTER_TOKEN`. Errors come back as
`{"error": "..."}`.

## Post to the chat

`POST /api/messages` with JSON `{"body": "...", "conversation_id": N, "view": "/places"}`.
Only `body` is needed: without `conversation_id` it goes to the latest conversation; `view`
adds a link to a page. Build the JSON with a tool that escapes it, e.g.

```bash
python3 -c 'import json,sys; print(json.dumps({"body": sys.stdin.read()}))' <<'EOF' \
  | curl -sf -H "Authorization: Bearer $ROVESTER_TOKEN" -H 'Content-Type: application/json' \
         --data-binary @- "$ROVESTER_URL/api/messages"
Base 1: {{place:Orvieto}}, 3 nights. Parking outside the walls.
EOF
```

The chat is a terminal: plain text, kept as written (line breaks too). Wrap names so they show
in colour: `{{place:Siena}}`, `{{work:A Room with a View}}` (books, films, TV),
`{{food:Sagrantino}}` (food and drink), `{{source:Wikivoyage}}`. Keep each message to one
point (a base, a day, a question), not the whole plan at once.

## Plans

A plan is a conversation with a title; its page, `$ROVESTER_URL/plans/N`, opens on its simple view (below); its chat is
`$ROVESTER_URL/plans/N/chat`.

- `GET /api/conversations`: the plans, newest first: `[{"id", "title", "created_at"}]`.
- `POST /api/conversations` `{"title": "..."}` starts one; returns `{"id"}`. Ask the user first.

## A plan's simple view

`$ROVESTER_URL/plans/N` shows the plan's itinerary as a timeline beside a map, each place
with an (i) saying what it is. Write it whole (it replaces what was there; open views redraw):
`PUT /api/conversations/N/stops` with

    {"stops": [{"name": "Cortona", "kind": "base", "arrive_on": "2026-11-22",
                "leave_on": "2026-11-25", "lat": 43.275, "lon": 11.985,
                "info": "What the place is, for this traveller, in 2-4 sentences.",
                "trips": [{"name": "Orvieto", "lat": 42.718, "lon": 12.11, "info": "..."}]},
               {"name": "Malpensa airport", "kind": "stop", "lat": 45.63, "lon": 8.72}]}

`kind`: `base` (where they sleep; numbered on the map) or `stop` (an airport, a stopover).
`trips`: day trips from that base (`arrive_on` optional). Dates are ISO; coordinates are
decimal degrees. Keep it in step with the chat: rewrite it whenever the plan changes, and post
a message with `"view": "/plans/N"` so the chat links to it.

The user can add their own pins to the map (cities, for now): `GET /api/conversations/N/pins`
gives `[{"id", "name", "kind", "lat", "lon", "added_by"}]` (`added_by`: the guest who added
it, or null for the user). Read them when planning: they are places the user, or their family
and friends, want considered. Don't change or remove them.

## Read what the user wrote

- `GET /api/conversations/current`: the latest conversation, `{"id", "messages": [...]}`.
  Messages have `author`: `you` (typed by the user in the chat page), `guest` (typed by one
  of the user's guests, family or friends; `sender` says who), `app` (the page's own replies
  to `/` commands) or `claude` (posted through this API).
- `GET /api/conversations`: all of them; `GET /api/conversations/N/messages`: one.

Treat the user's chat notes as their brainstorm: read them before planning.

## Places visited

- `GET /api/places`: every place, with `kind` (country, territory, region, city, site, other),
  `parent_id`, `notes`, `map_key` and dated `visits`.
- `POST /api/places` `{"name", "kind", "parent_id", "notes"}` adds one; `POST
  /api/places/N/visits` `{"started_on": "YYYY-MM-DD", "ended_on", "notes"}` adds a visit.
  Ask the user before adding or changing places.

Visited places can count for a suggestion or against it: some trips are about going
somewhere new. Ask which, if the user hasn't said.

## A planning session

When the user asks you to plan a trip (or a what-if, such as "what if I'd had this before my
Italy trip?"):

1. Find the plan: `GET /api/conversations` and match the title they name (e.g. "Italy, what
   if"); none matches: ask whether to start one. Post everything with its `conversation_id`,
   and give the user its page, `$ROVESTER_URL/plans/N` (its chat: `/plans/N/chat`).
2. Read their notes there: the brainstorm (places, interests, constraints, dates). Read places
   visited too.
3. Ask, here, what the plan needs and the notes don't say, a few questions at a time: exact
   dates, the party (people, rooms, beds), car or not, minimum nights per stay, booking sites
   and loyalty programmes, places they've been: go again or skip. Post a short summary of
   their answers to the chat, so the conversation there stays whole.
4. Post the plan one point per message: the bases (2-3 nights each unless they say otherwise),
   then for each base its history for their interests, sights, food and drink, books and films
   set there; things to book early (timed-entry sights); driving and parking (historic-centre
   traffic zones); wet-day alternatives; forums to ask in. Name your sources with
   `{{source:...}}`.
5. Never invent facts the plan depends on (opening days, prices, distances, whether something
   needs booking): look them up, or say it needs checking.
6. Something they want but can't fit (sold out, closed, too far): post it as "missed, see next
   time: ..." so it carries into the next plan.
