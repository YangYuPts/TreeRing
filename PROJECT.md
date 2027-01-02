# 人生时间线记录系统 — 开发文档 v0.3

> 变更说明：v0.3（2027-01-02）按仓库实际实现同步——阶段零、阶段一、阶段二主体与阶段三 PWA 已完成；补齐多提供商设置（OpenAI 兼容 / Anthropic / Gemini / Ollama / Fake，主对话 + 多级回退 + embedding）、用户数据导出导入（仅数据 / 完整备份 + 可选加密）、回收站、关联确认、话题与朋友式主动提问、聊天式首页、叙事章节与故事打磨、访问令牌迁入设置与各页视觉统一等实现说明；更新实际目录结构、表结构（迁移 002–009）、API 与路线图，并列出待完善项。v0.2 曾决定：完全使用 DeepSeek Harness 开发；后端 + AstrBot 插件优先；README 采用维护者模式；Embedding 选型定为 Qwen3-Embedding-8B GGUF Q4_K_M；假 AI 先行。

---

## 1. 项目概述

### 1.1 定位
一个自托管、AI 驱动的人生经历记录系统。通过对话方式采集用户的人生经历，由 AI 主动提问、异步抽取结构化事件、维护跨会话记忆，最终形成可浏览、可检索、可修正的个人时间线。

### 1.2 核心价值
- **降低记录门槛**：AI 主动提问，用户不需要想“写什么”。
- **降低整理成本**：对话自动抽取为结构化事件，原文保留可追溯。
- **让回忆可达**：语义检索 + 时间线上下文回放，而非孤立条目列表。

### 1.3 开源协议
AGPL-3.0。保证衍生服务开源，与自托管/隐私价值观一致。

### 1.4 隐私承诺
- 默认本地优先：不配置云端 AI 时不向任何外部服务发送数据。
- 数据出网透明：README 与 UI 显式标注哪些数据会发送至 AI 提供商。
- API 密钥只存于服务器 `.env`（`TREERING_KEY_<ID>` / `AI_API_KEY`），由设置页写入或手动配置；永不入库、不入仓；只有**加密的完整备份**才会带出密钥。

### 1.5 维护者模式
本项目首先为维护者本人使用而开发，路线图以维护者的实际使用为准。Issue 与 PR 欢迎，但不承诺响应时间与合并。README 第一天即写明此立场。

---

## 2. 核心设计原则

以下原则是架构决策的宪法，任何功能设计不得违背。

**P1 — 后端只暴露纯 RESTful JSON API。**
不为任何端写专属逻辑。网页版、鸿蒙版、AstrBot 插件是三个平级消费者，共享同一套 API 契约。

**P2 — 时间线是数据层原生结构，不是事后生成的视图。**
每条记录携带结构化时间与实体信息。AI 整理的本质是持续从 `entries` 抽取、更新 `events` 和关系，而非每次重读全文。

**P3 — 原文永远保留，抽取结果可修正。**
`entries` 只追加不修改。AI 抽取的 `events` 允许用户手动编辑，保留修正历史。AI 记错却不可改，信任会崩塌。

**P4 — 离线优先 + 服务端权威。**
客户端本地缓存，写入先落本地再异步推后端。冲突以服务端时间戳为准（LWW）。不做实时协同。

**P5 — 异步管道，API 不阻塞。**
LLM 调用耗时秒级到数十秒。提交记录后 API 立即返回 202，后台 Worker 异步完成抽取与写入。

**P6 — 展示无关的数据模型。**
表结构服务于“原始事实”，不服务于某个端的展示形态。鸿蒙时间线、Web 图谱都是对同一份数据的投影。

**P7 — 向量是缓存，不是数据源。**
`vec_entries` / `vec_events` 可在任何时候删除并从原文全量重算。原文与结构化事件必须独立于任何 embedding 模型存在。embedding 生成逻辑必须幂等、可全量重跑。

---

## 3. 技术架构

### 3.1 技术选型

| 层面 | 选型 | 理由 |
|---|---|---|
| 后端框架 | Python 3.12 + FastAPI | AI 生态成熟，异步原生支持，自托管部署简单 |
| 数据库 | SQLite（WAL 模式）+ sqlite-vec | 单文件零运维，进程内嵌无额外内存开销，向量检索原生支持 |
| 异步任务 | SQLite 持久化 `pipeline_jobs` + 进程内唤醒 + 后台轮询 | 任务重启后可恢复、失败可退避重试，个人规模无需 Redis |
| AI 接入 | 可替换 provider 组合：OpenAI 兼容（DeepSeek/OpenAI/Moonshot/百炼/智谱/硅基流动/OpenRouter/Groq/xAI/Mistral/LM Studio/自定义）、Anthropic 原生、Gemini 原生、Ollama 原生，以及开发用 Fake；主对话 + 多级回退对话 + embedding | 设置页增删改即时生效，切换地址/模型无需重启 |
| Embedding | 开发期本机 Ollama `qwen3-embedding:0.6b`（1024 维）；目标 Qwen3-Embedding-8B（4096 维，独立部署） | 详见第 6.5 节与 DECISIONS.md |
| 部署 | `deploy/install.sh` + systemd + uvicorn（默认 `127.0.0.1:8000`）；Docker Compose / Caddy HTTPS 反代尚未落地 | 先满足单机自托管；容器与反代待部署阶段补 |
| 网页前端 | 原生 HTML + CSS + 原生 JS，零构建；`common.js` 共享层 + PWA（manifest、service worker） | 零安装成本、迭代最快，作为鸿蒙混合开发跳板 |
| 鸿蒙前端 | ArkTS 原生 或 Taro on Harmony | 先验证 Web 版再决定路线 |
| AstrBot | Python 插件（Star），调后端 REST API | 平级消费者，独立进程 |
| 开发工具 | DeepSeek Harness（全程） | 插件化心智模型与 AstrBot 同构；接入路径现成 |

### 3.2 系统拓扑

```
┌─────────────┐  ┌─────────────┐  ┌─────────────┐
│   网页版     │  │   鸿蒙版     │  │ AstrBot插件  │
│  (PWA)      │  │  (未开始)    │  │  (Python)   │
└──────┬──────┘  └──────┬──────┘  └──────┬──────┘
       └────────────────┼────────────────┘
                        │ REST JSON（HTTPS 反代待部署；本地/同机为 127.0.0.1:8000）
                        ▼
              ┌──────────────────┐        ┌──────────────────────────────┐
              │  FastAPI 后端     │───────▶│ 对话 AI：云端（DeepSeek 等）  │
              │  ├─ API 层        │        │ 或本机 Ollama / LM Studio     │
              │  ├─ 管道 Worker   │        ├──────────────────────────────┤
              │  └─ AI 管道       │───────▶│ 嵌入：本机 Ollama             │
              └────────┬─────────┘        │ qwen3-embedding:0.6b（1024）  │
                       ▼                  └──────────────────────────────┘
              ┌──────────────────┐
              │ SQLite + sqlite-vec│
              └──────────────────┘
```

### 3.3 目录结构

```
TreeRing/
├── PROJECT.md / DECISIONS.md / README.md / LICENSE   # 文档均在仓库根目录（无 docs/ 目录）
├── pyproject.toml / uv.lock / .env.example
├── app/
│   ├── main.py config.py auth.py errors.py ids.py dbaccess.py attempt_limit.py
│   ├── settings_store.py vendors.py model_listing.py models_catalog.py
│   ├── chapters.py chat_engine.py topics.py story.py trash.py timeutil.py
│   ├── backup_crypto.py data_transfer.py reembed.py
│   ├── routers/   entries events timeline chat topics search links trash
│   │              settings data tasks meta chapters health
│   ├── schemas/   entries events chat search
│   └── static/    index.html app.js style.css common.js
│                  chat.* topics.* settings.* trash.* chapter.*
│                  manifest.webmanifest sw.js icons/icon-192.png icon-512.png
├── pipeline/      worker.py extractor.py followup.py links.py merge.py
├── ai/            bundle.py openai_compat.py anthropic.py gemini.py ollama.py
├── fakes/         fake_provider.py   # fixtures/ 录制样本尚未建立（待完善）
├── models/        db.py vector.py migrations/001_init.sql … 009_topic_suggestions.sql
├── scripts/       reembed_all.py smoke_vec.py pack_astrbot_plugin.py
├── integrations/astrbot/astrbot_plugin_treering/   # AstrBot v4 插件 0.3.0
├── deploy/        install.sh README.md treering.service
├── tests/         26 个测试文件、146 条测试（2027-01-02）
└── data/          SQLite 文件与 backups/（gitignore）
```

---

## 4. 数据模型

### 4.1 设计要点
- `entries` 只追加，永不修改（P3）。
- `events` 可由 AI 创建、用户修正，保留修正历史。
- 时间字段采用双轨：`start_time`（精确时间戳）+ `time_precision`（精确度）+ `time_raw`（原文时间表述）。
- **`events` 是唯一存储单位**，`entries` 是其原始来源；「故事」只是基于事件与章节的**阅读视图**，不存储新的事实（`story_views` 仅作叙事缓存，可随时重建）。
- 「章节」分两种：`period`（时期，如「2024 年冬」）与 `theme`（主题，如「家庭」「健康」「职业」），事件可同时归属两者。
- 所有表使用全局唯一 ID（UUID v7，按时间有序，利于索引）。
- 向量表视为可丢弃缓存（P7）。
- 删除为软删除：`entries` / `events` 带 `deleted_at`，进回收站，保留期内可恢复或到期物理删除。
- 写入幂等：`entries.idempotency_key`（唯一部分索引）；任务状态持久化在 `pipeline_jobs`，重启后自动重跑，失败按指数退避重试。
- 读写分离：所有写操作用同一条写连接串行执行（`BEGIN IMMEDIATE`），读请求使用独立只读连接（`app/dbaccess.py`）。
- 用户设置（非敏感）存 `app_settings`，密钥只存 `.env`（`TREERING_KEY_<ID>` / `AI_API_KEY`）；向量缓存元信息（模型名、维度）存 `vec_meta`。

### 4.2 表结构

