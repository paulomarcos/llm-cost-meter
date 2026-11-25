# llm-cost-meter

Know what each **task** costs, not just what each token costs.

An agent makes several model calls per task: lookups, retries, a reply. Your provider's bill shows tokens per model. This shows you cost per task, the most expensive tasks, and how many calls each one takes, so you can see which design or which step is eating the budget.

Built for [How to reduce AI agent costs: 4 builds, real bills compared](https://www.reachmind.co/blog/reduce-ai-agent-costs/), where it measured every call in the test.

## Install

```bash
pip install git+https://github.com/paulomarcos/llm-cost-meter.git
```

## Use

```python
from llm_cost_meter import Meter

meter = Meter("prices.yaml", log="calls.jsonl")

# Google (google-genai) and OpenAI: wrap the client once, every call is logged
client = meter.wrap_google(genai.Client())       # interactions.create and decisions.create
client = meter.wrap_openai(OpenAI())             # responses.create and decisions.create

# Group calls into tasks, with any tags you want to compare by
with meter.task("inbox-item-42", build="router", vendor="google"):
    handle(item)

# Anthropic, or anything else: record the response yourself
meter.record_anthropic(response)
meter.record("my-model", input_tokens=1200, output_tokens=300, cached_tokens=0)

print(meter.spent(vendor="google"))              # running total, e.g. for a budget stop
meter.report("report", group_by="build")         # report/summary.csv, cost_per_task.csv, index.html
```

`report/index.html` shows the cost per 1,000 tasks for each group, calls per task, and the 10 most expensive tasks.

## Prices

One dated YAML file, USD per 1M tokens. Cached input is optional (defaults to the input price). Thinking or reasoning tokens count as output.

```yaml
checked: "2026-11-25"
source: https://aistudio.google.com/docs/pricing
models:
  gemini-3.5-flash-lite: {input: 0.30, cached_input: 0.03, output: 2.50}
  gpt-6.2-sol:           {input: 2.00, cached_input: 0.10, output: 10.00}
```

A call to a model with no price raises an error, so a missing price can't silently count as $0. `examples/prices.yaml` has the prices used in the test; re-check them before you rely on them.

## What gets logged

One JSON line per call: timestamp, your task tags, model, kind (`llm` or `decision`), input, cached and output tokens, latency, error (failed calls cost $0) and the calculated cost.

## Licence

MIT.
