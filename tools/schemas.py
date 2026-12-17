"""Tool definitions passed to Ollama's /api/chat `tools` parameter (OpenAI-style function schemas)."""

TEAMS = [
    "Arsenal", "Aston Villa", "Bournemouth", "Brentford", "Brighton and Hove Albion",
    "Chelsea", "Coventry City", "Crystal Palace", "Everton", "Fulham",
    "Hull City", "Ipswich Town", "Leeds United", "Liverpool", "Manchester City",
    "Manchester United", "Newcastle United", "Nottingham Forest", "Sunderland", "Tottenham Hotspur",
]

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Search the web for recent Premier League news: injuries, transfers, manager changes, form.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query, e.g. 'Arsenal injury news November 2026'"},
                    "max_results": {"type": "integer", "description": "Number of results (1-10). Default 5."},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "team_stats",
            "description": (
                "Get Elo rating, FPL strength ratings and a squad summary (top players, total xG, "
                "unavailable players) for one team. Omit 'team' to get all 20 teams ranked by strength."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "team": {"type": "string", "enum": TEAMS, "description": "Team name. Omit for all teams."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "player_stats",
            "description": "Get the top players by a stat, optionally filtered by team and/or position.",
            "parameters": {
                "type": "object",
                "properties": {
                    "metric": {
                        "type": "string",
                        "enum": [
                            "total_points", "form", "expected_goals", "expected_assists",
                            "expected_goal_involvements", "goals_scored", "assists",
                            "clean_sheets", "minutes", "selected_by_percent",
                        ],
                        "description": "Stat to rank by. Default total_points.",
                    },
                    "team": {"type": "string", "enum": TEAMS},
                    "position": {"type": "string", "enum": ["Goalkeeper", "Defender", "Midfielder", "Forward"]},
                    "limit": {"type": "integer", "description": "Number of players (1-25). Default 10."},
                },
                "required": [],
            },
        },
    },
]

TOOL_NAMES = {t["function"]["name"] for t in TOOLS}
