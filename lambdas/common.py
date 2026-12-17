"""
Shared helpers for the tool Lambdas.

Every tool uses the same contract:
    input : {"args": {...}}
    output: {"ok": bool, "result": <any>, "error": str | None}
"""
import csv
import io
import json
import os
import time
import urllib.request

DATA_BASE_URL = os.environ.get(
    "DATA_BASE_URL",
    "https://raw.githubusercontent.com/olbauday/FPL-Core-Insights/main/data/2026-2027",
)
CACHE_TTL_SECONDS = int(os.environ.get("CACHE_TTL_SECONDS", "3600"))

# Module-level cache: survives across warm Lambda invocations.
_csv_cache = {}


def ok(result):
    return {"ok": True, "result": result, "error": None}


def err(message):
    return {"ok": False, "result": None, "error": str(message)}


def get_args(event):
    if isinstance(event, (str, bytes)):
        event = json.loads(event)
    args = (event or {}).get("args") or {}
    if not isinstance(args, dict):
        raise ValueError("'args' must be an object")
    return args


def load_csv(filename):
    """Fetch a CSV from the FPL-Core-Insights repo (same source as fetch_data.py), cached."""
    now = time.time()
    hit = _csv_cache.get(filename)
    if hit and now - hit[0] < CACHE_TTL_SECONDS:
        return hit[1]
    with urllib.request.urlopen(f"{DATA_BASE_URL}/{filename}", timeout=10) as resp:
        text = resp.read().decode("utf-8")
    rows = list(csv.DictReader(io.StringIO(text)))
    _csv_cache[filename] = (now, rows)
    return rows


def to_float(value, default=0.0):
    try:
        return float(value) if value not in (None, "") else default
    except (TypeError, ValueError):
        return default


# FPL CSV names -> the full names used everywhere else in the app (tool schemas, logos, prompt).
CANONICAL_NAMES = {
    "Man City": "Manchester City",
    "Man Utd": "Manchester United",
    "Spurs": "Tottenham Hotspur",
    "Leeds": "Leeds United",
    "Brighton": "Brighton and Hove Albion",
    "Nott'm Forest": "Nottingham Forest",
    "Newcastle": "Newcastle United",
}


def canonical_name(csv_name):
    return CANONICAL_NAMES.get(csv_name, csv_name)


def find_team(teams, query):
    """Match a team by full name, FPL name or short code, then by substring."""
    q = (query or "").strip().lower()
    if not q:
        return None
    for t in teams:
        if q in (t["name"].lower(), canonical_name(t["name"]).lower(), t["short_name"].lower()):
            return t
    for t in teams:
        if q in t["name"].lower() or q in canonical_name(t["name"]).lower():
            return t
    return None


def team_strength_key(team):
    """Sort key: Elo when the CSV has it, otherwise FPL overall home+away strength."""
    return (
        to_float(team.get("elo")),
        to_float(team.get("strength_overall_home")) + to_float(team.get("strength_overall_away")),
    )


def latest_player_stats():
    """playerstats.csv may hold several gameweeks per player; keep the latest row per id."""
    latest = {}
    for row in load_csv("playerstats.csv"):
        pid = row["id"]
        if pid not in latest or to_float(row.get("gw")) >= to_float(latest[pid].get("gw")):
            latest[pid] = row
    return latest
