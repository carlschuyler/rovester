"""Runs the web app (web.py) and admin commands.

    app.py [serve [--reload]] run the web app (--reload: restart when a .py file changes)
    app.py adduser USER       add a user, or reset their password (prompts)
    app.py token USER [--revoke]
                              print a new API token for USER, for clients that aren't the
                              browser (such as Claude Code); --revoke ends all of theirs
    app.py copy-db FILE --user USER
                              copy places and visits from a SQLite file into the database, as USER's

Env: DATABASE_URL (postgresql://...; if unset, SQLite at DB_PATH, default data/places.db),
PORT (first port to try, default 8004; the next free one up to PORT+99 is used),
HOST (default 127.0.0.1),
ROVESTER_DEMO (true: a demo; visitors get in by guest link only, each with a user of their own
seeded with demo/seed.json, in a database kept in memory; needs MORSOR_GUEST_KEY, see demo.py).
"""
import argparse
import errno
import getpass
import json
import os
import socket
import sys
from pathlib import Path

import accounts
import db


def bind_free_port(host, start, tries=100):
    """A listening socket on the first free port in [start, start + tries)."""
    for port in range(start, start + tries):
        sock = socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
        except OSError as e:
            sock.close()
            if e.errno != errno.EADDRINUSE:
                raise
            continue
        sock.listen(128)
        return sock
    raise OSError(errno.EADDRINUSE, f"No free port in {start}-{start + tries - 1}")


def open_db():
    import demo

    if demo.enabled():  # always in memory: nothing a visitor does is kept
        return db.Db(":memory:")
    return db.Db(os.environ.get("DATABASE_URL") or os.environ.get("DB_PATH", "data/places.db"))


# Seconds a stop (Ctrl-C, a reload, the container stopping) waits for open requests: the chat
# pages' live updates (/api/events) never finish on their own, so without a limit it waits forever.
SHUTDOWN_GRACE = 2


def serve(reload=False):
    """Run the web app; with reload, restart it whenever a .py file here changes."""
    import uvicorn

    host = os.environ.get("HOST", "127.0.0.1")
    sock = bind_free_port(host, int(os.environ.get("PORT", "8004")))
    print(f"Listening on http://{host}:{sock.getsockname()[1]}", flush=True)
    if reload:
        from uvicorn.supervisors import ChangeReload

        here = str(Path(__file__).resolve().parent)
        # web imports from here: this directory is on sys.path (app.py's), which the
        # reloader's worker processes inherit
        config = uvicorn.Config("web:from_env", factory=True, reload=True, reload_dirs=[here],
                                timeout_graceful_shutdown=SHUTDOWN_GRACE)
        ChangeReload(config, target=uvicorn.Server(config).run, sockets=[sock]).run()
    else:
        import web

        config = uvicorn.Config(web.create_app(open_db()), timeout_graceful_shutdown=SHUTDOWN_GRACE)
        uvicorn.Server(config).run(sockets=[sock])


def adduser(name, guest_of=None):
    """A new user, or a new password (which ends their sessions). With guest_of, the user is
    that owner's guest: they see the owner's plans and places, add city pins and write in the
    chats, but change nothing else. An existing user keeps their guest status otherwise."""
    user = accounts.normalize_username(name)
    if not user:
        raise db.UserError(f"not a valid user name: {name!r}")
    owner = accounts.normalize_username(guest_of) if guest_of else None
    if guest_of and not owner:
        raise db.UserError(f"not a valid user name: {guest_of!r}")
    d = open_db()  # first, so a database that's down fails before the prompts
    if owner:
        if owner == user:
            raise db.UserError("a user can't be their own guest")
        if not d.q("SELECT 1 FROM users WHERE email = ?", (owner,)).fetchone():
            raise db.UserError(f"no such user: {owner}")
        if db.guest_of(d, owner):
            raise db.UserError(f"{owner} is a guest themselves")
    password = getpass.getpass(f"Password for {user}: ")
    if len(password) < accounts.MIN_PASSWORD:
        raise db.UserError(f"use at least {accounts.MIN_PASSWORD} characters")
    if password != getpass.getpass("Repeat password: "):
        raise db.UserError("the passwords don't match")
    existed = db.save_user(d, user, accounts.hash_password(password))
    print(f"{'Password reset (sessions ended)' if existed else 'Added'}: {user}")
    if owner:
        db.set_guest_of(d, user, owner)
        print(f"{user} is a guest of {owner}")
        return
    # as morsor's create-user: offer the token an outside client (Claude Code) needs
    if input("Also create an API token for this user? (y/n): ").strip().lower() == "y":
        print(f"API token (shown only once; keep it secret): {db.create_api_token(d, user, 'cli')}")


