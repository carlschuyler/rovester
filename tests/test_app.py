import asyncio
import json
import socket
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fastapi.testclient import TestClient

import accounts
import app
import chat
import db
import rates
import web


class BindFreePortTest(unittest.TestCase):
    def test_skips_port_in_use(self):
        with socket.socket() as busy:
            busy.bind(("127.0.0.1", 0))
            busy.listen()
            taken = busy.getsockname()[1]
            with app.bind_free_port("127.0.0.1", taken, tries=50) as sock:
                self.assertGreater(sock.getsockname()[1], taken)

    def test_gives_up(self):
        with socket.socket() as busy:
            busy.bind(("127.0.0.1", 0))
            busy.listen()
            with self.assertRaises(OSError):
                app.bind_free_port("127.0.0.1", busy.getsockname()[1], tries=1)


class WebTest(unittest.TestCase):
    """The app on an in-memory database with one user."""

    def setUp(self):
        self.db = db.Db(":memory:")
        db.save_user(self.db, "me@example.com", accounts.hash_password("secret"))
        self.client = TestClient(web.create_app(self.db), follow_redirects=False)

    def sign_in(self):
        r = self.client.post("/login", content=b"email=ME%40example.com&password=secret")
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/"))
        return r


class SignInTest(WebTest):
    def test_requires_sign_in(self):
        self.assertEqual(self.client.get("/api/places").status_code, 401)
        r = self.client.get("/")
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/login"))
        self.assertEqual(self.client.head("/places").status_code, 303)
        self.assertEqual(self.client.get("/api/docs").status_code, 401)
        self.assertEqual(self.client.get("/login").status_code, 200)

    def test_sign_in_and_out(self):
        r = self.client.post("/login", content=b"email=me%40example.com&password=wrong")
        self.assertEqual(r.headers["location"], "/login?error=1")
        r = self.sign_in()
        self.assertIn("HttpOnly", r.headers["set-cookie"])
        self.assertNotIn("Secure", r.headers["set-cookie"])
        self.assertEqual(self.client.get("/api/me").json(),
                         {"user": "me@example.com", "owner": "me@example.com", "guest": False})
        for page in ("/", "/plans", "/places", "/plans/1", "/plans/1/chat", "/terminal.css",
                     "/vendor/topojson-client.min.js"):
            self.assertEqual(self.client.get(page).status_code, 200, page)
        self.client.post("/logout")
        self.assertEqual(self.client.get("/api/me").status_code, 401)

    def test_secure_cookie_behind_https_proxy(self):
        r = self.client.post("/login", content=b"email=me%40example.com&password=secret",
                             headers={"X-Forwarded-Proto": "https"})
        self.assertIn("Secure", r.headers["set-cookie"])

    def test_files_stay_inside_static(self):
        self.sign_in()
        self.assertEqual(self.client.get("/nope.html").status_code, 404)
        self.assertEqual(self.client.get("/%2e%2e/app.py").status_code, 404)


