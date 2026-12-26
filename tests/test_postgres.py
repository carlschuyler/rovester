"""The database code on Postgres: the other tests use SQLite, and the SQL must run on both.
Skipped unless TEST_DATABASE_URL names a database it may empty (./test-postgres.sh starts a
throwaway one)."""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_db import PlacesTest

import db

URL = os.environ.get("TEST_DATABASE_URL", "")


@unittest.skipUnless(URL, "TEST_DATABASE_URL isn't set")
class PostgresPlacesTest(PlacesTest):
    def make_db(self):
        d = db.Db(URL)
        for table in ("visits", "places", "sessions", "users"):
            d.q(f"DELETE FROM {table}")
        return d


del PlacesTest  # run only the Postgres variant from this module

if __name__ == "__main__":
    unittest.main()
