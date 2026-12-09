"""Reproducible local retrieval and HTTP benchmark; never calls a paid model.

python -u -X utf8 scripts/benchmark.py run
Production source is unmodified. Experimental settings only affect benchmark subprocesses.
"""
import argparse
import asyncio
from collections import Counter
import csv
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
import random
import socket
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / 'artifacts/benchmark'
OUT.mkdir(parents=True, exist_ok=True)


def save(name, value):
    (OUT / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def summary(values):
    import numpy as np
    return dict(n=len(values), mean_ms=round(float(np.mean(values)), 3),
                p50_ms=round(float(np.percentile(values, 50)), 3),
                p95_ms=round(float(np.percentile(values, 95)), 3),
                p99_ms=round(float(np.percentile(values, 99)), 3), max_ms=round(max(values), 3)) if values else dict(n=0)


def environment():
    import torch
    return dict(python=sys.version, platform=platform.platform(), processor=platform.processor(),
                logical_cpus=os.cpu_count(), torch_threads=torch.get_num_threads(),
                torch_interop_threads=torch.get_num_interop_threads(),
                packages={n: importlib.metadata.version(n) for n in ['torch', 'sentence-transformers', 'transformers', 'numpy', 'httpx', 'fastapi', 'uvicorn']},
                corpus_sha256=hashlib.sha256((ROOT / 'data/passages.json').read_bytes()).hexdigest(),
                dataset_sha256=hashlib.sha256((ROOT / 'data/retrieval_eval.json').read_bytes()).hexdigest(),
                source_sha256={name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in ['backend/retrieval.py', 'backend/main.py']})


def metric(rows):
    result = dict(n=len(rows))
    for k in (1, 5, 10):
        result[f'target_hit_at_{k}'] = sum(bool(set(r['top_ids'][:k]) & set(r['relevant_ids'])) for r in rows) / len(rows)
        result[f'target_recall_at_{k}'] = sum(len(set(r['top_ids'][:k]) & set(r['relevant_ids'])) / len(r['relevant_ids']) for r in rows) / len(rows)
    result['mrr_at_5'] = sum(next((1 / (i+1) for i, pid in enumerate(r['top_ids'][:5]) if pid in r['relevant_ids']), 0) for r in rows) / len(rows)
    return result


def quality(rows):
    return dict(overall=metric(rows), by_category={v: metric([r for r in rows if r['category'] == v]) for v in ['explicit', 'paraphrase']},
                by_book={v: metric([r for r in rows if r['book'] == v]) for v in ['论语', '史记', '礼记']})


class BigramBM25:
    """Experimental Chinese-character bigram BM25 + RRF(60); no fitted parameters."""
    def __init__(self, passages, normalize):
        import numpy as np
        import re
        self.normalize, self.re, self.np = normalize, re, np
        self.docs = [Counter(self.tokens(p['text'] + ' ' + p.get('note', ''))) for p in passages]
        self.lengths = np.array([sum(d.values()) for d in self.docs])
        self.avg = float(self.lengths.mean())
        self.df = Counter(t for d in self.docs for t in d)

    def tokens(self, text):
        return [s[i:i+2] for s in self.re.findall(r'[\u4e00-\u9fffA-Za-z0-9]+', self.normalize(text)) for i in range(max(0, len(s)-1))]

    def rank(self, question, dense):
        scores = self.np.zeros(len(self.docs))
        for token in set(self.tokens(question)):
            df = self.df[token]
            if not df:
                continue
            tf = self.np.array([d[token] for d in self.docs])
            idf = math.log(1 + (len(self.docs)-df+0.5)/(df+0.5))
            scores += idf * tf * 2.5 / (tf + 1.5 * (0.25 + 0.75*self.lengths/self.avg))
        # Only consider the same book-filtered candidate set as the real retriever.
        by_id = {p['id']: i for i, p in enumerate(self.passages)}
        lexical = sorted(dense, key=lambda p: (-scores[by_id[p['id']]], by_id[p['id']]))
        fused = {p['id']: 1/(60+i+1) for i, p in enumerate(dense)}
        for i, p in enumerate(lexical):
            if scores[by_id[p['id']]] > 0:
                fused[p['id']] += 1/(60+i+1)
        return sorted(dense, key=lambda p: -fused[p['id']])


def evaluate(threads):
    import torch
    from backend.retrieval import Retriever, normalize
    if threads:
        torch.set_num_threads(threads)
    cases = json.loads((ROOT / 'data/retrieval_eval.json').read_text(encoding='utf-8'))['items']
    passages = json.loads((ROOT / 'data/passages.json').read_text(encoding='utf-8'))
    retriever = Retriever(passages)
    start = time.perf_counter()
    retriever.search(cases[0]['question'])
    first_ms = (time.perf_counter()-start)*1000
    for q in cases[1:6]:
        retriever.search(q['question'])
    bm = BigramBM25(passages, normalize)
    bm.passages = passages
    rows, hybrid = [], []
    ordered = cases.copy()
    random.Random(20261207).shuffle(ordered)
    for n, q in enumerate(ordered):
        start = time.perf_counter()
        dense = retriever.search(q['question'], limit=len(passages))
        dense_ms = (time.perf_counter()-start)*1000
        start_lexical = time.perf_counter()
        fused = bm.rank(q['question'], dense)
        hybrid_ms = dense_ms + (time.perf_counter()-start_lexical)*1000
        base = {k: q[k] for k in ['id', 'topic', 'category', 'book', 'question', 'relevant_ids']}
        rows.append(dict(**base, top_ids=[p['id'] for p in dense[:10]], latency_ms=dense_ms))
        hybrid.append(dict(**base, top_ids=[p['id'] for p in fused[:10]], latency_ms=hybrid_ms))
        if (n+1) % 25 == 0:
            print(f'evaluated {n+1}/100 threads={torch.get_num_threads()}', flush=True)
    suffix = str(threads) if threads else 'default'
    save(f'quality-{suffix}.json', dict(environment=environment(), first_search_ms=first_ms,
         dense=quality(rows), hybrid=quality(hybrid),
         dense_latency=summary([r['latency_ms'] for r in rows]),
         hybrid_latency=summary([r['latency_ms'] for r in hybrid]), rows=rows, hybrid_rows=hybrid))
    print(json.dumps(dict(threads=torch.get_num_threads(), cold_ms=first_ms, quality=quality(rows)['overall'], latency=summary([r['latency_ms'] for r in rows])), ensure_ascii=False), flush=True)


def serve(port, threads, db):
    os.environ['CONFUCIUS_DB'] = db
    # A deliberate local-only sentinel, never used in a remote request.
    os.environ['DEEPSEEK_API_KEY'] = 'benchmark-local-stub-no-network'
    import torch
    import uvicorn
    from backend import main
    if threads:
        torch.set_num_threads(threads)

    async def mock_generate(question, evidence):
        pid = evidence[0]['id']
        return main.Generated(answer=f'本地性能测试固定回答 [{pid}]', citation_ids=[pid], insufficient=False), dict(model='LOCAL_BENCHMARK_STUB', input_tokens=0, output_tokens=0)

    main.generate = mock_generate

    @main.app.get('/_benchmark/status')
    def status():
        return dict(mode='REAL_RETRIEVAL_MOCK_GENERATION', threads=torch.get_num_threads())

    # The production static mount can mask routes appended after it.
    route = main.app.router.routes.pop()
    main.app.router.routes.insert(0, route)
    uvicorn.run(main.app, host='127.0.0.1', port=port, access_log=False, log_level='warning')


async def load(base_url, count=60, repeats=3):
    import httpx
    cases = json.loads((ROOT / 'data/retrieval_eval.json').read_text(encoding='utf-8'))['items']
    records, groups = [], []
    async with httpx.AsyncClient(base_url=base_url, timeout=60, trust_env=False,
                                limits=httpx.Limits(max_connections=40, max_keepalive_connections=40)) as client:
        status = (await client.get('/_benchmark/status')).json()
        first = time.perf_counter()
        response = await client.post('/api/chat', json={'question': cases[0]['question']})
        response.raise_for_status()
        cold_ms = (time.perf_counter()-first)*1000
        for q in cases[1:11]:
            (await client.post('/api/chat', json={'question': q['question']})).raise_for_status()
        # Alternating order reduces a systematic warm-up/temperature advantage.
        for repeat in range(repeats):
            levels = [1, 5, 10, 20] if repeat % 2 == 0 else [20, 10, 5, 1]
            for concurrency in levels:
                for endpoint in ['chat_mock_generation', 'passages_real']:
                    group = []
                    async def worker(worker_id):
                        for i in range(worker_id, count, concurrency):
                            q = cases[(i+repeat*17) % len(cases)]
                            started = time.perf_counter()
                            code, ok, error = 0, False, ''
                            try:
                                if endpoint == 'chat_mock_generation':
                                    response = await client.post('/api/chat', json={'question': q['question']})
                                else:
                                    response = await client.get('/api/passages', params={'book': q['book'], 'page_size': 10})
                                code = response.status_code
                                data = response.json()
                                ok = code == 200 and (data.get('status') == 'ok' and bool(data.get('citations')) if endpoint == 'chat_mock_generation' else bool(data.get('items')))
                                if not ok:
                                    error = str(data.get('detail', 'invalid_response'))[:100]
                            except Exception as exc:
                                error = type(exc).__name__
                            group.append(dict(repeat=repeat, concurrency=concurrency, endpoint=endpoint, query_id=q['id'], status_code=code, ok=ok,
                                              latency_ms=(time.perf_counter()-started)*1000, error=error))
                    started = time.perf_counter()
                    await asyncio.gather(*(worker(i) for i in range(concurrency)))
                    elapsed = time.perf_counter()-started
                    groups.append(dict(repeat=repeat, concurrency=concurrency, endpoint=endpoint, elapsed_s=elapsed,
                                       success_count=sum(r['ok'] for r in group), total=len(group),
                                       success_rps=sum(r['ok'] for r in group)/elapsed, latency=summary([r['latency_ms'] for r in group])))
                    records.extend(group)
                    print(json.dumps(groups[-1], ensure_ascii=False), flush=True)
    aggregates = []
    for endpoint in ['chat_mock_generation', 'passages_real']:
        for concurrency in [1, 5, 10, 20]:
            relevant = [r for r in records if r['endpoint']==endpoint and r['concurrency']==concurrency]
            durations = [g['elapsed_s'] for g in groups if g['endpoint']==endpoint and g['concurrency']==concurrency]
            aggregates.append(dict(endpoint=endpoint, concurrency=concurrency, requests=len(relevant), success_count=sum(r['ok'] for r in relevant),
                                   success_rate=sum(r['ok'] for r in relevant)/len(relevant),
                                   success_rps=sum(r['ok'] for r in relevant)/sum(durations), latency=summary([r['latency_ms'] for r in relevant]),
                                   errors=dict(Counter(r['error'] for r in relevant if not r['ok']))))
    return dict(status=status, first_http_chat_ms=cold_ms, measurement='Client loopback TCP time includes real dense retrieval, mock generation, citation checks, isolated SQLite writes and serialization. NOT real LLM throughput.',
                load_model='closed-loop fixed-worker finite workload; no think time; same machine client/server; not a sustained capacity claim',
                requests_per_level=count*repeats, groups=groups, aggregates=aggregates, records=records)


async def sustained_load(base_url, duration):
    import httpx
    cases = json.loads((ROOT / 'data/retrieval_eval.json').read_text(encoding='utf-8'))['items']
    records, groups = [], []
    async with httpx.AsyncClient(base_url=base_url, timeout=60, trust_env=False,
                                limits=httpx.Limits(max_connections=20, max_keepalive_connections=20)) as client:
        status = (await client.get('/_benchmark/status')).json()
        for q in cases[:11]:
            (await client.post('/api/chat', json={'question': q['question']})).raise_for_status()
        for repeat in range(2):
            group = []
            started = time.perf_counter()
            deadline = started + duration
            async def worker(worker_id):
                sequence = worker_id
                while time.perf_counter() < deadline:
                    q = cases[sequence % len(cases)]
                    sequence += 20
                    request_start = time.perf_counter()
                    code, ok, error = 0, False, ''
                    try:
                        response = await client.post('/api/chat', json={'question': q['question']})
                        code = response.status_code
                        data = response.json()
                        ok = code == 200 and data.get('status') == 'ok' and bool(data.get('citations'))
                        if not ok:
                            error = str(data.get('detail', 'invalid_response'))[:100]
                    except Exception as exc:
                        error = type(exc).__name__
                    group.append(dict(repeat=repeat, concurrency=20, endpoint='chat_mock_generation', query_id=q['id'], status_code=code, ok=ok,
                                      latency_ms=(time.perf_counter()-request_start)*1000, error=error))
            await asyncio.gather(*(worker(i) for i in range(20)))
            elapsed = time.perf_counter()-started
            groups.append(dict(repeat=repeat, elapsed_s=elapsed, requests=len(group), success_count=sum(r['ok'] for r in group),
                               success_rps=sum(r['ok'] for r in group)/elapsed, latency=summary([r['latency_ms'] for r in group])))
            records.extend(group)
            print('SUSTAINED', json.dumps(groups[-1], ensure_ascii=False), flush=True)
    return dict(status=status, duration_target_s=duration, concurrency=20, repeats=2,
                measurement='Real BGE retrieval + mock generation + real isolated SQLite, loopback TCP. Excludes real LLM.',
                requests=len(records), success_count=sum(r['ok'] for r in records),
                success_rate=sum(r['ok'] for r in records)/len(records),
                success_rps=sum(r['ok'] for r in records)/sum(g['elapsed_s'] for g in groups),
                latency=summary([r['latency_ms'] for r in records]),
                errors=dict(Counter(r['error'] for r in records if not r['ok'])), groups=groups, records=records)


def profile():
    from backend.retrieval import Retriever
    cases = json.loads((ROOT / 'data/retrieval_eval.json').read_text(encoding='utf-8'))['items']
    retriever = Retriever(json.loads((ROOT / 'data/passages.json').read_text(encoding='utf-8')))
    started = time.perf_counter()
    retriever.search(cases[0]['question'])
    cold = (time.perf_counter()-started)*1000
    for q in cases[1:11]:
        retriever.search(q['question'])
    rows = []
    for repeat in range(3):
        queries = cases.copy()
        random.Random(20261207+repeat).shuffle(queries)
        for q in queries:
            started = time.perf_counter()
            found = retriever.search(q['question'])
            rows.append(dict(repeat=repeat, query_id=q['id'], latency_ms=(time.perf_counter()-started)*1000, top_ids=[p['id'] for p in found]))
    # Check the real default top-5 path agrees with the evaluation's full ranking.
    quality_rows = json.loads((OUT / 'quality-default.json').read_text(encoding='utf-8'))['rows']
    expected = {q['id']: q['top_ids'][:5] for q in quality_rows}
    mismatches = [r for r in rows if r['top_ids'] != expected[r['query_id']]]
    result = dict(environment=environment(), first_search_ms=cold, scope='Actual unmodified Retriever.search(question, limit=5), three shuffled passes after warmup',
                  latency=summary([r['latency_ms'] for r in rows]), ranking_mismatches=len(mismatches), rows=rows)
    save('profile.json', result)
    print(json.dumps({k:v for k,v in result.items() if k!='rows'}, ensure_ascii=False), flush=True)


def http_benchmark(threads, duration=0):
    import httpx
    suffix = str(threads) if threads else 'default'
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    db = OUT / f'http-{suffix}-{time.time_ns()}.db'
    logpath = OUT / f'server-{suffix}.log'
    with logpath.open('w', encoding='utf-8') as logfile:
        proc = subprocess.Popen([sys.executable, '-u', '-X', 'utf8', __file__, 'serve', '--port', str(port), '--threads', str(threads), '--db', str(db)],
                                cwd=ROOT, stdout=logfile, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic()+90
            while True:
                if proc.poll() is not None:
                    raise RuntimeError(logpath.read_text(encoding='utf-8'))
                try:
                    with httpx.Client(trust_env=False, timeout=1) as c:
                        if c.get(f'http://127.0.0.1:{port}/_benchmark/status').status_code == 200:
                            break
                except httpx.HTTPError:
                    pass
                if time.monotonic() > deadline:
                    raise TimeoutError('benchmark server startup')
                time.sleep(0.25)
            if duration:
                save(f'sustained-{suffix}.json', asyncio.run(sustained_load(f'http://127.0.0.1:{port}', duration)))
            else:
                save(f'http-{suffix}.json', asyncio.run(load(f'http://127.0.0.1:{port}')))
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def run():
    for threads in (0, 4):
        subprocess.run([sys.executable, '-u', '-X', 'utf8', __file__, 'evaluate', '--threads', str(threads)], cwd=ROOT, check=True)
        http_benchmark(threads)
    result = {name: json.loads((OUT / name).read_text(encoding='utf-8')) for name in ['quality-default.json', 'quality-4.json', 'http-default.json', 'http-4.json']}
    # Raw request rows stay available as both JSON and CSV.
    for name in ['http-default.json', 'http-4.json']:
        with (OUT / name.replace('.json', '.csv')).open('w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=result[name]['records'][0].keys())
            writer.writeheader()
            writer.writerows(result[name]['records'])
    save('summary.json', {name: {k: v for k, v in value.items() if k not in ['records', 'rows', 'hybrid_rows', 'groups']} for name, value in result.items()})
    print('COMPLETE: artifacts/benchmark/summary.json', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['evaluate', 'serve', 'http', 'run', 'profile', 'sustained'])
    parser.add_argument('--threads', type=int, default=0)
    parser.add_argument('--port', type=int, default=18765)
    parser.add_argument('--db', default=str(OUT / 'local.db'))
    parser.add_argument('--duration', type=float, default=30)
    args = parser.parse_args()
    if args.mode == 'evaluate':
        evaluate(args.threads)
    elif args.mode == 'serve':
        serve(args.port, args.threads, args.db)
    elif args.mode == 'http':
        http_benchmark(args.threads)
    elif args.mode == 'profile':
        profile()
    elif args.mode == 'sustained':
        http_benchmark(args.threads, args.duration)
    else:
        run()
