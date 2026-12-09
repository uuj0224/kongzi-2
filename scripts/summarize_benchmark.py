"""Independently recompute metric totals and export the measured Markdown report."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import statistics

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'artifacts/benchmark'


def read(name):
    return json.loads((OUT / name).read_text(encoding='utf-8-sig'))


def run():
    q, q4 = read('quality-default.json'), read('quality-4.json')
    http, http4 = read('http-default.json'), read('http-4.json')
    profile, sustained, hardware = read('profile.json'), read('sustained-default.json'), read('hardware.json')
    dataset = json.loads((ROOT / 'data/retrieval_eval.json').read_text(encoding='utf-8'))
    assert len(dataset['items']) == 100 and len({r['topic'] for r in dataset['items']}) == 50
    assert len({r['question'] for r in dataset['items']}) == 100
    assert hashlib.sha256((ROOT/'data/retrieval_eval.json').read_bytes()).hexdigest() == q['environment']['dataset_sha256']
    corpus = {r['id']:r for r in json.loads((ROOT/'data/passages.json').read_text(encoding='utf-8'))}
    for case in dataset['items']:
        assert case['relevant_ids'] and set(case['relevant_ids']) <= corpus.keys()
    # Different implementation of the reported metrics, using per-query contributions.
    for rows, metrics in [(q['rows'], q['dense']['overall']), (q['hybrid_rows'], q['hybrid']['overall'])]:
        assert len(rows) == 100 and len({r['id'] for r in rows}) == 100
        recall, hits, rr = [], [], []
        for row in rows:
            gold = set(row['relevant_ids'])
            selected = row['top_ids'][:5]
            recall.append(sum(pid in gold for pid in selected)/len(gold))
            hits.append(any(pid in gold for pid in selected))
            ranks = [rank for rank,pid in enumerate(selected,1) if pid in gold]
            rr.append(1/min(ranks) if ranks else 0)
        assert abs(statistics.mean(recall)-metrics['target_recall_at_5']) < 1e-12
        assert abs(statistics.mean(hits)-metrics['target_hit_at_5']) < 1e-12
        assert abs(statistics.mean(rr)-metrics['mrr_at_5']) < 1e-12
    assert profile['ranking_mismatches'] == 0
    assert q['dense'] == q4['dense']
    for result in (http, http4):
        assert len(result['records']) == 1440
        for aggregate in result['aggregates']:
            rows = [r for r in result['records'] if r['endpoint']==aggregate['endpoint'] and r['concurrency']==aggregate['concurrency']]
            assert len(rows)==180==aggregate['requests']
            assert sum(r['ok'] for r in rows)==aggregate['success_count']
    assert sustained['requests']==len(sustained['records'])
    assert sustained['success_count']==sum(r['ok'] for r in sustained['records'])
    assert abs(sustained['success_rps']-sustained['success_count']/sum(g['elapsed_s'] for g in sustained['groups'])) < 1e-9
    baseline = {r['concurrency']:r for r in http['aggregates'] if r['endpoint']=='chat_mock_generation'}
    four = {r['concurrency']:r for r in http4['aggregates'] if r['endpoint']=='chat_mock_generation'}
    quality_rows = []
    for title, section in [('全部', 'overall'), ('直接提问', 'explicit'), ('白话转述', 'paraphrase')]:
        dense = q['dense']['overall'] if section=='overall' else q['dense']['by_category'][section]
        hybrid = q['hybrid']['overall'] if section=='overall' else q['hybrid']['by_category'][section]
        quality_rows.append(f"| {title} | {dense['n']} | {dense['target_hit_at_5']:.1%} | {dense['target_recall_at_5']:.1%} | {hybrid['target_hit_at_5']:.1%} | {hybrid['target_recall_at_5']:.1%} |")
    table = []
    for c, r in baseline.items():
        table.append(f"| {c} | {r['requests']} | {r['success_rate']:.1%} | {r['latency']['p50_ms']:.1f} | {r['latency']['p95_ms']:.1f} | {r['success_rps']:.1f} |")
    d, h = q['dense']['overall'], q['hybrid']['overall']
    doc = f'''# 孔子问答：检索与本地服务实测

实测日期：2026-12-07。环境：{hardware['cpu'].strip()}，{hardware['physical_cores']} 核 / {hardware['logical_processors']} 逻辑处理器，系统可见内存 {hardware['memory_gib']} GiB，Windows，Python 3.11.16，CPU 推理。BGE-small-zh-v1.5 固定版本、FP32；PyTorch 默认 16 个推理线程，单 Uvicorn 进程，客户端和服务端位于同一台电脑。

## 结论与适用范围

原版在自建 100 问诊断集上的目标文献 Recall@5 为 {d['target_recall_at_5']:.1%}，Hit@5 为 {d['target_hit_at_5']:.1%}，MRR@5 为 {d['mrr_at_5']:.4f}。真实 Top-5 检索预热后 300 次调用，P50 为 {profile['latency']['p50_ms']:.1f} ms，P95 为 {profile['latency']['p95_ms']:.1f} ms。

20 并发、两轮各 30 秒的本地 HTTP 测试共完成 {sustained['requests']} 次请求，成功 {sustained['success_count']} 次，合计吞吐 {sustained['success_rps']:.1f} 请求/秒，P95 为 {sustained['latency']['p95_ms']:.1f} ms。此路径包括真实 BGE 检索、引用编号校验、隔离 SQLite 写入与 HTTP 传输，但生成步骤为立即返回固定文本的测试替身。因此这些数据只代表本地服务链路，不代表 DeepSeek 完整问答的并发、延迟或回答质量。当前没有 DeepSeek 密钥，未进行真实生成性能测试，未产生模型 API 费用。

## 检索质量与原型对比

评测集包含 50 个主题、每个主题两种问法，共 100 问；《论语》60 问、《史记》20 问、《礼记》20 问。题目与证据锚点由 AI 阅读现有原文后编写，在观察检索结果前生成并固定。相关 ID 为指定典籍中包含该锚点的所有段落。未由独立人工或古籍专家复核，标注不穷尽全部合理出处；两种问法也并非独立样本。已有整理释义参与检索，可能使基于相同资料编写的问题得分偏高。结果应称“自建诊断集目标文献召回”，不能等同于开放场景总体召回或答案准确率。

Hit@5：前五条中至少出现一个标注目标的查询比例。Recall@5：逐题计算前五条找回的标注目标数 / 该题标注目标总数，再取宏平均。MRR@5：前五条中首个标注目标排名倒数的平均值。因部分题有多个目标段落，Hit@5 与 Recall@5 不相等。

| 子集 | 问题数 | 原版 Hit@5 | 原版 Recall@5 | 融合 Hit@5 | 融合 Recall@5 |
|---|---:|---:|---:|---:|---:|
{chr(10).join(quality_rows)}

实验原型为中文字符二元组 BM25（k1=1.5、b=0.75）与 BGE 稠密检索按 RRF（k=60）等权融合，沿用原版显式书名筛选。未在该集合上搜索超参数。总体 Recall@5 增加 {(h['target_recall_at_5']-d['target_recall_at_5'])*100:.1f} 个百分点，MRR@5 从 {d['mrr_at_5']:.4f} 变为 {h['mrr_at_5']:.4f}；白话转述 Recall@5 从 79% 下降为 78%，因此暂不建议直接替换生产检索。该原型只存在于基准脚本，没有接入应用后端。

原版 Recall@10 为 {d['target_recall_at_10']:.1%}，Hit@10 为 {d['target_hit_at_10']:.1%}。增加候选数能找回更多标注目标，但不等于最终回答变好；下一步可以用 Top-10 候选加重排序，在另行标注并冻结的独立测试集上验证。

融合实验的全候选排序耗时均值为 {q['hybrid_latency']['mean_ms']:.1f} ms，稠密排序为 {q['dense_latency']['mean_ms']:.1f} ms。这两项为了融合会返回全部候选，不能与默认 Top-5 路径混用；生产路径延迟以独立的 300 次 profile 结果为准。

## 原版延迟

默认 `Retriever.search(question, limit=5)`，10 次预热后，100 个诊断问题随机打乱运行 3 轮，共 300 次。均值 {profile['latency']['mean_ms']:.1f} ms，P50 {profile['latency']['p50_ms']:.1f} ms，P95 {profile['latency']['p95_ms']:.1f} ms，P99 {profile['latency']['p99_ms']:.1f} ms。300 次检索的前五名与质量评测结果一致，无排序差异。包含归一化、模型编码、向量打分、筛选与结果组装，不含网络、生成和数据库写入。

独立新进程中的首次检索（含延迟导入、模型和索引加载）为 {profile['first_search_ms']/1000:.2f} 秒；操作系统文件缓存未清空，不能称为机器完全冷启动。应用启动时预热可把该成本前置，但不减少总加载成本。

## 短轮次 HTTP 并发

原版真实检索 + 固定生成替身，单机环回 TCP，连接复用、无思考时间、闭环固定工作协程。每个并发档位 3 轮、每轮 60 次，共 180 次；下一轮反转并发档位顺序，问题序列在所有配置之间一致。不同档位之间顺序执行，延迟从客户端发出请求计到读取并验证完整响应，包含 SQLite 写入。没有使用服务端在写库之前计算的 `elapsed_ms` 代替客户端计时。

| 并发数 | 请求数 | 成功率 | P50 / ms | P95 / ms | 成功请求/秒 |
|---:|---:|---:|---:|---:|---:|
{chr(10).join(table)}

这些是短轮次数据，不能宣称系统最大容量或生产环境 SLA。原版 5 至 20 并发的吞吐基本不再增长，但尾延迟升高，与检索全局锁覆盖整个 search 的串行队列特征一致。

## 20 并发持续负载确认

同一模型和原版代码，两个连续阶段，每阶段至少 30 秒发出请求，再等待在途请求完成；分母包含最后的排空时间。共 {sustained['requests']} 次，成功率 {sustained['success_rate']:.1%}，吞吐 {sustained['success_rps']:.1f} 请求/秒，P50 {sustained['latency']['p50_ms']:.1f} ms，P95 {sustained['latency']['p95_ms']:.1f} ms，P99 {sustained['latency']['p99_ms']:.1f} ms。该有限时长内没有错误不代表错误概率为零，也不代表多用户真实模型调用的稳定性。

## 优化措施与验证状态

1. **已测原型：关键词与向量融合。** 本集合总体目标 Recall@5 从 84% 到 87.5%，但白话转述下降；需独立标注与测试，不能只报告总体增益。
2. **已测参数：16 线程降为 4 线程。** 质量结果相同，但短轮次 20 并发吞吐从 {baseline[20]['success_rps']:.1f} 降为 {four[20]['success_rps']:.1f} 请求/秒，P95 从 {baseline[20]['latency']['p95_ms']:.1f} 升为 {four[20]['latency']['p95_ms']:.1f} ms。本机没有支持该调整的收益证据，保留原版；两组顺序运行，系统负载和温度未控制，不能仅据此断言线程数有确定因果影响。
3. **待实施：模型与索引启动预热。** 首次检索存在数秒加载成本，适合前置到 readiness 之前；需要重新测首次用户请求和启动时间。
4. **待实施：检索批处理。** 保留模型访问的安全边界，在有界队列中合并短时间到达的多条问题编码，比较吞吐与等待成本。不能直接删锁后宣称支持高并发。
5. **待实施：生成客户端复用与限流。** 当前每次生成新建 AsyncOpenAI；可复用连接池，增加并发信号量、有限队列及超时统计。由于没有密钥，本轮无法测远程生成收益。
6. **待实施：流式回答。** 可改善首字等待，需要适配现有 JSON、引用校验与失败恢复；首字延迟与完整回答延迟必须分别记录。

## 可用于简历的表述

“建立覆盖 50 个主题、100 种问法的自建典籍检索诊断集，测得原版目标文献 Recall@5 为 84%、Hit@5 为 87%；实现 BM25＋BGE＋RRF 融合检索实验原型，诊断集 Recall@5 提升 3.5 个百分点，同时识别白话子集回退；完成本地真实检索与 HTTP 压测，预热后检索 P95 为 {profile['latency']['p95_ms']:.1f} ms，20 并发下真实检索＋模拟生成链路吞吐约 {sustained['success_rps']:.1f} 请求/秒。”

上述说法必须保留“自建诊断集”和“模拟生成”范围。不要写“人工标注 100 题”“已优化生产系统”“LLM 50 QPS”“端到端问答延迟 20ms”或“回答准确率 87.5%”。

## 复现与证据

```powershell
# 在项目根目录运行；脚本只在本机临时端口启动隔离服务，不调用远程模型。
.\\.venv\\Scripts\\python.exe -u -X utf8 scripts/download_model.py
.\\.venv\\Scripts\\python.exe -u -X utf8 -m backend.index
# 保留既有 data/retrieval_eval.json；只有修改题库时才重新生成。
.\\.venv\\Scripts\\python.exe -u -X utf8 scripts/benchmark.py run
.\\.venv\\Scripts\\python.exe -u -X utf8 scripts/benchmark.py profile
.\\.venv\\Scripts\\python.exe -u -X utf8 scripts/benchmark.py sustained --duration 30
.\\.venv\\Scripts\\python.exe -u -X utf8 scripts/summarize_benchmark.py
```

- `data/retrieval_eval.json`：完整题目、原文证据、标注目标及局限。
- `scripts/make_benchmark_cases.py`：50 主题与双问法的可检查定义。
- `scripts/benchmark.py`：实测、融合原型、隔离 HTTP 服务和并发负载脚本。
- `artifacts/benchmark/quality-default.json`、`quality-4.json`：逐题排名、指标、模型与代码指纹。
- `artifacts/benchmark/profile.json`：真实 Top-5 检索 300 次原始计时。
- `artifacts/benchmark/http-default.json`、`http-4.json` 及同名 CSV：全部短轮次请求、错误和各组统计。
- `artifacts/benchmark/sustained-default.json`：持续负载的全部请求与分阶段统计。
- `artifacts/benchmark/hardware.json`：硬件信息。
- `artifacts/benchmark/validation.json`：独立重算校验结果。

题库 SHA-256：`{q['environment']['dataset_sha256']}`。语料 SHA-256：`{q['environment']['corpus_sha256']}`。原始运行未配置 GPU、检索结果缓存或 ANN。基准数据库全部位于 artifacts/benchmark，未写入用户历史库。
'''
    destination = ROOT / 'docs/性能实测_2026-12-07.md'
    destination.write_text(doc, encoding='utf-8')
    validation = dict(status='passed', queries=100, topics=50, corpus_passages=len(corpus),
                      independently_recomputed=['target_hit_at_5', 'target_recall_at_5', 'mrr_at_5', 'HTTP_success_counts', 'sustained_success_rps'],
                      profile_ranking_mismatches=profile['ranking_mismatches'], total_short_http_requests=2880,
                      sustained_requests=sustained['requests'], warnings=['AI-authored non-exhaustive qrels', 'Mock LLM in HTTP workloads', 'Finite single-machine test'])
    (OUT/'validation.json').write_text(json.dumps(validation, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(validation, ensure_ascii=False))
    print(destination)


if __name__ == '__main__':
    run()