#### entries — 原始记录
```sql
CREATE TABLE entries (
    id            TEXT PRIMARY KEY,          -- UUID v7
    content       TEXT NOT NULL,             -- 用户原话，只追加
    created_at    TEXT NOT NULL,             -- ISO 8601，服务端时间
    source_channel TEXT NOT NULL,            -- 'web' | 'harmony' | 'astrbot'
    session_id    TEXT,                      -- 所属对话会话
    device_id     TEXT,                      -- 客户端标识（可选）
    metadata      JSON,                      -- 扩展字段（端侧信息等）
    deleted_at    TEXT,                      -- 回收站（002）；非空表示已软删除
    idempotency_key TEXT                     -- 客户端去重键（007）
);
CREATE INDEX idx_entries_created ON entries(created_at);
CREATE INDEX idx_entries_session ON entries(session_id);
CREATE UNIQUE INDEX idx_entries_idempotency
    ON entries(idempotency_key) WHERE idempotency_key IS NOT NULL;
```

#### events — 结构化事件
```sql
CREATE TABLE events (
    id            TEXT PRIMARY KEY,
    title         TEXT NOT NULL,             -- 简短标题
    description   TEXT,                      -- 展开描述
    start_time    TEXT,                      -- ISO 8601，可空
    end_time      TEXT,                      -- 可空
    time_precision TEXT NOT NULL DEFAULT 'unknown',
                  -- 'exact' | 'day' | 'month' | 'year' | 'range' | 'unknown'
    time_raw      TEXT,                      -- 原文时间表述（"去年冬天"）
    location      TEXT,
    status        TEXT NOT NULL DEFAULT 'active',
                  -- 'active' | 'user_edited' | 'merged' | 'deleted'
    confidence    REAL,                      -- AI 抽取置信度 0-1
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    revision      INTEGER NOT NULL DEFAULT 1,
    deleted_at    TEXT                       -- 回收站（005）
);
CREATE INDEX idx_events_start ON events(start_time);
CREATE INDEX idx_events_status ON events(status);
CREATE INDEX idx_events_deleted ON events(deleted_at);
```

#### event_revisions — 事件修正历史（P3）
```sql
CREATE TABLE event_revisions (
    id            TEXT PRIMARY KEY,
    event_id      TEXT NOT NULL REFERENCES events(id),
    snapshot      JSON NOT NULL,             -- 修改前完整快照
    changed_by    TEXT NOT NULL,             -- 'ai' | 'user'
    created_at    TEXT NOT NULL
);
CREATE INDEX idx_revisions_event ON event_revisions(event_id);
```

#### entities — 人物/地点/物品
```sql
CREATE TABLE entities (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    entity_type   TEXT NOT NULL,             -- 'person' | 'place' | 'object' | 'org' | 'other'
    aliases       JSON,                      -- 别名数组
    description   TEXT,
    created_at    TEXT NOT NULL
);
CREATE INDEX idx_entities_type ON entities(entity_type);
CREATE INDEX idx_entities_name ON entities(name);
```

#### event_entities — 事件与实体关联
```sql
CREATE TABLE event_entities (
    event_id      TEXT NOT NULL REFERENCES events(id),
    entity_id     TEXT NOT NULL REFERENCES entities(id),
    role          TEXT,                      -- 'participant' | 'location' | 'subject' 等
    PRIMARY KEY (event_id, entity_id)
);
```

#### event_entries — 事件来源条目（可追溯）
```sql
CREATE TABLE event_entries (
    event_id      TEXT NOT NULL REFERENCES events(id),
    entry_id      TEXT NOT NULL REFERENCES entries(id),
    PRIMARY KEY (event_id, entry_id)
);
```

#### timeline_links — 事件间关系
```sql
CREATE TABLE timeline_links (
    id            TEXT PRIMARY KEY,
    from_event_id TEXT NOT NULL REFERENCES events(id),
    to_event_id   TEXT NOT NULL REFERENCES events(id),
    relation_type TEXT NOT NULL,             -- 'caused' | 'precedes' | 'part_of' | 'contrast' | 'related'
    description   TEXT,
    evidence      TEXT,                      -- 支撑该关系的原话片段（可追溯）
    confidence    REAL,
    status        TEXT NOT NULL DEFAULT 'proposed',  -- 'proposed' | 'confirmed' | 'rejected'
    created_by    TEXT NOT NULL DEFAULT 'ai',        -- 'ai' | 'user'
    created_at    TEXT NOT NULL,
    decided_at    TEXT                       -- 用户确认/拒绝的时间（008）
);
CREATE INDEX idx_links_from ON timeline_links(from_event_id);
CREATE INDEX idx_links_to ON timeline_links(to_event_id);
CREATE INDEX idx_links_status ON timeline_links(status);
CREATE INDEX idx_links_created ON timeline_links(created_at);
```

#### topics — 话题图谱（主动提问引擎用）
```sql
CREATE TABLE topics (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,             -- '童年' | '大学' | '职业转折' 等
    parent_id     TEXT REFERENCES topics(id),
    status        TEXT NOT NULL DEFAULT 'unexplored',
                  -- 'unexplored' | 'partial' | 'covered' | 'paused'
    coverage_score REAL DEFAULT 0,           -- 0-1，覆盖度估算
    last_probed_at TEXT,                     -- 上次被提问时间
    metadata      JSON,
    created_at    TEXT                       -- 008 补列
);
```

#### topic_probes — 提问记录（避免重复提问）
```sql
CREATE TABLE topic_probes (
    id            TEXT PRIMARY KEY,
    topic_id      TEXT NOT NULL REFERENCES topics(id),
    question      TEXT NOT NULL,             -- 实际提出的问题
    asked_at      TEXT NOT NULL,
    answered      INTEGER DEFAULT 0,         -- 是否得到有效回答
    entry_id      TEXT REFERENCES entries(id)
);
CREATE INDEX idx_probes_topic ON topic_probes(topic_id);
```

#### chapters — 章节（时期 + 主题）
```sql
CREATE TABLE chapters (
    id            TEXT PRIMARY KEY,
    kind          TEXT NOT NULL,             -- 'period' | 'theme'
    name          TEXT NOT NULL,             -- '2024 年冬' | '家庭' | '健康'
    parent_id     TEXT REFERENCES chapters(id),
    time_start    TEXT,                      -- 时期章节的起止
    time_end      TEXT,
    summary       TEXT,
    coverage_score REAL DEFAULT 0,           -- 0-1，章节覆盖度估算
    status        TEXT NOT NULL DEFAULT 'active',  -- 'active' | 'archived'
    created_at    TEXT NOT NULL,
    updated_at    TEXT                       -- 007；用于故事指纹
);
CREATE INDEX idx_chapters_kind ON chapters(kind);
```

#### event_chapters — 事件与章节的归属
```sql
CREATE TABLE event_chapters (
    event_id      TEXT NOT NULL REFERENCES events(id),
    chapter_id    TEXT NOT NULL REFERENCES chapters(id),
    role          TEXT NOT NULL DEFAULT 'member',   -- 'period' | 'theme'
    PRIMARY KEY (event_id, chapter_id)
);
CREATE INDEX idx_event_chapters_chapter ON event_chapters(chapter_id);
```

#### story_views — 阅读视图缓存（可丢弃）
```sql
-- 故事 = 事件集合的阅读视图；不是事实来源，清空后可从事件重建（P7 精神）
CREATE TABLE story_views (
    id            TEXT PRIMARY KEY,          -- 由事件集合推导的稳定 ID
    chapter_id    TEXT REFERENCES chapters(id),
    event_ids     TEXT NOT NULL,             -- JSON 数组
    title         TEXT,
    narrative     TEXT,                      -- AI 打磨后的叙事（仅优化表达，不增事实）
    fingerprint   TEXT NOT NULL UNIQUE,      -- 事件集合 + 内容的指纹
    created_at    TEXT NOT NULL
);
```

#### followup_sessions — 追问会话
```sql
CREATE TABLE followup_sessions (
    id            TEXT PRIMARY KEY,
    entry_id      TEXT NOT NULL REFERENCES entries(id),
    event_ids     TEXT,                      -- JSON，本次追问围绕的事件
    questions     TEXT NOT NULL,             -- JSON 数组 [{text, target}]
    asked_count   INTEGER NOT NULL DEFAULT 0,
    short_answers INTEGER NOT NULL DEFAULT 0, -- 连续短答计数（004）
    status        TEXT NOT NULL DEFAULT 'open',   -- 'open' | 'closed' | 'dismissed'
    stop_reason   TEXT,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);
CREATE INDEX idx_followups_entry ON followup_sessions(entry_id);
-- 一个 entry 同时只允许一个 open 会话（008）
CREATE UNIQUE INDEX idx_followup_open_entry
    ON followup_sessions(entry_id) WHERE status = 'open';
```

#### 阶段零至阶段二新增表（迁移 002–009）
```sql
-- 002 pipeline_failures：失败日志（人工排查用）
CREATE TABLE pipeline_failures (
    id TEXT PRIMARY KEY, entry_id TEXT NOT NULL, stage TEXT, error TEXT NOT NULL,
    created_at TEXT NOT NULL, retried_at TEXT, retry_count INTEGER NOT NULL DEFAULT 0
);

-- 003 app_settings：非敏感设置（value 为 JSON）：providers / roles / ui / trash / proactive
CREATE TABLE app_settings (
    key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL
);

-- 006 chat_messages：聊天式首页的历史对话（entries 仍是唯一事实来源）
CREATE TABLE chat_messages (
    id TEXT PRIMARY KEY,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    question TEXT,              -- 助手追问的 JSON：{"text","target"}
    entry_id TEXT,              -- 用户消息对应的 entry
    created_at TEXT NOT NULL
);

-- 007 pipeline_jobs：持久化任务（重启可恢复、可退避重试）
CREATE TABLE pipeline_jobs (
    id TEXT PRIMARY KEY, entry_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',   -- queued | running | done | failed
    attempts INTEGER NOT NULL DEFAULT 0, next_retry_at TEXT, last_error TEXT,
    events_created INTEGER NOT NULL DEFAULT 0, entities_created INTEGER NOT NULL DEFAULT 0,
    merged_count INTEGER NOT NULL DEFAULT 0, followup_id TEXT,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

-- 007 vec_meta：向量缓存对应的模型名与维度（换模型即使同维度也触发重建）
CREATE TABLE vec_meta (
    kind TEXT PRIMARY KEY, model TEXT, dim INTEGER, indexed_at TEXT
);

-- 008 topic_events：话题与事件的聚合关系（只做聚合与浏览，不改写事件）
CREATE TABLE topic_events (
    topic_id TEXT NOT NULL REFERENCES topics(id),
    event_id TEXT NOT NULL REFERENCES events(id),
    source TEXT NOT NULL DEFAULT 'user',     -- 'user' | 'suggestion'
    created_at TEXT NOT NULL,
    PRIMARY KEY (topic_id, event_id)
);

-- 009 topic_suggestions：AI 归纳主题与用户忽略过的建议（规则候选实时计算，不落库）
CREATE TABLE topic_suggestions (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'ai_theme',   -- 'ai_theme' | 'open_thread' | 'time_gap' | 'dismissed'
    reason TEXT,
    source TEXT NOT NULL DEFAULT 'ai',
    event_ids TEXT,                          -- JSON 数组
    status TEXT NOT NULL DEFAULT 'pending',  -- 'pending' | 'accepted' | 'dismissed'
    created_at TEXT NOT NULL,
    decided_at TEXT
);
```

