import contextlib
import contextvars
import json
import time
from pathlib import Path

import yaml

_current = contextvars.ContextVar("llm_cost_meter_task", default=None)


class PriceTable:
    """USD per 1M tokens, per model, from a dated YAML file:

        checked: 2026-11-25
        source: https://...
        models:
          gemini-3.5-flash-lite: {input: 0.30, cached_input: 0.03, output: 2.50}
    """

    def __init__(self, path):
        d = yaml.safe_load(Path(path).read_text())
        self.checked, self.source, self.models = d.get("checked"), d.get("source"), d["models"]

    def cost(self, model, input_tokens=0, output_tokens=0, cached_tokens=0):
        p = self.models.get(model)
        if p is None:
            raise KeyError(f"no price for {model!r}: add it to the price table")
        fresh = max(0, input_tokens - cached_tokens)
        return (fresh * p["input"] + cached_tokens * p.get("cached_input", p["input"]) + output_tokens * p["output"]) / 1e6


class Meter:
    def __init__(self, prices, log="calls.jsonl"):
        self.prices = prices if isinstance(prices, PriceTable) else PriceTable(prices)
        self.log = Path(log)
        self.log.parent.mkdir(parents=True, exist_ok=True)

    # -------------------------------------------------------------- tasks
    @contextlib.contextmanager
    def task(self, task_id, **tags):
        token = _current.set({"task": task_id, **tags})
        try:
            yield
        finally:
            _current.reset(token)

    # -------------------------------------------------------------- recording
    def record(self, model, input_tokens=0, output_tokens=0, cached_tokens=0, latency_ms=None, kind="llm", error=None, **extra):
        """Log one call. Thinking tokens belong in output_tokens (they're billed as output)."""
        row = {"ts": time.time(), **(_current.get() or {"task": None}), "model": model, "kind": kind,
               "input_tokens": input_tokens, "cached_tokens": cached_tokens, "output_tokens": output_tokens,
               "latency_ms": latency_ms, "error": error, **extra}
        row["cost_usd"] = 0.0 if error else self.prices.cost(model, input_tokens, output_tokens, cached_tokens)
        with self.log.open("a") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        return row

    def record_google(self, response, model, latency_ms=None, kind="llm"):
        """A Gemini Interactions or Decisions response (google-genai SDK)."""
        u = getattr(response, "usage", None)
        g = lambda k: (getattr(u, k, 0) or 0) if u else 0
        return self.record(model, g("total_input_tokens"), g("total_output_tokens") + g("total_thought_tokens"),
                           g("total_cached_tokens"), latency_ms, kind)

    def record_openai(self, response, model=None, latency_ms=None):
        u = response.usage
        cached = getattr(getattr(u, "prompt_tokens_details", None), "cached_tokens", 0) or 0
        return self.record(model or response.model, u.prompt_tokens, u.completion_tokens, cached, latency_ms)

    def record_openai_responses(self, response, model=None, latency_ms=None, kind="llm"):
        """An OpenAI Responses or Decisions result. output_tokens already include reasoning tokens."""
        u = response.usage
        cached = getattr(getattr(u, "input_tokens_details", None), "cached_tokens", 0) or 0
        return self.record(model or response.model, u.input_tokens, u.output_tokens, cached, latency_ms, kind)

    def wrap_openai(self, client):
        """Log every client.responses.create and client.decisions.create call, with no other code change."""
        for attr, kind in (("responses", "llm"), ("decisions", "decision")):
            res = getattr(client, attr, None)
            if res is None or getattr(res.create, "_metered", False):
                continue
            original = res.create

            def create(*a, _orig=original, _kind=kind, **kw):
                t0 = time.perf_counter()
                try:
                    r = _orig(*a, **kw)
                except Exception as e:  # noqa: BLE001
                    self.record(kw.get("model", "?"), latency_ms=(time.perf_counter() - t0) * 1000, kind=_kind,
                                error=f"{type(e).__name__}: {e}"[:200])
                    raise
                self.record_openai_responses(r, kw.get("model"), (time.perf_counter() - t0) * 1000, _kind)
                return r
            create._metered = True
            setattr(res, "create", create)
        return client

    def spent(self, **match):
        """Total cost so far of the logged calls whose tags match, e.g. spent(vendor="openai")."""
        return sum(r["cost_usd"] for r in self.rows() if all(r.get(k) == v for k, v in match.items()))

    def record_anthropic(self, response, model=None, latency_ms=None):
        u = response.usage
        cached = (getattr(u, "cache_read_input_tokens", 0) or 0)
        total_in = u.input_tokens + cached + (getattr(u, "cache_creation_input_tokens", 0) or 0)
        return self.record(model or response.model, total_in, u.output_tokens, cached, latency_ms)

    def wrap_google(self, client):
        """Log every client.interactions.create and client.decisions.create call, with no other code change."""
        for attr, kind in (("interactions", "llm"), ("decisions", "decision")):
            res = getattr(client, attr, None)
            if res is None or getattr(res.create, "_metered", False):
                continue
            original = res.create

            def create(*a, _orig=original, _kind=kind, **kw):
                t0 = time.perf_counter()
                try:
                    r = _orig(*a, **kw)
                except Exception as e:  # noqa: BLE001  logged, then re-raised
                    self.record(kw.get("model", "?"), latency_ms=(time.perf_counter() - t0) * 1000, kind=_kind,
                                error=f"{type(e).__name__}: {e}"[:200])
                    raise
                self.record_google(r, kw.get("model", "?"), (time.perf_counter() - t0) * 1000, _kind)
                return r
            create._metered = True
            setattr(res, "create", create)
        return client

    # -------------------------------------------------------------- report
    def rows(self):
        return [json.loads(l) for l in self.log.open()] if self.log.exists() else []

    def report(self, out_dir="report", group_by=None):
        from .report import write_report
        return write_report(self.rows(), Path(out_dir), self.prices, group_by)
