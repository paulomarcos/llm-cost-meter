"""llm-cost-meter: know what each task costs, not just what each token costs.

    from llm_cost_meter import Meter
    meter = Meter("prices.yaml", log="calls.jsonl")
    meter.wrap_google(client)                 # every Gemini call is now logged
    with meter.task("inbox-item-42", build="router"):
        ...                                   # any calls in here count toward this task
    meter.report("report")                    # report/cost_per_task.csv + report/index.html
"""
from .meter import Meter, PriceTable

__all__ = ["Meter", "PriceTable"]
__version__ = "0.1.0"
