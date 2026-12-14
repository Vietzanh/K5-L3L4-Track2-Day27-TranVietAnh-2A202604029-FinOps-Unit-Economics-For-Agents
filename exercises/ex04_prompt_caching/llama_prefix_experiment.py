"""Bài 4 · câu 4 (tuỳ chọn): thí nghiệm thứ tự prefix trên llama.cpp thật.

Mỗi layout chạy trên một llama-server mới khởi động (cache sạch), gửi cùng chuỗi 10 order như
simulate_hits(): A1, B2, C3, A1, B2, D4, E5, F6, G7, H8. Với mỗi request đo:
  - cache_n : số token prompt được TÁI DÙNG từ KV cache (llama-server trả trong "timings")
  - prompt_n: số token phải prefill lại
  - TTFT    : thời gian từ lúc gửi đến khi nhận token đầu tiên (đo phía client, streaming)
Một request là HIT khi phần prefix trước breakpoint được tái dùng (cache_n >= 95% prefix tokens).

    python ex04_prompt_caching/llama_prefix_experiment.py --llama-dir D:/llama.cpp \
        --model D:/llama.cpp/models/qwen2.5-0.5b-instruct-q4_k_m.gguf
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import subprocess
import time
import urllib.request
from pathlib import Path

ORDERS = ["A1", "B2", "C3", "A1", "B2", "D4", "E5", "F6", "G7", "H8"]
TARGET = {"system": 3_000, "policy": 4_000, "tools": 1_000, "question": 180}


def post(port: int, path: str, payload: dict) -> dict:
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.loads(r.read())


def n_tokens(port: int, text: str) -> int:
    return len(post(port, "/tokenize", {"content": text})["tokens"])


def make_segment(port: int, name: str, line_fmt: str, target: int) -> str:
    """Lặp các dòng (có đánh số để không trùng lặp) cho tới khi đạt ~target token."""
    per_line = n_tokens(port, line_fmt.format(i=1))
    lines = [line_fmt.format(i=i) for i in range(1, max(1, target // per_line) + 1)]
    text = "".join(lines)
    while n_tokens(port, text) < target:
        lines.append(line_fmt.format(i=len(lines) + 1))
        text = "".join(lines)
    return f"### {name.upper()}\n{text}"


def build_segments(port: int) -> dict:
    return {
        "system": make_segment(port, "system", "Quy tắc {i}: Bạn là agent CSKH của shop, trả lời lịch sự, "
                               "ngắn gọn, không bịa thông tin, luôn xác minh mã đơn trước khi hành động.\n",
                               TARGET["system"]),
        "policy": make_segment(port, "policy", "Điều {i}: Hàng lỗi được đổi mới trong 7 ngày; phí vận chuyển "
                               "nội thành 20.000đ, ngoại thành 35.000đ; hoàn tiền trong 3-5 ngày làm việc.\n",
                               TARGET["policy"]),
        "tools": make_segment(port, "tools", "Tool {i}: lookup_order(order_id) trả trạng thái đơn; "
                              "refund(order_id, amount) tạo yêu cầu hoàn tiền.\n", TARGET["tools"]),
        "question": make_segment(port, "question", "Khách hỏi (ý {i}): đơn của tôi đang ở đâu, bao giờ giao, "
                                 "có được đổi địa chỉ không?\n", TARGET["question"]),
    }


def build_prompt(seg: dict, order_id: str, stable_first: bool) -> tuple[str, str]:
    """Trả về (prompt, prefix trước breakpoint) giống build_prompt() của caching.py."""
    order = f"### ORDER\nThông tin đơn hàng: mã đơn {order_id}, khách hàng thân thiết.\n"
    if stable_first:
        parts, bp = [seg["system"], seg["policy"], seg["tools"], order, seg["question"]], 3
    else:
        parts, bp = [order, seg["system"], seg["policy"], seg["tools"], seg["question"]], 4
    return "".join(parts) + "\n### ANSWER\n", "".join(parts[:bp])


def stream_completion(port: int, prompt: str, n_predict: int = 8) -> tuple[float, dict]:
    """Gửi request streaming, trả về (TTFT giây, timings)."""
    body = json.dumps({"prompt": prompt, "n_predict": n_predict, "temperature": 0,
                       "stream": True, "cache_prompt": True}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}/completion", data=body,
                                 headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    ttft, timings = None, {}
    with urllib.request.urlopen(req, timeout=600) as r:
        for raw in r:
            line = raw.decode("utf-8").strip()
            if not line.startswith("data:"):
                continue
            chunk = json.loads(line[5:])
            if ttft is None and chunk.get("content"):
                ttft = time.perf_counter() - t0
            if chunk.get("stop"):
                timings = chunk.get("timings", {})
    return (ttft if ttft is not None else time.perf_counter() - t0), timings


def start_server(llama_dir: Path, model: Path, port: int, log: Path) -> subprocess.Popen:
    exe = llama_dir / "bin" / "llama-server.exe"
    if not exe.exists():
        exe = llama_dir / "bin" / "llama-server"
    proc = subprocess.Popen([str(exe), "-m", str(model), "-c", "16384", "-np", "1", "--port", str(port)],
                            stdout=log.open("w"), stderr=subprocess.STDOUT)
    for _ in range(120):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as r:
                if r.status == 200:
                    return proc
        except Exception:
            time.sleep(1)
    proc.kill()
    raise RuntimeError("llama-server không khởi động được, xem log: " + str(log))


def run_layout(args, stable_first: bool) -> list[dict]:
    name = "prefix ổn định trước" if stable_first else "order ID lên đầu"
    proc = start_server(args.llama_dir, args.model, args.port, args.llama_dir / f"server_{int(stable_first)}.log")
    try:
        seg = build_segments(args.port)
        rows = []
        for i, oid in enumerate(ORDERS, 1):
            prompt, prefix = build_prompt(seg, oid, stable_first)
            prefix_tok, prompt_tok = n_tokens(args.port, prefix), n_tokens(args.port, prompt)
            ttft, tm = stream_completion(args.port, prompt)
            hit = tm.get("cache_n", 0) >= 0.95 * prefix_tok
            rows.append({"layout": name, "req": i, "order_id": oid, "prompt_tokens": prompt_tok,
                         "prefix_tokens": prefix_tok, "cache_n": tm.get("cache_n", 0),
                         "prompt_n": tm.get("prompt_n", 0), "ttft_ms": round(ttft * 1000, 1),
                         "hit": hit})
            print(f"{name:<21} #{i:>2} {oid}  cache_n={rows[-1]['cache_n']:>5}  prefill={rows[-1]['prompt_n']:>5}"
                  f"  TTFT={rows[-1]['ttft_ms']:>8.1f} ms  {'HIT' if hit else 'miss'}")
        return rows
    finally:
        proc.terminate()
        proc.wait(timeout=30)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--llama-dir", type=Path, default=Path("D:/llama.cpp"))
    ap.add_argument("--model", type=Path, default=Path("D:/llama.cpp/models/qwen2.5-0.5b-instruct-q4_k_m.gguf"))
    ap.add_argument("--port", type=int, default=8091)
    ap.add_argument("--out", type=Path, default=Path("llama_prefix_results.csv"))
    args = ap.parse_args()

    rows = run_layout(args, stable_first=True) + run_layout(args, stable_first=False)
    with args.out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    print(f"\n{'layout':<21} | hit/miss | cache reuse | TTFT median | TTFT hit | TTFT miss")
    for name in ("prefix ổn định trước", "order ID lên đầu"):
        rs = [r for r in rows if r["layout"] == name]
        hits = [r for r in rs if r["hit"]]
        miss = [r for r in rs if not r["hit"]]
        reuse = sum(r["cache_n"] for r in rs) / sum(r["prompt_tokens"] for r in rs)
        med = lambda xs: f"{statistics.median(x['ttft_ms'] for x in xs):.0f} ms" if xs else "-"
        print(f"{name:<21} | {len(hits):>2} / {len(miss):<3} | {reuse:>10.1%} | {med(rs):>11} | "
              f"{med(hits):>8} | {med(miss):>9}")
    print(f"\nĐã ghi {args.out}")


if __name__ == "__main__":
    main()
