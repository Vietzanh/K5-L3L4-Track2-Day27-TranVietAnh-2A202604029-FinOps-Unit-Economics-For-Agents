"""Bài 2 · Visibility & attribution: tag, bảng dạng FOCUS và showback report.

Đọc log gateway dạng LiteLLM_SpendLogs (data/spend_logs.json), kiểm tag bắt buộc,
map sang bảng dạng FOCUS (rút gọn) rồi sinh showback report Markdown.

    python ex02_attribution/attribution.py
    pytest ex02_attribution
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # để import common/

import json
from collections import defaultdict  # noqa: F401  (dùng khi bạn điền TODO)

from common.paths import data_path

REQUIRED_TAGS = ("user_id", "feature", "model")
UNTAGGED = "(untagged)"


def load_spend_logs(path=None) -> list[dict]:
    """ĐÃ CHO SẴN."""
    path = path or data_path("ex02_attribution", "spend_logs.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def parse_tags(request_tags: list[str] | None) -> dict[str, str]:
    """["feature:summary", "env:prod"] -> {"feature": "summary", "env": "prod"}.

    - request_tags có thể là None.
    - Bỏ qua tag không có dấu ":" hoặc có key/value rỗng.
    - Chỉ tách ở dấu ":" ĐẦU TIÊN ("note:a:b" -> {"note": "a:b"}).
    """
    tags: dict[str, str] = {}
    for raw in request_tags or []:
        if not isinstance(raw, str) or ":" not in raw:
            continue
        key, value = raw.split(":", 1)
        key, value = key.strip(), value.strip()
        if key and value:
            tags[key] = value
    return tags


def missing_required_tags(log: dict) -> list[str]:
    """Trả về các tag bắt buộc bị thiếu, theo thứ tự REQUIRED_TAGS.

    - user_id lấy từ log["user"]
    - feature lấy từ request_tags
    - model lấy từ log["model"]
    Giá trị None hoặc chuỗi rỗng coi như thiếu.
    """
    tags = parse_tags(log.get("request_tags"))
    values = {"user_id": log.get("user"), "feature": tags.get("feature"), "model": log.get("model")}
    return [name for name in REQUIRED_TAGS if not values[name]]


def to_focus_row(log: dict) -> dict:
    """Map một log sang một dòng dạng FOCUS (rút gọn) với đúng các key:

        ChargePeriodStart  <- startTime
        ProviderName       <- "Anthropic"
        ServiceName        <- model
        ConsumedQuantity   <- prompt_tokens + completion_tokens
        ConsumedUnit       <- "Tokens"
        BilledCost         <- spend (float)
        Tags               <- {"user_id", "feature", "tenant", "env"}

    tenant: tag "tenant", nếu không có thì dùng team_id (có thể None).
    env: tag "env", nếu không có thì "unknown".
    """
    tags = parse_tags(log.get("request_tags"))
    return {
        "ChargePeriodStart": log["startTime"],
        "ProviderName": "Anthropic",
        "ServiceName": log["model"],
        "ConsumedQuantity": (log.get("prompt_tokens") or 0) + (log.get("completion_tokens") or 0),
        "ConsumedUnit": "Tokens",
        "BilledCost": float(log.get("spend") or 0.0),
        "Tags": {
            "user_id": log.get("user"),
            "feature": tags.get("feature"),
            "tenant": tags.get("tenant", log.get("team_id")),
            "env": tags.get("env", "unknown"),
        },
    }


def showback_markdown(rows: list[dict], by: str = "tenant", only_prod: bool = True) -> str:
    """Bảng Markdown cộng BilledCost theo Tags[by], sắp xếp cost giảm dần.

    - only_prod=True: chỉ giữ dòng có Tags["env"] == "prod".
    - Giá trị tag None/rỗng gom vào nhóm UNTAGGED.
    - Định dạng CHÍNH XÁC:
        | {by} | Cost (USD) | Share |
        |---|---:|---:|
        | acme | $0.1320 | 40.8% |
        ...
        | **Tổng** | **$0.3237** | **100%** |
      (cost 4 chữ số thập phân, share 1 chữ số thập phân)
    """
    totals: dict[str, float] = defaultdict(float)
    for row in rows:
        if only_prod and row["Tags"].get("env") != "prod":
            continue
        key = row["Tags"].get(by) or UNTAGGED
        totals[key] += row["BilledCost"]
    grand = sum(totals.values())
    lines = [f"| {by} | Cost (USD) | Share |", "|---|---:|---:|"]
    for key, cost in sorted(totals.items(), key=lambda kv: -kv[1]):
        share = cost / grand if grand else 0.0
        lines.append(f"| {key} | ${cost:.4f} | {share:.1%} |")
    lines.append(f"| **Tổng** | **${grand:.4f}** | **100%** |")
    return "\n".join(lines)


def untagged_share(logs: list[dict], only_prod: bool = True) -> float:
    """Tỉ lệ spend (0..1) của các log thiếu ít nhất một tag bắt buộc.

    only_prod=True: chỉ xét log có tag env:prod. Không có spend -> 0.0.
    """
    total = untagged = 0.0
    for log in logs:
        if only_prod and parse_tags(log.get("request_tags")).get("env") != "prod":
            continue
        spend = float(log.get("spend") or 0.0)
        total += spend
        if missing_required_tags(log):
            untagged += spend
    return untagged / total if total else 0.0


if __name__ == "__main__":
    logs = load_spend_logs()
    for lg in logs:
        missing = missing_required_tags(lg)
        if missing:
            print(f"[THIẾU TAG] {lg['request_id']}: {', '.join(missing)}")
    rows = [to_focus_row(lg) for lg in logs]
    print("\n## Showback theo tenant (chỉ prod)\n")
    print(showback_markdown(rows, by="tenant"))
    print("\n## Showback theo feature (chỉ prod)\n")
    print(showback_markdown(rows, by="feature"))
    print(f"\nTỉ lệ spend prod thiếu tag bắt buộc: {untagged_share(logs):.1%}")