class PlacesApiTest(WebTest):
    def test_places_and_visits(self):
        self.sign_in()
        pid = self.client.post("/api/places", json={"name": "Italy", "kind": "country"}).json()
        r = self.client.post(f"/api/places/{pid['id']}/visits", json={"started_on": "2026-11-21"})
        self.assertEqual(r.status_code, 200)
        [italy] = self.client.get("/api/places").json()
        self.assertEqual((italy["name"], len(italy["visits"])), ("Italy", 1))
        r = self.client.post("/api/places", json={"name": ""})
        self.assertEqual((r.status_code, r.json()), (400, {"error": "Name is required"}))
        self.assertEqual(self.client.put("/api/places/999", json={"name": "x"}).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/places/{pid['id']}").json(), True)


class ChatApiTest(WebTest):
    def say(self, cid, text):
        r = self.client.post("/api/chat", json={"conversation_id": cid, "text": text})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_commands_and_notes(self):
        self.sign_in()
        cid = self.client.get("/api/conversations/current").json()["id"]
        self.assertEqual(self.say(cid, "Flying into Milan"), {"switch_to": None})
        self.say(cid, "/help")
        msgs = self.client.get(f"/api/conversations/{cid}/messages").json()
        self.assertEqual([m["author"] for m in msgs], ["you", "you", "app"])
        self.assertIn("/visited", msgs[-1]["body"])
        new = self.say(cid, "/new Italy, what if")["switch_to"]
        self.assertNotEqual(new, cid)
        self.assertEqual(self.client.get("/api/conversations/current").json()["id"], new)
        self.assertEqual(self.say(new, f"/open {cid}"), {"switch_to": cid})

    def test_plans_are_titled_conversations(self):
        self.sign_in()
        r = self.client.post("/api/conversations", json={"title": "  Italy, what if  "})
        self.assertEqual(r.status_code, 200, r.text)
        pid = r.json()["id"]
        self.assertEqual(self.client.get(f"/api/conversations/{pid}").json()["title"],
                         "Italy, what if")
        self.assertEqual([p["title"] for p in self.client.get("/api/conversations").json()],
                         ["Italy, what if"])
        self.assertEqual(self.client.post("/api/conversations", json={"title": ""}).status_code,
                         400)
        self.assertEqual(self.client.get("/api/conversations/999").status_code, 400)

    def test_itinerary(self):
        self.sign_in()
        pid = self.client.post("/api/conversations", json={"title": "Italy"}).json()["id"]
        self.assertEqual(self.client.get(f"/api/conversations/{pid}/stops").json(), [])
        stops = [
            {"name": "Cortona", "arrive_on": "2026-11-22", "leave_on": "2026-11-25",
             "lat": 43.275, "lon": 11.985, "info": "A hill town.",
             "trips": [{"name": "Orvieto", "lat": 42.718, "lon": 12.11}]},
            {"name": "Malpensa", "kind": "stop", "lat": 45.63, "lon": 8.72},
        ]
        r = self.client.put(f"/api/conversations/{pid}/stops", json={"stops": stops})
        self.assertEqual(r.status_code, 200, r.text)
        got = self.client.get(f"/api/conversations/{pid}/stops").json()
        self.assertEqual([(s["name"], s["kind"]) for s in got],
                         [("Cortona", "base"), ("Malpensa", "stop")])
        self.assertEqual(got[0]["arrive_on"], "2026-11-22")
        self.assertEqual([t["name"] for t in got[0]["trips"]], ["Orvieto"])
        # replaced whole, not added to
        self.client.put(f"/api/conversations/{pid}/stops", json={"stops": stops[1:]})
        self.assertEqual(len(self.client.get(f"/api/conversations/{pid}/stops").json()), 1)
        bad = [{"name": "X", "arrive_on": "2026-11-25", "leave_on": "2026-11-22"}]
        r = self.client.put(f"/api/conversations/{pid}/stops", json={"stops": bad})
        self.assertEqual(r.status_code, 400)
        r = self.client.put(f"/api/conversations/{pid}/stops", json={"stops": [{"name": "X",
                                                                               "lat": 200}]})
        self.assertEqual(r.status_code, 400)
        r = self.client.get(f"/plans/{pid}/view")  # moved: a plan opens in its simple view
        self.assertEqual((r.status_code, r.headers["location"]), (301, f"/plans/{pid}"))

    def test_pins(self):
        self.sign_in()
        pid = self.client.post("/api/conversations", json={"title": "Italy"}).json()["id"]
        r = self.client.post(f"/api/conversations/{pid}/pins",
                             json={"name": " Spoleto ", "lat": 42.73, "lon": 12.74})
        self.assertEqual(r.status_code, 200, r.text)
        pin = r.json()
        self.assertEqual((pin["name"], pin["kind"]), ("Spoleto", "city"))
        # survives the itinerary being rewritten
        self.client.put(f"/api/conversations/{pid}/stops", json={"stops": []})
        self.assertEqual([p["name"] for p in
                          self.client.get(f"/api/conversations/{pid}/pins").json()], ["Spoleto"])
        for bad in ({"name": "X", "lat": 95, "lon": 0}, {"name": "", "lat": 0, "lon": 0},
                    {"name": "X", "kind": "lake", "lat": 0, "lon": 0}):
            r = self.client.post(f"/api/conversations/{pid}/pins", json=bad)
            self.assertEqual(r.status_code, 400, bad)
        self.assertEqual(self.client.delete(f"/api/pins/{pin['id']}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/conversations/{pid}/pins").json(), [])
        self.assertEqual(self.client.delete(f"/api/pins/{pin['id']}").status_code, 404)

    def test_find_cities(self):
        self.sign_in()
        got = self.client.get("/api/cities", params={"q": "siena"}).json()
        self.assertEqual((got[0]["name"], got[0]["region"], got[0]["country"]),
                         ("Siena", "Tuscany", "Italy"))
        self.assertEqual(self.client.get("/api/cities", params={"q": "san gimig"}).json()[0]
                         ["name"], "San Gimignano")
        near = self.client.get("/api/cities", params={"q": "monte", "lat": 43.3,
                                                      "lon": 12.0}).json()
        self.assertTrue(all(c["country"] == "Italy" for c in near), near)
        self.assertEqual(self.client.get("/api/cities", params={"q": " "}).json(), [])

    def test_rates(self):
        calls = []

        def fake():
            calls.append(1)
            if len(calls) == 2:
                raise OSError("down")
            return {"base": "USD", "updated": "today", "per_usd": {"EUR": 0.9}, "source": "x"}

        saved = rates._fetch, dict(rates._cache)
        rates._fetch = fake
        rates._cache.update(at=0.0, data=None, tried=0.0)
        try:
            self.sign_in()
            self.assertEqual(self.client.get("/api/rates").json()["per_usd"], {"EUR": 0.9})
            t = rates._cache["at"] + rates.MAX_AGE
            self.assertEqual(rates.get(t)["per_usd"]["EUR"], 0.9)  # fetched once more: fails
            self.assertEqual(rates.get(t + 1)["per_usd"]["EUR"], 0.9)  # stale, no retry yet
            self.assertEqual(len(calls), 2)
            rates.get(t + rates.RETRY)
            self.assertEqual(len(calls), 3)
            rates._cache.update(at=0.0, data=None, tried=0.0)
            rates._fetch = lambda: (_ for _ in ()).throw(OSError("down"))
            self.assertEqual(self.client.get("/api/rates").status_code, 503)
        finally:
            rates._fetch = saved[0]
            rates._cache.clear()
            rates._cache.update(saved[1])

    def test_only_your_conversations(self):
        db.save_user(self.db, "other", accounts.hash_password("pw"))
        theirs = db.new_conversation(self.db, "other")
        self.sign_in()
        r = self.client.post("/api/chat", json={"conversation_id": theirs, "text": "hi"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.client.get(f"/api/conversations/{theirs}/messages").status_code, 400)
        self.assertEqual(self.client.get(f"/api/conversations/{theirs}").status_code, 400)

    def test_bad_request_is_400_with_error(self):
        self.sign_in()
        r = self.client.post("/api/chat", json={"text": "no conversation"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("conversation_id", r.json()["error"])


class GuestTest(WebTest):
    """A guest (family, friends) sees the owner's plans and places, adds city pins, writes in
    the chats; changes nothing else."""

    def setUp(self):
        super().setUp()
        self.sign_in()
        self.plan = self.client.post("/api/conversations", json={"title": "Italy"}).json()["id"]
        self.place = self.client.post("/api/places", json={"name": "Italy",
                                                           "kind": "country"}).json()["id"]
        r = self.client.post(f"/api/conversations/{self.plan}/pins",
                             json={"name": "Siena", "lat": 43.3, "lon": 11.3})
        self.owners_pin = r.json()["id"]
        self.client.post("/logout")
        db.save_user(self.db, "kid@example.com", accounts.hash_password("pw"))
        db.set_guest_of(self.db, "kid@example.com", "me@example.com")
        self.client.post("/login", content=b"email=kid%40example.com&password=pw")

    def test_sees_the_owners_things(self):
        self.assertEqual(self.client.get("/api/me").json(), {
            "user": "kid@example.com", "owner": "me@example.com", "guest": True})
        self.assertEqual([c["title"] for c in self.client.get("/api/conversations").json()],
                         ["Italy"])
        self.assertEqual([p["name"] for p in self.client.get("/api/places").json()], ["Italy"])
        self.assertEqual(self.client.get(f"/api/conversations/{self.plan}/stops").status_code,
                         200)

    def test_changes_nothing_else(self):
        for method, url, body in (
                ("POST", "/api/conversations", {"title": "Mine"}),
                ("PUT", f"/api/conversations/{self.plan}/stops", {"stops": []}),
                ("POST", "/api/messages", {"body": "hi", "conversation_id": self.plan})):
            r = self.client.request(method, url, json=body)
            self.assertEqual(r.status_code, 403, (method, url))
        self.assertEqual([p["name"] for p in self.client.get("/api/places").json()], ["Italy"])

    def test_own_places_only(self):
        """A guest keeps places of their own; the owner's stay out of reach."""
        r = self.client.post("/api/places", json={"name": "Spain", "kind": "country"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.put(f"/api/places/{self.place}",
                                         json={"name": "X", "kind": "country"}).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/places/{self.place}").status_code, 404)
        self.assertEqual(self.client.post(f"/api/places/{self.place}/visits",
                                          json={}).status_code, 400)
        self.assertEqual([p["name"] for p in self.client.get("/api/places").json()], ["Italy"])
        self.assertEqual([p["name"] for p in
                          self.client.get("/api/places", params={"mine": 1}).json()], ["Spain"])
        self.assertEqual(self.client.get("/places/mine").status_code, 200)

    def test_pins(self):
        r = self.client.post(f"/api/conversations/{self.plan}/pins",
                             json={"name": "Pienza", "lat": 43.08, "lon": 11.68})
        self.assertEqual(r.json()["added_by"], "kid@example.com")
        self.assertEqual(self.client.delete(f"/api/pins/{self.owners_pin}").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/pins/{r.json()['id']}").status_code, 200)
        self.assertEqual([p["name"] for p in
                          self.client.get(f"/api/conversations/{self.plan}/pins").json()],
                         ["Siena"])

    def test_chat(self):
        r = self.client.post("/api/chat", json={"conversation_id": self.plan, "text": "Lucca?"})
        self.assertEqual(r.status_code, 200)
        r = self.client.post("/api/chat", json={"conversation_id": self.plan, "text": "/new X"})
        self.assertEqual(r.json()["switch_to"], None)
        said = self.client.get(f"/api/conversations/{self.plan}/messages").json()
        self.assertEqual([(m["author"], m["sender"], m["body"]) for m in said[:2]],
                         [("guest", "kid@example.com", "Lucca?"),
                          ("guest", "kid@example.com", "/new X")])
        self.assertIn("Only the owner", said[2]["body"])
        self.assertEqual(len(self.client.get("/api/conversations").json()), 1)

    def test_no_guest_of_a_guest(self):
        db.save_user(self.db, "friend", accounts.hash_password("pw"))
        with self.assertRaises(db.UserError):
            db.set_guest_of(self.db, "friend", "kid@example.com")


class PlanExportTest(WebTest):
    def test_round_trip(self):
        self.sign_in()
        pid = self.client.post("/api/conversations", json={"title": "Italy"}).json()["id"]
        self.client.post("/api/chat", json={"conversation_id": pid, "text": "Hill towns"})
        self.client.post("/api/messages", json={"conversation_id": pid, "body": "Outline",
                                                "view": f"/plans/{pid}/view"})
        self.client.put(f"/api/conversations/{pid}/stops", json={"stops": [
            {"name": "Cortona", "arrive_on": "2026-11-22", "leave_on": "2026-11-25",
             "trips": [{"name": "Orvieto", "lat": 42.7, "lon": 12.1}]}]})
        self.client.post(f"/api/conversations/{pid}/pins",
                         json={"name": "Siena", "lat": 43.3, "lon": 11.3})
        plan = json.loads(json.dumps(db.export_plan(self.db, "me@example.com", pid)))
        other = db.Db(":memory:")
        db.save_user(other, "me@example.com", "x")
        db.new_conversation(other, "me@example.com", "already there")
        cid = db.import_plan(other, "me@example.com", plan)
        self.assertNotEqual(cid, pid)
        got = db.export_plan(other, "me@example.com", cid)
        self.assertEqual(got["title"], "Italy")
        self.assertEqual([m["body"] for m in got["messages"]], ["Hill towns", "Outline"])
        self.assertEqual(got["messages"][1]["view"], f"/plans/{cid}/view")
        self.assertEqual(got["stops"], plan["stops"])
        self.assertEqual([p["name"] for p in got["pins"]], ["Siena"])
        with self.assertRaises(db.UserError):
            db.import_plan(other, "nobody", plan)


class ApiTokenTest(WebTest):
    def test_outside_client_posts_to_latest_conversation(self):
        token = db.create_api_token(self.db, "me@example.com")
        auth = {"Authorization": f"Bearer {token}"}
        r = self.client.post("/api/messages", headers=auth,
                             json={"body": "Base 1: {{place:Orvieto}}", "view": "/places"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["author"], "claude")
        cid = db.current_conversation(self.db, "me@example.com")
        self.assertEqual(r.json()["conversation_id"], cid)
        self.assertEqual(self.client.get("/", headers=auth).status_code, 303)  # API only
        bad = {"Authorization": "Bearer nope"}
        self.assertEqual(self.client.post("/api/messages", headers=bad,
                                          json={"body": "x"}).status_code, 401)
        db.revoke_api_tokens(self.db, "me@example.com")
        self.assertEqual(self.client.get("/api/me", headers=auth).status_code, 401)


class HubTest(unittest.TestCase):
    def test_publish_reaches_only_that_users_subscribers(self):
        async def run():
            hub = web.Hub()
            mine, theirs = hub.subscribe("me"), hub.subscribe("them")
            hub.publish("me", "message", {"id": 1})
            self.assertEqual(mine.get_nowait(), ("message", {"id": 1}))
            self.assertTrue(theirs.empty())
            hub.unsubscribe("me", mine)
            hub.publish("me", "message", {"id": 2})
            self.assertTrue(mine.empty())
            self.assertNotIn("me", hub.queues)

        asyncio.run(run())


class InterpretTest(unittest.TestCase):
    def setUp(self):
        self.db = db.Db(":memory:")
        self.cid = db.new_conversation(self.db, "me")

    def test_unknown_command_and_visited(self):
        out = chat.interpret(self.db, "me", self.cid, "/frobnicate")
        self.assertIn("Unknown command /frobnicate", out.replies[0][0])
        db.add_place(self.db, "me", {"name": "Italy", "kind": "country"})
        [(body, view)] = chat.interpret(self.db, "me", self.cid, "/visited").replies
        self.assertEqual((body, view), ("You've recorded 1 places, 1 of them countries.",
                                        "/places"))

    def test_open_needs_your_conversation(self):
        other = db.new_conversation(self.db, "them")
        out = chat.interpret(self.db, "me", self.cid, f"/open {other}")
        self.assertIsNone(out.switch_to)


if __name__ == "__main__":
    unittest.main()


class DemoTest(unittest.TestCase):
    """A demo: guest links only, each visitor a user of their own with the canned data."""

    def setUp(self):
        import os
        from unittest import mock

        import demo
        self.demo = demo
        env = mock.patch.dict(os.environ, {"ROVESTER_DEMO": "true", "MORSOR_GUEST_KEY": "k"})
        env.start()
        self.addCleanup(env.stop)
        self.db = app.open_db()
        self.client = TestClient(web.create_app(self.db), follow_redirects=False)

    def link(self, nonce, key="k", exp=None):
        import time
        return "/login/guest?t=" + self.demo.sign(key, exp or int(time.time()) + 60, nonce)

    def test_always_in_memory(self):
        self.assertEqual(self.db.target, ":memory:")

    def test_a_guest_link_opens_once_for_a_visitor_of_their_own(self):
        link = self.link("a")
        r = self.client.get(link)
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/"))
        me = self.client.get("/api/me").json()
        self.assertTrue(me["user"].startswith("visitor@"))
        self.assertFalse(me["guest"])
        plans = self.client.get("/api/conversations").json()
        self.assertEqual([p["title"] for p in plans], ["A month in Italy, for the Italian"])
        stops = self.client.get(f"/api/conversations/{plans[0]['id']}/stops").json()
        self.assertIn("Bologna", [s["name"] for s in stops])
        places = self.client.get("/api/places").json()
        self.assertIn("Italy", [p["name"] for p in places])
        self.assertEqual(self.client.get(link).status_code, 403)

    def test_visitors_dont_see_each_others_changes(self):
        self.client.get(self.link("a"))
        self.client.post("/api/places", json={"name": "Atlantis", "kind": "other"})
        other = TestClient(web.create_app(self.db), follow_redirects=False)
        other.get(self.link("b"))
        self.assertNotIn("Atlantis", [p["name"] for p in other.get("/api/places").json()])

    def test_bad_or_expired_links_and_passwords_are_refused(self):
        self.assertEqual(self.client.get(self.link("x", key="wrong")).status_code, 403)
        self.assertEqual(self.client.get(self.link("y", exp=1)).status_code, 403)
        self.assertEqual(self.client.get("/login/guest?t=junk").status_code, 403)
        self.assertEqual(self.client.get("/login").status_code, 403)
        self.assertEqual(self.client.post("/login", content=b"email=a&password=b").status_code, 403)


class NoDemoTest(WebTest):
    def test_no_guest_links_outside_a_demo(self):
        self.assertEqual(self.client.get("/login/guest?t=x.y").status_code, 404)
