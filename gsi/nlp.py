"""Batched local sentiment inference. No review text leaves this process."""
from __future__ import annotations

import hashlib
import os
import re
from functools import lru_cache
from pathlib import Path

from . import ROOT, diagnostics

MODEL_ID = "cardiffnlp/twitter-roberta-base-sentiment-latest"
MODEL_REVISION = "d616e2bdfcdb0ca89d9b6efc4909e1db063af290"
WEIGHTS_SHA256 = "9efebad6b828ab4a1d1a33d55bd2b9623d1904f157b16921c0f31a41806939c8"
MODEL = "RoBERTa · Cardiff NLP"
MODEL_DIR = Path(os.getenv("GSI_MODELS", ROOT / ".models")) / MODEL_REVISION
# Forecast identity. Diagnostics have a separate cache schema and preserve issued forecasts.
PIPELINE = "steam-en-v1-" + MODEL_REVISION[:10]
TOPICS = {
    "Performance": r"\b(fps|lag(?:s|gy|ging)?|frame ?rates?|stutter\w*|optimi[sz]\w*|performance|freez\w*|gpu)\b",
    "Bugs & crashes": r"\b(crash\w*|bugs?|buggy|broken|glitch\w*|unplayable|soft ?lock\w*)\b",
    "Servers": r"\b(servers?|disconnect\w*|latency|packet loss|ping|netcode|network|connection)\b",
    "Matchmaking": r"\b(matchmaking|match making|rank(?:ed|ing)?|smurfs?|lobbies|queues?|team ?mates?)\b",
    "Fair play": r"\b(cheat\w*|hackers?|hacks?|aimbot\w*|anti.?cheat|vac|bots?)\b",
    "Pricing & purchases": r"\b(money|pric\w+|expensive|pay.?to.?win|p2w|microtransactions?|battle pass|moneti[sz]\w*|overpriced|dlcs?|refund\w*)\b",
    "Balance & updates": r"\b(balance\w*|unbalanced|patch\w*|updates?|nerf\w*|buffs?|overpowered)\b",
    "Community": r"\b(toxic\w*|community|harass\w*|grief\w*|racis\w*|trolls?)\b",
    "Gameplay": r"\b(gameplay|grind\w*|repetitive|mechanics?|boring|controls?|difficulty|tutorial|story|quests?)\b",
}
RULES = [(name, re.compile(pattern, re.I)) for name, pattern in TOPICS.items()]
BREAK = re.compile(r"(?<=[.!?])\s+|[\n;]+|(?:,\s*)?\b(?:but|however|although|yet)\b", re.I)
THRESHOLD = 0.55


def clean(text: str) -> str:
    text = re.sub(r"\[/?[a-zA-Z][^\]\n]{0,80}\]", " ", text)
    text = re.sub(r"https?://\S+|\b\S+@\S+\.\S+|@\w+|\b\d{9,}\b", "[redacted]", text)
    return re.sub(r"[^\S\n]+", " ", text).strip()


def parts(text: str):
    """Pair topics with local context. A topic can appear in several clauses."""
    for clause in BREAK.split(text):
        clause = clause.strip(" ,\t\r")
        if clause:
            names = [name for name, rule in RULES if rule.search(clause)]
            if names:
                yield clause, names


@lru_cache(maxsize=1)
def device() -> tuple[str, str]:
    import torch
    requested = os.environ.get("GSI_DEVICE", "auto").lower()
    if requested not in {"auto", "cpu", "cuda", "mps"}:
        raise ValueError("GSI_DEVICE must be auto, cuda, mps or cpu")
    if requested in ("auto", "cuda") and torch.cuda.is_available():
        return "cuda", "CUDA · " + torch.cuda.get_device_name(0)
    if requested in ("auto", "mps") and torch.backends.mps.is_available():
        return "mps", "Apple GPU · MPS"
    if requested != "auto" and requested != "cpu":
        raise RuntimeError(f"Requested {requested} is not available in PyTorch.")
    return "cpu", "CPU"


def prepare():
    from huggingface_hub import snapshot_download
    files = ["config.json", "model.safetensors", "special_tokens_map.json",
             "merges.txt", "vocab.json"]
    if not all((MODEL_DIR / f).is_file() for f in files):
        snapshot_download(MODEL_ID, revision=MODEL_REVISION, allow_patterns=files,
                          local_dir=MODEL_DIR)
    with (MODEL_DIR / "model.safetensors").open("rb") as fh:
        if hashlib.file_digest(fh, "sha256").hexdigest() != WEIGHTS_SHA256:
            raise RuntimeError(f"Model checksum failed. Move {MODEL_DIR} aside and run again.")


