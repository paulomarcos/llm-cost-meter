import csv
import html
import statistics
from collections import defaultdict


def write_report(rows, out, prices, group_by=None):
    """cost_per_task.csv, summary.csv and index.html (top 10 tasks, cost per task by group)."""
    out.mkdir(parents=True, exist_ok=True)
    tasks = defaultdict(lambda: {"calls": 0, "errors": 0, "input_tokens": 0, "cached_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "latency_ms": 0.0})
    meta = {}
    for r in rows:
        key = (r.get("task"), r.get(group_by) if group_by else None, r.get("run"))
        t = tasks[key]
        t["calls"] += 1
        t["errors"] += bool(r.get("error"))
        for k in ("input_tokens", "cached_tokens", "output_tokens", "cost_usd"):
            t[k] += r.get(k) or 0
        t["latency_ms"] += r.get("latency_ms") or 0
        meta[key] = r
    with open(out / "cost_per_task.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["task", group_by or "group", "run", "calls", "errors", "input_tokens", "cached_tokens", "output_tokens", "cost_usd", "latency_s"])
        for (task, g, run), t in sorted(tasks.items(), key=lambda x: -x[1]["cost_usd"]):
            w.writerow([task, g, run, t["calls"], t["errors"], t["input_tokens"], t["cached_tokens"], t["output_tokens"], round(t["cost_usd"], 6), round(t["latency_ms"] / 1000, 2)])
    groups = defaultdict(list)
    for (task, g, run), t in tasks.items():
        groups[g].append(t)
    summary = []
    for g, ts in sorted(groups.items(), key=lambda x: str(x[0])):
        c = [t["cost_usd"] for t in ts]
        summary.append({"group": g, "tasks": len(ts), "calls_per_task": round(statistics.mean(t["calls"] for t in ts), 2),
                        "cost_per_task_usd": round(statistics.mean(c), 6), "cost_per_1000_tasks_usd": round(1000 * statistics.mean(c), 2),
                        "p95_cost_per_task_usd": round(sorted(c)[int(0.95 * (len(c) - 1))], 6)})
    with open(out / "summary.csv", "w", newline="") as f:
        w = csv.DictWriter(f, list(summary[0]) if summary else ["group"])
        w.writeheader(); w.writerows(summary)
    top = sorted(tasks.items(), key=lambda x: -x[1]["cost_usd"])[:10]
    mx = max([s["cost_per_1000_tasks_usd"] for s in summary] + [1e-9])
    bars = "".join(f'<div class="row"><span>{html.escape(str(s["group"]))}</span><span class="track"><span class="bar" style="width:{80 * s["cost_per_1000_tasks_usd"] / mx:.1f}%"></span>'
                   f'<b>${s["cost_per_1000_tasks_usd"]:,.2f}</b> per 1,000 tasks &middot; {s["calls_per_task"]} calls per task</span></div>' for s in summary)
    trs = "".join(f"<tr><td>{html.escape(str(k[0]))}</td><td>{html.escape(str(k[1]))}</td><td>{t['calls']}</td><td>{t['input_tokens']:,}</td><td>{t['output_tokens']:,}</td><td>${t['cost_usd']:.5f}</td></tr>" for k, t in top)
    (out / "index.html").write_text(f"""<!doctype html><meta charset="utf-8"><title>LLM cost report</title>
<style>body{{font:14px system-ui,sans-serif;max-width:900px;margin:40px auto;padding:0 16px;color:#1d1d1f;background:#fbfbfa}}
h1{{font-size:22px}} .row{{display:grid;grid-template-columns:180px 1fr;gap:10px;align-items:center;margin:8px 0}}
.track{{display:flex;align-items:center;gap:10px}} .bar{{height:14px;background:#2a78d6;border-radius:0 4px 4px 0;display:inline-block}}
table{{border-collapse:collapse;width:100%;margin-top:12px}} td,th{{text-align:left;padding:6px 8px;border-bottom:1px solid #e4e3df}}
@media (prefers-color-scheme:dark){{body{{background:#1a1a19;color:#f0efec}} .bar{{background:#3987e5}} td,th{{border-color:#383835}}}}</style>
<h1>LLM cost report</h1><p>Prices checked {prices.checked} &middot; {html.escape(str(prices.source or ""))}</p>
<h2>Cost per 1,000 tasks</h2>{bars}<h2>Top 10 most expensive tasks</h2>
<table><tr><th>Task</th><th>{html.escape(group_by or "group")}</th><th>Calls</th><th>Input tokens</th><th>Output tokens</th><th>Cost</th></tr>{trs}</table>""")
    return summary
