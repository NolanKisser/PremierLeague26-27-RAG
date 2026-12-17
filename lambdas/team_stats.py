"""Tool: team_stats — Elo, FPL strength ratings and a squad summary for one team (or all teams)."""
from common import canonical_name, err, find_team, get_args, latest_player_stats, load_csv, ok, team_strength_key, to_float


def _team_overview(team):
    return {
        "name": canonical_name(team["name"]),
        "short_name": team["short_name"],
        "elo": to_float(team.get("elo"), None),
        "strength_overall_home": to_float(team.get("strength_overall_home"), None),
        "strength_overall_away": to_float(team.get("strength_overall_away"), None),
    }


def _squad_summary(team):
    players = [p for p in load_csv("players.csv") if p["team_code"] == team["code"]]
    stats = latest_player_stats()
    squad = []
    for p in players:
        s = stats.get(p["player_id"])
        if s:
            squad.append((p, s))

    def player_line(p, s):
        return {
            "name": p["web_name"],
            "position": p["position"],
            "total_points": to_float(s.get("total_points")),
            "expected_goal_involvements": to_float(s.get("expected_goal_involvements")),
        }

    top = sorted(squad, key=lambda ps: to_float(ps[1].get("total_points")), reverse=True)[:5]
    unavailable = [
        {"name": p["web_name"], "status": s.get("status"), "news": s.get("news", "")}
        for p, s in squad
        if s.get("status") not in ("a", "", None)
    ]
    return {
        "squad_size": len(squad),
        "total_expected_goals": round(sum(to_float(s.get("expected_goals")) for _, s in squad), 2),
        "total_fpl_points": sum(to_float(s.get("total_points")) for _, s in squad),
        "top_players": [player_line(p, s) for p, s in top],
        "unavailable_or_doubtful": unavailable[:10],
    }


def handler(event, context=None):
    try:
        args = get_args(event)
        teams = load_csv("teams.csv")
        team_query = args.get("team")

        if not team_query:
            ranked = sorted(teams, key=team_strength_key, reverse=True)
            return ok({"teams_by_strength": [_team_overview(t) for t in ranked]})

        team = find_team(teams, team_query)
        if not team:
            return err(f"Unknown team '{team_query}'. Valid teams: {', '.join(canonical_name(t['name']) for t in teams)}")
        return ok({**_team_overview(team), "squad": _squad_summary(team)})
    except Exception as e:  # noqa: BLE001
        return err(f"team_stats failed: {e}")
