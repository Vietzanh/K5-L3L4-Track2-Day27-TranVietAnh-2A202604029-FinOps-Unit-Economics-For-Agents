"""Bài 5 · Semantic-cache trap: đo false-hit rate trên tập near-miss.

Tập data/near_miss.jsonl gồm các cặp (câu đã cache, câu mới) có nhãn same_answer:
- near-miss: chỉ khác mã đơn, số điện thoại, mã giảm giá -> đáp án KHÁC
- paraphrase: diễn đạt khác nhưng cùng đáp án

    python ex05_semantic_cache_trap/trap.py
    pytest ex05_semantic_cache_trap
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # để import common/

import hashlib
import json
import re

import numpy as np

from common.paths import data_path


def embed(text: str, dim: int = 512) -> np.ndarray:
    """ĐÃ CHO SẴN: embedding offline bằng character trigram (không cần API key).

    Muốn dùng embedding thật, truyền embed_fn khác vào score_pairs (xem README).
    """
    t = " " + re.sub(r"\s+", " ", text.lower()).strip() + " "
    v = np.zeros(dim)
    for i in range(len(t) - 2):
        h = int(hashlib.md5(t[i:i + 3].encode("utf-8")).hexdigest(), 16)
        v[h % dim] += 1.0
    n = np.linalg.norm(v)
    return v / n if n else v


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    """ĐÃ CHO SẴN."""
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))


def load_pairs(path=None) -> list[dict]:
    """ĐÃ CHO SẴN."""
    path = path or data_path("ex05_semantic_cache_trap", "near_miss.jsonl")
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def score_pairs(pairs, embed_fn=embed):
    """Với mỗi cặp, trả về dict gồm mọi key cũ + "similarity" = cosine(embed(cached), embed(incoming))."""
    scored = []
    for p in pairs:
        a, b = embed_fn(p["cached"]), embed_fn(p["incoming"])
        scored.append({**p, "similarity": cosine(np.asarray(a), np.asarray(b))})
    return scored


def evaluate_threshold(scored, threshold, guard=None):
    """Mô phỏng semantic cache ở một ngưỡng.

    Một cặp là HIT khi similarity >= threshold và (guard là None hoặc guard(cached, incoming) trả True).
    Trả về dict:
        threshold, hits, true_hits (hit có same_answer=True), false_hits (hit có same_answer=False),
        hit_rate = hits / số cặp, false_hit_rate = false_hits / hits (0.0 nếu không có hit)
    """
    hits = true_hits = false_hits = 0
    for s in scored:
        if s["similarity"] < threshold:
            continue
        if guard is not None and not guard(s["cached"], s["incoming"]):
            continue
        hits += 1
        if s["same_answer"]:
            true_hits += 1
        else:
            false_hits += 1
    n = len(scored)
    return {
        "threshold": threshold,
        "hits": hits,
        "true_hits": true_hits,
        "false_hits": false_hits,
        "hit_rate": hits / n if n else 0.0,
        "false_hit_rate": false_hits / hits if hits else 0.0,
    }


def sweep(scored, thresholds, guard=None):
    """evaluate_threshold cho từng ngưỡng, giữ nguyên thứ tự."""
    return [evaluate_threshold(scored, th, guard) for th in thresholds]


def extract_entities(text: str) -> frozenset[str]:
    """Lấy các "entity" quyết định đáp án: mọi từ có chứa chữ số.

    Ví dụ: "Đơn #48213 giao chưa?" -> {"48213"}; "Mã SALE50" -> {"SALE50"}.
    Bỏ dấu "#" ở đầu và viết HOA để so sánh. Không có entity -> frozenset().
    Gợi ý regex: r"#?\\w*\\d[\\w-]*"
    """
    return frozenset(tok.lstrip("#").upper() for tok in re.findall(r"#?\w*\d[\w-]*", text))


def entity_guard(cached: str, incoming: str) -> bool:
    """Chỉ cho phép dùng cache khi hai câu có CÙNG tập entity."""
    return extract_entities(cached) == extract_entities(incoming)


if __name__ == "__main__":
    scored = score_pairs(load_pairs())
    for s in sorted(scored, key=lambda x: -x["similarity"]):
        tag = "cùng đáp án" if s["same_answer"] else "KHÁC đáp án"
        print(f"{s['similarity']:.3f}  {tag:<12} {s['cached']}  ||  {s['incoming']}")
    print(f"\n{'ngưỡng':>6} | {'hits':>4} | {'false hits':>10} | {'false-hit rate':>14} | với entity guard")
    for th in (0.80, 0.85, 0.90, 0.95):
        r = evaluate_threshold(scored, th)
        g = evaluate_threshold(scored, th, guard=entity_guard)
        print(f"{th:>6.2f} | {r['hits']:>4} | {r['false_hits']:>10} | {r['false_hit_rate']:>14.0%} | "
              f"{g['hits']} hits, {g['false_hits']} false")
