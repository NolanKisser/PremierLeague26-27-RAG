"""
Dispatches tool calls either to AWS Lambda (TOOLS_MODE=lambda) or to the same handler
code imported in-process (TOOLS_MODE=local, the default — no AWS needed for dev).

Env vars:
    TOOLS_MODE      local | lambda              (default: local)
    TOOL_FN_PREFIX  Lambda function name prefix (default: pl-tools-)  -> e.g. pl-tools-web_search
    AWS_REGION      region of the deployed stack
"""
import importlib
import json
import os
import sys
import time
from pathlib import Path

from tools.schemas import TOOL_NAMES

_LAMBDAS_DIR = Path(__file__).resolve().parent.parent / "lambdas"


class ToolRegistry:
    def __init__(self, mode=None, prefix=None, region=None):
        self.mode = (mode or os.environ.get("TOOLS_MODE", "local")).lower()
        self.prefix = prefix if prefix is not None else os.environ.get("TOOL_FN_PREFIX", "pl-tools-")
        self.region = region or os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")
        self._client = None
        self._local_modules = {}
        if self.mode not in ("local", "lambda"):
            raise ValueError(f"TOOLS_MODE must be 'local' or 'lambda', got '{self.mode}'")

    def invoke(self, name, args):
        """Run a tool. Always returns {"ok", "result", "error"} — never raises."""
        if name not in TOOL_NAMES:
            return {"ok": False, "result": None, "error": f"Unknown tool '{name}'"}
        if isinstance(args, str):
            try:
                args = json.loads(args) if args.strip() else {}
            except json.JSONDecodeError:
                return {"ok": False, "result": None, "error": "Tool arguments were not valid JSON"}
        event = {"args": args or {}}
        try:
            return self._invoke_lambda(name, event) if self.mode == "lambda" else self._invoke_local(name, event)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "result": None, "error": f"{self.mode} invoke of '{name}' failed: {e}"}

    # --- local -------------------------------------------------------------
    def _invoke_local(self, name, event):
        if name not in self._local_modules:
            if str(_LAMBDAS_DIR) not in sys.path:
                sys.path.insert(0, str(_LAMBDAS_DIR))
            self._local_modules[name] = importlib.import_module(name)
        return self._local_modules[name].handler(event, None)

    # --- lambda ------------------------------------------------------------
    def _lambda_client(self):
        if self._client is None:
            import boto3
            from botocore.config import Config

            self._client = boto3.client(
                "lambda",
                region_name=self.region,
                config=Config(read_timeout=30, connect_timeout=5, retries={"max_attempts": 2}),
            )
        return self._client

    def _invoke_lambda(self, name, event):
        resp = self._lambda_client().invoke(
            FunctionName=f"{self.prefix}{name}",
            InvocationType="RequestResponse",
            Payload=json.dumps(event).encode("utf-8"),
        )
        payload = json.loads(resp["Payload"].read() or b"null")
        if resp.get("FunctionError"):
            msg = payload.get("errorMessage") if isinstance(payload, dict) else payload
            return {"ok": False, "result": None, "error": f"Lambda error: {msg}"}
        return payload


def timed_invoke(registry, name, args):
    """Invoke and return (result, trace_entry) for debugging / API responses."""
    start = time.perf_counter()
    result = registry.invoke(name, args)
    trace = {
        "tool": name,
        "args": args,
        "mode": registry.mode,
        "ok": bool(result.get("ok")) if isinstance(result, dict) else False,
        "error": result.get("error") if isinstance(result, dict) else "malformed tool response",
        "latency_ms": round((time.perf_counter() - start) * 1000),
    }
    return result, trace
