import asyncio
from concurrent.futures import Future
from contextlib import closing
import gc
import sqlite3
import threading
from types import SimpleNamespace

import pytest

from backend import main


@pytest.fixture
def batch_writer(tmp_path, request):
    path = tmp_path / "writes.db"
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE conversations(id TEXT PRIMARY KEY, title TEXT NOT NULL);
            CREATE TABLE messages(
                id INTEGER PRIMARY KEY,
                conversation_id TEXT NOT NULL REFERENCES conversations(id),
                question TEXT NOT NULL,
                response TEXT NOT NULL
            );
            CREATE TRIGGER reject_message BEFORE INSERT ON messages
            WHEN NEW.question = 'fail'
            BEGIN
                SELECT RAISE(ABORT, 'message rejected');
            END;
        """)
    worker = main._BatchWriter(path, **getattr(request, "param", {}))
    worker.start()
    try:
        yield worker
    finally:
        worker.close()


@pytest.fixture
def blocked_writer(batch_writer):
    started = threading.Event()
    release = threading.Event()

    def block(db):
        started.set()
        if not release.wait(10):
            raise TimeoutError("test did not release writer")

    running = batch_writer.submit(block)
    try:
        assert started.wait(5)
        yield batch_writer, running, release
    finally:
        release.set()


def saved_conversations(worker):
    with closing(sqlite3.connect(worker.path)) as db:
        return db.execute("SELECT id FROM conversations ORDER BY id").fetchall()


def test_failed_insert_rolls_back_only_its_job(blocked_writer):
    worker, _, release = blocked_writer
    before = worker.submit(lambda db: main._insert(db, "before", "ok", "{}", True))
    failed = worker.submit(lambda db: main._insert(db, "failed", "fail", "{}", True))
    after = worker.submit(lambda db: main._insert(db, "after", "ok", "{}", True))
    release.set()

    assert before.result(timeout=5) == 1
    with pytest.raises(sqlite3.IntegrityError, match="message rejected"):
        failed.result(timeout=5)
    assert after.result(timeout=5) == 2
    assert saved_conversations(worker) == [("after",), ("before",)]
    with closing(sqlite3.connect(worker.path)) as db:
        assert db.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 2


def test_cancelled_queued_job_is_skipped(blocked_writer):
    worker, _, release = blocked_writer
    cancelled = worker.submit(lambda db: main._insert(db, "cancelled", "ok", "{}", True))
    assert cancelled.cancel()
    following = worker.submit(lambda db: main._insert(db, "following", "ok", "{}", True))
    release.set()

    assert following.result(timeout=5) == 1
    assert cancelled.cancelled()
    assert saved_conversations(worker) == [("following",)]


def test_running_job_finishes_after_cancellation_attempt(blocked_writer):
    worker, running, release = blocked_writer
    assert running.cancel() is False
    release.set()
    assert running.result(timeout=5) is None
    following = worker.submit(lambda db: main._insert(db, "following", "ok", "{}", True))
    assert following.result(timeout=5) == 1
    assert saved_conversations(worker) == [("following",)]


def test_cancelled_job_is_skipped_within_running_batch(blocked_writer):
    worker, _, release = blocked_writer
    started = threading.Event()
    finish = threading.Event()

    def slow_insert(db):
        started.set()
        if not finish.wait(10):
            raise TimeoutError("test did not release batch")
        return main._insert(db, "running", "ok", "{}", True)

    running = worker.submit(slow_insert)
    cancelled = worker.submit(lambda db: main._insert(db, "cancelled", "ok", "{}", True))
    following = worker.submit(lambda db: main._insert(db, "following", "ok", "{}", True))
    try:
        release.set()
        assert started.wait(5)
        assert cancelled.cancel()
    finally:
        finish.set()

    assert running.result(timeout=5) == 1
    assert following.result(timeout=5) == 2
    assert cancelled.cancelled()
    assert saved_conversations(worker) == [("following",), ("running",)]


def test_persist_cancellation_keeps_running_write_and_worker(batch_writer, monkeypatch):
    started = threading.Event()
    release = threading.Event()
    original_insert = main._insert

    def slow_insert(*args):
        started.set()
        if not release.wait(10):
            raise TimeoutError("test did not release insert")
        return original_insert(*args)

    monkeypatch.setattr(main, "writer", lambda: batch_writer)
    monkeypatch.setattr(main, "_insert", slow_insert)

    async def cancel_save():
        task = asyncio.create_task(main._persist("running", "ok", "{}", True))
        try:
            assert await asyncio.to_thread(started.wait, 5)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        finally:
            release.set()
        # 下一次保存经过同一个写线程，并验证取消后仍能正常提交。
        assert await main._persist("following", "ok", "{}", True) == 2

    asyncio.run(cancel_save())
    assert saved_conversations(batch_writer) == [("following",), ("running",)]


@pytest.mark.parametrize("batch_writer", [{"capacity": 3}], indirect=True)
def test_commit_failure_rolls_back_whole_batch_and_recovers(blocked_writer):
    worker, _, release = blocked_writer

    def deferred_failure(db):
        db.execute("PRAGMA defer_foreign_keys=ON")
        return main._insert(db, "missing", "ok", "{}", False)

    failed = worker.submit(deferred_failure)
    rolled_back = worker.submit(lambda db: main._insert(db, "rolled_back", "ok", "{}", True))
    release.set()
    for future in (failed, rolled_back):
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            future.result(timeout=5)
    assert saved_conversations(worker) == []
    following = worker.submit(lambda db: main._insert(db, "following", "ok", "{}", True))
    assert following.result(timeout=5) == 1
    assert saved_conversations(worker) == [("following",)]


def test_close_drains_writes_and_rejects_new_jobs(blocked_writer):
    worker, _, release = blocked_writer
    saved = worker.submit(lambda db: main._insert(db, "saved", "ok", "{}", True))
    release.set()
    worker.close()

    assert saved.result(timeout=5) == 1
    assert not worker._thread.is_alive()
    assert saved_conversations(worker) == [("saved",)]
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        worker._db.execute("SELECT 1")
    with pytest.raises(RuntimeError):
        worker.submit(lambda db: None)
    worker.close()


def test_writer_restarts_after_close_and_database_change(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "_WRITER", None)
    monkeypatch.setattr(main, "DB", tmp_path / "first.db")
    first = main.writer()
    second = None
    third = None
    try:
        first.close()
        second = main.writer()
        assert second is not first
        monkeypatch.setattr(main, "DB", tmp_path / "second.db")
        third = main.writer()
        assert third is not second
        assert not second._thread.is_alive()
        assert third.submit(lambda db: 42).result(timeout=5) == 42
    finally:
        first.close()
        if second is not None:
            second.close()
        if third is not None:
            third.close()


@pytest.mark.parametrize("batch_writer", [{"capacity": 2}], indirect=True)
def test_full_queue_rejects_immediately_and_recovers(blocked_writer):
    worker, _, release = blocked_writer
    queued = worker.submit(lambda db: main._insert(db, "queued", "ok", "{}", True))
    with pytest.raises(main._WriteQueueUnavailable, match="队列已满"):
        worker.submit(lambda db: main._insert(db, "rejected", "ok", "{}", True))
    release.set()

    assert queued.result(timeout=5) == 1
    assert worker.submit(lambda db: 42).result(timeout=5) == 42
    assert saved_conversations(worker) == [("queued",)]


@pytest.mark.parametrize("batch_writer", [{"capacity": 3}], indirect=True)
def test_capacity_includes_jobs_in_current_batch(blocked_writer):
    worker, _, release = blocked_writer
    started = threading.Event()
    finish = threading.Event()

    def block_batch(db):
        started.set()
        if not finish.wait(10):
            raise TimeoutError("test did not release batch")

    active = worker.submit(block_batch)
    waiting = worker.submit(lambda db: 1)
    try:
        release.set()
        assert started.wait(5)
        following = worker.submit(lambda db: 2)
        with pytest.raises(main._WriteQueueUnavailable):
            worker.submit(lambda db: 3)
    finally:
        finish.set()

    assert active.result(timeout=5) is None
    assert waiting.result(timeout=5) == 1
    assert following.result(timeout=5) == 2


@pytest.mark.parametrize("batch_writer", [{"capacity": 2}], indirect=True)
def test_cancelled_job_keeps_slot_until_worker_cleans_it(blocked_writer):
    worker, _, release = blocked_writer
    queued = worker.submit(lambda db: main._insert(db, "cancelled", "ok", "{}", True))
    assert queued.cancel()
    with pytest.raises(main._WriteQueueUnavailable):
        worker.submit(lambda db: None)
    release.set()
    worker.close()

    assert saved_conversations(worker) == []
    assert worker._slots.acquire(blocking=False)
    assert worker._slots.acquire(blocking=False)
    assert not worker._slots.acquire(blocking=False)


@pytest.mark.parametrize("batch_writer", [{"capacity": 2}], indirect=True)
def test_close_can_signal_a_full_queue(blocked_writer, monkeypatch):
    worker, _, release = blocked_writer
    queued = worker.submit(lambda db: main._insert(db, "queued", "ok", "{}", True))
    signalled = threading.Event()
    original_put = worker.q.put

    def put(item):
        original_put(item)
        if item is None:
            signalled.set()

    monkeypatch.setattr(worker.q, "put", put)
    closer = threading.Thread(target=worker.close, daemon=True)
    closer.start()
    try:
        assert signalled.wait(5)
        with pytest.raises(main._WriteQueueUnavailable):
            worker.submit(lambda db: None)
    finally:
        release.set()
        closer.join(timeout=5)

    assert not closer.is_alive()
    assert queued.result(timeout=5) == 1
    assert saved_conversations(worker) == [("queued",)]


def test_expired_job_is_skipped_without_async_waiter(blocked_writer, monkeypatch):
    worker, _, release = blocked_writer
    clock = [100.0]
    monkeypatch.setattr(main, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    expired = worker.submit(lambda db: main._insert(db, "expired", "ok", "{}", True))
    clock[0] += worker.queue_timeout + 1
    following = worker.submit(lambda db: main._insert(db, "following", "ok", "{}", True))
    release.set()

    with pytest.raises(main._WriteQueueTimeout):
        expired.result(timeout=5)
    assert following.result(timeout=5) == 1
    assert saved_conversations(worker) == [("following",)]


@pytest.mark.parametrize("batch_writer", [{"queue_timeout": 0.05}], indirect=True)
def test_persist_queue_timeout_cancels_queued_write(blocked_writer, monkeypatch):
    worker, _, release = blocked_writer
    monkeypatch.setattr(main, "writer", lambda: worker)

    async def timeout_save():
        with pytest.raises(main.HTTPException) as exc:
            await main._persist("expired", "ok", "{}", True)
        assert exc.value.status_code == 503
        assert "排队超时" in exc.value.detail
        assert exc.value.headers == {"Retry-After": "1"}

    asyncio.run(timeout_save())
    release.set()
    assert worker.submit(lambda db: 42).result(timeout=5) == 42
    assert saved_conversations(worker) == []


def test_persist_cancellation_cancels_queued_write(blocked_writer, monkeypatch):
    worker, _, release = blocked_writer
    submitted = threading.Event()
    original_submit = worker.submit

    def submit(fn):
        future = original_submit(fn)
        submitted.set()
        return future

    monkeypatch.setattr(worker, "submit", submit)
    monkeypatch.setattr(main, "writer", lambda: worker)

    async def cancel_save():
        task = asyncio.create_task(main._persist("cancelled", "ok", "{}", True))
        assert await asyncio.to_thread(submitted.wait, 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(cancel_save())
    release.set()
    assert worker.submit(lambda db: 42).result(timeout=5) == 42
    assert saved_conversations(worker) == []


@pytest.mark.parametrize("batch_writer", [{"queue_timeout": 0.05}], indirect=True)
def test_persist_waits_for_started_write_past_queue_deadline(batch_writer, monkeypatch):
    started = threading.Event()
    release = threading.Event()
    original_insert = main._insert

    def slow_insert(*args):
        started.set()
        if not release.wait(10):
            raise TimeoutError("test did not release insert")
        return original_insert(*args)

    monkeypatch.setattr(main, "_insert", slow_insert)
    monkeypatch.setattr(main, "writer", lambda: batch_writer)

    async def save():
        task = asyncio.create_task(main._persist("running", "ok", "{}", True))
        try:
            assert await asyncio.to_thread(started.wait, 5)
            await asyncio.sleep(batch_writer.queue_timeout * 3)
            assert not task.done()
        finally:
            release.set()
        assert await task == 1

    asyncio.run(save())
    assert saved_conversations(batch_writer) == [("running",)]


@pytest.mark.parametrize("name,value", [
    ("WRITE_QUEUE_CAPACITY", "0"),
    ("WRITE_QUEUE_CAPACITY", "-1"),
    ("WRITE_QUEUE_CAPACITY", "1.5"),
    ("WRITE_QUEUE_TIMEOUT", "0"),
    ("WRITE_QUEUE_TIMEOUT", "-1"),
    ("WRITE_QUEUE_TIMEOUT", "nan"),
    ("WRITE_QUEUE_TIMEOUT", "inf"),
])
def test_invalid_queue_configuration_is_rejected(tmp_path, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError):
        main._BatchWriter(tmp_path / "invalid.db")


def test_queue_configuration_from_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("WRITE_QUEUE_CAPACITY", "7")
    monkeypatch.setenv("WRITE_QUEUE_TIMEOUT", "0.25")
    worker = main._BatchWriter(tmp_path / "configured.db")
    assert worker.capacity == 7
    assert worker.queue_timeout == 0.25


def test_cancellation_consumes_concurrent_queue_error(monkeypatch):
    failed = Future()
    failed.set_exception(main._WriteQueueTimeout())
    worker = SimpleNamespace(submit=lambda fn: failed, queue_timeout=5)
    monkeypatch.setattr(main, "writer", lambda: worker)

    async def cancel_when_error_arrives(futures, *, timeout):
        # 让写入错误先传到 asyncio Future，再在等待协程中触发取消。
        await asyncio.sleep(0)
        raise asyncio.CancelledError

    monkeypatch.setattr(asyncio, "wait", cancel_when_error_arrives)
    errors = []

    async def cancel_save():
        loop = asyncio.get_running_loop()
        loop.set_exception_handler(lambda loop, context: errors.append(context))
        with pytest.raises(asyncio.CancelledError):
            await main._persist("cancelled", "ok", "{}", True)
        gc.collect()
        await asyncio.sleep(0)

    asyncio.run(cancel_save())
    assert errors == []
