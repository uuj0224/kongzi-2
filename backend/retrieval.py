"""Phase-one dense retrieval. No silent lexical fallback.

并发模型说明（2026-12-09 改造）

原版在 ``search()`` 外层套了一把全局 ``threading.Lock``，把「索引加载 + 模型
encode + 打分 + 排序」整体串行化。由于 ``model.encode`` 是 CPU 密集操作，
20 并发时所有请求退化成单文件队列，P50 恰好等于「并发数 × 单次检索耗时」。

改造后：
1. encode 交给单一后台线程 ``BatchEncoder``，把短时间窗口内到达的多个 query
   合并成一次 ``model.encode(batch)``，既避免多线程争抢 torch 的 intra-op
   线程池，又把逐条固定开销摊薄；
2. 打分 ``self.vectors @ vector`` 是 BLAS 调用，会释放 GIL，天然可并行，
   因此完全不加锁；
3. 索引加载用一次性 init 锁（双检），加载完成后只读，不需要锁。

返回值、排序 tie-break 与原版逐位一致，质量指标不可变。
"""
import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path

import numpy as np
from opencc import OpenCC

ROOT = Path(__file__).resolve().parents[1]
NORMALIZER = OpenCC("t2s")
QUERY_PREFIX = "为这个句子生成表示以用于检索相关文章："


def normalize(text):
    return NORMALIZER.convert(text).replace("爲", "为").strip()


class _Future:
    """极简 future：给 BatchEncoder 的调用方等待编码结果。"""

    __slots__ = ("event", "value", "error")

    def __init__(self):
        self.event = threading.Event()
        self.value = None
        self.error = None

    def set(self, value):
        self.value = value
        self.event.set()

    def set_error(self, error):
        self.error = error
        self.event.set()

    def result(self, timeout=None):
        if not self.event.wait(timeout):
            raise TimeoutError("embedding encode timeout")
        if self.error is not None:
            raise self.error
        return self.value


class BatchEncoder:
    """单后台线程编码 + 微批合并。

    并发到达的请求在队列里短暂停留（最多 ``max_wait_ms``），凑够 ``min_batch``
    条立即开跑，或攒满 ``max_batch`` 条。单请求最坏只多等 ``max_wait_ms``。
    """

    def __init__(self, model, max_batch=16, min_batch=1, max_wait_ms=0.0):
        # Windows 上 threading.Condition.wait() 的定时精度约 15.6 ms，任何
        # 1–10 ms 的「攒批窗口」实际都会睡满一个时钟 tick，单请求延迟白白
        # 翻倍（实测 11.9 ms → 30.0 ms）而吞吐毫无提升。因此默认不等待：
        # 队列里有多少取多少，靠「编码期间新请求持续到达」形成流水线聚批。
        self.model = model
        self.max_batch = max_batch
        self.min_batch = min_batch
        self.max_wait = max_wait_ms / 1000.0
        self._cv = threading.Condition()
        self._pending = []
        self._stop = False
        self.stats = {"batches": 0, "items": 0}
        self._thread = threading.Thread(target=self._loop, name="bge-encoder", daemon=True)
        self._thread.start()

    def encode(self, text):
        future = _Future()
        with self._cv:
            self._pending.append((text, future))
            self._cv.notify()
        return future.result()

    def shutdown(self):
        with self._cv:
            self._stop = True
            self._cv.notify_all()

    def _loop(self):
        while True:
            with self._cv:
                while not self._pending and not self._stop:
                    self._cv.wait()
                if self._stop and not self._pending:
                    return
                deadline = time.monotonic() + self.max_wait
                while len(self._pending) < self.max_batch:
                    if len(self._pending) >= self.min_batch:
                        break
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    self._cv.wait(remaining)
                batch = self._pending[: self.max_batch]
                self._pending = self._pending[self.max_batch:]
            texts = [text for text, _ in batch]
            try:
                vectors = self.model.encode(texts, normalize_embeddings=True, batch_size=len(texts))
                for (_, future), vector in zip(batch, vectors):
                    future.set(np.asarray(vector, dtype=np.float32))
            except Exception as exc:  # noqa: BLE001 - 必须把异常送回调用方
                for _, future in batch:
                    future.set_error(exc)
            self.stats["batches"] += 1
            self.stats["items"] += len(batch)


class Retriever:
    def __init__(self, passages, index_path=None, max_batch=16):
        self.passages = passages
        self.path = Path(index_path or ROOT / "data/index.npz")
        local = ROOT / "data/models/bge-small-zh-v1.5"
        self.model_name = os.getenv("EMBEDDING_MODEL") or (
            str(local) if (local / "download_manifest.json").exists() else "BAAI/bge-small-zh-v1.5"
        )
        self.fingerprint = hashlib.sha256(
            json.dumps([self.model_name, passages], ensure_ascii=False, sort_keys=True).encode()
        ).hexdigest()
        self.model = None
        self.vectors = None
        self.max_batch = max_batch
        self._init_lock = threading.Lock()
        self._encoder = None

    def load_model(self, local_only=False):
        if self.model is None:
            from sentence_transformers import SentenceTransformer

            self.model = SentenceTransformer(self.model_name, device="cpu", local_files_only=local_only)
        return self.model

    def build(self):
        texts = [normalize(p["text"] + " " + p.get("note", "")) for p in self.passages]
        vectors = self.load_model().encode(texts, normalize_embeddings=True, show_progress_bar=True)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(self.path, vectors=vectors, fingerprint=np.array(self.fingerprint))
        self.vectors = np.ascontiguousarray(vectors, dtype=np.float32)

    def _ensure_ready(self):
        if self._encoder is not None and self.vectors is not None:
            return
        with self._init_lock:
            if self._encoder is None:
                self._encoder = BatchEncoder(self.load_model(local_only=True), max_batch=self.max_batch)
            if self.vectors is None:
                if not self.path.exists():
                    raise RuntimeError("检索索引尚未建立，请运行 python -m backend.index。")
                with np.load(self.path, allow_pickle=False) as cached:
                    if str(cached["fingerprint"]) != self.fingerprint:
                        raise RuntimeError("知识库或嵌入模型已变更，请重建检索索引。")
                    vectors = cached["vectors"].astype(np.float32, copy=True)
                if vectors.ndim != 2 or vectors.shape[0] != len(self.passages):
                    raise RuntimeError("检索索引损坏，请重建索引。")
                self.vectors = np.ascontiguousarray(vectors)

    def search(self, question, limit=5):
        self._ensure_ready()
        textual = normalize(question)
        vector = self._encoder.encode(QUERY_PREFIX + textual)
        # BLAS 矩阵乘：释放 GIL，多线程可真正并行，因此不加锁。
        scores = self.vectors @ vector
        # Respect an explicit book title without changing dense scoring.
        titles = re.findall(r"《([^》]+)》", textual)
        scoped_books = {
            p.get("book")
            for p in self.passages
            if any(t.split("·")[0] == normalize(p.get("book", "")) for t in titles)
        }
        if scoped_books:
            candidates = np.array(
                [i for i, p in enumerate(self.passages) if p.get("book") in scoped_books], dtype=int
            )
        else:
            candidates = np.arange(len(self.passages), dtype=int)
        order = candidates[np.argsort(-scores[candidates], kind="stable")[:limit]]
        return [dict(self.passages[int(i)], score=round(float(scores[i]), 4)) for i in order]
