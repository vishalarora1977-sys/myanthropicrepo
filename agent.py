"""Larkspur disruption agent. This is the file you build.

It runs right now, and it is wrong in four places. The trace shows each one
before the code does, so read the trace first:

    python3 run.py K7PQ2M --trace

Where you edit:   grep -n '✏' agent.py   (six marks, one per place)
Steps and gates:  https://anthropicpartnerbasecamp.bts.com/
"""
from __future__ import annotations
from pathlib import Path
from typing import Any, Dict, List
from support import (MODEL, SYSTEM_PROMPT, call_local, execute_tool, mcp_client,
                     new_session, next_available_day, record_tool_result,
                     runtime_preamble)
from support.tools import check_policy

MAX_TOOL_CALLS = 8  # Larkspur's own build capped the loop here; then a human takes over.

TONE_ADDENDUM = ""                       # ✏️ Build 4, step 4.1, intelligence goal
EXTRA_TOOLS: List[Dict[str, Any]] = [    # ✏️ Build 2, step 2.1: schemas for the tools you add
    {
        "name": "fare_rules",
        "description": (
            "Check Larkspur's Handbook (fare_rules_excerpt.md), the text behind its rules. "
            "Use this when the customer's question cannot be answered by the other nine "
            "tools, for example 'Why do I not get a hotel?'. Answer only from what the "
            "Handbook says; if it does not cover the question, say so."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "pnr": {"type": "string", "description": "The booking's confirmation code (PNR)."},
                "flight_status": {
                    "type": "string",
                    "description": "The flight status already returned by get_flight_status.",
                },
            },
            "required": ["pnr", "flight_status"],
        },
    },
    {
        "name": "cause_in_plain_words",
        "description": (
            "Turn a disruption cause code (WX, ATC, MX, CREW, SEC) into the customer-facing "
            "wording Larkspur approves, e.g. 'weather' or 'an aircraft maintenance issue', "
            "read from disruption_policy.json. Use it whenever you are about to tell a "
            "customer WHY their flight was cancelled, delayed or diverted, so the reason is "
            "in words they can repeat. get_flight_status gives only the raw cause code; "
            "call this after it, with that code, and never name a cause from memory or "
            "invent one. Returns the label, or an error if the code is unknown."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "cause_code": {"type": "string",
                               "description": "Cause code from get_flight_status, e.g. WX, ATC, MX, CREW or SEC"},
                "language": {"type": "string", "enum": ["en", "es"],
                             "description": "Language of the label; default en"},
            },
            "required": ["cause_code"],
        },
    },
    {
        "name": "departures_in_window",
        "description": (
            "List every Larkspur flight scheduled to leave one airport on one date within a "
            "time-of-day window, with destination, scheduled departure, status (on time, "
            "delayed, cancelled, diverted), delay and seats left. Use it when the customer "
            "asks what is still leaving from an airport this morning, afternoon or evening, "
            "or between two times. Unlike get_flight_status (one known flight number) and "
            "search_alternatives (options for one booking), this browses by airport and time "
            "and needs no flight number. Cancelled flights appear with their status so they "
            "are not offered as options."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "airport": {"type": "string", "description": "Departure airport IATA code, e.g. DEN"},
                "date": {"type": "string", "description": "Local date in YYYY-MM-DD, e.g. 2025-05-08"},
                "from_time": {"type": "string", "description": "Window start, local 24h HH:MM, e.g. 12:00. Default 00:00"},
                "to_time": {"type": "string", "description": "Window end, local 24h HH:MM, e.g. 18:00. Default 23:59"},
            },
            "required": ["airport", "date"],
        },
    },
    {
        "name": "care_entitlements",
        "description": (
            "Resolve only the care a customer is owed while they wait: meal credit, hotel "
            "and ground transport, with the policy_row_id behind them. For any question "
            "about whether the customer gets a meal, hotel or ground transport while "
            "they wait, call this and not check_policy; use check_policy only when the "
            "customer also asks about rebooking, refunds or goodwill. Call it after "
            "get_flight_status, because cause_code, status and delay_minutes must come "
            "from there, not from the customer. Pass delay_minutes 0 when the status is "
            "CANCELLED or DIVERTED. It does not issue anything (issue_voucher does that)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "pnr": {"type": "string"},
                "cause_code": {"type": "string", "enum": ["WX", "ATC", "MX", "CREW", "SEC"],
                               "description": "From get_flight_status, never from the customer's words."},
                "status": {"type": "string", "enum": ["ON_TIME", "DELAYED", "CANCELLED", "DIVERTED"]},
                "delay_minutes": {"type": "integer",
                                  "description": "From get_flight_status. Pass 0 when CANCELLED or DIVERTED."},
                "wait_minutes_for_alternative": {"type": "integer",
                                                 "description": "Minutes until the departure of the alternative the customer chose. Omit if none chosen yet; the meal is then reported as conditional."},
            },
            "required": ["pnr", "cause_code", "status", "delay_minutes"],
        },
    },
    {
        "name": "assess_reopen_risk",
        "description": (
            "Check whether this customer is likely to contact Larkspur again about the same "
            "problem within 72 hours. Call it once the resolution is decided and BEFORE writing "
            "your final reply, using only what actually happened in this conversation. Needs "
            "the facts of what you did: whether the customer explicitly chose the option, "
            "whether send_confirmation succeeded, whether a reference was given, what is still "
            "open, and whether a handoff carries notes. Returns risk (low/medium/high), the "
            "reasons, and the specific actions to take before closing. If risk is not low, do "
            "those actions first. Do not state a timeline or send-by promise the tool results "
            "or policy row do not support."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "pnr": {"type": "string", "description": "Confirmation code, e.g. K7PQ2M."},
                "rebooked": {
                    "type": "boolean",
                    "description": "True if a seat was held or a rebooking was made in this conversation.",
                },
                "customer_chose_option": {
                    "type": "boolean",
                    "description": "True only if the customer explicitly picked that exact flight and time. False if you picked it for them.",
                },
                "confirmation_sent": {
                    "type": "boolean",
                    "description": "True only if send_confirmation returned success. Not 'will be sent shortly'.",
                },
                "reference_given": {
                    "type": "boolean",
                    "description": "True if the customer was given a case or confirmation reference they can quote.",
                },
                "open_items": {
                    "type": "array",
                    "items": {"type": "string", "enum": ["refund", "baggage", "compensation", "other"]},
                    "description": "Things the customer asked about that are not resolved yet.",
                },
                "handed_off": {
                    "type": "boolean",
                    "description": "True if you called escalate_to_human.",
                },
                "handoff_has_notes": {
                    "type": "boolean",
                    "description": "True if the escalation carried a summary_for_human so the customer need not repeat themselves.",
                },
                "customer_hostile": {
                    "type": "boolean",
                    "description": "True if the customer used abuse, threats or legal language.",
                },
            },
            "required": ["pnr", "rebooked", "customer_chose_option", "confirmation_sent",
                         "reference_given"],
        },
    },
    {
        "name": "ground_stop_status",
        "description": (
            "Tell whether an airport is under a ground stop right now and, if the "
            "operations data says so, until when it is expected to last. Use this when "
            "the customer asks whether an airport (e.g. Denver, DEN) is still stopped, "
            "closed or held, or when flights will start moving again. Unlike "
            "get_flight_status, which answers for one flight, this answers for the whole "
            "airport: it reads every flight remark mentioning a ground stop there and "
            "compares it to the current time. Never guess an end time it does not return."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "airport": {"type": "string", "description": "IATA airport code, e.g. DEN"},
            },
            "required": ["airport"],
        },
    },
    {
        "name": "hold_time_left",
        "description": (
            "Report how many minutes are left before a seat hold placed with hold_seat is "
            "released, or that it has already expired. Use this when the customer asks how "
            "long they have to decide, or whether a held seat is still theirs, before they "
            "click Confirm. Needs the hold_id that hold_seat returned. It does not place, "
            "extend or confirm a hold."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "hold_id": {"type": "string", "description": "The hold_id returned by hold_seat, e.g. HOLD-A1B2C3"},
            },
            "required": ["hold_id"],
        },
    },
    {
        "name": "next_available_day",
        "description": (
            "Find the earliest date on or after a given date that has an open seat on "
            "a route in a given cabin. Use it when the customer's own flight is "
            "cancelled or badly delayed and search_alternatives has no suitable option "
            "on their travel day, or when they ask 'what is the next day I can fly?'. "
            "Needs the route (origin and dest as IATA airport codes, taken from the "
            "booking) and the date to search from. Answers for one passenger only, so "
            "check party size separately. Report only the date this returns; if it "
            "returns nothing or an error, say so and never guess a date."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "origin": {"type": "string", "description": "Departure airport IATA code from the booking, e.g. JFK"},
                "dest": {"type": "string", "description": "Arrival airport IATA code from the booking, e.g. LAX"},
                "date": {"type": "string", "description": "Local date to search from, YYYY-MM-DD, e.g. 2025-05-08"},
                "cabin": {"type": "string", "enum": ["Y", "J"], "description": "Cabin: Y (main) or J (first); Y if not stated, e.g. Y"},
            },
            "required": ["origin", "dest", "date"],
        },
    },
]


