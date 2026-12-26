"""The web app (FastAPI): home at /, the plans at /plans, a plan's simple view (itinerary and
map) at /plans/N and its chat at /plans/N/chat, places visited at /places, the JSON API under /api,
sign-in at /login. Everything but /login and /logout needs a signed-in user: a session cookie,
or for the API an `Authorization: Bearer <token>` header from a client that isn't the browser
(such as Claude Code). Open pages get changes live from /api/events (Server-Sent Events).

The database connection is shared, so calls to it take LOCK; blocking calls run in FastAPI's
thread pool (sync endpoints, or `locked` from async ones)."""
import asyncio
import threading
from datetime import date
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import parse_qs

from fastapi import Body, FastAPI, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, Field

import accounts
import chat
import cities
import db
import demo
import rates

STATIC = Path(__file__).parent / "static"
LOCK = threading.Lock()
PUBLIC = {"/login", "/logout", "/login/guest"}
JsonBody = Annotated[dict, Body(default_factory=dict)]  # any JSON object; the db checks it


def _locked(fn, *args):
    with LOCK:
        return fn(*args)


async def locked(fn, *args):
    return await run_in_threadpool(_locked, fn, *args)


class Hub:
    """Live events per user, for their open chat pages (within this one process)."""

    def __init__(self):
        self.queues = {}

    def subscribe(self, user):
        q = asyncio.Queue()
        self.queues.setdefault(user, set()).add(q)
        return q

    def unsubscribe(self, user, q):
        subscribers = self.queues.get(user, set())
        subscribers.discard(q)
        if not subscribers:
            self.queues.pop(user, None)

    def publish(self, user, kind, data):
        for q in self.queues.get(user, ()):
            q.put_nowait((kind, data))


class ChatIn(BaseModel):
    conversation_id: int
    text: str = Field(max_length=20_000)


class PlanIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class TripIn(BaseModel):
    """A day trip from a base."""
    name: str = Field(min_length=1, max_length=200)
    arrive_on: date | None = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    info: str | None = Field(default=None, max_length=5000)


class StopIn(TripIn):
    """A stop in a plan's itinerary: a base (where you sleep) or another stop (an airport)."""
    kind: Literal["base", "stop"] = "base"
    leave_on: date | None = None
    trips: list[TripIn] = []


class PinIn(BaseModel):
    """A pin the user adds to a plan's map."""
    name: str = Field(min_length=1, max_length=200)
    kind: Literal["city"] = "city"
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class StopsIn(BaseModel):
    stops: list[StopIn] = Field(max_length=100)


class MessageIn(BaseModel):
    body: str = Field(max_length=200_000)
    conversation_id: int | None = None  # default: the latest conversation
    view: str | None = Field(default=None, max_length=200)


def from_env():
    """The app on the database the environment names (for uvicorn's reloader)."""
    import app

    return create_app(app.open_db())


