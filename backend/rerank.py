"""Optional cross-encoder reranking stage.

A dense retriever can only rank what it retrieved; a cross-encoder reads the
query and passage together and can lift a correct passage from rank 6–20 into
the top 5. On this corpus that matters: of the 13 queries that miss top-5,
10 have their answer sitting at rank 6–20.

It is *not* enabled by default. CPU inference over 20 candidates costs far more
than the 13 ms dense search, so it is a quality/latency trade the caller opts
into (see docs/rerank实验_2026-12-09.md for the measured numbers).

    RERANK=1 RERANK_POOL=20   # opt in via env, resolved in backend/main.py
"""
import os
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DIR = ROOT / "data/models/bge-reranker-base"


class Reranker:
    """Lazy cross-encoder. One model, one lock.

    CPU inference is compute-bound: running `predict` from several threads only
    makes them fight over torch's intra-op pool (same effect the dense encoder
    had before BatchEncoder). Serialising here is a deliberate choice, not an
    oversight.
    """

    def __init__(self, path=None, max_length=512):
        self.path = Path(path or os.getenv("RERANK_MODEL") or DEFAULT_DIR)
        self.max_length = max_length
        self._model = None
        self._lock = threading.Lock()
        self.calls = 0
        self.total_ms = 0.0
        self.last_ms = 0.0

    def ready(self):
        return (self.path / "config.json").exists()

    def _load(self):
        if self._model is None:
            with self._lock:
                if self._model is None:
                    from sentence_transformers import CrossEncoder

                    self._model = CrossEncoder(
                        str(self.path), max_length=self.max_length, device="cpu", local_files_only=True
                    )
        return self._model

    def rerank(self, question, candidates, top_k=5):
        if len(candidates) <= 1:
            return candidates[:top_k]
        model = self._load()
        pairs = [(question, c["text"] + " " + c.get("note", "")) for c in candidates]
        started = time.perf_counter()
        with self._lock:
            scores = model.predict(pairs, batch_size=16, show_progress_bar=False)
        elapsed = (time.perf_counter() - started) * 1000
        self.calls += 1
        self.total_ms += elapsed
        self.last_ms = elapsed
        order = sorted(range(len(candidates)), key=lambda i: -float(scores[i]))
        return [candidates[i] for i in order[:top_k]]
