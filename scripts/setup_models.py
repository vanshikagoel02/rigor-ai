"""Download immutable model assets. The auditor itself never accesses the network."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from urllib.request import urlopen

from src.config import model_directory, model_manifest


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def install(spec, root):
    base = f"https://huggingface.co/{spec['repo']}/resolve/{spec['revision']}"
    folder = root / spec["repo"] / spec["revision"]
    folder.mkdir(parents=True, exist_ok=True)
    for remote, local in [
        (spec["graph"], "model.onnx"),
        ("tokenizer.json", "tokenizer.json"),
        ("config.json", "config.json"),
    ]:
        target = folder / local
        if target.exists():
            if local == "model.onnx" and digest(target) == spec["sha256"]:
                continue
            if local != "model.onnx":
                try:
                    json.loads(target.read_text(encoding="utf8"))
                    continue
                except ValueError:
                    pass
        print(f"Downloading {spec['repo']}/{remote}", flush=True)
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
            path = Path(tmp.name)
        try:
            with (
                urlopen(f"{base}/{remote}", timeout=180) as src,
                path.open("wb") as dst,
            ):
                shutil.copyfileobj(src, dst)
            if local == "model.onnx":
                if digest(path) != spec["sha256"]:
                    raise ValueError(f"Invalid graph digest for {spec['repo']}")
            else:
                json.loads(path.read_text(encoding="utf8"))
            os.replace(path, target)
        finally:
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reranker", action="store_true")
    args = parser.parse_args()
    for role, spec in model_manifest().items():
        if role != "reranker" or args.reranker:
            install(spec, model_directory())