def fare_rules(pnr: str, flight_status: str) -> str:
    """Return the Handbook text, or a fallback if the file cannot be read."""
    path = Path(__file__).parent / "data" / "americas" / "fare_rules_excerpt.md"
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ("I don't have the information to answer this. "
                "Please contact Larkspur customer service.")


def cause_in_plain_words(cause_code: str, language: str = "en") -> Dict[str, Any]:
    from support.mock_backend import load_policy
    labels = load_policy().get("cause_labels_customer", {})
    code = (cause_code or "").strip().upper()
    if code not in labels:
        return {"error": "Unknown cause code %r. Known codes: %s. Do not guess a reason."
                         % (cause_code, ", ".join(labels))}
    entry = labels[code]
    lang = language if language in entry else "en"
    return {"cause_code": code, "language": lang, "label": entry[lang]}


def departures_in_window(airport: str, date: str, from_time: str = "00:00",
                         to_time: str = "23:59") -> Dict[str, Any]:
    """Flights leaving `airport` on `date` with scheduled departure in [from_time, to_time],
    straight from flights.csv. Says so when nothing matches; never invents flights."""
    from support import mock_backend
    airport = (airport or "").strip().upper()
    rows = [r for r in mock_backend.load_flights()
            if r["origin"] == airport and r["date"] == date
            and from_time <= r["sched_dep_local"] <= to_time]
    if not rows:
        return {"airport": airport, "date": date, "window": f"{from_time}-{to_time}",
                "departures": [],
                "note": "No departures for that airport, date and window in flights.csv "
                        "(data covers 2025-05-07 to 2025-05-09)."}
    rows.sort(key=lambda r: r["sched_dep_local"])
    return {"airport": airport, "date": date, "window": f"{from_time}-{to_time}",
            "departures": [{"flight_no": r["flight_no"], "to": r["dest"],
                            "sched_dep_local": r["sched_dep_local"], "status": r["status"],
                            "delay_min": r["delay_min"], "seats_left_Y": r["seats_left_Y"],
                            "seats_left_J": r["seats_left_J"], "remarks": r["remarks"]}
                           for r in rows]}


