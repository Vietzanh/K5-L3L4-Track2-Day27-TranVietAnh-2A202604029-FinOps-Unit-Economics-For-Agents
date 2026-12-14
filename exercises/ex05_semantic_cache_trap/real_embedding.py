"""Bài 5 · câu 4 (tuỳ chọn): đo semantic-cache trap với embedding thật (Gemini).

API key đọc từ biến môi trường GEMINI_API_KEY, hoặc từ file `.env` ở thư mục gốc repo:

    GEMINI_API_KEY=your-key-here

(`.env` đã nằm trong .gitignore, không bị commit.)

    python ex05_semantic_cache_trap/real_embedding.py
"""

from __future__ import annotations

import csv
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE.parent))

import numpy as np  # noqa: E402

from _loader import load_impl  # noqa: E402

trap = load_impl("ex05_semantic_cache_trap", "trap")
THRESHOLDS = (0.80, 0.85, 0.90, 0.95)


def load_api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    env_file = REPO_ROOT / ".env"
    if not key and env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "GEMINI_API_KEY":
                key = value.strip().strip('"').strip("'")
    if not key:
        sys.exit(f"Chưa có GEMINI_API_KEY. Dán key vào {env_file} (dòng GEMINI_API_KEY=...) rồi chạy lại.")
    return key


def make_embed_fn(model: str = "gemini-embedding-001"):
    from google import genai

    client = genai.Client(api_key=load_api_key())
    memo: dict[str, np.ndarray] = {}

    def get_embedding(text: str) -> np.ndarray:
        if text not in memo:
            resp = client.models.embed_content(model=model, contents=text)
            memo[text] = np.array(resp.embeddings[0].values)
        return memo[text]

    return get_embedding


def report(label: str, scored: list[dict]) -> None:
    near = [s["similarity"] for s in scored if not s["same_answer"]]
    para = [s["similarity"] for s in scored if s["same_answer"]]
    print(f"\n== {label}")
    print(f"near-miss  : min {min(near):.3f}  mean {np.mean(near):.3f}  max {max(near):.3f}")
    print(f"paraphrase : min {min(para):.3f}  mean {np.mean(para):.3f}  max {max(para):.3f}")
    print(f"{'ngưỡng':>6} | {'hits':>4} | {'true':>4} | {'false':>5} | {'false-hit rate':>14} | với entity guard")
    for th in THRESHOLDS:
        r = trap.evaluate_threshold(scored, th)
        g = trap.evaluate_threshold(scored, th, guard=trap.entity_guard)
        print(f"{th:>6.2f} | {r['hits']:>4} | {r['true_hits']:>4} | {r['false_hits']:>5} | "
              f"{r['false_hit_rate']:>14.0%} | {g['hits']} hits ({g['true_hits']} true), {g['false_hits']} false")


def main() -> None:
    pairs = trap.load_pairs()
    trigram = trap.score_pairs(pairs)
    real = trap.score_pairs(pairs, embed_fn=make_embed_fn())

    report("Embedding offline (character trigram)", trigram)
    report("Embedding thật (gemini-embedding-001)", real)

    out = HERE.parent / "real_embedding_results.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["same_answer", "sim_trigram", "sim_gemini", "cached", "incoming"])
        for t, r in zip(trigram, real):
            w.writerow([t["same_answer"], f"{t['similarity']:.4f}", f"{r['similarity']:.4f}", t["cached"], t["incoming"]])
    print(f"\nĐã ghi {out}")


if __name__ == "__main__":
    main()