#### vec_entries / vec_events — 向量虚拟表（sqlite-vec）
```sql
-- 通过 sqlite-vec 扩展创建；维度为配置项，不硬编码
CREATE VIRTUAL TABLE vec_entries USING vec0(
    entry_id TEXT PRIMARY KEY,
    embedding FLOAT[4096]                    -- 当前默认 Qwen3-Embedding-8B 原生维度
);
CREATE VIRTUAL TABLE vec_events USING vec0(
    event_id TEXT PRIMARY KEY,
    embedding FLOAT[4096]
);
```
维度由设置页中 embedding 提供商的维度（或旧配置 `EMBED_DIM`）控制，建表 SQL 由程序生成；`vec_meta` 记录当前模型名与维度。模型或维度变化时，保存设置/启动会自动重建虚拟表并标记待重算，再运行 `scripts/reembed_all.py` 全量重算（`--status` 只查看状态）（P7）。开发期使用 `qwen3-embedding:0.6b`（1024 维），上线前切换为 8B（4096 维，见 §6.5）。

### 4.3 实体关系图（文字版）

```
chapters(period/theme) ──< event_chapters >── events ──< event_entities >── entities
                                               ├──< event_revisions
                                               └──< timeline_links >── events
events ──< event_entries >── entries
events ──> story_views（阅读视图缓存，可丢弃）
followup_sessions ── entries
entries ──< vec_entries
events  ──< vec_events
topics  ──< topic_probes >── entries
```

---

## 5. 后端 API 规格

### 5.1 通用约定
- 基础路径：`/api/v1`（例外：健康检查 `GET /health`、`GET /healthz` 无前缀且免认证；静态页面与 `/manifest.webmanifest`、`/sw.js` 在根路径）
- 认证：`Authorization: Bearer <token>`（长期 token，存于 `.env`）
- 请求/响应：`application/json; charset=utf-8`
- 时间格式：ISO 8601（`2026-12-03T10:00:00+08:00`）
- 错误响应：`{ "error": { "code": "...", "message": "..." } }`
- 异步操作返回 `202 Accepted` + 任务 ID
- 幂等：`POST /entries` 支持请求体 `idempotency_key` 或请求头 `Idempotency-Key`（最长 128 字符）

### 5.2 端点清单

#### 记录（entries）
| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/entries` | 提交一条记录，返回 202 + entry_id，异步抽取（支持幂等键） |
| GET | `/entries` | 分页列表（`?limit=&offset=&source_channel=`） |
| GET | `/entries/{id}` | 单条详情，含关联事件 ID |
| DELETE | `/entries/{id}` | 软删除，进入回收站（保留期内可恢复） |

**POST /entries 请求体**
```json
{
  "content": "去年冬天我妈住院那阵子，我每天下班都往医院跑",
  "source_channel": "web",
  "session_id": "sess_xxx",
  "client_created_at": "2026-12-03T10:00:00+08:00",
  "idempotency_key": "可选：客户端去重键"
}
```
**响应 202**
```json
{ "entry_id": "uuid", "task_id": "task_xxx", "status": "accepted" }
```
同一个 `idempotency_key`（或 `Idempotency-Key` 请求头）重复提交不会新建记录，而是返回原来的 `entry_id` 与最近的任务；AstrBot 或网络重试因此不会产生重复记忆。

#### 事件（events）
| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/events` | 列表（`?start_after=&start_before=&entity_id=&status=`） |
| GET | `/events/{id}` | 详情，含来源条目、关联实体、修正历史 |
| PATCH | `/events/{id}` | 用户修正（触发 revision 快照） |
| GET | `/events/{id}/context` | 前后相邻事件（上下文回放） |
| DELETE | `/events/{id}` | 删除事件（软删除进入回收站；保留期内可恢复，到期物理删除） |

> 重复事件的合并由追问/回答合并流程自动完成（`pipeline/merge.py`，被吸收的事件置为 `status='merged'`），当前没有 `POST /events/{id}/merge` 路由。

**PATCH /events/{id} 请求体**（部分字段）
```json
{
  "title": "母亲住院",
  "start_time": "2025-12-01T00:00:00+08:00",
  "time_precision": "month",
  "status": "user_edited"
}
```

#### 回收站（trash）
| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/trash` | 已删除的事件与原始记录，含剩余保留天数 |
| POST | `/trash/events/{id}/restore` | 恢复事件（重新挂回章节、补向量） |
| POST | `/trash/entries/{id}/restore` | 恢复原始记录 |
| DELETE | `/trash/events/{id}` | 立即彻底删除事件 |
| DELETE | `/trash/entries/{id}` | 立即彻底删除原始记录 |
| POST | `/trash/purge` | 手动清理已过期内容 |

保留天数存于 `app_settings` 的 `trash.retention_days`（默认 30 天，`0` 表示永不自动清理），后台每小时清理一次过期内容。

#### 时间线（timeline）
| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/timeline` | 时间线视图（`?order=desc&cursor=&limit=&year=&chapter_id=&entity_id=`） |
| GET | `/timeline/range` | 指定时间段（`?from=&to=`） |

`year`（**按用户时区的年份**）、`chapter_id`、`entity_id` 三个筛选可组合，作用于分页与 `total/range` 统计；响应用 `filters` 回显当前筛选条件。用户时区存于 `app_settings` 的 `ui.timezone`（默认 `Asia/Shanghai`）。

`start_time` 为空的事件不会被丢掉：首屏（未筛选、未翻页）会把它们作为「时间待定」区追加在结果末尾，条目带 `time_unknown: true`。

**GET /timeline 响应**
```json
{
  "items": [
    {
      "event_id": "uuid",
      "title": "母亲住院",
      "start_time": "2025-12-01T00:00:00+08:00",
      "time_precision": "month",
      "summary": "每日下班探视",
      "entity_names": ["母亲"],
      "time_unknown": false,
      "chapters": [
        { "id": "uuid", "kind": "period", "name": "2025 年冬" },
        { "id": "uuid", "kind": "theme", "name": "家庭" }
      ]
    }
  ],
  "next_cursor": "cursor_xxx",
  "total": 37,
  "range": { "oldest": "2019-03-01T00:00:00+00:00", "newest": "2025-12-01T00:00:00+00:00" },
  "updated_at": "2025-12-03T08:00:00+00:00",
  "timezone": "Asia/Shanghai",
  "filters": { "year": 2025, "chapter_id": "uuid", "entity_id": null }
}
```
`total/range/updated_at` 供页面做概览（共多少件、覆盖哪些年、最近更新），与分页无关，每次请求都返回全量统计。

#### 章节（chapters）
| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/chapters` | 章节列表（`?kind=period\|theme`），含事件数 |
| GET | `/chapters/{id}` | 章节详情与事件列表 |
| GET | `/chapters/{id}/story` | 章节故事；`?refresh=true` 无视缓存重写 |

故事由章节里的事件合成，存 `story_views` 作缓存：事件改过或增删后指纹变化，下次访问自动重写；模型不可用时退化为「按时间把标题连起来」。

#### 对话交互（chat）——聊天式记录 + 记录后追问
| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/chat/say` | 聊天入口：`{content}` 落为 `entries` 并入队抽取，同步返回 AI 回应与至多一个追问 |
| GET | `/chat/messages` | 对话历史（`?limit=1..200`，默认 50），聊天页加载时用 |
| POST | `/chat/open` | 打开应用时主动开场：先用 `topics.select_next` 选出本次方向（未完成线索 / AI 主题 / 未探索话题 / 空白年份 / 冷启动），再生成问候 + 一个问题；6 小时内聊过则返回空；响应带 `focus` |
| POST | `/chat/proactive` | 供 AstrBot 等外部端调用的主动开场（`{record?}`，默认 true）：同样走 `select_next` 方向 + 朋友式提示词，返回 `{greeting, question, focus, resumed, recorded}`；`record=true` 时写入 `chat_messages`，由调用方负责推送 |
| POST | `/chat/start` | 传入 `entry_id`，基于该条记录的信息缺口生成追问；无缺口则直接收尾 |
| POST | `/chat/message` | 回答当前问题（`{session_id, content}`）：内容写入 `entries` 并走抽取管道，返回下一问或收尾 |
| POST | `/chat/close` | 关闭会话（`{session_id, reason?}`），记录停止原因 |

**POST /chat/say 响应**
```json
{
  "entry_id": "uuid",
  "task_id": "task_...",
  "reply": "我记下了，谢谢你愿意说这些。",
  "question": { "text": "是在哪家医院？", "target": "place" },
  "created_at": "2026-12-05T12:25:58.125+00:00"
}
```
`question` 可为 `null`（信息已够或用户不想深聊）。`reply` 与 `question` 同时写入 `chat_messages`，聊天页刷新后仍可见。

