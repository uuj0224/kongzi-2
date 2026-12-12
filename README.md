# 孔子问答 · 第一期

基于原典和史传的可追溯问答系统。Vue 3 + TypeScript + Element Plus / FastAPI / SQLite / BGE 中文向量检索 / DeepSeek API。

问答设定：用户以孔子弟子的身份请教，智能体以孔子的口吻引用或结合文献回答，温和启发，并联系具体困惑给出建议。角色为 AI 模拟，原文引用、史传记述和现代延伸解读分别标明；资料不足时不编造言论或经历。

「名句漫画」有独立入口 `/#comics`。选读五则《论语》原句，浏览器会按对应分镜即时画出三格情景，点击「换一幅画」可更换构图。问答中的引用和文库中的每条原文都提供「生成漫画」，会把完整原文、篇章和出处带入漫画页。原文漫画会从原文中提取连续章句作为画面主题，分镜文案标明原文场景；本地画面是基于原文语境的情景演绎。每则都能查看典籍原文，或带着名句返回对话页请教夫子。本地绘制无需模型密钥。要启用「用 AI 绘制」，在后端 `.env` 中填写 `COMIC_IMAGE_API_KEY` 后重启服务。兼容的图片服务可通过 `COMIC_IMAGE_BASE_URL`、`COMIC_IMAGE_MODEL` 和 `COMIC_IMAGE_SIZE` 配置，须支持返回 base64 图像的 Images API。仅点击 AI 绘制才会调用云端，画幅保留在当前页面会话中。

## 快速启动

需要 Python 3.11+（本机验证使用 3.13）、Node.js 20.19+ 或 22.12+、建议 16GB 内存。首次安装和下载嵌入模型需要网络。

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

在 `.env` 中填写**新生成的** `DEEPSEEK_API_KEY`，不要将其提交到仓库。可设置 `DEEPSEEK_MODEL`、`DEEPSEEK_BASE_URL` 与 `EMBEDDING_MODEL`。默认使用 `deepseek-flash`，非思考模式。API 按实际用量计费。

