"""
Tests for the tool layer. Stats tests hit the FPL-Core-Insights GitHub CSVs (network required).
Run: python -m pytest tests/ -v     (or: python tests/test_tools.py)
"""
import json
import os
import sys
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from tools.registry import ToolRegistry, timed_invoke  # noqa: E402

local = ToolRegistry(mode="local")


def test_team_stats_single_team():
    r = local.invoke("team_stats", {"team": "Arsenal"})
    assert r["ok"], r["error"]
    assert r["result"]["name"] == "Arsenal"
    assert r["result"]["squad"]["squad_size"] > 0


def test_team_stats_all_teams():
    r = local.invoke("team_stats", {})
    assert r["ok"], r["error"]
    teams = r["result"]["teams_by_strength"]
    assert len(teams) == 20
    assert {"Manchester City", "Tottenham Hotspur"} <= {t["name"] for t in teams}  # canonical names


def test_team_stats_full_name_lookup():
    r = local.invoke("team_stats", {"team": "Nottingham Forest"})
    assert r["ok"] and r["result"]["name"] == "Nottingham Forest"


def test_team_stats_unknown_team():
    r = local.invoke("team_stats", {"team": "Real Madrid"})
    assert not r["ok"] and "Unknown team" in r["error"]


def test_player_stats_filters():
    r = local.invoke("player_stats", {"metric": "expected_goals", "position": "Forward", "limit": 5})
    assert r["ok"], r["error"]
    players = r["result"]["players"]
    assert 0 < len(players) <= 5 and all(p["position"] == "Forward" for p in players)


def test_string_args_and_unknown_tool():
    assert local.invoke("team_stats", '{"team": "Chelsea"}')["ok"]
    assert not local.invoke("rm_rf", {})["ok"]


def test_lambda_mode_uses_boto3_invoke():
    reg = ToolRegistry(mode="lambda", prefix="pl-tools-", region="us-east-1")
    fake = mock.Mock()
    fake.invoke.return_value = {"Payload": mock.Mock(read=lambda: json.dumps({"ok": True, "result": 1, "error": None}).encode())}
    reg._client = fake
    result, trace = timed_invoke(reg, "team_stats", {"team": "Fulham"})
    assert result["ok"] and trace["mode"] == "lambda"
    kwargs = fake.invoke.call_args.kwargs
    assert kwargs["FunctionName"] == "pl-tools-team_stats"
    assert json.loads(kwargs["Payload"]) == {"args": {"team": "Fulham"}}


def test_lambda_function_error_is_reported():
    reg = ToolRegistry(mode="lambda", region="us-east-1")
    fake = mock.Mock()
    fake.invoke.return_value = {
        "FunctionError": "Unhandled",
        "Payload": mock.Mock(read=lambda: b'{"errorMessage": "boom"}'),
    }
    reg._client = fake
    r = reg.invoke("web_search", {"query": "x"})
    assert not r["ok"] and "boom" in r["error"]


def _ollama_reply(message, status=200, text=""):
    return mock.Mock(status_code=status, text=text, json=lambda: {"message": message})


def test_agent_loop_runs_tools_then_returns_json():
    import predictor

    standings = {"standings": [{"position": i + 1, "team": t, "explanation": "x"} for i, t in enumerate(predictor.TEAMS)]}
    replies = [
        _ollama_reply({"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "team_stats", "arguments": {}}},
            {"function": {"name": "player_stats", "arguments": {"metric": "form", "limit": 3}}},
        ]}),
        _ollama_reply({"role": "assistant", "content": "I have enough evidence."}),
        _ollama_reply({"role": "assistant", "content": json.dumps(standings)}),
    ]
    with mock.patch.object(predictor.requests, "post", side_effect=replies) as post:
        out = predictor.LeaguePredictor(None, None, tools=local).predict_table("Predict the table")
    assert len(out["standings"]) == 20
    assert [t["tool"] for t in out["tool_trace"]] == ["team_stats", "player_stats"]
    assert all(t["ok"] for t in out["tool_trace"])
    sent = post.call_args_list[1].kwargs["json"]["messages"]
    assert [m["role"] for m in sent].count("tool") == 2
    assert post.call_args_list[2].kwargs["json"]["format"] == "json"


def test_agent_falls_back_when_model_lacks_tools():
    import predictor

    fake_tools = mock.Mock(mode="local")
    fake_tools.invoke.return_value = {"ok": True, "result": [], "error": None}
    replies = [
        _ollama_reply({}, status=400, text='{"error":"llama3 does not support tools"}'),
        _ollama_reply({"role": "assistant", "content": '{"standings": []}'}),
    ]
    with mock.patch.object(predictor.requests, "post", side_effect=replies):
        out = predictor.LeaguePredictor(None, None, ollama_model="llama3", tools=fake_tools).predict_table("q")
    assert out["standings"] == [] and out["tool_trace"][0]["tool"] == "web_search"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
