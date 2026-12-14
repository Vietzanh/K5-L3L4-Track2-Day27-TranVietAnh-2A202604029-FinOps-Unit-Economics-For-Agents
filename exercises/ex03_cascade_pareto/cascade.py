"""Bài 3 · Routing & cascade: quét ngưỡng confidence, đường Pareto, chọn ngưỡng qua gate.

Cascade: mọi ticket thử Claude Haiku 5.5 trước; nếu confidence < ngưỡng thì escalate
lên Claude Sonnet 5.5. Ticket bị escalate trả CẢ HAI lần call.

    python ex03_cascade_pareto/cascade.py
    pytest ex03_cascade_pareto
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # để import common/

import csv
import random
from dataclasses import dataclass

from common.pricing import MTOK, PRICES

SMALL, LARGE = "claude-haiku-5-5", "claude-sonnet-5-5"


@dataclass
class Ticket:
    ticket_id: int
    in_tokens: int
    out_tokens: int
    small_confidence: float  # độ tự tin của Haiku (0..1)
    small_correct: bool      # Haiku trả lời đúng?
    large_correct: bool      # Sonnet trả lời đúng?


def call_cost(model: str, in_tokens: int, out_tokens: int) -> float:
    """ĐÃ CHO SẴN: cost một lần gọi model."""
    p = PRICES[model]
    return (in_tokens * p["input"] + out_tokens * p["output"]) / MTOK


def generate_eval_dataset(n: int = 1000, seed: int = 42) -> list[Ticket]:
    """ĐÃ CHO SẴN: tập eval giả lập (70% ticket dễ, 30% khó)."""
    rng = random.Random(seed)
    tickets = []
    for i in range(n):
        easy = rng.random() < 0.70
        in_tok, out_tok = rng.randint(1500, 3000), rng.randint(200, 500)
        if easy:
            conf, small_ok, large_ok = round(rng.uniform(0.75, 0.99), 2), rng.random() < 0.96, rng.random() < 0.99
        else:
            conf, small_ok, large_ok = round(rng.uniform(0.30, 0.80), 2), rng.random() < 0.45, rng.random() < 0.95
        tickets.append(Ticket(i, in_tok, out_tok, conf, small_ok, large_ok))
    return tickets


def evaluate_cascade(tickets: list[Ticket], threshold: float, human_cost_usd: float = 0.0) -> dict:
    """Chạy cascade với một ngưỡng, trả về dict:

        {"threshold", "resolution_rate", "escalation_rate", "total_cost", "cost_per_resolved"}

    - Luôn trả cost Haiku. confidence >= threshold: dùng câu trả lời của Haiku.
    - Ngược lại: escalate, trả thêm cost Sonnet, dùng câu trả lời của Sonnet.
    - Ticket không được giải quyết đúng: cộng human_cost_usd vào total_cost.
    - cost_per_resolved = total_cost / số ticket resolved (0 resolved -> inf).
    """
    total_cost, resolved, escalated = 0.0, 0, 0
    for t in tickets:
        total_cost += call_cost(SMALL, t.in_tokens, t.out_tokens)
        if t.small_confidence >= threshold:
            correct = t.small_correct
        else:
            escalated += 1
            total_cost += call_cost(LARGE, t.in_tokens, t.out_tokens)
            correct = t.large_correct
        if correct:
            resolved += 1
        else:
            total_cost += human_cost_usd
    n = len(tickets)
    return {
        "threshold": threshold,
        "resolution_rate": resolved / n if n else 0.0,
        "escalation_rate": escalated / n if n else 0.0,
        "total_cost": total_cost,
        "cost_per_resolved": total_cost / resolved if resolved else float("inf"),
    }


def large_only(tickets: list[Ticket], human_cost_usd: float = 0.0) -> dict:
    """Baseline: gọi thẳng Sonnet cho mọi ticket (không cascade).

    Trả về dict cùng key như evaluate_cascade, với threshold=None, escalation_rate=1.0.
    """
    total_cost, resolved = 0.0, 0
    for t in tickets:
        total_cost += call_cost(LARGE, t.in_tokens, t.out_tokens)
        if t.large_correct:
            resolved += 1
        else:
            total_cost += human_cost_usd
    n = len(tickets)
    return {
        "threshold": None,
        "resolution_rate": resolved / n if n else 0.0,
        "escalation_rate": 1.0,
        "total_cost": total_cost,
        "cost_per_resolved": total_cost / resolved if resolved else float("inf"),
    }


def sweep(tickets: list[Ticket], thresholds: list[float], human_cost_usd: float = 0.0) -> list[dict]:
    """Gọi evaluate_cascade cho từng ngưỡng, giữ nguyên thứ tự."""
    return [evaluate_cascade(tickets, th, human_cost_usd) for th in thresholds]


def pareto_frontier(results: list[dict]) -> list[dict]:
    """Giữ các điểm KHÔNG bị dominate.

    a dominate b khi a có cost_per_resolved <= b VÀ resolution_rate >= b,
    và tốt hơn hẳn ở ít nhất một tiêu chí.
    Trả về danh sách sắp xếp theo cost_per_resolved tăng dần.
    """
    def dominates(a, b):
        no_worse = a["cost_per_resolved"] <= b["cost_per_resolved"] and a["resolution_rate"] >= b["resolution_rate"]
        better = a["cost_per_resolved"] < b["cost_per_resolved"] or a["resolution_rate"] > b["resolution_rate"]
        return no_worse and better

    frontier = [r for r in results if not any(dominates(o, r) for o in results if o is not r)]
    return sorted(frontier, key=lambda r: (r["cost_per_resolved"], -r["resolution_rate"]))


def choose_threshold(results: list[dict], min_resolution: float) -> dict | None:
    """Chọn kết quả có cost_per_resolved thấp nhất trong các kết quả có
    resolution_rate >= min_resolution (eval gate). Hoà thì lấy resolution cao hơn.
    Không có kết quả nào qua gate -> None.
    """
    passing = [r for r in results if r["resolution_rate"] >= min_resolution]
    if not passing:
        return None
    return min(passing, key=lambda r: (r["cost_per_resolved"], -r["resolution_rate"]))


def write_csv(results: list[dict], path: str) -> None:
    """ĐÃ CHO SẴN: xuất kết quả để vẽ biểu đồ Pareto (cost_per_resolved vs resolution_rate)."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        writer.writeheader()
        writer.writerows(results)


if __name__ == "__main__":
    GATE = 0.90
    data = generate_eval_dataset()
    base = large_only(data)
    print(f"Baseline 100% Sonnet: resolution {base['resolution_rate']:.1%}, "
          f"${base['cost_per_resolved']:.5f}/resolved")
    results = sweep(data, [round(0.1 * i, 1) for i in range(11)])
    frontier_ids = {r["threshold"] for r in pareto_frontier(results)}
    print(f"\n{'th':>4} | {'escalate':>8} | {'resolution':>10} | {'$/resolved':>10} | gate | pareto")
    for r in results:
        gate = "PASS" if r["resolution_rate"] >= GATE else "FAIL"
        star = "*" if r["threshold"] in frontier_ids else ""
        print(f"{r['threshold']:>4.1f} | {r['escalation_rate']:>8.1%} | {r['resolution_rate']:>10.1%} | "
              f"${r['cost_per_resolved']:>9.5f} | {gate} | {star}")
    best = choose_threshold(results, GATE)
    print(f"\nNgưỡng chọn: {best['threshold']} (resolution {best['resolution_rate']:.1%}, "
          f"${best['cost_per_resolved']:.5f}/resolved)")
    write_csv(results, "pareto.csv")
