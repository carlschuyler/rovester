# API

The chat has no LLM of its own: it answers `/` commands by rule (`/help` lists them) and keeps
everything else as notes. Planning happens in an assistant or any client that can make HTTP
requests, which posts its results with an API token. Open chat pages show them as they arrive
(Server-Sent Events).

Signed-in API docs are at `/api/docs`.

## Tokens

    ./rovester token you@example.com            # prints a new API token (keep it secret)
    ./rovester token you@example.com --revoke   # ends all of that user's tokens

Send it as `Authorization: Bearer <token>`. The browser uses a session cookie instead.

## Posting to the chat

    curl -s -H "Authorization: Bearer $ROVESTER_TOKEN" -H 'Content-Type: application/json' \
         -d '{"body": "Base 1: {{place:Orvieto}}, 3 nights"}' "$ROVESTER_URL/api/messages"

The message goes to the user's latest plan unless it names a `conversation_id`. A plan is a
conversation with a title: `GET`/`POST /api/conversations`. A `view` (e.g. `"/places"`) adds a
link to open.

Words wrapped as `{{place:...}}`, `{{work:...}}`, `{{food:...}}` or `{{source:...}}` are
coloured by kind.

## Itineraries

`PUT /api/conversations/N/stops` writes a plan's itinerary: the timeline and map at `/plans/N`,
each place with a note on what it is. The plan's chat is at `/plans/N/chat`.

## For assistants

`skills/rovester-chat/SKILL.md` teaches an assistant this API: posting, reading the user's chat
notes, and reading or adding places. It needs `ROVESTER_URL` and `ROVESTER_TOKEN` in its
environment.
