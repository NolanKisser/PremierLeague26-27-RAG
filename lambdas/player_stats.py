"""Tool: player_stats — top-N players by an FPL/xG metric, optionally filtered by team or position."""
from common import canonical_name, err, find_team, get_args, latest_player_stats, load_csv, ok, to_float

METRICS = [
    "total_points",
    "form",
    "expected_goals",
    "expected_assists",
    "expected_goal_involvements",
    "goals_scored",
    "assists",
    "clean_sheets",
    "minutes",
    "selected_by_percent",
]
POSITIONS = ["Goalkeeper", "Defender", "Midfielder", "Forward"]


def handler(event, context=None):
    try:
        args = get_args(event)
        metric = args.get("metric") or "total_points"
        if metric not in METRICS:
            return err(f"Unknown metric '{metric}'. Use one of: {', '.join(METRICS)}")
        limit = max(1, min(int(args.get("limit", 10)), 25))
        position = args.get("position")
        if position and position not in POSITIONS:
            return err(f"Unknown position '{position}'. Use one of: {', '.join(POSITIONS)}")

        teams = load_csv("teams.csv")
        team_by_code = {t["code"]: canonical_name(t["name"]) for t in teams}
        team_code = None
        if args.get("team"):
            team = find_team(teams, args["team"])
            if not team:
                return err(f"Unknown team '{args['team']}'")
            team_code = team["code"]

        stats = latest_player_stats()
        rows = []
        for p in load_csv("players.csv"):
            if team_code and p["team_code"] != team_code:
                continue
            if position and p["position"] != position:
                continue
            s = stats.get(p["player_id"])
            if not s:
                continue
            rows.append({
                "name": f'{p["first_name"]} {p["second_name"]}',
                "team": team_by_code.get(p["team_code"], "Unknown"),
                "position": p["position"],
                metric: to_float(s.get(metric)),
                "status": s.get("status"),
                "news": s.get("news", ""),
            })

        rows.sort(key=lambda r: r[metric], reverse=True)
        return ok({"metric": metric, "players": rows[:limit]})
    except Exception as e:  # noqa: BLE001
        return err(f"player_stats failed: {e}")
