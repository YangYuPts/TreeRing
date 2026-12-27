# 人生时间线记录系统 — 开发文档 v0.2

> 变更说明：v0.2 在 v0.1 基础上纳入以下决策——完全使用 DeepSeek Harness 开发；开发顺序调整为后端 + AstrBot 插件优先；README 采用维护者模式；Embedding 选型定为 Qwen3-Embedding-8B GGUF Q4_K_M；新增“假 AI 先行”开发策略；AstrBot 优先级提前；导出功能不列为需求。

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
- API 密钥仅存于环境变量 / `secrets.env`，永不入库、不入仓。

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
| 异步任务 | 进程内 asyncio 队列（MVP）→ 可升级为 arq/Redis | 个人规模无需重型队列，先简单后扩展 |
| AI 接入 | 抽象为可替换层，兼容 OpenAI 接口 + Ollama | 默认本地模型，云端 API 为可选项 |
| Embedding | Qwen3-Embedding-8B GGUF Q4_K_M，独立部署于 8GB RTX 3060 Ti | 详见第 6.5 节与 DECISIONS.md |
| 部署 | Docker Compose + Caddy 反向代理 | 一键部署，HTTPS 自动签发 |
| 网页前端 | 轻量框架（React/Svelte）+ PWA | 零安装成本，迭代最快，鸿蒙混合开发跳板 |
| 鸿蒙前端 | ArkTS 原生 或 Taro on Harmony | 先验证 Web 版再决定路线 |
| AstrBot | Python 插件（Star），调后端 REST API | 平级消费者，独立进程 |
| 开发工具 | DeepSeek Harness（全程） | 插件化心智模型与 AstrBot 同构；接入路径现成 |

### 3.2 系统拓扑

```
┌─────────────┐  ┌─────────────┐  ┌─────────────┐
│   网页版     │  │   鸿蒙版     │  │ AstrBot插件  │
│  (PWA)      │  │  (ArkTS)    │  │  (Python)   │
└──────┬──────┘  └──────┬──────┘  └──────┬──────┘
       │                │                │
       └────────────────┼────────────────┘
                        │ HTTPS / REST JSON
                        ▼
              ┌──────────────────┐
              │  Caddy 反向代理   │
              └────────┬─────────┘
                       ▼
              ┌──────────────────┐        ┌─────────────────────┐
              │  FastAPI 后端     │───────▶│ Embedding 服务       │
              │  ├─ API 层        │ OpenAI │ Qwen3-Embedding-8B  │
              │  ├─ 异步 Worker   │ 兼容   │ (独立 8GB 3060 Ti)  │
              │  └─ AI 管道       │ 端点   └─────────────────────┘
              └────────┬─────────┘
                       ▼
              ┌──────────────────┐
              │ SQLite + vec     │
              │  (数据目录挂载)   │
              └──────────────────┘
```

### 3.3 目录结构

