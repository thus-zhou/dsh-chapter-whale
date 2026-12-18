"""Build a human blind-read packet: pairs shown as 甲/乙 in random order, key kept separately.

Usage: python blind_read.py --pairs pairs.json --out packet.md --key key.json
The reader marks which one reads more like a human; scoring uses key.json.
"""
import argparse
import json
import random
import re
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pairs", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args()
    rng = random.Random(args.seed)
    lines, key = ["# 盲读：每组选更像人写的一篇（甲 / 乙 / 持平）", ""], {}
    for pair in json.loads(Path(args.pairs).read_text(encoding="utf-8")):
        flip = rng.random() < 0.5
        order = [("甲", pair["b"] if flip else pair["a"]), ("乙", pair["a"] if flip else pair["b"])]
        key[pair["id"]] = {"甲": "b" if flip else "a", "乙": "a" if flip else "b"}
        lines += [f"## {pair['id']}", "", "你的选择：____", ""]
        for name, path in order:
            text = re.sub(r"(?m)^#.*\n", "", Path(path).read_text(encoding="utf-8-sig")).strip()
            lines += [f"### {name}", "", text, ""]
    Path(args.out).write_text("\n".join(lines), encoding="utf-8")
    Path(args.key).write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(key)} pairs written")


if __name__ == "__main__":
    main()
