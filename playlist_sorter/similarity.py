"""Suggest a provisional topic only when the semantic match is clear."""

from functools import lru_cache
import hashlib
from pathlib import Path

MODEL_DIR = Path(__file__).resolve().parent.parent / ".topic-model"
MIN_SIMILARITY = 0.40
MIN_LEAD = 0.06
BASE = "https://huggingface.co/Xenova/all-MiniLM-L6-v2/resolve/751bff37182d3f1213fa05d7196b954e230abad9/"


def _asset(name, digest):
    import requests
    path = MODEL_DIR / Path(name).name
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
        return str(path)
    MODEL_DIR.mkdir(exist_ok=True)
    response = requests.get(BASE + name, timeout=60)
    response.raise_for_status()
    if hashlib.sha256(response.content).hexdigest() != digest:
        raise RuntimeError("The topic model download was incomplete. Please retry.")
    path.write_bytes(response.content)
    return str(path)


@lru_cache(maxsize=1)
def _load():
    import onnxruntime as ort
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(_asset("tokenizer.json",
        "da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0"))
    tokenizer.enable_truncation(max_length=96)
    tokenizer.enable_padding()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 3
    weights = _asset("onnx/model_quantized.onnx",
        "afdb6f1a0e45b715d0bb9b11772f032c399babd23bfc31fed1c170afc848bdb1")
    model = ort.InferenceSession(weights, options,
                                 providers=["CPUExecutionProvider"])
    return tokenizer, model


def _embed(texts):
    import numpy as np
    tokenizer, model = _load()
    tokens = tokenizer.encode_batch(texts)
    inputs = {"input_ids": np.array([t.ids for t in tokens], dtype=np.int64),
              "attention_mask": np.array([t.attention_mask for t in tokens], dtype=np.int64),
              "token_type_ids": np.array([t.type_ids for t in tokens], dtype=np.int64)}
    hidden = model.run(None, {i.name: inputs[i.name] for i in model.get_inputs()})[0]
    pooled = (hidden * inputs["attention_mask"][:, :, None]).sum(axis=1)
    return pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-9)


def nearest(videos, topics, stopped):
    if not videos or not topics:
        return {}
    names = list(topics)
    vectors = _embed([name + ". " + ", ".join(topics[name]) for name in names])
    choices = {}
    for start in range(0, len(videos), 16):
        if stopped():
            break
        batch = videos[start:start + 16]
        texts = [". ".join(filter(None, (v["title"], v.get("description", "").split("http")[0][:220].strip())))
                 for v in batch]
        for video, scores in zip(batch, _embed(texts) @ vectors.T):
            best = int(scores.argmax())
            if scores[best] < MIN_SIMILARITY:
                continue
            if len(names) > 1 and scores[best] - sorted(scores)[-2] < MIN_LEAD:
                continue
            choices[video["id"]] = names[best]
    return choices
