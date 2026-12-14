"""Bài 6 · Log sampling cho AI agent.

Policy (theo slide "Sampling điển hình cho AI agent"):
  - Giữ 100% trace có log ERROR hoặc WARN
  - Giữ 100% trace chậm hơn 10s (tail sampling theo latency)
  - Giữ 100% trace có cost > $1 (outlier)
  - Các trace còn lại: giữ 10% INFO, 1% DEBUG

    python ex06_log_sampling/sampler.py
    pytest ex06_log_sampling
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # để import common/

import hashlib
import random

KEEP_RATE = {"ERROR": 1.0, "WARN": 1.0, "INFO": 0.10, "DEBUG": 0.01}
SLOW_SECONDS = 10.0
EXPENSIVE_USD = 1.0


def bucket(trace_id: str) -> float:
    """ĐÃ CHO SẴN: số giả ngẫu nhiên ổn định trong [0, 1) theo trace_id.

    Dùng cùng một bucket cho mọi log của một trace để giữ hoặc bỏ cả trace một cách nhất quán.
    """
    return int(hashlib.md5(trace_id.encode("utf-8")).hexdigest()[:8], 16) / 2**32


def generate_traces(n: int = 5_000, seed: int = 7) -> list[dict]:
    """ĐÃ CHO SẴN: mỗi trace có trace_id, latency_s, cost_usd và 10 log (level INFO/DEBUG/WARN/ERROR)."""
    rng = random.Random(seed)
    traces = []
    for i in range(n):
        latency = round(rng.lognormvariate(0.8, 0.6), 2)
        if rng.random() < 0.03:
            latency = round(rng.uniform(10.5, 30.0), 2)
        cost = round(rng.uniform(0.002, 0.05), 4)
        if rng.random() < 0.01:
            cost = round(rng.uniform(1.2, 4.0), 2)
        levels = ["INFO"] * 6 + ["DEBUG"] * 4
        if rng.random() < 0.05:
            levels[1] = "WARN"
        if rng.random() < 0.02:
            levels[2] = "ERROR"
        traces.append({
            "trace_id": f"tr-{i:05d}",
            "latency_s": latency,
            "cost_usd": cost,
            "logs": [{"level": lv, "step": k} for k, lv in enumerate(levels)],
        })
    return traces


def must_keep_trace(trace: dict) -> bool:
    """True nếu trace có log ERROR/WARN, hoặc latency_s > SLOW_SECONDS, hoặc cost_usd > EXPENSIVE_USD."""
    if any(lg["level"] in ("ERROR", "WARN") for lg in trace["logs"]):
        return True
    return trace["latency_s"] > SLOW_SECONDS or trace["cost_usd"] > EXPENSIVE_USD


def keep_log(trace: dict, log: dict) -> bool:
    """Trace phải giữ -> giữ mọi log. Ngược lại giữ log khi bucket(trace_id) < KEEP_RATE[level]."""
    if must_keep_trace(trace):
        return True
    return bucket(trace["trace_id"]) < KEEP_RATE.get(log["level"], 0.0)


def apply_policy(traces: list[dict]) -> list[tuple[str, str]]:
    """Trả về danh sách (trace_id, level) của mọi log được giữ, theo thứ tự xuất hiện."""
    kept = []
    for t in traces:
        keep_all = must_keep_trace(t)
        b = bucket(t["trace_id"])
        for lg in t["logs"]:
            if keep_all or b < KEEP_RATE.get(lg["level"], 0.0):
                kept.append((t["trace_id"], lg["level"]))
    return kept


def log_cost(n_events: int, avg_event_kb: float, ingest_per_gb: float = 0.10, index_per_million: float = 1.70) -> float:
    """Cost log (USD) = ingest theo GB + index theo số event.

    Quy ước 1 GB = 1,000,000 KB. Giá mặc định là giá niêm yết Datadog dùng trong slide
    (ingest $0.10/GB, index $1.70 / 1M events, retention 15 ngày).
    """
    gb = n_events * avg_event_kb / 1_000_000
    return gb * ingest_per_gb + n_events / 1_000_000 * index_per_million


def summarize(traces: list[dict]) -> dict:
    """Trả về dict: total_logs, kept_logs, reduction (total/kept, kept=0 -> inf),
    error_logs_total, error_logs_kept."""
    kept = apply_policy(traces)
    total_logs = sum(len(t["logs"]) for t in traces)
    error_total = sum(1 for t in traces for lg in t["logs"] if lg["level"] == "ERROR")
    return {
        "total_logs": total_logs,
        "kept_logs": len(kept),
        "reduction": total_logs / len(kept) if kept else float("inf"),
        "error_logs_total": error_total,
        "error_logs_kept": sum(1 for _, level in kept if level == "ERROR"),
    }


if __name__ == "__main__":
    traces = generate_traces()
    s = summarize(traces)
    print(f"Tổng log: {s['total_logs']:,} -> giữ {s['kept_logs']:,} (giảm {s['reduction']:.1f}x)")
    print(f"ERROR giữ được: {s['error_logs_kept']}/{s['error_logs_total']}")
    per_day = 1_000_000
    before = log_cost(per_day, avg_event_kb=4.0)
    after = log_cost(per_day / s["reduction"], avg_event_kb=4.0)
    print(f"1M log/ngày, 4 KB/log: ${before:.2f}/ngày -> ${after:.2f}/ngày sau sampling")