```
lifelog/
├── app/
│   ├── main.py              # FastAPI 入口
│   ├── config.py            # 环境变量与配置
│   ├── auth.py              # Token 认证中间件
│   ├── deps.py              # 依赖注入
│   ├── routers/
│   │   ├── entries.py       # 记录相关端点
│   │   ├── events.py        # 事件相关端点
│   │   ├── timeline.py      # 时间线端点
│   │   ├── chat.py          # 对话式交互端点
│   │   ├── topics.py        # 主动提问建议端点
│   │   └── search.py        # 检索端点
│   └── schemas/             # Pydantic 模型
├── pipeline/
│   ├── worker.py            # 异步任务队列与 Worker
│   ├── extractor.py         # 事件/实体抽取
│   ├── time_parser.py       # 相对时间解析
│   ├── embedder.py          # 向量化（可全量重算）
│   └── topic_engine.py      # 主动提问引擎
├── models/
│   ├── db.py                # 数据库连接与 schema
│   ├── migrations/          # schema 版本迁移
│   └── vector.py            # sqlite-vec 虚拟表管理
├── ai/
│   ├── provider.py          # AI 提供商抽象层
│   ├── openai_compat.py     # OpenAI 兼容接口实现
│   └── ollama.py            # Ollama 本地模型实现
├── fakes/                   # 假 AI 实现（开发期用）
│   ├── fake_provider.py     # 固定问题脚本替代真 LLM
│   └── fixtures/            # 录制样本（输入/输出）
├── scripts/
│   ├── reembed_all.py       # 全量重算 embedding
│   └── smoke_vec.py         # sqlite-vec 冒烟测试
├── tests/
├── docs/
│   ├── PROJECT.md           # 本文档
│   └── DECISIONS.md         # 架构决策记录
├── data/                    # SQLite 文件（gitignore）
├── .env.example
├── docker-compose.yml
├── Dockerfile
├── pyproject.toml
├── README.md
└── LICENSE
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
    metadata      JSON                       -- 扩展字段（端侧信息等）
);
CREATE INDEX idx_entries_created ON entries(created_at);
CREATE INDEX idx_entries_session ON entries(session_id);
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
    revision      INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX idx_events_start ON events(start_time);
CREATE INDEX idx_events_status ON events(status);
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
    created_at    TEXT NOT NULL
);
CREATE INDEX idx_links_from ON timeline_links(from_event_id);
CREATE INDEX idx_links_to ON timeline_links(to_event_id);
CREATE INDEX idx_links_status ON timeline_links(status);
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
    metadata      JSON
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
    created_at    TEXT NOT NULL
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
    status        TEXT NOT NULL DEFAULT 'open',   -- 'open' | 'closed' | 'dismissed'
    stop_reason   TEXT,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);
CREATE INDEX idx_followups_entry ON followup_sessions(entry_id);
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
维度由配置项 `EMBED_DIM` 控制，建表 SQL 由程序生成。切换模型时必须先删除并重建虚拟表，再运行 `scripts/reembed_all.py`（P7）。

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
- 基础路径：`/api/v1`
- 认证：`Authorization: Bearer <token>`（长期 token，存于 `.env`）
- 请求/响应：`application/json; charset=utf-8`
- 时间格式：ISO 8601（`2026-12-03T10:00:00+08:00`）
- 错误响应：`{ "error": { "code": "...", "message": "..." } }`
- 异步操作返回 `202 Accepted` + 任务 ID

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
| POST | `/events/{id}/merge` | 合并重复事件 |
| GET | `/events/{id}/context` | 前后相邻事件（上下文回放） |
| DELETE | `/events/{id}` | 删除事件（软删除进入回收站；保留期内可恢复，到期物理删除） |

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
| POST | `/search/semantic` | 语义检索（`{ "query": "...", "limit": 10 }`） |
| GET | `/search/keyword` | 关键词检索（`?q=`） |

**POST /search/semantic 响应**
```json
{
  "results": [
    {
      "event_id": "uuid",
      "title": "母亲住院",
      "score": 0.87,
      "context": {
        "before": { "event_id": "...", "title": "..." },
        "after": { "event_id": "...", "title": "..." }
      }
    }
  ]
}
```
检索结果以“事件 + 上下文”回放形态返回（P6）。

#### 系统
| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 健康检查（无需认证） |
| GET | `/meta` | 版本、配置状态（AI 提供商、embedding 模型与维度、时区、向量缓存状态） |
| GET | `/tasks/{task_id}` | 任务状态（持久化在 `pipeline_jobs`，进程重启后仍可查） |
| POST | `/tasks/{id}/retry` | 重试失败任务（重置退避计时并重新入队） |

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
  "ui": { "confirm_delete": true },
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

新 `entry` 提交后，异步 Worker 按以下步骤处理：

```
entry 入队
  → [1] 时间解析（time_parser）
  → [2] 事件抽取（extractor）
  → [3] 实体识别与链接
  → [4] 关系建立（timeline_links）
  → [5] 向量化（embedder）
  → [6] 话题状态更新（topic_engine）
  → 完成，写入 events / entities / links / vec_*
```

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
- 处理：与近期事件比较，识别因果关系（“因为 A 所以 B”）、时序关系、主题关联，写入 `timeline_links`。
- 约束：只建立高置信度关系（`confidence >= 0.7`），低置信度不入库，避免噪声。

**[5] 向量化**
- 处理：对 `entry.content` 和每个 `event` 的 `title + description` 生成 embedding，写入 `vec_entries` / `vec_events`。
- 模型：Qwen3-Embedding-8B GGUF Q4_K_M，通过 OpenAI 兼容端点调用（详见 6.5）。
- 幂等要求：同一文本重复生成应得到可复现结果；支持按 ID 覆盖写入。

**[6] 话题状态更新**
- 处理：根据新抽取的事件，更新相关 `topics` 的 `coverage_score` 和 `status`。

### 6.3 Worker 实现（MVP）

```python
# pipeline/worker.py 伪代码
import asyncio