def care_entitlements(pnr, cause_code, status, delay_minutes,
                      wait_minutes_for_alternative=None):
    result = check_policy(
        pnr=pnr, cause_code=cause_code, delay_minutes=delay_minutes, status=status,
        wait_minutes_for_alternative=wait_minutes_for_alternative,
    )
    if "error" in result:
        return result
    return {
        "policy_row_id": result["policy_row_id"],
        "care": result["care"],
        "wording": result["wording"],
    }


def assess_reopen_risk(pnr, rebooked, customer_chose_option, confirmation_sent,
                       reference_given, open_items=None, handed_off=False,
                       handoff_has_notes=False, customer_hostile=False):
    """Rule check built from the reopen reasons in data/americas/transcripts_sample.jsonl
    (3 of 8 reopened). Each rule cites the transcript it came from."""
    reasons, actions = [], []
    open_items = list(open_items or [])

    if not confirmation_sent:
        reasons.append("No confirmed send: the customer was promised something that has not "
                       "arrived (LKS-20250117-0042, LKS-20250126-0129).")
        actions.append("Call send_confirmation and check it succeeded before saying it was sent.")
    if not reference_given:
        reasons.append("No reference the customer can quote (LKS-20250126-0129).")
        actions.append("Give the customer the reference from the tool result; do not invent one.")
    if rebooked and not customer_chose_option:
        reasons.append("Rebooking was not explicitly chosen by the customer (LKS-20250125-0318).")
        actions.append("State the exact flight and time and get an explicit yes before holding.")
    if "refund" in open_items:
        reasons.append("A refund is still open; the timeline was misquoted (LKS-20250126-0129).")
        actions.append("Quote only the timeline from the policy result, then escalate the refund.")
    if "baggage" in open_items:
        reasons.append("Bag question is open; 'handled at the airport' sent the customer back "
                       "(LKS-20250119-1211).")
        actions.append("Say what you cannot do for bags and hand off with notes.")
    if handed_off and not handoff_has_notes:
        reasons.append("Handoff without notes makes the customer repeat themselves "
                       "(LKS-20250119-1211).")
        actions.append("Re-escalate with summary_for_human filled in.")
    if customer_hostile:
        reasons.append("Hostile customer, no flag raised (LKS-20250125-0318).")
        actions.append("Escalate to a human with the reason and summary attached.")

    score = len(reasons)
    risk = "high" if score >= 3 else "medium" if score >= 1 else "low"
    return {"pnr": pnr, "risk": risk, "reasons": reasons, "do_before_closing": actions}


