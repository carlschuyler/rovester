import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import accounts
import db

U = "me@example.com"


class PlacesTest(unittest.TestCase):
    """Runs on SQLite; tests/test_postgres.py runs these same cases on Postgres."""

    def make_db(self):
        return db.Db(":memory:")

    def setUp(self):
        self.d = self.make_db()

    def test_migrate_is_idempotent(self):
        self.d.migrate()
        n = self.d.q("SELECT COUNT(*) AS n FROM schema_migrations").fetchone()["n"]
        self.assertEqual(n, len(list(db.MIGRATIONS_DIR.glob("*.sql"))))

    def test_add_and_list_with_visits(self):
        fr = db.add_place(self.d, U, {"name": "France", "kind": "country"})
        paris = db.add_place(self.d, U, {"name": "Paris", "kind": "city", "parent_id": str(fr)})
        db.add_visit(self.d, U, paris, {"started_on": "2019-05-01", "ended_on": "2019-05-04"})
        by_name = {p["name"]: p for p in db.list_places(self.d, U)}
        self.assertEqual(by_name["Paris"]["parent_id"], fr)
        self.assertEqual(by_name["Paris"]["visits"][0]["started_on"], "2019-05-01")
        self.assertEqual(by_name["France"]["visits"], [])

    def test_users_see_only_their_own(self):
        p = db.add_place(self.d, U, {"name": "Peru", "kind": "country"})
        v = db.add_visit(self.d, U, p, {})
        other = "you@example.com"
        self.assertEqual(db.list_places(self.d, other), [])
        self.assertFalse(db.update_place(self.d, other, p, {"name": "Mine now"}))
        self.assertFalse(db.delete_place(self.d, other, p))
        self.assertFalse(db.delete_visit(self.d, other, v))
        with self.assertRaises(db.ValidationError):
            db.add_visit(self.d, other, p, {})
        with self.assertRaises(db.ValidationError):
            db.add_place(self.d, other, {"name": "Lima", "parent_id": p})
        # the same map area can be linked once per user
        db.add_place(self.d, U, {"name": "USA", "map_key": "840"})
        db.add_place(self.d, other, {"name": "USA", "map_key": "840"})

    def test_map_key(self):
        p = db.add_place(self.d, U, {"name": "USA", "kind": "country", "map_key": "840"})
        with self.assertRaises(db.ValidationError):
            db.add_place(self.d, U, {"name": "US again", "map_key": "840"})
        db.update_place(self.d, U, p, {"name": "United States", "kind": "country"})
        (row,) = db.list_places(self.d, U)
        self.assertEqual((row["name"], row["map_key"]), ("United States", "840"))

    def test_validation(self):
        with self.assertRaises(db.ValidationError):
            db.add_place(self.d, U, {"name": "  "})
        with self.assertRaises(db.ValidationError):
            db.add_place(self.d, U, {"name": "X", "kind": "planet"})
        with self.assertRaises(db.ValidationError):
            db.add_place(self.d, U, {"name": "X", "parent_id": 999})
        p = db.add_place(self.d, U, {"name": "X"})
        with self.assertRaises(db.ValidationError):
            db.add_visit(self.d, U, p, {"started_on": "2020-02-02", "ended_on": "2020-01-01"})
        with self.assertRaises(db.ValidationError):
            db.add_visit(self.d, U, p, {"started_on": "yesterday"})

    def test_rejects_cycles(self):
        a = db.add_place(self.d, U, {"name": "A"})
        b = db.add_place(self.d, U, {"name": "B", "parent_id": a})
        c = db.add_place(self.d, U, {"name": "C", "parent_id": b})
        with self.assertRaises(db.ValidationError):
            db.update_place(self.d, U, a, {"name": "A", "parent_id": c})
        with self.assertRaises(db.ValidationError):
            db.update_place(self.d, U, a, {"name": "A", "parent_id": a})

    def test_delete(self):
        a = db.add_place(self.d, U, {"name": "A"})
        b = db.add_place(self.d, U, {"name": "B", "parent_id": a})
        db.add_visit(self.d, U, b, {})
        with self.assertRaises(db.ValidationError):
            db.delete_place(self.d, U, a)
        self.assertTrue(db.delete_place(self.d, U, b))
        self.assertTrue(db.delete_place(self.d, U, a))
        self.assertEqual(db.list_places(self.d, U), [])
        self.assertFalse(db.delete_place(self.d, U, a))

    def test_users_and_sessions(self):
        self.assertFalse(db.save_user(self.d, U, accounts.hash_password("secret")))
        self.assertTrue(db.authenticate(self.d, U, "secret"))
        self.assertFalse(db.authenticate(self.d, U, "wrong"))
        self.assertFalse(db.authenticate(self.d, "nobody", "secret"))
        token = db.create_session(self.d, U)
        self.assertEqual(db.session_user(self.d, token), U)
        self.assertEqual(db.session_user(self.d, "bogus"), "")
        # a password reset ends sessions
        self.assertTrue(db.save_user(self.d, U, accounts.hash_password("other")))
        self.assertEqual(db.session_user(self.d, token), "")
        token = db.create_session(self.d, U)
        db.end_session(self.d, token)
        self.assertEqual(db.session_user(self.d, token), "")


class CopyTest(unittest.TestCase):
    def test_copies_old_sqlite_file_without_changing_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "old.db"
            c = sqlite3.connect(src)  # as the app left it before the map link: 001 only
            c.executescript((db.MIGRATIONS_DIR / "001_init.sql").read_text()
                            .replace("{id}", db.ID[False]))
            c.executescript("CREATE TABLE schema_migrations (version VARCHAR(100));"
                            "INSERT INTO schema_migrations VALUES ('001_init');"
                            "INSERT INTO places (id, name, kind, parent_id) VALUES"
                            " (5, 'Lyon', 'city', 9), (9, 'France', 'country', NULL);"
                            "INSERT INTO visits (place_id, started_on) VALUES (5, '2018-01-02');")
            c.commit()
            c.close()
            before = src.read_bytes()

            dst = db.Db(":memory:")
            self.assertEqual(db.copy_places(db.Db.sqlite_read_only(src), dst, U), (2, 1))
            by_name = {p["name"]: p for p in db.list_places(dst, U)}
            self.assertEqual(by_name["Lyon"]["parent_id"], by_name["France"]["id"])
            self.assertEqual(by_name["Lyon"]["visits"][0]["started_on"], "2018-01-02")
            self.assertEqual(src.read_bytes(), before)
            with self.assertRaises(db.UserError):
                db.copy_places(db.Db.sqlite_read_only(src), dst, U)


if __name__ == "__main__":
    unittest.main()