queue: asyncio.Queue = asyncio.Queue()

async def enqueue(entry_id: str):
    await queue.put(entry_id)

async def worker_loop():
    while True:
        entry_id = await queue.get()
        try:
            await process_entry(entry_id)
        except Exception as e:
            log.error(f"pipeline failed for {entry_id}: {e}")
        finally:
            queue.task_done()
```

- 启动时在 FastAPI `lifespan` 中创建 2–4 个 worker 协程。
- 失败任务写入 `pipeline_failures` 表，支持手动重试端点。
- 未来如需持久化队列，替换为 arq + Redis，接口不变。

### 6.4 AI 提供商抽象层

```python
# ai/provider.py 伪代码
class AIProvider(Protocol):
    async def complete(self, messages: list[dict], **kwargs) -> str: ...
    async def embed(self, text: str) -> list[float]: ...

def get_provider(config) -> AIProvider:
    if config.fake_ai:
        return FakeProvider(config)      # 开发期固定脚本
    if config.ai_provider == "ollama":
        return OllamaProvider(config)
    return OpenAICompatProvider(config)
```

- 所有管道代码只依赖 `AIProvider` 接口，不直接依赖具体厂商 SDK。
- 配置项：`AI_PROVIDER`、`AI_BASE_URL`、`AI_API_KEY`、`AI_MODEL`、`EMBED_BASE_URL`、`EMBED_MODEL`、`EMBED_DIM`、`FAKE_AI`。

### 6.5 Embedding 服务（Qwen3-Embedding-8B GGUF Q4_K_M）

**部署位置**：独立 Linux 服务器，独享 RTX 3060 Ti 8GB 显存。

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

**验收**
- 部署后从已有记录中抽取 20–30 对“查询—期望事件”做小规模检索测试，确认在“找某个人相关的事”“搜索情绪强烈时期”等场景下召回优于 bge-m3，再正式固定选型。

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
- 定期或在用户点「看看关联」时，AI 对比近期故事的事件与实体，提议 `timeline_links`：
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
- 认证：Bearer token，存于端侧安全存储。
- 离线缓存：本地保存最近 N 条 entries/events，写入先落本地再异步同步。
- 冲突：以服务端 `updated_at` 为准（LWW）。

### 8.2 网页版（PWA）

**MVP 页面**
1. **对话页**：AI 提问 + 用户输入 + 历史消息。核心交互页。
2. **时间线页**：倒序列表，点开单条看详情与来源原文。
3. **检索页**：语义/关键词搜索，结果带上下文回放。
4. **设置页**：AI 提供商配置状态、主动提问触发策略。

**技术建议**
- React 或 Svelte + Vite，PWA manifest + service worker。
- 状态管理从简，MVP 用 fetch + 本地缓存即可。
- 不做实时 WebSocket，轮询或手动刷新足够（个人规模）。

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

**职责**
- 接收用户在聊天平台的消息 → 调 `POST /entries` 存入。
- 支持查询指令（如“我上次提到 X 是什么时候”）→ 调 `/search/semantic`。
- 支持触发 AI 提问 → 调 `/chat/start`，把问题发到聊天平台。
- 支持开启会话 → 调 `POST /chat/start`，后续消息走 `/chat/message`。

**主动提问（最小闭环）**
- 每 10 分钟检查一次：距上次提问超过 `proactive_min_gap_hours`、当天未超过 `proactive_max_per_day`、不在 `proactive_quiet_start`–`proactive_quiet_end` 免打扰时段、且不在拒绝退避期（`proactive_backoff_hours`）才开口。
- 只对 `proactive_session`（一个 `unified_msg_origin`）生效，不向任意会话推送；未配置则永不主动提问。
- 问题来源：`GET /timeline` 里时间只到年/月或没有时间的近期事件（「想起你提过『X』，后来还记得是哪个月吗？」），没有则问「最近过得怎么样」。
- 写回时间线时带 `idempotency_key=proactive:<umo>:<日期>:<序号>`，重试不会重复记录。
- 用户回复「算了 / 不想聊」等拒绝词后进入退避期，不追问。

**实现要点**
- Python 插件（Star），使用 AstrBot 的 `HTTPClient` 调用后端。
- 独立进程运行，不阻塞主进程。
- 认证 token 存于插件配置（环境变量），不入插件代码。
- `source_channel` 标记为 `astrbot`。
- 用 DeepSeek Harness 开发，Harness 的插件化心智模型与本任务同构。

**验收**
- 通过聊天窗口发一句话，能在时间线中查到对应事件。
- 能通过聊天指令触发一次 AI 提问并完成一轮对话。

---

## 9. 认证与安全

### 9.1 认证
- 单用户长期 token：`AUTH_TOKEN` 环境变量。
- 所有 `/api/v1/*` 端点（除 `/health`）校验 `Authorization: Bearer <token>`。
- Token 生成：`openssl rand -hex 32`。
- 未来多用户/多设备可升级为每设备独立 token + 撤销机制。

### 9.2 传输安全
- 生产环境必须 HTTPS，Caddy 自动签发证书。
- 不允许明文 HTTP 暴露公网。

### 9.3 密钥管理
- `.env` 或 `secrets.env` 存密钥，权限 `600`。
- `.gitignore` 覆盖所有密钥文件。
- pre-commit 加 `detect-secrets`。
- 代码中不出现任何硬编码密钥。

### 9.4 数据安全
- SQLite 文件权限收紧到运行用户。
- 数据出网透明：`/meta` 端点返回当前 AI 提供商与是否出网。
- 日志中不打印用户原文内容。

---

## 10. 部署与运维

### 10.1 Docker Compose

```yaml
services:
  api:
    build: .
    restart: unless-stopped
    env_file: .env
    volumes:
      - ./data:/app/data
    ports:
      - "127.0.0.1:8000:8000"

  caddy:
    image: caddy:2
    restart: unless-stopped
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile
      - caddy_data:/data
    ports:
      - "80:80"
      - "443:443"
```

- SQLite 文件挂载到宿主机 `./data`，容器重建不丢数据。
- Caddy 反代 `api:8000`，自动 HTTPS。
- Embedding 服务独立部署，通过 `EMBED_BASE_URL` 接入。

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
- 结构化日志（JSON），记录 API 请求、管道步骤、AI 调用耗时与错误。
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
- [x] `POST /search/semantic`（结果带上下文回放；上下文回放字段待补）
- [x] AstrBot 插件 MVP：随手记录 + 关键词/语义查询（v0.2.0 已装到服务器；含「我会永远陪着你」记忆桥）
- [x] 冒烟测试 + 基础 pytest（75 条）；录制样本回归待做
- [x] 回收站（软删除 + 自定义保留期 + 过期自动清理）

**验收标准**：通过 AstrBot 在聊天窗口发一句话，时间线出现事件；能通过聊天查询“我上次提到 X 是什么时候”并得到带上下文的结果。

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

**验收标准**：打开软件或通过 AstrBot 收到基于旧记录的具体提问；语义搜索返回带上下文的结果；触发策略可配置。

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
- AI 管道用 `fakes/fixtures/` 中的录制样本做回归测试。
- 向量管道测试：验证同一文本重复 embedding 的幂等性、全量重算脚本可跑通。

### 12.3 文档约定
- `docs/DECISIONS.md`：每定一件事追加一行（日期、决策、理由）。这是给 AI 助手的“项目记忆”。
- `docs/PROJECT.md`：本文档，架构变更时同步更新。
- `README.md`：面向使用者，含隐私声明、维护者模式声明、部署方式。

### 12.4 AI 助手协作约定（全程使用 DeepSeek Harness）
- 每次开新对话，先让 Harness 读 `docs/PROJECT.md` + `docs/DECISIONS.md`。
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

1. **话题图谱初始内容**：参考 memoir 的分类（童年、成长、事业、家庭、转折、感悟），需人工整理一份初始话题树。
2. **事件合并策略**：AI 抽取可能产生重复事件，合并算法（相似度阈值 + 用户确认）待细化。
3. **多设备 token 管理**：MVP 单 token，后续是否按设备签发。
4. **主动提问的情感分析**：是否需要独立的情感浓度评估步骤，或复用 LLM 输出。
5. **云端 AI 与本地 AI 的混合边界**：当前 embedding 本地、抽取可配置；是否进一步明确“哪些步骤绝不出网”的产品承诺，待讨论。

---

*文档版本：v0.2 | 最后更新：2026-12-03 | 变更时同步更新 `docs/DECISIONS.md`*