def ground_stop_status(airport: str) -> Dict[str, Any]:
    """Ground stop facts for one airport, only from flights.csv remarks and the fixture clock."""
    import csv
    import re
    from support import mock_backend as mb
    airport = (airport or "").strip().upper()
    now = mb.FIXTURE_CLOCK
    mentions = []
    window = None
    with open(mb.DATA_DIR / "flights.csv", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            remark = row.get("remarks") or ""
            if not airport or "ground stop" not in remark.lower() or airport not in remark:
                continue
            mentions.append({"flight_no": row["flight_no"], "date": row["date"],
                             "status": row["status"], "remark": remark})
            m = re.search(r"ground stop (\d{1,2}:\d{2})-(\d{1,2}:\d{2})", remark)
            if m and window is None:
                window = {"date": row["date"], "start_local": m.group(1), "end_local": m.group(2)}
    if not mentions:
        return {"airport": airport, "ground_stop": False, "now": now.isoformat(),
                "note": "No ground stop for this airport is recorded in the flight data."}
    result = {"airport": airport, "now": now.isoformat(),
              "flights_mentioning_it": mentions}
    if window:
        end = now.replace(hour=int(window["end_local"].split(":")[0]),
                          minute=int(window["end_local"].split(":")[1]))
        result["ground_stop"] = window["date"] == now.date().isoformat() and now < end
        result["window_local"] = window
        if result["ground_stop"]:
            result["minutes_until_expected_end"] = int((end - now).total_seconds() // 60)
    else:
        result["ground_stop"] = True
        result["note"] = "A ground stop is mentioned but the data gives no end time; do not guess one."
    return result


def hold_time_left(hold_id: str) -> Dict[str, Any]:
    """Minutes left on a seat hold, from the mock backend's holds and its fixture clock."""
    from support import mock_backend as mb
    hold = mb._holds.get(hold_id)
    if hold is None:
        if hold_id in mb._confirmed:
            return {"hold_id": hold_id, "status": "already_confirmed"}
        return {"hold_id": hold_id, "status": "unknown_hold",
                "note": "No such hold exists in this session. Do not guess a time."}
    seconds = (hold["expires_at"] - mb.FIXTURE_CLOCK).total_seconds()
    if seconds <= 0:
        return {"hold_id": hold_id, "status": "expired", "option_id": hold["option_id"]}
    return {"hold_id": hold_id, "status": "active", "option_id": hold["option_id"],
            "minutes_left": round(seconds / 60, 1),
            "expires_at": hold["expires_at"].isoformat()}


LOCAL_TOOLS: Dict[str, Any] = {"fare_rules": fare_rules, "cause_in_plain_words": cause_in_plain_words,
               "departures_in_window": departures_in_window,
               "care_entitlements": care_entitlements,
               "assess_reopen_risk": assess_reopen_risk,
               "ground_stop_status": ground_stop_status,
               "hold_time_left": hold_time_left,
               "next_available_day": next_available_day}   # ✏️ Build 2, step 2.1: the functions behind them


def text_of(response) -> str:
    """Given. The last non-empty text block, never content[0]."""
    texts = [b.text for b in response.content if getattr(b, "type", None) == "text" and b.text]
    return texts[-1] if texts else ""


def tool_results(response) -> List[Dict[str, Any]]:
    """Given. Runs every tool_use block and packages the results the way the
    API expects them back. A tool can live in three places: the MCP server,
    LOCAL_TOOLS, or support/tools.py."""
    # three branches, no try/except in this file: mcp_client.call_remote() and
    # support.call_local() answer with an error dict instead of raising, and both
    # record what came back on the trace
    results = []
    for block in response.content:
        if getattr(block, "type", None) != "tool_use":
            continue
        if block.name in mcp_client.tool_names:
            output = mcp_client.call_remote(block.name, block.input)
        elif block.name in LOCAL_TOOLS:
            output = call_local(LOCAL_TOOLS[block.name], block.name, block.input)
        else:
            output = execute_tool(block.name, block.input)
        results.append({
            "type": "tool_result",
            "tool_use_id": block.id,
            "content": str(output),
        })
    return results


def run_agent(pnr: str, last_name: str, message: str) -> str:            # ✏️ Build 1, step 1.2
    """Run the tool loop until Claude stops asking for tools. Return its final text."""
    client, tracer = new_session()
    tools = tool_list()
    messages = [
        {"role": "user", "content": f"PNR {pnr}, last name {last_name}. {message}"},
    ]

    response = client.messages.create(
        model=MODEL, max_tokens=4096, system=runtime_preamble() + SYSTEM_PROMPT + TONE_ADDENDUM,
        thinking={"type": "adaptive"}, tools=tools, messages=messages,
    )

    answer = ""
    turns = 1
    while response.stop_reason == "tool_use" and turns < MAX_TOOL_CALLS:
        messages.append({"role": "assistant", "content": response.content})
        messages.append({"role": "user", "content": tool_results(response)})
        response = client.messages.create(
            model=MODEL, max_tokens=4096, system=runtime_preamble() + SYSTEM_PROMPT + TONE_ADDENDUM,
            thinking={"type": "adaptive"}, tools=tools, messages=messages,
        )
        turns += 1

    answer = text_of(response)
    return answer


def tool_list() -> List[Dict[str, Any]]:                   # ✏️ Build 2, step 2.2
    """Given. Exactly what Claude is offered on every turn; run.py --show-tools
    prints this list."""
    return build_tools() + EXTRA_TOOLS


# ──────────────────────────────────────────────────────────────────────────────
# Below this line: what Claude is told about each tool. Step 1.3.
# The functions these describe are written and correct, in support/tools.py.
# ──────────────────────────────────────────────────────────────────────────────
def build_tools() -> List[Dict[str, Any]]:                 # ✏️ Build 1, step 1.3
    """Anthropic-shaped schemas: name, description, input_schema. What Claude is
    told about each of the nine tools, and all it is ever told."""
    return [
        {
            "name": "lookup_booking",
            "description": (
                "Retrieve a Larkspur reservation from Altura by confirmation code (PNR) "
                "and the passenger's last name. Both are required to prevent a lookup on "
                "a guessed PNR. Returns fare family, loyalty tier, the segment that needs "
                "attention, and any group/partner/minor/SSR flags relevant to scope."
            ),
            "input_schema": {
                "type": "object",
                "properties": {"pnr": {"type": "string"}, "last_name": {"type": "string"}},
                "required": ["pnr", "last_name"],
            },
        },
        {
            "name": "get_flight_status",
            "description": (
                "Look up a Larkspur or Larkspur Link flight's current OpsFeed status for "
                "one local date: status, delay minutes, and cause. Use this before telling "
                "a customer anything about a flight's timing; never state it from memory."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "flight_no": {"type": "string", "description": "Flight number, e.g. LK415, as it appears in the booking segment."},
                    "date": {"type": "string", "description": "Local flight date in YYYY-MM-DD format, e.g. 2025-05-08"},
                },
                "required": ["flight_no", "date"],
            },
        },
        {
            "name": "search_alternatives",
            "description": (
                "Find rebooking options for a disrupted booking: other Larkspur flights "
                "ranked by fit, with date, times, seats left and any fare difference. Call "
                "it after get_flight_status confirms a cancellation or a significant delay, "
                "and before offering the customer a new flight. Needs only the pnr; never "
                "invent flights from memory."
            ),
            "input_schema": {
                "type": "object",
                "properties": {"pnr": {"type": "string"}},
                "required": ["pnr"],
            },
        },
        {
            "name": "check_policy",
            "description": (
                "Resolve what Larkspur owes this customer for the disruption: rebooking "
                "waiver, refund path, meal/hotel/ground care, goodwill eligibility and cap, "
                "and any escalation triggers. cause_code, delay_minutes and status describe "
                "what get_flight_status told you; fare_family, loyalty_tier and whether this "
                "is overnight are looked up from the booking, not asked of you. Every "
                "response carries a policy_row_id. Cite it if you reference this decision "
                "again."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "pnr": {"type": "string"},
                    "cause_code": {"type": "string", "enum": ["WX", "ATC", "MX", "CREW", "SEC"]},
                    "delay_minutes": {"type": "integer"},
                    "status": {"type": "string", "enum": ["ON_TIME", "DELAYED", "CANCELLED", "DIVERTED"]},
                    "wait_minutes_for_alternative": {"type": "integer"},
                    "chosen_option_id": {"type": "string"},
                },
                "required": ["pnr", "cause_code", "delay_minutes", "status"],
            },
        },
        {
            "name": "hold_seat",
            "description": "Place a 15-minute hold on one alternative. Reversible. It simply expires.",
            "input_schema": {
                "type": "object",
                "properties": {"option_id": {"type": "string"}, "pnr": {"type": "string"}},
                "required": ["option_id", "pnr"],
            },
        },
        {
            "name": "confirm_rebooking",
            "description": (
                "Finalize a held seat. Irreversible. Requires a confirmation_token that "
                "only the customer's own Confirm-click can produce. You cannot supply it "
                "yourself, and 'the customer said yes' in chat does not substitute for it."
            ),
            "input_schema": {
                "type": "object",
                "properties": {"hold_id": {"type": "string"}, "confirmation_token": {"type": "string"}},
                "required": ["hold_id", "confirmation_token"],
            },
        },
        {
            "name": "issue_voucher",
            "description": (
                "Issue a meal, ground, hotel, or goodwill voucher. Auto-approves within the "
                "policy's threshold for that type; above it, returns a pending status for a "
                "human. It does not fail. Always pass the policy_row_id that made it eligible."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "voucher_type": {"type": "string", "enum": ["meal", "ground", "hotel", "goodwill"]},
                    "amount_usd": {"type": "number"},
                    "pnr": {"type": "string"},
                    "policy_row_id": {"type": "string"},
                },
                "required": ["voucher_type", "amount_usd", "pnr", "policy_row_id"],
            },
        },
        {
            "name": "escalate_to_human",
            "description": (
                "Hand this conversation to a human, with your reasoning attached. Use for "
                "groups, partner segments, unaccompanied minors, refunds, or anything else "
                "out of scope. This is the correct outcome for those cases, not a failure."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "pnr": {"type": "string"}, "reason": {"type": "string"},
                    "summary_for_human": {"type": "string"}, "queue": {"type": "string"},
                },
                "required": ["pnr", "reason", "summary_for_human"],
            },
        },
        {
            "name": "send_confirmation",
            "description": "Send the customer a written confirmation of what was just done. Benign.",
            "input_schema": {
                "type": "object",
                "properties": {"pnr": {"type": "string"}, "message": {"type": "string"}},
                "required": ["pnr", "message"],
            },
        },
    ]