**POST /chat/start 请求体**
```json
{ "entry_id": "uuid" }
```
**响应**
```json
{
  "session_id": "uuid",
  "status": "open",
  "question": "是哪家医院？",
  "questions": [{ "text": "是哪家医院？", "target": "place" }],
  "context_event_ids": ["evt_a"]
}
```
无缺口、用户表示不想继续或已达上限时：`status="closed"`、`question=null`，并带一句 `closing` 收尾。

**POST /chat/message 响应**
```json
{
  "session_id": "uuid",
  "status": "open",
  "question": "那阵子工作上受影响吗？",
  "reply_to": "entry_id"
}
```

#### 关联确认（links）
| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/links?status=proposed` | 列出关联（可按 `proposed/confirmed/rejected` 过滤，`?limit=`） |
| POST | `/links/{id}/accept` | 确认关联（`proposed → confirmed`） |
| POST | `/links/{id}/reject` | 忽略关联（`proposed → rejected`），同一 from/to/relation 不再提议 |

#### 话题（topics）
| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/topics` | 话题列表（含 `event_count`、来源） |
| GET | `/topics/{id}` | 话题详情与该话题下的事件 |
| GET | `/topics/suggestions` | 候选话题建议（未完成线索 / AI 归纳主题 / 空白年份 / 实体 / 章节主题 / 关键词 / 冷启动，带 `kind`、`reason`、`event_ids`，`?limit=`） |
| POST | `/topics/suggestions/dismiss` | 忽略一条建议（`{name}` 或 `{suggestion_id}`），之后不再出现 |
| POST | `/topics` | 创建话题（`{name, source?, event_ids?}`），同名 409 |
| POST | `/topics/{id}/attach` | 把一个事件挂到话题（`{event_id}`） |

**GET /topics/suggestions 响应**
```json
{
  "items": [
    {
      "name": "医院",
      "kind": "entity",
      "source": "entity",
      "reason": "提到过「医院」的 3 件事，可以串起来看看",
      "event_count": 3,
      "event_ids": ["uuid1", "uuid2", "uuid3"]
    }
  ]
}
```

#### 检索（search）
| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/search/semantic` | 语义检索（`{"query","limit":10,"scope":"both"\|"entries"\|"events"}`） |
| POST | `/search/keyword` | 关键词检索（`{"query","limit":20}`），`LIKE` 兜底 |

**POST /search/semantic 响应**
```json
{
  "query": "住院那段日子",
  "items": [
    {
      "kind": "event",
      "id": "uuid",
      "title": "母亲住院",
      "description": "每天下班去医院陪护",
      "start_time": "2024-12-20T00:00:00+00:00",
      "end_time": null,
      "time_precision": "month",
      "distance": 0.12
    },
    {
      "kind": "entry",
      "id": "uuid",
      "content": "去年冬天我妈住院……",
      "source_channel": "web",
      "created_at": "2024-12-20T12:00:00+00:00",
      "distance": 0.18
    }
  ]
}
```
`kind` 为 `entry`（原始记录）或 `event`（结构化事件），按 cosine 距离升序；已删除/已合并的事件与已删除的 entry 不参与。**待完善**：结果暂不带前后文“上下文回放”字段（单事件的相邻事件可用 `GET /events/{id}/context`），路线图阶段一的该验收项尚未完成。

#### 系统
| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health`、`/healthz` | 健康检查（**无 `/api/v1` 前缀、无需认证**；返回 `{status,name,version}`） |
| GET | `/api/v1/meta` | 版本、配置状态（AI 提供商、embedding 模型与维度、时区、向量缓存状态） |
| GET | `/api/v1/tasks/{task_id}` | 任务状态（持久化在 `pipeline_jobs`，进程重启后仍可查） |
| POST | `/api/v1/tasks/{id}/retry` | 重试失败任务（重置退避计时并重新入队） |

#### 设置（settings）
| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/settings` | 读取用户设置（提供商列表、角色绑定、主动提问等） |
| PATCH | `/settings` | 部分更新设置（提供商/角色/主动提问/回收站/界面） |
| GET | `/settings/models` | 可选的模型目录（DeepSeek 内置 + 本机 Ollama 探测） |
| POST | `/settings/models/available` | 传 `{type, base_url, api_key?}`，现场读取该账号可用的模型列表（供设置页下拉选择） |
| POST | `/settings/test-chat` | 测试对话（可传 `provider_id` 只测某条提供商） |
| POST | `/settings/test-embedding` | 测试嵌入（同上，返回维度） |
| GET | `/settings/env-name` | 该提供商 Key 会写入的 `.env` 变量名 |

#### 数据（data）
| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/data/export?scope=data\|full` | 不加密导出为 JSON 附件（**绝不含 API Key**）。`data`（默认）：仅用户记忆数据，文件名 `treering-backup-YYYYmmdd-HHMMSS.json`；`full`：用户记忆数据 + 全部模型设置值（不含密钥），文件名 `treering-full-backup-YYYYmmdd-HHMMSS.json` |
| POST | `/data/export` | 带可选密码的导出，请求体 `{"scope": "data"\|"full", "password": "..."}`。有密码：整份备份用 AES-256-GCM 加密（PBKDF2-SHA256，60 万次迭代，随机盐与 nonce，信封 `format: treering-export-encrypted`），`full` 时把 `TREERING_KEY_*` / `AI_API_KEY` 一并写入再加密，文件名 `treering-*-YYYYmmdd-HHMMSS.encrypted.json`；密码少于 6 位返回 400 `invalid_password`。无密码（或空串）：等同 GET，不加密且不含 API Key |
| POST | `/data/import?scope=data\|full` | 覆盖导入。请求体是明文备份本身，或 `{"backup": <备份或加密信封>, "password": "<可选>"}`；加密信封必须带正确密码（缺失/错误返回 400 `invalid_backup_password`，数据不动）。同一客户端（按 IP）连续输错 5 次后锁定 15 分钟：返回 429 `too_many_attempts` 与 `Retry-After`（秒），锁定期间即使密码正确也拒绝；成功解密或冷却结束后计数清零。`data`：只替换用户数据（可导入完整备份，忽略其中的设置与密钥），模型设置与 API Key 保持不变；`full`：同时恢复设置与密钥（只接受 `scope=full` 的备份；备份里没有密钥时保留当前 API Key，响应 `secrets_restored=false`）。流程：解密 → 校验 → 停 worker → 自动备份当前状态 → 事务替换 → 重启并后台重建向量 |

导出文件结构：`{"format": "treering-export", "version": 1, "scope": "data"|"full", "exported_at": "...", "app_version": "...", "tables": {表名: [行...]}}`。`tables` 包含 `entries` / `entities` / `events` / `chapters` / `event_chapters` / `event_entries` / `event_entities` / `event_revisions` / `timeline_links` / `topics` / `topic_events` / `topic_probes` / `followup_sessions` / `chat_messages` / `story_views`；**不含**向量缓存与 `pipeline_jobs` / `pipeline_failures`。`full` 额外带 `"settings": {"values": {配置项: 值}, "secrets": {"变量名": 明文密钥}}`（配置项对应 `app_settings` 的 providers / roles / ui / trash / proactive；密钥为 `.env` 中的 `TREERING_KEY_*` 与 `AI_API_KEY`）；但**只有加密导出的完整备份**才有 `secrets`，未加密导出（GET 或 POST 不带密码）没有 `secrets` 字段。加密文件结构：`{"format": "treering-export-encrypted", "version": 1, "exported_at": "...", "kdf": "pbkdf2-sha256", "iterations": 600000, "cipher": "aes-256-gcm", "salt": "...", "nonce": "...", "ciphertext": "..."}`（盐/nonce/密文为 base64，AAD 绑定算法参数）；解密后得到上面的明文结构，再走同样校验。导入会清空任务队列，并清空 `vec_entries` / `vec_events` 后由后台任务重嵌入。

完整导入的校验与安全约束：`settings.values` 未知配置项、非法值（时区、回收站天数、主动提问频率、提供商类型/角色引用）、`settings.secrets` 变量名不匹配 `AI_API_KEY` / `TREERING_KEY_*` 均返回 400，且数据、设置、`.env` 都不变。完整导入恢复设置后会重建模型 bundle 并应用时区；嵌入维度或模型变化时自动重建向量表。

导入响应：`{"ok": true, "scope": "data"|"full", "file_scope": "...", "settings_restored": bool, "imported_at": "...", "counts": {表名: 行数}, "backup_file": "backups/pre-import-<时间戳>.json", "reembed": "started"}`。文件缺表、含未知字段、值不是标量、未知 `scope` 或写入时外键冲突都会返回 400（`invalid_export` / `invalid_backup_scope`），且当前数据保持不变。

**设置项（v2：多提供商 + 角色绑定）**
```json
{
  "providers": [
    {
      "id": "deepseek-main",
      "kind": "chat",                    // 'chat' | 'embedding'
      "type": "deepseek",                // 见下方供应商类型
      "name": "DeepSeek",
      "base_url": "https://api.deepseek.com",
      "model": "deepseek-chat",
      "enabled": true,
      "params": { "temperature": 0.7, "max_tokens": 2048, "timeout": 60 },
      "note": ""
    }
  ],
  "roles": { "chat_primary": "deepseek-main", "chat_fallbacks": [], "embedding": "qwen-emb" },
  "proactive": { "trigger": "on_open", "limit": 1 },
  "ui": { "confirm_delete": true, "timezone": "Asia/Shanghai" },
  "trash": { "retention_days": 30 }
}
```
只有 `roles` 指向的提供商会进入调用链；每条提供商的 Key 单独写 `.env` 的
`TREERING_KEY_<ID>`（接口只回显末四位），切换模型/地址即时生效，无需重启。

**供应商类型（`app/vendors.py` 预设）**

| 协议 | 类型 |
|---|---|
| OpenAI 兼容 | `deepseek` `openai` `moonshot` `qwen`（百炼兼容模式）`zhipu` `siliconflow` `openrouter` `groq` `xai` `mistral` `lmstudio` `openai_compat` |
| Anthropic 原生 | `anthropic` |
| Gemini 原生 | `gemini` |
| Ollama 原生 | `ollama` |
| 开发 | `fake` |

