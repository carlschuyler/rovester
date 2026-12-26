"""The terminal chat's own replies: rule-based, no LLM. Lines starting with / are commands;
anything else is kept in the conversation without a reply (planning happens in an outside
client such as Claude Code, whose messages arrive through the API)."""
from dataclasses import dataclass, field

import db

HELP = """Commands:
  /help            this list
  /new [title]     start a new plan
  /list            your plans
  /open N          go to plan N
  /visited         places you've been
  /map             the world map of places you've been
Anything else is kept here as a note."""


@dataclass
class Outcome:
    replies: list = field(default_factory=list)  # (body, view) pairs
    switch_to: int | None = None  # the conversation the page should show next


def interpret(d, user, conversation_id, text, guest=False):
    """What the app answers to text, typed in conversation_id (user: the plans' owner; guest:
    typed by one of their guests, who may not start plans)."""
    text = text.strip()
    if not text.startswith("/"):
        return Outcome()
    command, _, arg = text[1:].partition(" ")
    arg = arg.strip()
    match command.lower():
        case "help" | "?":
            return Outcome([(HELP, None)])
        case "new" if guest:
            return Outcome([("Only the owner of these plans can start one.", None)])
        case "new":
            new = db.new_conversation(d, user, arg or None)
            return Outcome([(f"Plan {new} started.", None)], switch_to=new)
        case "list":
            rows = db.list_conversations(d, user)
            lines = [f"  {c['id']:>4}  {c['title'] or '(untitled)'}"
                     + ("   <- here" if c["id"] == conversation_id else "") for c in rows]
            return Outcome([("Plans:\n" + "\n".join(lines), None)])
        case "open":
            if not arg.isdigit() or not db.conversation_owned(d, user, int(arg)):
                return Outcome([(f"No plan {arg or '(none given)'}. Try /list.", None)])
            return Outcome(switch_to=int(arg))
        case "visited" | "map":
            places = db.list_places(d, user)
            countries = sum(1 for p in places if p["kind"] == "country")
            summary = (f"You've recorded {len(places)} places, {countries} of them countries."
                       if places else "No places recorded yet.")
            return Outcome([(summary, "/places")])
        case _:
            return Outcome([(f"Unknown command /{command}. Type /help.", None)])
