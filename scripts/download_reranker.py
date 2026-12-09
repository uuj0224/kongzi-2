"""Fetch the BGE cross-encoder reranker from ModelScope, verify SHA256, no remote code.

Mirrors scripts/download_model.py so the repo keeps a single, auditable download path.
Skips onnx/ and pytorch_model.bin: sentence-transformers loads safetensors fine and
those two account for 2.2 GB of duplicate weights.

    .\\.venv\\Scripts\\python.exe -u -X utf8 scripts/download_reranker.py
"""
import hashlib
import json
from pathlib import Path
import urllib.parse
import urllib.request
import time

MODEL_ID = "BAAI/bge-reranker-base"
REVISION = "master"
SKIP_PREFIX = ("onnx/",)
SKIP_FILES = {"pytorch_model.bin"}
ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "data/models/bge-reranker-base"


def fetch(url, timeout=120):
    """小文件（manifest/配置）直接读进内存。"""
    for attempt in range(3):
        try:
            return urllib.request.urlopen(url, timeout=timeout).read()
        except (OSError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(attempt + 1)


def fetch_to(url, dest, expect_sha, chunk=1 << 20):
    """流式下载并按块写盘。

    原来用 read() 一次性把 1.1 GB 读进内存：既看不到进度，也无法在中途失败后
    续传（实测卡了 6 分钟仍无任何输出）。改成边下边写，至少能量化进度。
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    digest = hashlib.sha256()
    done = 0
    started = time.perf_counter()
    last_report = started
    with urllib.request.urlopen(url, timeout=300) as response, tmp.open("wb") as fh:
        total = int(response.headers.get("Content-Length") or 0)
        while True:
            block = response.read(chunk)
            if not block:
                break
            fh.write(block)
            digest.update(block)
            done += len(block)
            now = time.perf_counter()
            if now - last_report >= 5:
                speed = done / max(1e-9, now - started) / 1e6
                print("    %6.1f%%  %7.1f/%7.1f MB  %5.2f MB/s" % (
                    100 * done / total if total else -1, done / 1e6, total / 1e6, speed), flush=True)
                last_report = now
    if digest.hexdigest() != expect_sha:
        tmp.unlink(missing_ok=True)
        raise ValueError("Checksum mismatch: " + dest.name)
    tmp.replace(dest)
    return done, time.perf_counter() - started


if __name__ == "__main__":
    query = urllib.parse.urlencode({"Revision": REVISION, "Recursive": "true"})
    manifest = json.loads(fetch(f"https://modelscope.cn/api/v1/models/{MODEL_ID}/repo/files?{query}"))
    TARGET.mkdir(parents=True, exist_ok=True)
    saved = skipped = 0
    for item in manifest["Data"]["Files"]:
        name = item["Path"]
        if item["Type"] != "blob" or name.startswith(".") or name in SKIP_FILES or name.startswith(SKIP_PREFIX):
            continue
        dest = TARGET / name
        if dest.exists() and hashlib.sha256(dest.read_bytes()).hexdigest() == item["Sha256"]:
            print("cached", name, flush=True)
            saved += 1
            continue
        url = (f"https://modelscope.cn/models/{MODEL_ID}/resolve/"
               + REVISION + "/" + urllib.parse.quote(name, safe="/"))
        try:
            size, elapsed = fetch_to(url, dest, item["Sha256"])
        except Exception as exc:  # noqa: BLE001
            print("FAILED %s: %s" % (name, exc), flush=True)
            raise
        saved += 1
        print("%-32s %8.1f MB  %5.1fs  %.2f MB/s" % (
            name, size / 1e6, elapsed, size / 1e6 / max(1e-9, elapsed)), flush=True)
    (TARGET / "download_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("saved %d files to %s" % (saved, TARGET), flush=True)