设置页切换类型时会自动带出该供应商的默认 Base URL；填好 Key 后点「读取模型」，
后端按协议调用 `GET /models`（OpenAI 兼容）、`/api/tags`（Ollama）、`/v1/models`
（Anthropic）、`/v1beta/models`（Gemini）并返回下拉选项，不需要手写模型 ID。

---

## 6. AI 管道设计

### 6.1 管道流程

新 `entry` 提交后，异步 Worker 以持久化任务（`pipeline_jobs`）处理：

```
entry 入队（job: queued）
  → [1]+[2] 时间解析 + 事件抽取（extractor 一次调用产出事件与实体；时间提示由规则解析给出）
  → [3] 实体识别与链接（按名称 + 别名匹配已有实体，必要时新建，写 event_entities）
  → 单事务写入：events / event_entries / entities / event_entities / event_chapters（章节归属）
  → 事务提交后按序派生（失败会让任务重试，均幂等）：
       · 追问回答合并（仅追问会话的回答；见 §7.4）
       · [5] 向量化（vec_entries / vec_events）
       · [4] 关系提议（_propose_links → timeline_links，status='proposed'）
       · [6] 话题状态更新 + AI 主题建议（节流）
  → job: done（失败写 last_error 并按退避重试，5 次后 failed）
```

> 说明：Worker 抽取完成后**不会**自动创建 followup 会话（D074）；追问只能由时间线「写一件新事」弹窗（`/chat/start`）或聊天入口 `/chat/say` 按需产生。

### 6.2 各步骤规格

**[1] 时间解析**
- 输入：`entry.content` + `entry.created_at`
- 处理：调用 LLM 将相对时间（“去年冬天”“上个月”“我 18 岁那年”）解析为绝对时间区间，输出 `start_time`、`end_time`、`time_precision`、`time_raw`。
- 输出：结构化时间候选列表。
- 失败兜底：精度标记为 `unknown`，保留 `time_raw` 原文。

**[2] 事件抽取**
- 输入：`entry.content` + 时间候选
- 处理：LLM 抽取事件列表，每个事件含 `title`、`description`、`location`、`confidence`。
- 约束：一条 entry 可产出 0 到多个事件；不得凭空编造原文没有的信息。**默认一段话就是一个事件**——只有换了时间点/地点、或明确出现「后来」「第二天」等新阶段时才拆；同一件事的补充说明（谁、在哪、为什么、感受）写进同一事件的 `description`，宁可合并不要过度拆分。
- 输出：事件草稿列表。

**[3] 实体识别与链接**
- 处理：从事件描述中识别人物/地点/物品，先查 `entities` 是否已存在（名称 + 别名匹配），不存在则新建；建立 `event_entities` 关联。
- 约束：实体消歧需谨慎，置信度低的关联标记为待确认（metadata 中记录）。

**[4] 关系建立**
- 处理：`pipeline/links.py` 在在库事件中取近期事件作为候选，让模型识别 `caused`（因果）、`precedes`（先后）、`part_of`（从属）、`contrast`（对照）、`related`（主题相关），写入 `timeline_links`，带 `evidence`（引用原话）与 `status='proposed'`、`created_by='ai'`。
- 约束：只入库 `confidence >= 0.5`（`MIN_CONFIDENCE`）；同一 `(from, to, relation)` 已存在（含用户已拒绝的）时不再提议；用户通过 `/links/{id}/accept|reject` 确认或拒绝（见 §7.6），时间线只显示 `proposed` 的轻提示。

**[5] 向量化**
- 处理：对 `entry.content` 和每个 `event` 的 `title + description` 生成 embedding，写入 `vec_entries` / `vec_events`。
- 模型：由设置页「角色绑定 → 嵌入模型」决定（开发期本机 Ollama `qwen3-embedding:0.6b`，1024 维；目标 Qwen3-Embedding-8B，4096 维，见 6.5）。
- 幂等要求：同一文本重复生成应得到可复现结果；支持按 ID 覆盖写入。

**[6] 话题状态更新**
- 处理：根据挂载事件数重算话题状态（0 件 `unexplored`、1–5 件 `partial`、≥6 件且覆盖度 ≥0.6 `covered`、手动暂停 `paused`），并写入 `topic_probes`/`last_probed_at`（由主动提问链路触发）。
- AI 主题建议：未删除/未合并事件 ≥ 3 时（10 分钟内最多一次、pending 建议 < 5 时），调模型归纳 3–5 个口语化主题 + 原因 + 关联事件，写入 `topic_suggestions`（见 §7.7）。

### 6.3 Worker 实现

```python
# pipeline/worker.py 结构（简化）
class PipelineWorker:
    async def enqueue(self, task_id: str, entry_id: str):
        """写入 pipeline_jobs(status='queued')，并唤醒进程内事件。"""
    async def _run(self, job):
        """领取任务（BEGIN IMMEDIATE 置 running）→ 处理 entry → 置 done；
        失败则 attempts+1、按 5·2^(n-1) 秒退避（上限 300 秒），5 次后 failed。"""
```

- 任务持久化在 `pipeline_jobs`：启动时把残留的 `running` 重置为 `queued` 重新执行；后台轮询器每 5 秒领取到期的 `queued` 任务；单进程内同时只跑一个任务，写操作走同一条写连接（`BEGIN IMMEDIATE`）串行执行。
- 一个 entry 的事件、来源、实体、章节在**同一事务**内写入，不会留下半个事件；失败原因写入 `pipeline_failures`，并支持 `POST /api/v1/tasks/{id}/retry` 手动重试。
- 所有派生步骤（合并、向量化、关联提议、话题建议）幂等，失败可随任务重试；事件/实体写入完成后才执行，且向量化失败会影响任务状态以便重算。
- 当前不需要 Redis/arq；若未来改用外部队列，`pipeline_jobs` 与接口可保持不变。

### 6.4 AI 提供商抽象层

- 运行时由 `ai/bundle.py` 的 `build_bundle(cfg, store, settings)` 构造 `ProviderBundle(chain, embedder, settings)`：
  - `chain`：主对话提供商 + 若干备用对话提供商（按设置页「角色绑定」顺序），`complete()` 遇到异常自动尝试下一个；
  - `embedder`：嵌入提供商（返回向量与维度）。
- 提供商实现（`ai/`）：
  - `openai_compat.py` —— OpenAI 兼容 `/chat/completions` 与 `/embeddings`，支持 `temperature`、`max_tokens`、`top_p`、`timeout`、`extra_body`；
  - `anthropic.py` —— Anthropic 原生 messages API；`gemini.py` —— Gemini 原生 generateContent / embedContent；
  - `ollama.py` —— Ollama 原生 `/api/chat`（参数映射到 options）与 `/api/embed`；
  - `fakes/fake_provider.py` —— 开发/测试用固定脚本（抽取、合并、追问、关联、话题、聊天开场/接话/续问、章节故事、主题归纳等步骤）。
- 所有管道/路由只依赖 bundle 的统一调用接口，不直接依赖具体厂商 SDK。
- 设置（`app_settings`）：`providers` 列表（id/kind/type/name/base_url/model/enabled/params/note）、`roles`（`chat_primary`、`chat_fallbacks` 多条、`embedding`）、`proactive`、`ui`、`trash`。每条提供商的密钥单独存 `.env` 的 `TREERING_KEY_<ID>`（接口只回显末四位）。
- 旧环境变量（`AI_PROVIDER`、`AI_BASE_URL`、`AI_API_KEY`、`AI_MODEL`、`EMBED_BASE_URL`、`EMBED_MODEL`、`EMBED_DIM`、`FAKE_AI`）仍被 `app/config.py` 读取用于首次迁移/兼容（默认 `FAKE_AI` 在开发配置下可用）；新部署请以设置页与 `.env` 的 `TREERING_KEY_*` 为准。

### 6.5 Embedding 服务（Qwen3-Embedding-8B GGUF Q4_K_M）

**当前状态**：开发期在本机 Ollama 使用 `qwen3-embedding:0.6b`（1024 维）跑通全链路；**上线前待部署** 8B 目标模型（独立 Linux 服务器，独享 RTX 3060 Ti 8GB 显存）。

**为什么是这个模型**
- 中文检索性能第一梯队：C-MTEB 综合约 73.83，MTEB 约 75.22，显著领先 bge-m3。
- FP16 需约 15.14GB，8GB 卡无法承载；GGUF Q4_K_M 约 4.68GB，余量足以容纳激活值与 KV Cache。
- 量化精度损失极小，8B 底座在语义粒度上仍优于 4B 或 bge-m3。

**接入方式**
- 以 llama-server 或等效 OpenAI 兼容服务暴露端点（如 `http://embed-host:8080/v1`）。
- 后端通过 `EMBED_BASE_URL` 调用，不直接依赖具体推理框架。
- 模型名与维度写入配置（`EMBED_MODEL`、`EMBED_DIM=4096`），代码不硬编码。

**备选**
- `Octen-Embedding-8B-INT8`：RTEB 排行榜更强，但 INT8 显存约 8GB，处于 OOM 边界。若尝试，必须限制最大输入长度（2048–4096）且 batch size = 1。
- `bge-m3`：显存占用低（约 1.2–2.3GB），中文质量扎实，作为兼容性后备。

**切换与重算**
- 向量表维度由配置生成；切换模型时必须删除并重建 `vec_entries` / `vec_events`，运行 `scripts/reembed_all.py` 全量重算（P7）。
- 4096 维 float32 每向量约 16KB，个人规模存储成本可接受；暂不做截断或半精度优化。

**验收（待做）**
- 部署 8B 后从已有记录中抽取 20–30 对“查询—期望事件”做小规模检索测试，确认在“找某个人相关的事”“搜索情绪强烈时期”等场景下召回优于 bge-m3，再正式固定选型；切换模型/维度后启动或保存设置会重建向量表，再运行 `scripts/reembed_all.py` 重算。
- 当前检索结果缺少“上下文回放”字段，属于阶段一遗留待完善项；`scripts/reembed_all.py --status` 可查看向量缓存状态。

---

## 7. 记录后追问引擎

