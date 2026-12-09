"""Rebuild structural columns from Git and retain the original review annotations."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
INDEX = "docs/agent-refactor/证据/版本基线全文件索引.tsv"
SPEC = ROOT / "docs/agent-refactor/证据/版本基线快照.json"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def render():
    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    tree = git("ls-tree", "-rz", spec["snapshotCommit"])
    annotated = git("show", spec["annotationCommit"] + ":" + INDEX).decode().splitlines()
    notes = {}
    for row in annotated[1:]:
        path, area, method, _, _, _, headings, references = row.split("\t")
        notes[path] = (area, method, headings, references)

    result = [annotated[0]]
    with subprocess.Popen(["git", "cat-file", "--batch"], cwd=ROOT,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as reader:
        try:
            for entry in tree.rstrip(b"\0").split(b"\0"):
                meta, path_bytes = entry.split(b"\t", 1)
                _, kind, oid = meta.split()
                if kind != b"blob":
                    raise ValueError(f"Unexpected Git entry {meta!r}")
                path = path_bytes.decode()
                area, method, headings, references = notes.pop(path)
                reader.stdin.write(oid + b"\n")
                reader.stdin.flush()
                actual, kind, size = reader.stdout.readline().split()
                if actual != oid or kind != b"blob":
                    raise ValueError(f"Missing blob for {path}")
                blob = reader.stdout.read(int(size))
                if len(blob) != int(size) or reader.stdout.read(1) != b"\n":
                    raise ValueError(f"Incomplete blob for {path}")
                lines = "" if method == "二进制目录/字节核对" else str(len(blob.decode("utf-8-sig").splitlines()))
                result.append("\t".join([path, area, method, oid.decode(), str(len(blob)), lines, headings, references]))
        finally:
            reader.stdin.close()
    if reader.returncode or notes:
        raise ValueError("Incomplete tree or unmatched review annotations")
    return ("\n".join(result) + "\n").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="write the regenerated TSV to this path")
    args = parser.parse_args()
    data = render()
    if args.output:
        args.output.write_bytes(data)
    elif data != (ROOT / INDEX).read_text(encoding="utf-8").encode():
        sys.exit("Baseline index differs from the recorded snapshot")
    print(f"Verified {len(data.splitlines()) - 1} baseline paths")


if __name__ == "__main__":
    main()
