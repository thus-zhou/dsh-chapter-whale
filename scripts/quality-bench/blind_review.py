"""Unified blind review for A/B chapter pairs (0.8.6 quality bench).

Both versions' finals are judged by one fixed prompt (blind_review_prompt.md)
at one fixed thinking level, in random 甲/乙 order, so a stricter reviewer in
one version cannot skew the comparison.

Usage:
  python blind_review.py --pairs pairs.json --out review.json [--effort low]
pairs.json: [{"id": "city-1", "outline": "...", "a": "path/to/base.md", "b": "path/to/new.md"}, ...]
Env: BENCH_BASE_URL (default https://api.deepseek.com/v1), BENCH_MODEL (default deepseek-flash),
     BENCH_KEY_FILE (file holding the API key; the key is never printed or written).
"""
import argparse
import json
import os
import random
import re
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent


def call(prompt, effort):
    base = os.environ.get("BENCH_BASE_URL", "https://api.deepseek.com/v1").rstrip("/")
    key = Path(os.environ["BENCH_KEY_FILE"]).read_text(encoding="utf-8").strip()
    body = {"model": os.environ.get("BENCH_MODEL", "deepseek-flash"), "temperature": 0.2,
            "max_tokens": 16000, "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": prompt}]}
    if effort == "off":
        body["thinking"] = {"type": "disabled"}
    else:
        body.update(thinking={"type": "enabled"}, reasoning_effort=effort)
    request = urllib.request.Request(base + "/chat/completions", data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(request, timeout=600) as response:
        data = json.loads(response.read())
    return data["choices"][0]["message"].get("content") or "", data.get("usage") or {}


def body(path):
    return re.sub(r"(?m)^#.*\n", "", Path(path).read_text(encoding="utf-8-sig")).strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pairs", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--effort", default="low", choices=["off", "low", "high"])
    parser.add_argument("--seed", type=int, default=86)
    args = parser.parse_args()
    template = (HERE / "blind_review_prompt.md").read_text(encoding="utf-8")
    rng = random.Random(args.seed)
    results = []
    for pair in json.loads(Path(args.pairs).read_text(encoding="utf-8")):
        flip = rng.random() < 0.5
        first, second = (pair["b"], pair["a"]) if flip else (pair["a"], pair["b"])
        prompt = (template + "\n\n【细纲】\n" + pair.get("outline", "") + "\n\n【甲】\n" + body(first)
                  + "\n\n【乙】\n" + body(second))
        text, usage = call(prompt, args.effort)
        try:
            verdict = json.loads(text[text.find("{"):text.rfind("}") + 1])
        except ValueError:
            verdict = {"parse_error": text[:400]}
        label = {"甲": "b" if flip else "a", "乙": "a" if flip else "b"}
        mapped = {label[k]: verdict.get(k) for k in ("甲", "乙") if isinstance(verdict, dict)}
        winner = verdict.get("more_human") if isinstance(verdict, dict) else None
        results.append({"id": pair["id"], "a": mapped.get("a"), "b": mapped.get("b"),
                        "more_human": label.get(winner, "tie" if winner == "持平" else None),
                        "reason": verdict.get("reason") if isinstance(verdict, dict) else None,
                        "usage": usage})
    Path(args.out).write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    wins = {k: sum(r["more_human"] == k for r in results) for k in ("a", "b", "tie")}
    print(json.dumps({"pairs": len(results), "more_human": wins}, ensure_ascii=False))


if __name__ == "__main__":
    main()