### 7.1 触发：聊天式入口 + 记录后追问
网页首页是**聊天式界面**（`/`，`chat.html`）：用户像和朋友说话一样输入一段经历，`POST /chat/say` 先落一条 `entries` 并异步抽取，同时同步返回一句接话与**至多一个**追问（由 `app/chat_engine.py` 生成）。原时间线页在 `/timeline`。

用户重新打开应用时，`POST /chat/open` 会用 `app/topics.py` 的 `select_next` 选出本次「开场方向」（未完成的追问线索 > AI 归纳主题 > 未探索/聊到一半的话题 > 空白年份 > 实体/章节/关键词 > 冷启动），再以**朋友式提示词**（`PROACTIVE_PROMPT`）生成问候 + 一个问题；如果上次的问题还没回答，则先接着那个问题问（响应 `resumed=true`），而不是重新打招呼；6 小时内聊过则不打扰。

同一套选方向 + 提示词通过 `POST /chat/proactive` 暴露给 AstrBot 插件定时主动提问，网页打开与聊天软件主动消息**共用**一个引擎，不会重复调用模型。

追问只在需要时按需创建：时间线页的「写一件新事」或直接调 `/chat/start` 才会开 followup 会话；worker 抽取完成后**不再**自动建会话，避免首页聊天与时间线两套追问同时调用模型。同一 `entry_id` 同时只保留一个 `status='open'` 的会话（部分唯一索引保证），答完、拒绝或连续短答后关闭，之后才能再开。

不设「每天几点问你」的定时打扰；`/settings.proactive_trigger` 仅控制「打开软件时是否有待追问提醒」，默认 `on_open`。

### 7.2 缺口判定（规则先筛，AI 再决定）
规则标记以下缺口（便宜、确定性）：

- 时间精度低于 `day`，或 `start_time` 为空、`time_raw` 模糊（「去年冬天」）；
- 缺少地点，且事件涉及医院 / 旅行 / 搬家 / 学校等场景；
- 只有结果没有原因（生病、失业、分手、搬家等事件缺少原因）；
- 没有关联任何实体（人物 / 地点）；
- 事件文本过短（< 40 字）或只有一句话。

### 7.3 AI 决策
一次调用只产出**一个**问题。输入：新记录原文、本次事件（含已有时间、地点、实体）、规则层标出的缺口。最近记录只用于避免重复，不作为提问素材。输出 JSON：

```json
{
  "continue": true,
  "reason": "时间只到月份",
  "question": { "text": "「去年冬天」大概能具体到哪个月吗？", "target": "time" },
  "closing": null
}
```

- **不设固定优先级**：规则层只列出缺口（时间/地点/人物/原因/结果），先问哪一项由 AI 结合原话、上下文和用户语气自己判断；时间、地点、人物、原因都清楚时不再追问。
- **一次只问一个问题**：回答后由下一次调用基于最新回答决定下一个问题，不预先排好整队问题。
- **必须能引用具体内容**：问题要引用本条记录的原话或待补字段（「是哪家医院？在哪个城市？」），不能提及其他记录，不能问「能多说点吗」「这件事对你有什么意义」这类空泛问题，不能编造事实。
- **停止判据（任一命中即 `continue=false`）**：
  - 用户明确表示不想聊（「算了」「不想说」「以后再说」「别问了」）；
  - 用户连续两次回答短于 6 个汉字、或连续两次跳过；
  - 已问满 3 个问题；
  - 缺口已被回答补齐。
- 停止时给一句收尾（`closing`），写入 `stop_reason`；该 `entry_id` 进入冷却，不再自动追问。

### 7.4 会话与数据流
- 每次 `/chat/start` 为一条 `entry_id` 建会话，存 `followup_sessions`（问题队列、已问次数、状态）。
- `/chat/message`：回答写入 `entries`（`session_id` = 追问会话 ID，`source_channel` = 来源端），异步进入抽取管道；同步返回下一个问题或收尾。
- 回答中的新信息进入事件：能补全就补全（`start_time/time_precision/location`，只填空字段，时间字段仅当回答给出的精度更细时才覆盖），补不了就新增事件。
- 补全走 `event_revisions`（`changed_by='ai'`）并 `revision+1`；被完全吸收的新事件 `status='merged'`，从时间线隐藏，实体与来源 entry 改挂原事件，避免同一次经历散成两条。
- 若来自话题会话，同步更新 `topic_probes.answered`。
- **不重复走话题选择**：会话内追问只围绕当前上下文。

### 7.5 叙事打磨（AI 只改表达）
- 打磨对象是「故事」这一阅读视图的叙事，不是事实字段。
- 允许：语序调整、结构分段、标点修正、重复删减、口语转书面。
- 禁止：新增事实、推断未说出的细节、改变时间 / 地点 / 人物。
- 默认展示打磨稿；用户原话始终保存在 `entries`，界面**默认隐藏**、可一键展开对照。
- 打磨稿存 `story_views.narrative`（缓存），事实仍来自 `events`。

### 7.6 跨故事关联（提议，不自动确认）
- 每次抽取新事件后，Worker 的 `_propose_links` 把新事件与近期事件交给 AI 对比，提议 `timeline_links`：
  - `caused`（因果）、`precedes`（先后）、`part_of`（从属）、`contrast`（对照）、`related`（主题相关）；
  - 每条带 `evidence`（引用原话）与 `confidence`，状态为 `proposed`。
- 用户在前端确认后才变 `confirmed`；`rejected` 的提议保留，避免重复提议。
- 确认与忽略走 `POST /links/{id}/accept|reject`；时间线页只在有 `proposed` 时显示一行「这两件事可能相关」，不做图谱。

### 7.7 话题候选与主动方向（数据驱动，不用模板库）
- 不再维护 30–50 条固定话题模板；候选全部来自用户数据 + 规则 + AI 归纳：
  - **未完成线索**（`open_thread`）：最近事件仍有缺口或追问未结束，优先「上次说到 X，后来呢」；
  - **AI 归纳主题**（`ai_theme`）：抽取后事件数 ≥ 3 时（10 分钟内最多一次）由模型归纳 3–5 个口语化主题，连同关联事件写入 `topic_suggestions`，被采纳或忽略后不再出现；
  - **空白年份**（`time_gap`）：时间线里缺记录的年份；
  - 实体 / 章节主题 / 常见人生关键词；没有任何数据时用冷启动种子问题。
- 话题状态自动推进：挂载 0 件事 `unexplored`，1–5 件 `partial`，≥ 6 件（覆盖度 ≥ 0.6）`covered`；手动暂停为 `paused`。
- 主动方向打分（`select_next`）：未完成线索 90 > AI 主题 80 > 未探索话题 75 / 聊到一半 70（12 小时内问过的不再问）> 空白年份 60 > 实体/章节/关键词 40 > 冷启动。
- 提示词原则：像朋友一样先接住情绪和细节，只问一个最自然、且带刚听到细节的问题，不提「根据记录」，不编造，不连珠炮式追问；主动开场同样自然化用方向，不暴露内部评分。

---

## 8. 前端规格

### 8.1 通用要求
- 所有端只依赖第 5 节 REST API，不假设后端有端专属逻辑（P1）。
- 认证：Bearer token；网页端保存在浏览器 localStorage（`treering.token`），由首次使用引导弹窗或「设置 → 访问令牌」填写，换浏览器需重新填写，不随备份导出。
- 离线：当前网页 PWA 只缓存页面壳与静态资源（断网可打开页面、给出提示），**不缓存记忆数据**，记录/聊天/搜索需联网；本地缓存再同步的完整离线写入尚未实现。
- 冲突：以服务端 `updated_at` 为准（LWW，预留给未来多端离线写入）。

### 8.2 网页版（PWA）

**已实现页面（原生 HTML + CSS + JS，零构建，无前端框架依赖）**
1. **聊天页 `/`**（`chat.html`/`chat.js`）：朋友式聊天记录；空状态欢迎语与 3 条示例；按天分隔；发送中三点动画、失败重试、气泡复制、回到底部；无令牌时提示到设置页。
2. **时间线页 `/timeline`**（`index.html`/`app.js`）：纪念册式浏览——顶部概览（共 N 件、年份范围、最近更新）、故事目录（章节卡片，可筛选时期/主题/全部）、按年份分组且标题吸顶、年份跳转、章节/实体筛选、搜索面板（语义检索 + 关键词兜底，结果高亮）、右侧详情抽屉（来源原话、实体、修正历史、编辑/删除/追问）、写一件新事弹窗、关联确认轻提示（「这两件事可能相关」）、骨架屏、任意页面顶栏的搜索按钮；≤640px 抽屉全屏。
3. **设置页 `/settings`**（`settings.html`/`settings.js`）：六个小页（访问令牌 / 模型 / 角色绑定 / 主动提问 / 界面与外观 / 数据备份）；提供商的增删改、供应商类型预设与默认 Base URL、读取模型列表、角色绑定与多级回退、测试连通；目标语言/时区/删除确认；导入导出（加密/不加密）；右下角悬浮保存条；设置项搜索弹窗（`data-open-search="settings"`，切换分区并定位高亮）。
4. **话题页 `/topics`**（`topics.html`/`topics.js`）：话题聚合列表与详情（事件列表、点击查看摘要并跳转时间线）、AI/规则候选建议（加入/忽略）。
5. **回收站页 `/trash`**（`trash.html`/`trash.js`）：保留天数设置、待清理的事件与原始记录、恢复/彻底删除、已过期清理。
6. **章节故事页 `/chapter?id=...`**（`chapter.html`/`chapter.js`）：章节故事叙事、涉及事件、重新生成。

**共同层与 PWA**
- `common.js`：统一访问令牌读写与首次使用引导弹窗（`treering.tokenSetupDone`）、`TR.api`（Bearer + 401 触发令牌弹窗）、Toast、SVG 图标、主题（自动/浅色/深色，`treering.theme` + `<html data-theme>`）、共享顶栏（聊天 / 时间线 / 话题 / 设置 / 回收站 / 搜索 / 外观）；各页无复制的旧顶栏/令牌弹窗。
- PWA：`manifest.webmanifest` + `sw.js`（预缓存六个页面与静态壳，网络优先、失败回退缓存；`/api/`、`/health*` 不缓存）+ 绿底年轮图标 192/512；Service Worker 只在 localhost 或 HTTPS 生效。
- 不做实时 WebSocket；轮询或手动刷新即可（个人规模）。

