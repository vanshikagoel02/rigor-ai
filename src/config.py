from dataclasses import dataclass, fields
from math import isfinite
import json
import os
from pathlib import Path


def model_directory():
    return Path(os.environ.get("RIGOR_MODELS", Path.home() / ".cache" / "rigor-ai"))


def model_manifest():
    path = Path(
        os.environ.get(
            "RIGOR_MANIFEST", Path(__file__).with_name("model_manifest.json")
        )
    )
    return json.loads(path.read_text(encoding="utf8"))


@dataclass(frozen=True)
class Policy:
    weights: tuple = (0.25, 0.30, 0.30, 0.10, 0.05)
    relevant: float = 0.28
    topic: float = 0.27
    qa_margin: float = 1.5
    duplicate_cosine: float = 0.78
    duplicate_entailment: float = 0.66
    claim_similarity: float = 0.48
    conflict: float = 0.72
    accept_score: float = 62
    semantic_only_accept: float = 0.50
    max_pairs: int = 32
    max_duplicate_pairs: int = 32
    max_chunks: int = 32
    max_sentences: int = 100
    max_aspects: int = 10
    candidates: int = 6
    head_weight: float = 0.75

    def __post_init__(self):
        if (
            len(self.weights) != 5
            or not all(isfinite(w) for w in self.weights)
            or min(self.weights) < 0
            or abs(sum(self.weights) - 1) > 1e-7
        ):
            raise ValueError("Five nonnegative weights must sum to one.")
        for field in fields(self):
            value = getattr(self, field.name)
            if field.name == "weights":
                continue
            if field.name == "qa_margin":
                valid = isfinite(value)
            elif field.name == "accept_score":
                valid = 0 <= value <= 100
            elif field.name.startswith("max_") or field.name == "candidates":
                valid = isinstance(value, int) and value >= 1
            else:
                valid = 0 <= value <= 1
            if not valid:
                raise ValueError(f"Invalid policy field {field.name}")


def load_policy():
    path = os.getenv("RIGOR_POLICY")
    return (
        Policy(**json.loads(Path(path).read_text(encoding="utf8")))
        if path
        else Policy()
    )
