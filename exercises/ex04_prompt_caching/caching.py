"""Bài 4 · Prompt caching: cost kỳ vọng, điểm hoà vốn và thứ tự prefix.

    python ex04_prompt_caching/caching.py
    pytest ex04_prompt_caching
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # để import common/

from common.pricing import CACHE_READ_MULT, CACHE_WRITE_MULT, MTOK, PRICES  # noqa: F401

SEGMENT_TOKENS = {"system": 3_000, "policy": 4_000, "tools": 1_000, "order": 20, "question": 180}


def expected_request_cost(model, prefix_tokens, suffix_tokens, output_tokens, hit_rate=None, ttl="5m"):
    """Cost kỳ vọng (USD) của một request có prefix cacheable.

    - hit_rate=None: không dùng cache, mọi input tính giá input thường.
    - Có hit_rate: tỉ lệ hit đọc prefix với CACHE_READ_MULT[model],
      tỉ lệ miss (1 - hit_rate) GHI prefix với CACHE_WRITE_MULT[ttl].
    - suffix luôn tính giá input thường; output tính giá output.
    """
    in_price, out_price = PRICES[model]["input"], PRICES[model]["output"]
    if hit_rate is None:
        prefix_cost = prefix_tokens * in_price
    else:
        mult = hit_rate * CACHE_READ_MULT[model] + (1 - hit_rate) * CACHE_WRITE_MULT[ttl]
        prefix_cost = prefix_tokens * in_price * mult
    return (prefix_cost + suffix_tokens * in_price + output_tokens * out_price) / MTOK


def monthly_cost(cost_per_request, requests_per_day, days=30):
    """Cost một tháng."""
    return cost_per_request * requests_per_day * days


def break_even_hit_rate(model, ttl="5m"):
    """Hit rate h mà tại đó cache hoà vốn với không cache, chỉ xét phần prefix:

        h × read_mult + (1 − h) × write_mult = 1

    Giải ra h theo write_mult (CACHE_WRITE_MULT[ttl]) và read_mult (CACHE_READ_MULT[model]).
    """
    write, read = CACHE_WRITE_MULT[ttl], CACHE_READ_MULT[model]
    # h*read + (1-h)*write = 1  ->  h = (write - 1) / (write - read)
    return (write - 1) / (write - read)


def build_prompt(order_id: str, stable_first: bool = True):
    """ĐÃ CHO SẴN: trả về (segments, breakpoint). segments là list (tên, nội dung, tokens);
    cache breakpoint đặt sau `breakpoint` segment đầu tiên."""
    system = ("system", "Bạn là agent CSKH...", SEGMENT_TOKENS["system"])
    policy = ("policy", "Chính sách đổi trả, vận chuyển...", SEGMENT_TOKENS["policy"])
    tools = ("tools", "Định nghĩa tool: lookup_order, refund...", SEGMENT_TOKENS["tools"])
    order = ("order", f"Mã đơn: {order_id}", SEGMENT_TOKENS["order"])
    question = ("question", "Câu hỏi của khách...", SEGMENT_TOKENS["question"])
    if stable_first:
        return [system, policy, tools, order, question], 3
    return [order, system, policy, tools, question], 4


def shared_prefix_tokens(prev_segments, curr_segments):
    """Tổng tokens của các segment GIỐNG HỆT NHAU tính từ đầu prompt; dừng ở segment khác đầu tiên."""
    total = 0
    for a, b in zip(prev_segments, curr_segments):
        if a != b:
            break
        total += a[2]
    return total


def simulate_hits(order_ids, stable_first=True):
    """Mô phỏng prefix cache (bỏ qua TTL): với mỗi order_id, dựng prompt bằng build_prompt;
    khoá cache = tuple(segments[:breakpoint]). Khoá đã có -> hit, chưa có -> miss rồi thêm vào cache.
    Trả về (hits, misses).
    """
    cache, hits, misses = set(), 0, 0
    for oid in order_ids:
        segments, bp = build_prompt(oid, stable_first=stable_first)
        key = tuple(segments[:bp])
        if key in cache:
            hits += 1
        else:
            misses += 1
            cache.add(key)
    return hits, misses


if __name__ == "__main__":
    S = "claude-sonnet-5-5"
    no_cache = expected_request_cost(S, 8_000, 200, 500)
    cached = expected_request_cost(S, 8_000, 200, 500, hit_rate=0.8)
    print(f"Không cache: ${no_cache:.5f}/req -> ${monthly_cost(no_cache, 100_000):,.0f}/tháng")
    print(f"Cache hit 80%: ${cached:.5f}/req -> ${monthly_cost(cached, 100_000):,.0f}/tháng")
    print(f"Hit rate hoà vốn (Sonnet, TTL 5m): {break_even_hit_rate(S):.1%}; TTL 1h: {break_even_hit_rate(S, '1h'):.1%}")
    orders = ["A1", "B2", "C3", "A1", "B2", "D4", "E5", "F6", "G7", "H8"]
    for layout in (True, False):
        h, mi = simulate_hits(orders, stable_first=layout)
        name = "prefix ổn định trước" if layout else "order ID lên đầu"
        print(f"{name:<22}: {h} hit / {mi} miss")