@lru_cache(maxsize=1)
def _load():
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    prepare()
    backend, _ = device()
    tokenizer = AutoTokenizer.from_pretrained(MODEL_DIR, local_files_only=True)
    net = AutoModelForSequenceClassification.from_pretrained(
        MODEL_DIR, use_safetensors=True, local_files_only=True,
        dtype=torch.float16 if backend == "cuda" else torch.float32,
        attn_implementation="eager" if backend == "mps" else "sdpa",
    )
    if net.config.id2label != {0: "negative", 1: "neutral", 2: "positive"}:
        raise RuntimeError("Unexpected sentiment class order")
    return tokenizer, net.eval().to(backend)


def classify(texts, progress=lambda msg: None):
    """Map unique strings to positive, neutral, negative probability triples."""
    import torch
    backend, _ = device()
    tok, net = _load()
    ordered = sorted(set(texts), key=len)
    batch_size = {"cuda": 96, "mps": 32, "cpu": 12}[backend]
    result = {}
    with torch.inference_mode():
        for index in range(0, len(ordered), batch_size):
            batch = ordered[index:index + batch_size]
            encoded = tok(batch, padding=True, truncation=True, max_length=256,
                          return_tensors="pt").to(backend)
            scores = net(**encoded).logits.float().softmax(-1).flip(-1)
            if not torch.isfinite(scores).all().item():
                raise RuntimeError("The sentiment model produced non-finite scores.")
            result.update(zip(batch, scores.cpu().tolist()))
            if index % (batch_size * 4) == 0:
                progress(f"Scoring review text on {backend.upper()} · {len(result):,} / {len(ordered):,}")
    return result


CLASSES = ("positive", "neutral", "negative")


def _assess(text, clauses, scores):
    """One decision rule for both interactive explanations and Steam reports."""
    p = scores[text]
    label = CLASSES[max(range(3), key=p.__getitem__)]
    negative_topics = {}
    best, example, topic = p[2], text, "Overall"
    for clause, names in clauses:
        negative = scores[clause][2]
        if negative >= THRESHOLD:
            negative_topics.update(dict.fromkeys(names))
            if negative > best or topic == "Overall":
                best, example, topic = negative, clause, names[0]
    flagged = p[2] >= THRESHOLD or bool(negative_topics)
    return {"label": label, "negative": float(p[2]), "flagged": flagged,
            "topics": list(negative_topics)}, {
                "topic": topic, "confidence": float(best), "recommended": True,
                "text": example[:250]}


def explain(text: str):
    """Score a single scratchpad input. Never send it to storage or the forecast."""
    text = clean(text)
    if not text:
        raise ValueError("Enter some review text.")
    matches = list(parts(text))
    clauses = matches[:8]
    scores = classify([text, *(c for c, _ in clauses)])
    assessment, _ = _assess(text, clauses, scores)
    return {**assessment, "model": MODEL, "device": device()[1],
            "scores": dict(zip(CLASSES, scores[text])), "threshold": THRESHOLD,
            "clauses": [{"text": c, "topics": names, "negative": scores[c][2],
                         "flagged": scores[c][2] >= THRESHOLD} for c, names in clauses],
            "omitted": len(matches) - len(clauses)}


def score_reviews(rows, progress=lambda msg: None, classifier=classify):
    documents = []
    for row in rows:
        text = clean(row["text"][:5000])
        if text:
            documents.append((row, text, list(parts(text))[:8]))
    if not documents:
        return []
    inputs = {s for _, text, clauses in documents for s in [text, *(c for c, _ in clauses)]}
    progress(f"Loading local model · {len(documents):,} reviews")
    scores = classifier(inputs, progress)
    result = []
    seen = set()
    for row, text, clauses in sorted(documents, key=lambda doc: doc[0]["created"]):
        assessment, excerpt = _assess(text, clauses, scores)
        result.append({**diagnostics.indicators(row, seen),
                       "created": row["created"], "recommended": row["recommended"],
                       **assessment, "example": excerpt if assessment["flagged"]
                       and row["recommended"] else None})
    return result
