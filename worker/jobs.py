import csv
import io
import json
import random
from typing import Any, Callable

JobFunc = Callable[[bytes | None, dict[str, Any]], tuple[bytes, str]]


def clean_csv(input_bytes: bytes | None, params: dict[str, Any]) -> tuple[bytes, str]:
    """Strips whitespace from cells and drops completely empty rows."""
    if not input_bytes:
        # Fallback sample data if a test run doesn't attach an input dataset
        raw_text = "asset,price\nAAPL,185.50\nMSFT,420.10\n"
    else:
        raw_text = input_bytes.decode("utf-8")

    reader = csv.reader(io.StringIO(raw_text))
    output = io.StringIO()
    writer = csv.writer(output)

    for row in reader:
        cleaned = [cell.strip() for cell in row]
        if any(cleaned):
            writer.writerow(cleaned)

    return output.getvalue().encode("utf-8"), "cleaned.csv"


def monte_carlo(input_bytes: bytes | None, params: dict[str, Any]) -> tuple[bytes, str]:
    """Runs a simple random-walk price simulation."""
    iterations = int(params.get("iterations", 1000))
    start_price = float(params.get("start_price", 100.0))
    volatility = float(params.get("volatility", 0.02))

    final_prices = []
    for _ in range(iterations):
        price = start_price
        for _ in range(30):  # 30-day walk
            price *= 1.0 + random.gauss(0.0, volatility)
        final_prices.append(price)

    result = {
        "iterations": iterations,
        "mean_final_price": round(sum(final_prices) / len(final_prices), 4),
        "min_final_price": round(min(final_prices), 4),
        "max_final_price": round(max(final_prices), 4),
    }
    return json.dumps(result, indent=2).encode("utf-8"), "simulation.json"


def aggregate(input_bytes: bytes | None, params: dict[str, Any]) -> tuple[bytes, str]:
    """Summarizes an incoming JSON payload or marks a merge step complete."""
    payload = {}
    if input_bytes:
        try:
            payload = json.loads(input_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            payload = {"raw_bytes": len(input_bytes)}

    summary = {
        "status": "aggregated",
        "params": params,
        "input_summary": payload,
    }
    return json.dumps(summary, indent=2).encode("utf-8"), "summary.json"


JOB_REGISTRY: dict[str, JobFunc] = {
    "clean_csv": clean_csv,
    "monte_carlo": monte_carlo,
    "aggregate": aggregate,
}


def execute_job(
    job_type: str,
    input_bytes: bytes | None,
    params: dict[str, Any],
) -> tuple[bytes, str]:
    job_fn = JOB_REGISTRY.get(job_type)
    if not job_fn:
        raise ValueError(f"Unknown job_type: '{job_type}'")
    return job_fn(input_bytes, params)