def token(name, revoke=False):
    """A new API token for an outside client such as Claude Code, or revoke all of a user's."""
    user = accounts.normalize_username(name)
    if not user:
        raise db.UserError(f"not a valid user name: {name!r}")
    d = open_db()
    if revoke:
        print(f"Revoked {db.revoke_api_tokens(d, user)} API tokens of {user}")
        return
    if not d.q("SELECT 1 FROM users WHERE email = ?", (user,)).fetchone():
        raise db.UserError(f"no such user: {user} (add them with adduser)")
    print(db.create_api_token(d, user, "cli"))


def export_plan(plan_id, name):
    """Print the plan (title, messages, itinerary, pins) as JSON, for import-plan elsewhere."""
    user = accounts.normalize_username(name)
    print(json.dumps(db.export_plan(open_db(), user, plan_id), indent=1, ensure_ascii=False))


def import_plan(path, name):
    """Add the plan in path (from export-plan) to user's plans, as a new plan."""
    user = accounts.normalize_username(name)
    if not user:
        raise db.UserError(f"not a valid user name: {name!r}")
    plan = json.loads(Path(path).read_text(encoding="utf-8"))
    cid = db.import_plan(open_db(), user, plan)
    print(f"Imported \"{plan['title']}\" as plan {cid} of {user}: /plans/{cid}")


def copy_db(path, name):
    user = accounts.normalize_username(name)
    if not user:
        raise db.UserError(f"not a valid user name: {name!r}")
    dst = open_db()
    if not dst.pg and Path(dst.target).resolve() == Path(path).resolve():
        raise db.UserError(f"{path} is the configured database already")
    places, visits = db.copy_places(db.Db.sqlite_read_only(path), dst, user)
    print(f"Copied {places} places and {visits} visits for {user}")


def main(argv=None):
    p = argparse.ArgumentParser(description="Rovester: web app and admin commands")
    sub = p.add_subparsers(dest="cmd")
    sv = sub.add_parser("serve", help="run the web app (the default)")
    sv.add_argument("--reload", action="store_true",
                    help="restart whenever a .py file changes (for development)")
    au = sub.add_parser("adduser", help="add a user or reset their password (prompts)")
    au.add_argument("user", help="an email or any other user name")
    au.add_argument("--guest-of", metavar="OWNER",
                    help="make USER a guest (family, friends) of OWNER: sees OWNER's plans and "
                         "places, adds city pins, writes in the chats, changes nothing else")
    tk = sub.add_parser("token", help="print a new API token for USER, for clients that aren't "
                        "the browser (such as Claude Code); --revoke ends all of theirs")
    tk.add_argument("user")
    tk.add_argument("--revoke", action="store_true")
    cp = sub.add_parser("copy-db", help="copy places and visits from a SQLite file into the "
                        "database (DATABASE_URL), as one user's")
    cp.add_argument("sqlite_file")
    cp.add_argument("--user", required=True, help="whose places they become")
    ex = sub.add_parser("export-plan", help="print plan N of USER as JSON (for import-plan)")
    ex.add_argument("plan_id", type=int)
    ex.add_argument("--user", required=True)
    im = sub.add_parser("import-plan", help="add the plan in FILE (from export-plan) to USER's "
                        "plans, in the database (DATABASE_URL)")
    im.add_argument("file")
    im.add_argument("--user", required=True, help="whose plan it becomes")
    args = p.parse_args(argv)
    try:
        match args.cmd:
            case "adduser":
                adduser(args.user, args.guest_of)
            case "token":
                token(args.user, args.revoke)
            case "export-plan":
                export_plan(args.plan_id, args.user)
            case "import-plan":
                import_plan(args.file, args.user)
            case "copy-db":
                copy_db(args.sqlite_file, args.user)
            case "serve":
                serve(args.reload)
            case _:
                serve()
    except (db.UserError, db.ValidationError) as e:
        sys.exit(f"error: {e}")


if __name__ == "__main__":
    main()
