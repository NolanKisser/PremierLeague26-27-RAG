"""Tool: web_search — live DuckDuckGo search for recent Premier League news."""
from common import err, get_args, ok

MAX_RESULTS_CAP = 10


def handler(event, context=None):
    try:
        args = get_args(event)
        query = str(args.get("query", "")).strip()
        if not query:
            return err("'query' is required")
        max_results = max(1, min(int(args.get("max_results", 5)), MAX_RESULTS_CAP))

        try:
            from ddgs import DDGS  # current package name
        except ImportError:  # pragma: no cover - legacy package name
            from duckduckgo_search import DDGS

        hits = list(DDGS().text(query, max_results=max_results) or [])
        return ok([
            {"title": h.get("title", ""), "snippet": h.get("body", ""), "url": h.get("href", "")}
            for h in hits
        ])
    except Exception as e:  # noqa: BLE001 - tools must always return the contract
        return err(f"web_search failed: {e}")