def create_app(database):
    app = FastAPI(title="Rovester", docs_url="/api/docs", openapi_url="/api/openapi.json",
                  redoc_url=None)
    hub = Hub()
    in_demo = demo.enabled()
    links = demo.Links(demo.key()) if in_demo else None

    def https(request):
        return request.headers.get("x-forwarded-proto") == "https"

    def set_session(response, request, token):
        response.set_cookie(accounts.SESSION_COOKIE, token,
                            max_age=accounts.SESSION_TTL if token else 0, path="/",
                            httponly=True, samesite="lax", secure=https(request))
        return response

    @app.middleware("http")
    async def require_user(request: Request, call_next):
        path = request.url.path
        if path in PUBLIC:
            return await call_next(request)
        user = await locked(db.session_user, database,
                            request.cookies.get(accounts.SESSION_COOKIE, ""))
        auth = request.headers.get("authorization", "")
        if not user and path.startswith("/api/") and auth.lower().startswith("bearer "):
            user = await locked(db.api_token_user, database, auth[7:].strip())
        if not user:
            if path.startswith("/api/"):
                return JSONResponse({"error": "Sign in first"}, 401)
            return RedirectResponse("/login", 303)
        # a guest (family, friends) acts on their owner's plans and places, with limits
        owner = await locked(db.guest_of, database, user)
        request.state.user, request.state.owner = user, owner or user
        request.state.guest = owner is not None
        return await call_next(request)

    @app.exception_handler(db.ValidationError)
    async def bad_input(request, e):
        return JSONResponse({"error": str(e)}, 400)

    @app.exception_handler(RequestValidationError)
    async def bad_request(request, e):
        first = e.errors()[0] if e.errors() else {}
        where = ".".join(str(p) for p in first.get("loc", ()) if p != "body")
        return JSONResponse({"error": f"{where}: {first.get('msg', 'bad request')}".lstrip(": ")},
                            400)

    class GuestRefused(Exception):
        pass

    @app.exception_handler(GuestRefused)
    async def guest_refused(request, e):
        return JSONResponse({"error": "Only the owner can change this"}, 403)

    def owner_only(request):
        """The owner, for a change a guest may not make."""
        if request.state.guest:
            raise GuestRefused()
        return request.state.owner

    def not_found():
        return JSONResponse({"error": "Not found"}, 404)

    # ---- sign-in ----

    @app.get("/login")
    def login_page():
        if in_demo:
            return PlainTextResponse(demo.HOW_TO_GET_IN, 403)
        return FileResponse(STATIC / "login.html")

    @app.get("/login/guest")
    async def guest_link(request: Request, t: str = ""):
        """A demo's way in: a guest link from another site, good once, for a user of one's own."""
        if not in_demo:
            return not_found()
        if not demo.key():
            return PlainTextResponse("Guest access isn't set up.", 503)
        if not links.open(t):
            return PlainTextResponse(demo.HOW_TO_GET_IN, 403)

        def visitor():
            return db.create_session(database, demo.new_visitor(database))

        return set_session(RedirectResponse("/", 303), request, await locked(visitor))

    @app.post("/login")
    async def login(request: Request):
        if in_demo:
            return PlainTextResponse(demo.HOW_TO_GET_IN, 403)
        form = parse_qs((await request.body()).decode())
        user = accounts.normalize_username(form.get("email", [""])[0])
        password = form.get("password", [""])[0]

        def check():
            ok = bool(user) and db.authenticate(database, user, password)
            return db.create_session(database, user) if ok else ""

        token = await locked(check)
        if not token:
            return RedirectResponse("/login?error=1", 303)
        return set_session(RedirectResponse("/", 303), request, token)

    @app.post("/logout")
    async def logout(request: Request):
        await locked(db.end_session, database, request.cookies.get(accounts.SESSION_COOKIE, ""))
        return set_session(RedirectResponse("/login", 303), request, "")

    # ---- places and visits ----

    @app.get("/api/me")
    def me(request: Request):
        """Who's signed in; for a guest, whose plans and places they see."""
        s = request.state
        return {"user": s.user, "owner": s.owner, "guest": s.guest}

    @app.get("/api/places")
    def list_places(request: Request, mine: bool = False):
        """The owner's places; with mine, the signed-in user's own (a guest's)."""
        s = request.state
        return _locked(db.list_places, database, s.user if mine else s.owner)

    @app.post("/api/places")
    def add_place(request: Request, body: JsonBody):
        return {"id": _locked(db.add_place, database, request.state.user, body)}

    @app.put("/api/places/{place_id}")
    def update_place(request: Request, place_id: int, body: JsonBody):
        ok = _locked(db.update_place, database, request.state.user, place_id, body)
        return True if ok else not_found()

    @app.delete("/api/places/{place_id}")
    def delete_place(request: Request, place_id: int):
        ok = _locked(db.delete_place, database, request.state.user, place_id)
        return True if ok else not_found()

    @app.post("/api/places/{place_id}/visits")
    def add_visit(request: Request, place_id: int, body: JsonBody):
        return {"id": _locked(db.add_visit, database, request.state.user, place_id, body)}

    @app.delete("/api/visits/{visit_id}")
    def delete_visit(request: Request, visit_id: int):
        ok = _locked(db.delete_visit, database, request.state.user, visit_id)
        return True if ok else not_found()

    # ---- chat ----

    @app.get("/api/conversations")
    def conversations(request: Request):
        return _locked(db.list_conversations, database, request.state.owner)

    @app.post("/api/conversations")
    def new_plan(request: Request, plan: PlanIn):
        """A new plan: a conversation with a title."""
        user = owner_only(request)
        return {"id": _locked(db.new_conversation, database, user, plan.title)}

    @app.get("/api/conversations/current")
    def current(request: Request):
        user = request.state.owner
        with LOCK:
            # it starts a plan if there's none, which a guest may not do
            if request.state.guest and not db.list_conversations(database, user):
                return not_found()
            cid = db.current_conversation(database, user)
            return {"id": cid, "messages": db.messages(database, user, cid)}

    @app.get("/api/conversations/{conversation_id}")
    def conversation(request: Request, conversation_id: int):
        return _locked(db.get_conversation, database, request.state.owner, conversation_id)

    @app.get("/api/conversations/{conversation_id}/messages")
    def conversation_messages(request: Request, conversation_id: int):
        return _locked(db.messages, database, request.state.owner, conversation_id)

    @app.get("/api/conversations/{conversation_id}/stops")
    def stops(request: Request, conversation_id: int):
        """The plan's itinerary, for its simple view."""
        return _locked(db.get_stops, database, request.state.owner, conversation_id)

    @app.put("/api/conversations/{conversation_id}/stops")
    async def set_stops(request: Request, conversation_id: int, itinerary: StopsIn):
        """Replace the plan's itinerary; open views of it reload."""
        user = owner_only(request)
        stops = [s.model_dump(mode="json") for s in itinerary.stops]
        await locked(db.set_stops, database, user, conversation_id, stops)
        hub.publish(user, "stops", {"conversation_id": conversation_id})
        return await locked(db.get_stops, database, user, conversation_id)

    @app.get("/api/cities")
    def find_cities(q: str = Query(max_length=100),
                    lat: float | None = Query(default=None, ge=-90, le=90),
                    lon: float | None = Query(default=None, ge=-180, le=180)):
        """Places of 1000 or more people whose name starts with q, for adding a pin by name;
        given lat and lon (the map's centre), those near it first."""
        near = (lat, lon) if lat is not None and lon is not None else None
        return cities.search(q, near=near)

    @app.get("/api/rates")
    def exchange_rates():
        """Exchange rates per US dollar, at most a day old (for the map's country facts)."""
        got = rates.get()
        return got if got else JSONResponse({"error": "Exchange rates unavailable"}, 503)

    @app.get("/api/conversations/{conversation_id}/pins")
    def pins(request: Request, conversation_id: int):
        """Pins added to the plan's map (added_by: a guest's, else null)."""
        return _locked(db.get_pins, database, request.state.owner, conversation_id)

    @app.post("/api/conversations/{conversation_id}/pins")
    async def add_pin(request: Request, conversation_id: int, pin: PinIn):
        user, guest = request.state.owner, request.state.guest
        added = await locked(db.add_pin, database, user, conversation_id, pin.name, pin.lat,
                             pin.lon, pin.kind, request.state.user if guest else None)
        hub.publish(user, "pins", {"conversation_id": conversation_id})
        return added

    @app.delete("/api/pins/{pin_id}")
    async def delete_pin(request: Request, pin_id: int):
        """The owner removes any pin; a guest, only those they added."""
        user, guest = request.state.owner, request.state.guest
        cid = await locked(db.delete_pin, database, user, pin_id,
                           request.state.user if guest else None)
        if cid is None:
            return not_found()
        hub.publish(user, "pins", {"conversation_id": cid})
        return True

    async def post(user, conversation_id, author, body, view=None, sender=None):
        message = await locked(db.add_message, database, user, conversation_id, author, body,
                               view, sender)
        hub.publish(user, "message", message)
        return message

    @app.post("/api/chat")
    async def say(request: Request, said: ChatIn):
        """A line typed in the chat page: kept, then answered by the app's rules."""
        user, guest = request.state.owner, request.state.guest
        if guest:
            await post(user, said.conversation_id, "guest", said.text,
                       sender=request.state.user)
        else:
            await post(user, said.conversation_id, "you", said.text)
        outcome = await locked(chat.interpret, database, user, said.conversation_id, said.text,
                               guest)
        for body, view in outcome.replies:
            await post(user, said.conversation_id, "app", body, view)
        return {"switch_to": outcome.switch_to}

    @app.post("/api/messages")
    async def add_message(request: Request, message: MessageIn):
        """A message from an outside client such as Claude Code; open chat pages show it."""
        user = owner_only(request)
        cid = message.conversation_id or await locked(db.current_conversation, database, user)
        return await post(user, cid, "claude", message.body, message.view)

    @app.get("/api/events", response_class=EventSourceResponse)
    async def events(request: Request):
        user = request.state.owner
        q = hub.subscribe(user)
        try:
            while True:
                kind, data = await q.get()
                yield ServerSentEvent(event=kind, data=data)
        finally:
            hub.unsubscribe(user, q)

    # ---- pages and their files ----

    @app.get("/")
    def home_page():
        return FileResponse(STATIC / "home.html")

    @app.get("/plans")
    def plans_page():
        return FileResponse(STATIC / "plans.html")

    @app.get("/plans/{conversation_id}")
    def plan_page(conversation_id: int):
        """A plan opens in its simple view (itinerary and map)."""
        return FileResponse(STATIC / "plan-view.html")

    @app.get("/plans/{conversation_id}/chat")
    def plan_chat_page(conversation_id: int):
        return FileResponse(STATIC / "chat.html")

    @app.get("/plans/{conversation_id}/view")
    def plan_view_moved(conversation_id: int):
        """Where the simple view was; older chat messages link here."""
        return RedirectResponse(f"/plans/{conversation_id}", 301)

    @app.get("/places")
    def places_page():
        return FileResponse(STATIC / "places.html")

    @app.get("/places/mine")
    def my_places_page():
        """A guest's own places (for the owner, the same as /places)."""
        return FileResponse(STATIC / "places.html")

    @app.get("/{path:path}")
    def static_file(path: str):
        f = (STATIC / path).resolve()
        if not f.is_file() or not f.is_relative_to(STATIC.resolve()):
            return JSONResponse({"error": "Not found"}, 404)
        return FileResponse(f)

    app.state.hub = hub
    return app