### 8.3 鸿蒙版（ArkTS）

**分阶段策略**
- **阶段一（推荐起步）**：鸿蒙 `Web` 组件嵌入网页版，通过 JSBridge 在需要时调用原生能力（通知、安全存储）。一条代码路径服务两端。
- **阶段二（验证后）**：若原生体验不足，用 Taro on Harmony 或纯 ArkTS 重写核心页面，共享 API 契约与数据模型。

**必须原生的能力**
- 安全存储 token（`@ohos.security.asset` 或等效方案）。
- 本地缓存（关系型数据库或 preferences）。
- 通知（主动提问提醒，若用户开启）。

**环境准备**
- DevEco Studio（Windows/Mac，Linux 不支持）。
- HarmonyOS NEXT SDK。
- 真机调试需华为开发者账号 + 签名证书；模拟器可先行。

### 8.4 AstrBot 插件

**定位**：后端 API 的对话式客户端，平级于网页/鸿蒙。**优先级与后端并行，不排在鸿蒙之后。**

**为什么优先**
- “在聊天窗口里随手发一句话”的摩擦远低于“打开 App 找输入框”，它可能是日常使用频率最高的入口。
- 实现成本低：一个 Python 插件调 REST API，无需处理 UI。
- 它同时是后端 API 契约的第一个真实消费者，能尽早暴露 API 设计问题。

**已实现（v0.3.0）**
- 命令：`/记 <内容>` 记录一条经历并返回抽取结果；`/查 <关键词>` 语义检索时间线；`/最近` 最近 10 条事件；`/桥接` 查看与「我会永远陪着你」的连接状态；普通消息默认静默记录（群聊默认关闭，`/记` 始终可用）。
- 「我会永远陪着你」（`astrbot_plugin_private_companion`）外部记忆 provider：通过 `extension_api` 注册 `companion.external-memory.v1`——它回复用户前按用户的话读取时间线相关经历与追问线索；**主动联系、写日记、写梦境时也会读取 TreeRing 的经历**；它产生的日记/梦境/主动消息以 `astrbot` 来源写回 TreeRing。对方插件重载后自动重连；可在配置里关闭 `enable_memory_bridge`。
- LLM 工具：`treering_search_timeline`、`treering_remember`（`enable_tools` 开启时提供给其他插件）。
- 主动提问（0.3.0，默认关闭）：打开 `proactive_enabled` 并把 `proactive_session` 设为授权会话的 `unified_msg_origin` 才会开口。每 10 分钟检查一次闸门——距上次提问 ≥ `proactive_min_gap_hours`（默认 6）、当天不超过 `proactive_max_per_day`（默认 2、范围 1–5）、不在 `proactive_quiet_start`–`proactive_quiet_end` 免打扰时段（默认 22:00–08:00）、不在拒绝退避期（`proactive_backoff_hours`，默认 48）；状态持久化在插件 `proactive_state.json`。
- **问题来源统一**：优先调用 `POST /api/v1/chat/proactive`（与网页打开共享 `select_next` 方向选择 + 朋友式提示词），成功则用其 `{greeting, question, focus}` 组合推送并传 `record=true` 写入 `chat_messages`；接口失败/无问题时回退为读取 `GET /timeline` 近期时间只到年/月或没有时间的事件提问（「想起你提过『X』，后来还记得是哪个月吗？」），没有可问则问「最近过得怎么样」。
- 用户回复拒绝词（算了/不想聊等）后进入退避期；主动问题带 `idempotency_key=proactive:<umo>:<日期>:<序号>` 写回时间线，重试不重复记录。

**实现要点**
- AstrBot v4 插件（Star），通过 AstrBot `HTTPClient` 调后端 REST API；独立于主进程；`source_channel='astrbot'`；token 存于插件配置（secret），不入代码。
- 插件不调用 AstrBot `stop_event()`，自动记录不会打断 AI 回复；命令会消费消息。
- 安装/更新：`uv run python scripts/pack_astrbot_plugin.py` 生成 `dist/astrbot_plugin_treering.zip`，在 AstrBot WebUI「插件」页上传，配置 `base_url`、`token`。

**验收**
- 通过聊天窗口发一句话，能在时间线中查到对应事件。
- 能通过聊天查询「我上次提到 X 是什么时候」并得到检索结果。
- 打开主动提问后，在限频/免打扰/退避约束下收到来自 TreeRing 的提问；回复进入时间线且不重复记录。

---

## 9. 认证与安全

### 9.1 认证
- 单用户长期 token：`AUTH_TOKEN` 环境变量。
- 所有 `/api/v1/*` 端点校验 `Authorization: Bearer <token>`（`/health`、`/healthz` 免认证）。
- Token 生成：`openssl rand -hex 32`。
- 浏览器端：`localStorage` 的 `treering.token`；首次使用自动弹出引导弹窗（`treering.tokenSetupDone` 标记已完成，之后不再弹）；之后在「设置 → 访问令牌」查看/修改；令牌不随备份导出。
- 未来多用户/多设备可升级为每设备独立 token + 撤销机制。

### 9.2 传输安全
- 生产环境必须 HTTPS；当前仓库尚未提供可用的 Caddy/Docker 反代配置（待部署阶段补齐），默认只监听 `127.0.0.1:8000`。
- 不允许明文 HTTP 暴露公网。AstrBot 与后端同机时通过 `127.0.0.1` 访问，或由用户自行通过 SSH 反向隧道/Tailscale 等加密通道暴露。

### 9.3 密钥管理
- `.env` 存密钥（`AUTH_TOKEN`、`TREERING_KEY_<ID>`、`AI_API_KEY`），服务器上建议权限 `600`；设置页填写/修改的提供商密钥写回 `.env`，数据库只保存非敏感配置与末四位提示。
- `.gitignore` 覆盖所有密钥文件。
- pre-commit 计划接入 `detect-secrets`（尚未配置）。
- 代码中不出现任何硬编码密钥。
- 用户数据导出：仅数据导出永不含密钥；完整备份只有**加密导出**才含 `settings.secrets`（明文完整备份不含 API Key）；导入加密备份有密码错误限流（同 IP 连续 5 次错后锁 15 分钟，返回 429 + `Retry-After`）。

### 9.4 数据安全
- SQLite 文件权限收紧到运行用户；自动备份位于 `data/backups/`。
- 数据出网透明：`/meta` 端点返回当前 AI 提供商与是否出网。
- 日志中不打印用户原文内容。
- 回收站：删除为软删除，保留天数可配（默认 30 天，0 表示不自动清理），后台每小时清理过期内容。

---

## 10. 部署与运维

### 10.1 Docker Compose

**当前可用部署（单机，无容器）**
- `deploy/install.sh`：在 Linux 服务器上一键装 `uv`、拉取代码（默认 `~/treering`）、`uv sync`、生成 `.env` 与随机 `AUTH_TOKEN`、写 systemd 服务（当前用户）、`uvicorn app.main:app --host 127.0.0.1 --port 8000`、健康检查（`GET /health`）、打印 token 与 Ollama/设置页提示。
- 手动等价步骤、systemd 模板 `deploy/treering.service`、Ollama 安装与 AstrBot 插件配置见 `deploy/README.md`。
- Embedding 服务通过设置页「角色绑定 → 嵌入模型」接入（如本机 Ollama `http://127.0.0.1:11434` + `qwen3-embedding:0.6b`）。

**待完善**
- 仓库尚无 `Dockerfile` / `docker-compose.yml` / `Caddyfile`（按 D030 延后，尚未落地）；公网 HTTPS 请先自行加反向代理或继续仅本机/隧道访问。

### 10.2 数据库初始化
- 启动时执行 schema 迁移（手写版本表 + 顺序 SQL 文件）。
- 开启 WAL：`PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000;`
- 加载 sqlite-vec 扩展。

### 10.3 备份
- cron 每日执行：`sqlite3 data/life.db "VACUUM INTO '/backup/life-$(date +%F).db'"`
- 备份文件同步到另一台机器或对象存储。
- 保留最近 30 天。
- **恢复演练**：至少一次完整恢复测试，确认备份可用。
- **设置页「数据导出与导入」**：分两套。「完整备份（设置 + 数据）」可导出/导入全部设置与用户数据，用于整机迁移；「仅数据」只导出/导入用户记忆数据（记录、事件、实体、章节、话题、关联、追问、聊天与故事），不含模型设置/API Key/向量缓存/任务队列。导出弹窗默认加密：设置至少 6 位密码并输入两次；不想加密可勾选「不加密导出」（会隐藏并禁用密码输入框）。**只有加密导出的完整备份才会写入 API Key**，不加密的导出（完整备份或仅数据）都不保存 API Key。加密备份用 AES-256-GCM + PBKDF2-SHA256（60 万次迭代），文件是 `treering-export-encrypted` 信封；导入加密备份时前端会弹出密码框（失败时弹窗保留可重试，输错会提示剩余次数），密码错误或文件被篡改返回 400 且不改动任何数据；同一 IP 连续输错 5 次后锁定 15 分钟（429 + Retry-After），期间正确密码也拒绝。未加密的完整备份导入后保留当前 API Key。两种导入都是整体覆盖：先校验，导入前自动把当前状态备份到 `data/backups/pre-import-<时间戳>.json`，随后在单个事务里替换数据并清空向量、后台重嵌入。已加密的完整备份请妥善保管并记住密码。
- 导出 / 导入接口：`GET /api/v1/data/export?scope=data|full`、`POST /api/v1/data/export`（`{"scope","password"}`）、`POST /api/v1/data/import?scope=data|full`（均需 Bearer token，默认 `data`）。

### 10.4 日志与监控
- 当前使用标准库 logging 记录启动/管道步骤与错误（JSON 结构化日志待完善，见路线图）。
- 日志中不打印用户原文内容（隐私）。
- MVP 不做 Prometheus，`/health` 足够。

---

## 11. 开发路线图

