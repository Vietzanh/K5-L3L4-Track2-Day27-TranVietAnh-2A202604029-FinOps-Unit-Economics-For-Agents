"""Bài 1 · Unit economics: cost per request và cost per resolved ticket.

Điền các chỗ TODO, rồi chạy:
    python ex01_unit_economics/cost_calculator.py
    pytest ex01_unit_economics
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # để import common/

from dataclasses import dataclass, field

from common.pricing import (  # noqa: F401  (dùng khi bạn điền TODO)
    BATCH_DISCOUNT,
    CACHE_READ_MULT,
    CACHE_WRITE_MULT,
    LONG_CONTEXT,
    MTOK,
    PRICES,
)


@dataclass
class Usage:
    """Token của một lần gọi model."""

    uncached_input: int = 0
    cache_write: int = 0
    cache_read: int = 0
    output: int = 0
    reasoning: int = 0

    @property
    def prompt_tokens(self) -> int:
        return self.uncached_input + self.cache_write + self.cache_read


@dataclass
class Ticket:
    """Một ticket = một agent loop gồm nhiều call (kể cả retry)."""

    ticket_id: str
    calls: list[tuple[str, Usage]] = field(default_factory=list)
    tool_cost_usd: float = 0.0
    human_escalation_cost_usd: float = 0.0
    resolved_by_agent: bool = False


def rates_for(model: str, prompt_tokens: int) -> tuple[float, float]:
    """Trả về (giá input, giá output) per MTok cho một request.

    - Model không có trong PRICES -> raise ValueError.
    - Nếu model có trong LONG_CONTEXT và prompt_tokens VƯỢT threshold (>, không phải >=)
      thì dùng giá long-context cho cả input và output.
    """
    if model not in PRICES:
        raise ValueError(f"Unknown model: {model}")
    lc = LONG_CONTEXT.get(model)
    if lc is not None and prompt_tokens > lc["threshold"]:
        return lc["input"], lc["output"]
    p = PRICES[model]
    return p["input"], p["output"]


def request_cost(model: str, usage: Usage, ttl: str = "5m", batch: bool = False) -> float:
    """Cost (USD) của một request:

        uncached_input × giá input
      + cache_write    × giá input × CACHE_WRITE_MULT[ttl]
      + cache_read     × giá input × CACHE_READ_MULT[model]
      + (output + reasoning) × giá output

    Tất cả chia MTOK. Nếu batch=True thì nhân BATCH_DISCOUNT.
    Gợi ý: lấy giá bằng rates_for(model, usage.prompt_tokens).
    """
    in_price, out_price = rates_for(model, usage.prompt_tokens)
    if ttl not in CACHE_WRITE_MULT:
        raise ValueError(f"Unknown TTL: {ttl}")
    cost = (
        usage.uncached_input * in_price
        + usage.cache_write * in_price * CACHE_WRITE_MULT[ttl]
        + usage.cache_read * in_price * CACHE_READ_MULT[model]
        + (usage.output + usage.reasoning) * out_price
    ) / MTOK
    return cost * BATCH_DISCOUNT if batch else cost


def ticket_cost(ticket: Ticket) -> float:
    """Tổng cost của một ticket = mọi model call + tool cost + human escalation cost."""
    model_cost = sum(request_cost(model, usage) for model, usage in ticket.calls)
    return model_cost + ticket.tool_cost_usd + ticket.human_escalation_cost_usd


def cost_per_resolved_ticket(tickets: list[Ticket]) -> float:
    """Tổng cost của TẤT CẢ ticket chia cho số ticket agent giải quyết được.

    Không có ticket nào resolved -> trả về float("inf").
    """
    resolved = sum(1 for t in tickets if t.resolved_by_agent)
    if resolved == 0:
        return float("inf")
    return sum(ticket_cost(t) for t in tickets) / resolved


# ----------------------------------------------------------------------------
# ĐÃ CHO SẴN: dựng kịch bản để so sánh hai cấu hình agent.
# ----------------------------------------------------------------------------
def build_scenario(
    model: str,
    calls_per_ticket: int,
    resolved_count: int,
    n: int = 100,
    in_tokens: int = 3_000,
    out_tokens: int = 400,
    tool_cost_usd: float = 0.002,
    human_cost_usd: float = 1.50,
) -> list[Ticket]:
    """Tạo n ticket; resolved_count ticket đầu được agent giải quyết, phần còn lại
    phải escalate sang người (human_cost_usd là chi phí GIẢ ĐỊNH cho mỗi lần escalate)."""
    tickets = []
    for i in range(n):
        resolved = i < resolved_count
        tickets.append(
            Ticket(
                ticket_id=f"{model}-{i}",
                calls=[(model, Usage(uncached_input=in_tokens, output=out_tokens))] * calls_per_ticket,
                tool_cost_usd=tool_cost_usd,
                human_escalation_cost_usd=0.0 if resolved else human_cost_usd,
                resolved_by_agent=resolved,
            )
        )
    return tickets


if __name__ == "__main__":
    rag = Usage(uncached_input=8_200, output=500)
    print(f"Request RAG (Sonnet 5.5, không cache): ${request_cost('claude-sonnet-5-5', rag):.4f}")

    a = build_scenario("claude-sonnet-5-5", calls_per_ticket=3, resolved_count=92)
    b = build_scenario("claude-haiku-5-5", calls_per_ticket=4, resolved_count=70)
    call = Usage(uncached_input=3_000, output=400)
    print(f"A · Sonnet: ${request_cost('claude-sonnet-5-5', call):.4f}/call, "
          f"${cost_per_resolved_ticket(a):.4f}/resolved ticket")
    print(f"B · Haiku : ${request_cost('claude-haiku-5-5', call):.4f}/call, "
          f"${cost_per_resolved_ticket(b):.4f}/resolved ticket")
