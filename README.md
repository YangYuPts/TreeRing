# TreeRing · 人生时间线记录系统

> 一个自托管、AI 驱动的人生经历记录系统。通过对话采集回忆，AI 主动提问、异步抽取结构化事件、维护跨会话记忆，最终形成可浏览、可检索、可修正的个人时间线。

**当前状态：设计阶段。** 架构文档已定稿至 v0.2，代码尚未开始（按 [PROJECT.md](PROJECT.md) §11 阶段零推进）。下面的接口与目录结构是**目标形态**，不是已实现的功能。

---

## 为什么做这个

记日记的门槛是"今天写什么"，而回忆真正的难点是"想不起来该问自己什么"。

TreeRing 的出发点是三件事：

- **降低记录门槛** —— AI 主动提问，用户只需要回答，不需要组织语言。
- **降低整理成本** —— 对话自动抽取为结构化事件，原文完整保留以便追溯。
- **让回忆可达** —— 语义检索 + 时间线上下文回放，而不是一列孤立条目。

## 核心原则

这些是架构的宪法，任何功能设计不得违背（完整版见 [PROJECT.md](PROJECT.md) §2）：

| # | 原则 |
|---|---|
| P1 | 后端只暴露纯 RESTful JSON API，网页 / 鸿蒙 / AstrBot 是平级消费者 |
| P2 | 时间线是数据层原生结构，不是事后生成的视图 |
| P3 | 原文只追加不修改；AI 抽取的事件可人工修正，并保留修正历史 |
| P4 | 离线优先 + 服务端权威（LWW），不做实时协同 |
| P5 | 异步管道：提交记录立即返回 `202`，抽取在后台 Worker 完成 |
| P6 | 数据模型与展示无关，同一份事实可投影成时间线、图谱、聊天卡片 |
| P7 | 向量只是缓存，可随时删除并从原文全量重算 |

## 技术栈

| 层面 | 选型 |
|---|---|
| 后端 | Python 3.12 · FastAPI · 进程内 asyncio 队列 |
| 存储 | SQLite（WAL）+ sqlite-vec |
| AI | 可替换的 `AIProvider` 抽象：OpenAI 兼容 / Ollama / Fake |
| Embedding | Qwen3-Embedding-8B GGUF Q4_K_M（4096 维，独立部署） |
| 客户端 | Web PWA（React/Svelte）· 鸿蒙（先 Web 嵌入）· AstrBot 插件 |
| 部署 | Docker Compose + Caddy（仓库提供容器文件，开发期不依赖 Docker） |

## 目录结构

```text
TreeRing/
├── PROJECT.md          # 架构文档（数据模型、API 契约、路线图）
├── DECISIONS.md        # 决策记录：每定一件事追加一行，写清理由
├── .env.example        # 环境变量模板（复制为 .env）
├── LICENSE             # AGPL-3.0
├── app/                # FastAPI 入口、路由、Pydantic 模型   ← 待建
├── pipeline/           # 异步 Worker、抽取、时间解析、向量化  ← 待建
├── models/             # 数据库 schema、迁移、sqlite-vec 表   ← 待建
├── ai/                 # 提供商抽象层与各实现                ← 待建
├── fakes/              # 假 AI：固定脚本 + 录制样本           ← 待建
├── scripts/            # reembed_all、smoke_vec 等运维脚本    ← 待建
├── tests/              # 单元 / 集成 / 录制样本回归           ← 待建
└── data/               # SQLite 文件（gitignore）
```

## 快速开始（暂不可用）

开发环境与启动方式将在阶段零完成后补全。落地的目标形态是：

```bash
uv sync                                  # 安装依赖（Python 3.12）
cp .env.example .env                     # 生成 AUTH_TOKEN 后填入
uv run uvicorn app.main:app --reload     # http://127.0.0.1:8000
```

## 文档

- [PROJECT.md](PROJECT.md) —— 架构文档：数据模型、API 规格、AI 管道、路线图
- [DECISIONS.md](DECISIONS.md) —— 决策记录：定了什么、为什么这么定、还有哪些未决

## 隐私

这是一个人生经历记录系统，数据敏感度极高，因此：

- **默认本地优先**：不配置云端 AI 时，数据不会发送到任何外部服务。
- **数据出网透明**：`/api/v1/meta` 会返回当前 AI 提供商以及是否会把数据发出本机；README 与 UI 同样会标注。
- **密钥不入库**：所有密钥只存在于环境变量或 `secrets.env`，`.gitignore` 覆盖全部密钥文件，pre-commit 计划接入 `detect-secrets`。
- **日志不含原文**：日志只记录请求元信息、管道步骤与耗时，不打印用户原文。

## 维护者模式

本项目首先是为维护者自己使用而开发的，路线图以实际使用情况为准。

**Issue 与 PR 欢迎，但不承诺响应时间，也不承诺合并。** 如果你的需求与本项目的方向不一致，更推荐 fork 一份自己改——AGPL 允许你这么做。

## 许可

[AGPL-3.0](LICENSE)。如果你修改后以网络服务的形式提供给别人使用，需要公开修改后的源码。
