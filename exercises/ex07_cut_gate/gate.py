"""Bài 7 · Cut-validation gate: script pass/fail cho mỗi lần cắt cost.

    python ex07_cut_gate/gate.py ex07_cut_gate/data/baseline.json ex07_cut_gate/data/cut_cascade_th06.json
    pytest ex07_cut_gate

Exit code 0 = PASS, 1 = FAIL, để gắn vào CI trước khi ship một lần cắt cost.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # để import common/

import argparse
import json
import math  # noqa: F401  (dùng khi bạn điền TODO)
import sys

from common.paths import data_path

REASONS = {
    "eval_below_min": "eval score dưới ngưỡng tối thiểu",
    "eval_regression": "eval score giảm quá mức cho phép so với baseline",
    "latency_p95": "p95 latency vượt SLO",
    "ttft_p95": "p95 time-to-first-token vượt SLO",
    "no_savings": "cost per resolved ticket không giảm",
}


def load_json(path):
    """ĐÃ CHO SẴN."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def percentile(values, p):
    """Percentile theo nearest-rank: sắp xếp tăng dần, k = ceil(p/100 × n), trả về phần tử thứ k (đếm từ 1).

    values rỗng hoặc p ngoài khoảng (0, 100] -> raise ValueError.
    """
    if not values or not (0 < p <= 100):
        raise ValueError("values must be non-empty and 0 < p <= 100")
    ordered = sorted(values)
    k = math.ceil(p / 100 * len(ordered))
    return ordered[max(k, 1) - 1]


def validate_cut(baseline, candidate, slo):
    """Trả về (passed, reasons). reasons là list mã lỗi, theo ĐÚNG thứ tự kiểm tra:

      1. "eval_below_min"  : candidate.eval_score < slo.min_eval_score
      2. "eval_regression" : baseline.eval_score − candidate.eval_score > slo.max_eval_drop
      3. "latency_p95"     : percentile(candidate.latency_ms, 95) > slo.p95_latency_ms
      4. "ttft_p95"        : percentile(candidate.ttft_ms, 95) > slo.p95_ttft_ms
      5. "no_savings"      : candidate.cost_per_resolved >= baseline.cost_per_resolved

    passed = True khi reasons rỗng.
    """
    reasons = []
    if candidate["eval_score"] < slo["min_eval_score"]:
        reasons.append("eval_below_min")
    if baseline["eval_score"] - candidate["eval_score"] > slo["max_eval_drop"]:
        reasons.append("eval_regression")
    if percentile(candidate["latency_ms"], 95) > slo["p95_latency_ms"]:
        reasons.append("latency_p95")
    if percentile(candidate["ttft_ms"], 95) > slo["p95_ttft_ms"]:
        reasons.append("ttft_p95")
    if candidate["cost_per_resolved"] >= baseline["cost_per_resolved"]:
        reasons.append("no_savings")
    return (not reasons, reasons)


def main(argv=None) -> int:
    """ĐÃ CHO SẴN: CLI in báo cáo và trả exit code."""
    parser = argparse.ArgumentParser(description="Gate pass/fail cho một lần cắt cost.")
    parser.add_argument("baseline")
    parser.add_argument("candidate")
    parser.add_argument("--slo", default=str(data_path("ex07_cut_gate", "slo.json")))
    args = parser.parse_args(argv)

    baseline, candidate, slo = load_json(args.baseline), load_json(args.candidate), load_json(args.slo)
    passed, reasons = validate_cut(baseline, candidate, slo)
    saving = 1 - candidate["cost_per_resolved"] / baseline["cost_per_resolved"]
    print(f"Ứng viên: {candidate['name']}")
    print(f"  eval {candidate['eval_score']:.3f} (baseline {baseline['eval_score']:.3f}) | "
          f"p95 latency {percentile(candidate['latency_ms'], 95)} ms | "
          f"p95 TTFT {percentile(candidate['ttft_ms'], 95)} ms | cost thay đổi {-saving:+.0%}")
    if passed:
        print("  => PASS")
        return 0
    for code in reasons:
        print(f"  - FAIL [{code}] {REASONS[code]}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
