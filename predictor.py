import json
import os

import requests

from tools.registry import ToolRegistry, timed_invoke
from tools.schemas import TEAMS, TOOLS

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
MAX_TOOL_STEPS = int(os.environ.get("MAX_TOOL_STEPS", "6"))
MAX_TOOL_RESULT_CHARS = 6000  # keep tool output from blowing the model's context window

SYSTEM_PROMPT = (
    "You are a Premier League football expert. You have tools for live web search, team stats "
    "(Elo, FPL strength, squad summary) and player stats (FPL points, xG, form). Before predicting, "
    "call the tools to gather evidence: start with team_stats (no team) for a strength overview of all teams, then "
    "look up news or details for teams where you are uncertain. Be efficient - only call what you need."
)

FINAL_JSON_INSTRUCTION = (
    "Now produce your final prediction. You MUST output strict JSON matching exactly this schema:\n"
    "{\n"
    '  "standings": [\n'
    '    {"position": 1, "team": "Arsenal", "explanation": "Short explanation of why they are 1st..."},\n'
    '    {"position": 2, "team": "Manchester City", "explanation": "Short explanation of why they are 2nd..."},\n'
    "    // ... Provide exactly 20 teams in this exact format. DO NOT use '...', do not skip any teams.\n"
    "  ]\n"
    "}\n"
    "Ensure every team has the actual team name in the 'team' field and a valid reason in the "
    "'explanation' field, citing the evidence you gathered where possible.\n"
    f"You MUST use exactly these 20 teams (and no others): {', '.join(TEAMS)}.\n"
    "Output ONLY the raw JSON object and absolutely nothing else."
)


class LeaguePredictor:
    """
    Predicts the Premier League table with an agent loop: the local Ollama model decides which
    tools to call (web search, team stats, player stats). Tools run on AWS Lambda when
    TOOLS_MODE=lambda, or in-process when TOOLS_MODE=local.
    """

    def __init__(self, embedder, vector_store, ollama_model=None, tools=None):
        self.embedder = embedder
        self.vector_store = vector_store
        # llama3 (original) does not support tool calling in Ollama; llama3.1+ / qwen2.5 do.
        self.ollama_model = ollama_model or os.environ.get("OLLAMA_MODEL", "llama3.1")
        self.tools = tools or ToolRegistry()
        self.base_teams = list(TEAMS)

    def _chat(self, messages, tools=None, fmt=None):
        payload = {"model": self.ollama_model, "messages": messages, "stream": False}
        if tools:
            payload["tools"] = tools
        if fmt:
            payload["format"] = fmt
        response = requests.post(f"{OLLAMA_URL}/api/chat", json=payload, timeout=600)
        if response.status_code >= 400:
            raise requests.HTTPError(f"{response.status_code}: {response.text[:300]}", response=response)
        return response.json().get("message", {})

    def _run_tool(self, name, args, trace):
        result, entry = timed_invoke(self.tools, name, args)
        trace.append(entry)
        print(f"  tool {name}({args}) -> ok={entry['ok']} in {entry['latency_ms']}ms")
        content = json.dumps(result, default=str)
        if len(content) > MAX_TOOL_RESULT_CHARS:
            content = content[:MAX_TOOL_RESULT_CHARS] + '..."[truncated]"'
        return content

    def predict_table(self, query):
        print("\n--- Premier League Prediction Initiated ---")
        print(f"Model: {self.ollama_model} | tools mode: {self.tools.mode}")
        trace = []
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": query},
        ]

        try:
            # 1. Agent loop: let the model call tools until it stops asking or we hit the step cap.
            try:
                for step in range(MAX_TOOL_STEPS):
                    message = self._chat(messages, tools=TOOLS)
                    tool_calls = message.get("tool_calls") or []
                    messages.append(message)
                    if not tool_calls:
                        break
                    print(f"Step {step + 1}: model requested {len(tool_calls)} tool call(s)")
                    for call in tool_calls:
                        fn = call.get("function", {})
                        name = fn.get("name", "")
                        content = self._run_tool(name, fn.get("arguments") or {}, trace)
                        messages.append({"role": "tool", "tool_name": name, "content": content})
            except requests.HTTPError as e:
                if "does not support tools" not in str(e):
                    raise
                # Fallback for models without tool support: one fixed search, like the old pipeline.
                print(f"Model '{self.ollama_model}' lacks tool support; falling back to a single web search.")
                content = self._run_tool(
                    "web_search", {"query": f"{query} Premier League latest news stats"}, trace
                )
                messages.append({"role": "user", "content": f"Web search results:\n{content}"})

            # 2. Final structured answer.
            messages.append({"role": "user", "content": FINAL_JSON_INSTRUCTION})
            final = self._chat(messages, fmt="json")
        except requests.exceptions.RequestException as e:
            return {"error": f"Error communicating with Ollama: {e}", "tool_trace": trace}

        try:
            structured = json.loads(final.get("content") or "{}")
        except json.JSONDecodeError:
            print("Failed to decode JSON from Ollama.")
            return {"standings": [], "error": "Invalid JSON from model", "tool_trace": trace}
        if not isinstance(structured, dict):
            return {"standings": [], "error": "Model returned non-object JSON", "tool_trace": trace}
        structured["tool_trace"] = trace
        return structured