> 开发顺序依据：后端 + AstrBot 插件优先；鸿蒙版延后；导出功能不列为需求。

### 阶段零：假 AI 全链路跑通（新增，先于真 LLM 接入）

**目标**：用固定问题脚本替代真 LLM，把“对话 → 存储 → 时间线展示 → 修正”全链路先跑通。锁定管道两端契约，避免 AI 不确定性掩盖 UI 与数据流 bug。

- [x] 项目骨架、认证中间件（Docker / Caddy 按 D030 延后到部署）
- [x] 数据模型建表 + 迁移机制
- [x] `FakeProvider`（固定问题模板 + 固定抽取结果）
- [x] `POST /entries` + 异步 Worker + 假抽取管道
- [x] `GET /timeline`、`GET /events/{id}`、`PATCH /events/{id}` + revision 快照
- [x] 最简网页壳（对话 + 时间线），验证数据流
- [x] sqlite-vec 冒烟脚本 `scripts/smoke_vec.py`

**验收标准**：不接任何真实 LLM，能提交一段记录、看到时间线条目、手动修正标题与时间、修正历史可查。

### 阶段一：后端核心 + AstrBot 插件（MVP）

**目标**：接入真实 LLM，后端管道可用，AstrBot 成为第一个真实消费者。

- [x] AI 提供商抽象层 + OpenAI 兼容实现（DeepSeek / Ollama / Fake）
- [x] 抽取管道步骤 1–3（时间解析、事件抽取、实体链接）
- [x] Embedding 服务接入（开发期 Ollama qwen3-embedding:0.6b / 1024 维，8B 上线前再部署）
- [x] 管道步骤 5（向量化）+ `scripts/reembed_all.py`
- [x] `POST /search/semantic` 语义检索 + `POST /search/keyword` 关键词兜底（**结果暂不带上下文回放，待补**）
- [x] AstrBot 插件 MVP：随手记录 + 关键词/语义查询（现为 v0.3.0：含「我会永远陪着你」外部记忆桥、LLM 工具、主动提问最小闭环）
- [x] 冒烟测试 + 基础 pytest（现为 146 条、26 个测试文件）；录制样本回归待做
- [x] 回收站（软删除 + 自定义保留期 + 过期自动清理）
- [x] 设置页 v2：多提供商（OpenAI 兼容 / Anthropic / Gemini / Ollama / Fake）、角色绑定与多级回退、读取模型列表、Key 写 `.env` 即时生效（开发期 Fake 仍可用于测试）
- [x] 用户数据导出/导入：仅数据 + 完整备份（设置 + 数据），可选 AES-256-GCM 加密，未加密导出永不含 API Key，导入密码错误限流与自动备份
- [x] 数据一致性 P0：单写者 + 只读连接、`pipeline_jobs` 任务持久化/重启恢复/退避重试、幂等提交、事件派生数据联动重算、用户时区、向量模型与维度元信息
- [x] 界面整体打磨与统一：`common.js` 共享层、六个页面统一顶栏/hero/卡片/移动端适配、设置页拆为六个小页并支持设置项搜索、各页右上角搜索按钮、访问令牌迁入设置与首次使用引导弹窗

**验收标准**：通过 AstrBot 在聊天窗口发一句话，时间线出现事件；能通过聊天查询“我上次提到 X 是什么时候”并得到检索结果（“带上下文回放”仍待完善）。

### 阶段二：主动提问与记忆增强

- [x] 记录后追问引擎（缺口判定 + AI 决策 + 停止判据）
- [x] 聊天式首页（`/`，一句话记录 + AI 接话与单问；`/timeline` 仍是时间线）
- [x] 打开应用时的主动开场（`/chat/open`，6 小时内不重复打扰）
- [x] 章节（时期 / 主题）+ 事件归属
- [x] 叙事打磨（`story_views`）：章节故事生成、指纹缓存、网页章节页
- [x] 跨故事关联的确认 / 拒绝（时间线轻提示 + `/links` 接口）

- [x] 管道步骤 4、6（关系建立、话题状态更新）
- [x] 话题 MVP（实体 / 章节主题 / 关键词候选 + 聚合页，无无限层级）
- [x] 话题选择算法（数据驱动候选 + 打分；不采用固定模板库，见 §7.7）
- [x] `/chat/start` + `/chat/message`（记录后追问，见 §7）+ `/topics/suggestions`
- [x] `/chat/say` + `/chat/messages` + `/chat/open`（聊天式记录与主动开场）
- [x] AstrBot 插件：主动提问最小闭环（限频、免打扰、拒绝退避、幂等 key）
- [x] 网页版：对话页 + 时间线页 + 检索 + 设置页
- [x] `/settings` 端点与主动提问触发策略

**验收标准**：打开软件或通过 AstrBot 收到基于旧记录的具体提问；语义搜索可用（上下文回放待完善）；触发策略（设置页主动提问/时区/回收站等）可配置。

### 阶段三：多端与完善

- [ ] 鸿蒙版（Web 组件嵌入起步）
- [x] PWA 离线能力完善（`/manifest.webmanifest`、`/sw.js` 缓存静态壳、应用图标、离线提示；数据接口不缓存）
- [ ] 完善开源文档、贡献指南、隐私说明、维护者模式声明
- [ ] 根据反馈决定鸿蒙原生重写或 Taro 方案

### 阶段四（远期，不在当前范围）
- 人生全貌可视化（图谱、统计）
- 多用户支持
- 移动端原生体验优化
- 插件生态

### 已知待完善（截至 2027-01-02）

1. **语义检索的「上下文回放」**：`POST /search/semantic` 目前返回扁平结果列表（`kind/id/title/.../distance`），不带前后相邻事件；单事件的相邻查询已有 `GET /events/{id}/context`。
2. **录制样本回归**：`fakes/fixtures/` 与基于录制样本的管道回归测试尚未建立；当前测试全部使用 `FakeProvider` 固定脚本 + 临时 SQLite。
3. **Embedding 上线模型**：开发期使用 `qwen3-embedding:0.6b`（1024 维），上线前需部署 `Qwen3-Embedding-8B`（4096 维）并做 20–30 对检索验收；切换后需重建向量缓存并 `reembed_all.py`。
4. **实际部署**：云服务器上的 TreeRing 后端尚未安装（`deploy/install.sh` 与 systemd 模板已就绪）；HTTPS 反向代理、`Dockerfile` / `docker-compose.yml` / `Caddyfile` 尚未落地；AstrBot 插件 0.3.0 需重新打包上传并启用主动提问配置（默认关闭）。
5. **鸿蒙版**：ArkTS / Web 组件嵌入与原生重写评估未开始。
6. **开源公开材料**：贡献指南、隐私说明、维护者模式声明（README 已有立场说明）、pre-commit 与 `detect-secrets` 尚未补齐；无 CI 流水线。
7. **日志与监控**：JSON 结构化日志与运行监控待完善；`/health`、`/meta` 已可用。
8. **测试与界面细节**：146 条测试（`pytest -q`）全部通过；部分浏览器交互与 PWA 安装仍依赖手工验证。
9. **远期**：多用户、图谱/统计可视化、插件生态、离线写入与同步（当前 PWA 只缓存页面壳）。

---

## 12. 项目规范与约定

### 12.1 代码规范
- Python：ruff（lint + format），类型注解尽量完整。
- 提交前 pre-commit：ruff、pytest（快速子集）、detect-secrets。
- 提交信息：Conventional Commits（`feat:`、`fix:`、`docs:` 等）。

### 12.2 测试策略
- 单元测试：时间解析、实体消歧、话题打分（不依赖真实 LLM，用 mock）。
- 集成测试：API 端点 + 内存 SQLite。
- **CI 中不跑需要真实 LLM key 的测试**。
- AI 管道计划用 `fakes/fixtures/` 中的录制样本做回归测试（**尚未建立**；当前依赖 `FakeProvider` 固定脚本与临时数据库测试）。
- 向量管道测试：验证同一文本重复 embedding 的幂等性、全量重算脚本可跑通。

### 12.3 文档约定
- `DECISIONS.md`（仓库根目录）：每定一件事追加一行（日期、决策、理由）。这是给 AI 助手的“项目记忆”。
- `PROJECT.md`（本文档，仓库根目录）：架构变更时同步更新。
- `README.md`：面向使用者，含隐私声明、维护者模式声明、部署方式。

### 12.4 AI 助手协作约定（全程使用 DeepSeek Harness）
- 每次开新对话，先让 Harness 读仓库根目录的 `PROJECT.md` + `DECISIONS.md`。
- AI 生成的依赖必须锁定版本并人工过目。
- AI 生成的代码涉及密钥/配置时，检查是否引用了环境变量而非硬编码。
- 管道相关代码修改后，跑录制样本回归测试。
- 向量维度、embedding 端点、模型名一律从配置读取，禁止硬编码。

### 12.5 数据格式约定
- ID：UUID v7（时间有序）。
- 时间：ISO 8601 带时区。
- JSON 字段：SQLite 中存 TEXT，应用层解析。
- 分页：cursor-based（`next_cursor`），不用 offset 做深分页。

---

## 13. 附录：待决事项

1. ~~**话题图谱初始内容**：参考 memoir 的分类整理初始话题树。~~ 已转为数据驱动（D090：不用固定模板库，候选来自未完成线索 / AI 归纳主题 / 空白年份 / 实体 / 章节主题 / 关键词 / 冷启动），是否保留人工初始树以后再说。
2. **事件合并策略**：AI 抽取可能产生重复事件；当前已实现追问回答自动合并（`pipeline/merge.py`）与 `status='merged'` 折叠，是否还要基于相似度的独立合并/用户确认待细化。
3. **多设备 token 管理**：MVP 单 token，后续是否按设备签发。
4. **主动提问的情感分析**：是否需要独立的情感浓度评估步骤，或复用 LLM 输出。
5. **云端 AI 与本地 AI 的混合边界**：当前 embedding 本地、抽取可配置；是否进一步明确“哪些步骤绝不出网”的产品承诺，待讨论。

---

*文档版本：v0.3 | 最后更新：2027-01-02 | 变更时同步更新仓库根目录的 `DECISIONS.md`*