```sh
python scripts/import_data.py
python -m backend.index
cd frontend
npm ci
npm run build
cd ..
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

打开 http://127.0.0.1:8000 。第一次建立索引会从 Hugging Face 下载 `BAAI/bge-small-zh-v1.5`；可预先下载模型，并将 `EMBEDDING_MODEL` 设置为本地目录。如 Hugging Face 连接持续失败，可选运行 `python scripts/download_model.py` 从 ModelScope 固定版本下载并校验相同模型，下载完整后自动采用本地模型。模型或知识库变更后须重新运行 `python -m backend.index`。

开发模式：后端同上，另一个终端在 `frontend` 运行 `npm run dev`，浏览器打开 http://127.0.0.1:5173 。`/api` 自动代理到 8000 端口。

没有 Key 或索引时，原文浏览、来源查看和历史记录仍可用，问答会明确提示配置问题，不生成模拟答案。索引与模型缓存准备完成后，原文浏览和本地检索不需要远程模型服务；生成答案需要联网。

## 写入排队控制

每个服务进程默认最多接受 256 项未完成写入，包含等待中和当前批次中的任务。通过 `.env` 中的 `WRITE_QUEUE_CAPACITY` 设置正整数容量，`WRITE_QUEUE_TIMEOUT` 设置有限正数排队秒数，默认 5 秒，修改后重启服务。

容量耗尽时立即返回 HTTP 503，排队超时也返回 HTTP 503，响应包含 `Retry-After: 1`。超时或取消的待执行任务由写线程清理后释放容量。写入开始执行后，请求继续等待提交结果。关闭服务时完成已接受的有效写入并释放连接。

## 验证

```sh
python -m pytest backend -q
cd frontend
npm run build
```

精确的本机验证版本保存在 `requirements.lock.txt`（Python 3.13 / macOS arm64）。可选浏览器验收：安装 `playwright` 后运行 `python scripts/browser_qa.py`，使用本机 Google Chrome，仅检查桌面浏览器。

测试使用明确的模型替身，不产生 API 费用；真实问答需要自行配置新密钥。接口文档：http://127.0.0.1:8000/docs 。

## 回答质量测评

诊断集位于 `data/answer_eval.json`，共 30 题，覆盖经典释义、史传事实、说话者归属、现代情境、资料边界和提示注入。题目及预期由 AI 基于当前知识库编写，独立专家复核待完成。每次运行记录代码、题集和知识库指纹。

```sh
# 本地检索基线，包含既有 100 问和新诊断集的目标文献命中检查
python -X utf8 scripts/answer_eval.py
# 使用 .env 中的模型配置运行 30 次真实生成，按实际用量计费
python -X utf8 scripts/answer_eval.py --live
# 也可显式指定环境文件
python -X utf8 scripts/answer_eval.py --live --env-file /path/to/.env
# 填完该运行目录中的逐题复核后，校验评分并汇总通过率
python -X utf8 scripts/answer_eval.py --summarize-review artifacts/answer-quality/运行目录
```

结果写入独立的 `artifacts/answer-quality/` 运行目录。`results.json` 保存逐题证据、原始生成、展示答案和自动检查，`summary.json` 汇总目标文献命中及状态判断，`review.json` 按正确性、证据支持、归属、实用性和角色边界记录 0–2 分复核。逐题语义评分需要对照实际证据填写。每次运行使用独立测评数据库，服务错误会停止后续生成并保留已完成结果。

首轮真实测评、逐题评分和改进优先级见 [回答质量测评报告](docs/回答质量测评_2026-12-10.md)。

## 知识库

- 《论语》二十篇全文，按资料底本章次编号。
- 《史记》孔子世家、仲尼弟子列传全文，按最长约 460 字分段。
- 《礼记》学记、礼运、仲尼燕居、孔子闲居、儒行选篇全文。
- 80 条项目整理释义，明确标记为待教师复核，不冒充权威译注。
- 《孔子家语》仅作为候选下载，当前底本正文与注释混杂，暂不入库。

数据来源、固定提交号和 SHA-256 在 `data/sources.json`。来源及使用边界见 [资料来源说明](docs/资料来源说明.md)。

## 使用范围

单机单用户课设；每次提问独立检索；显式使用《书名》时先限制资料范围，再按向量相似度排序。不支持省略上下文的连续追问。引用编号有效仅证明出处存在，不代表已自动验证整段回答的真实性。一期依靠提示词说明证据不足，已增加首轮回答质量诊断测评。自动阈值拒答属于二期。

模型 Key 只保存在后端环境；不接受前端传入服务地址或 Key。模型出错时不保存半条问答，输入采用参数化 SQL，模型文本采用 Vue 文本插值，不渲染 HTML。默认仅监听本机；不包含公网鉴权、多租户或公开部署配置。

[两期建设方案](docs/孔子问答系统_两期建设方案.md) · [一期验收与演示](docs/一期验收.md)

## 界面交付范围

浏览器打开项目即可使用。桌面横向阅读三格漫画，窄屏下三格按故事顺序纵排。

## 前端维护

项目已安装 Impeccable 4.8.0，技能入口 `.agents/skills/impeccable/SKILL.md`，后续对话可继续使用。桌面交互补充检查：安装可选的 Playwright 后，运行 `python scripts/frontend_qa.py`；脚本需要本机 Chrome、已启动的服务、已就绪的模型配置以及至少一条已保存的回答，用于检查引用与复制功能。异常请求由测试拦截，不调用付费模型。

## 展览式桌面界面

当前界面采用顶部导航与历史抽屉、完整孔子读书画卷、专注问答阅读及篇章目录。示例问题只填入输入框，点击「向夫子请教」或按回车后发送。桌面回归命令为 `python scripts/exhibition_qa.py`（旧的两个 QA 入口转发到该脚本）；需要已启动的服务和至少一条带引用的已有会话。异常请求由测试拦截。设计记录见 `PRODUCT.md`、`DESIGN.md` 及 `docs/展览式前端设计说明.md`。

界面评审修复回归：`python scripts/refinement_qa.py`。需要本机 Chrome、Playwright 和已启动的服务；使用隔离浏览器及模拟历史，拦截全部模型请求，不改动已保存问答。覆盖草稿保护、历史检索、原文提问准备、分页与释义折叠、回答段落、出处失败重试、停止等待及无障碍状态，截图与检查结果保存在 `artifacts/refined-*.png`、`artifacts/refinement-checks.json`。
