"""CPU ONNX adapters; no implicit downloads or changes of scoring method."""

import json
import os
from collections import OrderedDict
from functools import cached_property
from time import perf_counter

import numpy as np

from .config import model_directory, model_manifest


class ModelUnavailable(RuntimeError):
    pass


class Graph:
    def __init__(self, role, spec, root):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        folder = root / spec["repo"] / spec["revision"]
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        provider = os.getenv("RIGOR_PROVIDER", "CPUExecutionProvider")
        if provider not in ort.get_available_providers():
            raise ValueError(f"Unavailable ONNX provider: {provider}")
        self.session = ort.InferenceSession(
            str(folder / "model.onnx"), options, providers=[provider]
        )
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.no_padding()
        self.tokenizer.no_truncation()
        self.config = json.loads((folder / "config.json").read_text(encoding="utf8"))
        self.pad = self.config.get("pad_token_id", 0)
        self.limit = 256 if role == "encoder" else 512
        self.inputs = [x.name for x in self.session.get_inputs()]

    def batches(self, texts, batch_size=8):
        for i in range(0, len(texts), batch_size):
            encs = self.tokenizer.encode_batch(texts[i : i + batch_size])
            width = max(len(e.ids) for e in encs)
            if width > self.limit:
                raise ValueError(
                    f"Input exceeds the model's {self.limit}-token window. Split the passage into smaller chunks."
                )
            data = {}
            for name in self.inputs:
                attr, pad = {
                    "input_ids": ("ids", self.pad),
                    "attention_mask": ("attention_mask", 0),
                    "token_type_ids": ("type_ids", 0),
                }[name]
                data[name] = np.asarray(
                    [getattr(e, attr) + [pad] * (width - len(e.ids)) for e in encs],
                    dtype=np.int64,
                )
            arrays = self.session.run(None, data)
            outputs = dict(zip([x.name for x in self.session.get_outputs()], arrays))
            yield encs, data, outputs


class Models:
    """One audit session owns its bounded text cache; callers can reuse it for a benchmark."""

    def __init__(self, root=None, manifest=None):
        self.root = root if root is not None else model_directory()
        self.manifest = manifest if manifest is not None else model_manifest()
        self.graphs = {}
        self.cache = OrderedDict()
        self.parse_cache = OrderedDict()
        self.used = set()
        self.load_seconds = 0.0

    def graph(self, role):
        self.used.add(role)
        if role not in self.graphs:
            start = perf_counter()
            try:
                self.graphs[role] = Graph(role, self.manifest[role], self.root)
            except Exception as exc:
                raise ModelUnavailable(
                    f"Cannot load {role}. Run python -m scripts.setup_models"
                    " --reranker or explicitly select lexical mode."
                ) from exc
            self.load_seconds += perf_counter() - start
        return self.graphs[role]

    @cached_property
    def parser(self):
        import spacy

        start = perf_counter()
        try:
            model = spacy.load("en_core_web_sm")
        except OSError as exc:
            raise ModelUnavailable(
                "Install the pinned en_core_web_sm wheel in the README."
            ) from exc
        self.load_seconds += perf_counter() - start
        return model

    def parse(self, text):
        self.used.add("parser")
        if text not in self.parse_cache:
            self.parse_cache[text] = self.parser(text)
            if len(self.parse_cache) > 512:
                self.parse_cache.popitem(last=False)
        return self.parse_cache[text]

    def provenance(self):
        return {
            key: (
                "en_core_web_sm@" + self.parser.meta["version"]
                if key == "parser"
                else self.manifest[key]["repo"] + "@" + self.manifest[key]["revision"]
            )
            for key in sorted(self.used)
        }

    def encode(self, texts, batch_size=8):
        graph = self.graph("encoder")
        missing = [s for s in dict.fromkeys(texts) if s not in self.cache]
        cursor = 0
        for enc, data, out in graph.batches(missing, batch_size):
            hidden = out["last_hidden_state"]
            mask = data["attention_mask"][:, :, None]
            vectors = (hidden * mask).sum(axis=1) / mask.sum(axis=1)
            vectors /= np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)
            self.cache.update(zip(missing[cursor : cursor + len(enc)], vectors))
            cursor += len(enc)
        result = np.stack([self.cache[s] for s in texts])
        while len(self.cache) > 1024:
            self.cache.popitem(last=False)
        return result

    def rank(self, pairs):
        return [
            float(z)
            for _, _, out in self.graph("reranker").batches(pairs)
            for z in out["logits"].ravel()
        ]

    def infer_nli(self, pairs):
        if not pairs:
            return []
        graph = self.graph("nli")
        labels = {
            int(i): label.lower() for i, label in graph.config["id2label"].items()
        }
        if set(labels.values()) != {"neutral", "entailment", "contradiction"}:
            raise ModelUnavailable("Unsupported NLI class mapping.")
        results = []
        for _, _, out in graph.batches(pairs):
            for row in out["logits"]:
                values = np.exp(row - row.max())
                results.append(
                    {labels[i]: float(x) for i, x in enumerate(values / values.sum())}
                )
        return results

    def answers(self, pairs):
        """Best valid context span versus CLS null span. Margin is a logit difference."""
        results = []
        for encs, _, out in self.graph("qa").batches(pairs):
            for enc, starts, ends in zip(encs, out["start_logits"], out["end_logits"]):
                candidates = [
                    i
                    for i, seq in enumerate(enc.sequence_ids)
                    if seq == 1 and enc.offsets[i][1] > enc.offsets[i][0]
                ]
                best = None
                for i in candidates:
                    stop = min(candidates[-1] + 1, i + 30)
                    j = i + int(np.argmax(ends[i:stop]))
                    score = float(starts[i] + ends[j] - starts[0] - ends[0])
                    if best is None or score > best[2]:
                        best = (enc.offsets[i][0], enc.offsets[j][1], score)
                results.append(best)
        return results
