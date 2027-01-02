# TreeRing · 人生时间线记录系统

> 一个自托管、AI 驱动的人生经历记录系统。通过对话采集回忆，AI 主动提问、异步抽取结构化事件、维护跨会话记忆，最终形成可浏览、可检索、可修正的个人时间线。

**当前状态（2027-01-02）：阶段零、阶段一、阶段二主体与阶段三的 PWA 已完成（146 条测试通过）。** 网页端可聊天式记录（AI 朋友式接话与追问、超过 6 小时重开主动开场）、按纪念册浏览时间线与章节故事、语义/关键词检索、话题聚合、回收站、关联确认；设置页支持多提供商组合（OpenAI 兼容 / Anthropic / Gemini / Ollama / Fake、主对话 + 多级回退 + embedding），API Key 由界面填写后写入服务器本地 `.env`（`TREERING_KEY_<ID>`），不入数据库；支持用户数据「仅数据」或「设置 + 数据完整备份」导出/导入（可选密码加密，未加密导出不含 API Key）。AstrBot 插件 v0.3.0 含外部记忆桥与主动提问最小闭环。**尚未完成**：检索结果上下文回放、录制样本回归、8B embedding 上线部署、云服务器实际部署与 HTTPS 反代/容器文件、鸿蒙版与开源公开材料等（详见文末「已知限制与待完善」与 [PROJECT.md](PROJECT.md) §11）。架构文档见 [PROJECT.md](PROJECT.md)。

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
| 后端 | Python 3.12 · FastAPI · SQLite 持久化任务队列（`pipeline_jobs`）+ 进程内 Worker、写连接串行 / 读连接只读 |
| 存储 | SQLite（WAL）+ sqlite-vec |
| AI | 可替换的 provider 组合：OpenAI 兼容（DeepSeek 等）/ Anthropic / Gemini / Ollama / Fake；主对话 + 多级回退对话 + embedding 全部在设置页增删改并即时切换 |
| Embedding | 开发期 Ollama `qwen3-embedding:0.6b`（1024 维）；目标 Qwen3-Embedding-8B（4096 维，独立部署） |
| 客户端 | Web PWA（原生 HTML/CSS/JS 零构建 + `common.js` 共享层）· 鸿蒙（未开始）· AstrBot 插件 v0.3.0 |
| 部署 | Linux 单机：`deploy/install.sh` + systemd + uvicorn（默认 `127.0.0.1:8000`）；Docker Compose / HTTPS 反代尚未落地 |

## 目录结构

```text
TreeRing/
├── PROJECT.md          # 架构文档（数据模型、API 契约、路线图）
├── DECISIONS.md        # 决策记录：每定一件事追加一行，写清理由
├── .env.example        # 环境变量模板（复制为 .env）
├── LICENSE             # AGPL-3.0
├── app/                # FastAPI 入口、路由、Pydantic 模型、静态网页壳
├── pipeline/           # 异步 Worker、抽取、追问合并、关联提议
├── models/             # 数据库连接、迁移（001–009）、sqlite-vec 表
├── ai/                 # 提供商抽象层（OpenAI 兼容 / Anthropic / Gemini / Ollama）与 bundle
├── fakes/              # 假 AI 固定脚本（录制样本 fixtures 待建立）
├── scripts/            # reembed_all、smoke_vec、pack_astrbot_plugin
├── integrations/       # AstrBot 插件（astrbot_plugin_treering）
├── deploy/             # install.sh、systemd 模板与部署说明
├── tests/              # 26 个测试文件、146 条单元 / 集成测试
└── data/               # SQLite 文件（gitignore）
```

## 快速开始

需要 [uv](https://docs.astral.sh/uv/)（会自动准备 Python 3.12）。

```bash
uv sync                                  # 安装依赖
cp .env.example .env                     # Windows: Copy-Item .env.example .env
# 编辑 .env，把 AUTH_TOKEN 换成一个随机串：
#   uv run python -c "import secrets; print(secrets.token_urlsafe(32))"

uv run uvicorn app.main:app --port 8000 --reload
```

打开 <http://127.0.0.1:8000/>，第一次使用会自动弹出引导窗口，填入与 `.env` 一致的 `AUTH_TOKEN` 后就可以开始聊天式记录；这个窗口只在尚未配置令牌时出现一次，之后想查看或修改令牌，请到「设置 → 访问令牌」。时间线在 <http://127.0.0.1:8000/timeline>（右上角「时间线」入口），按「纪念册」方式浏览：

- 首屏是**故事目录**：按「时期」（2024 年冬）和「主题」（家庭/健康/职业）自动生成的章节卡片，点进去是章节故事；
- 下面是**全部记录**：按年份分组、年份标题吸顶，滚到底自动加载更多，点任意一条从右侧滑出详情抽屉（来源原话、涉及的人/地、修正次数），可直接编辑或追问；
- 年份条可以**一键跳到某一年**（再点一次回到全部）；「章节」下拉按时期或主题筛选；抽屉里的「涉及」人名/地点点一下，就只看和它有关的记录，筛选条件可叠加、可一键清除；
- 顶部概览显示「共 N 件事 · 2019 – 2025 · 最近更新」，搜索是独立面板；
- 记录入口收进「✎ 写一件新事」弹窗，页面更安静；
- 右上角可切换外观（跟随系统 / 浅色 / 深色），也可以在设置 → 界面与外观里改；设置页按类别分为「访问令牌 / 模型 / 角色绑定 / 主动提问 / 界面与外观 / 数据备份」六个小页，保存按钮固定在右下角。所有页面共用同一个顶栏导航（聊天 / 时间线 / 话题 / 设置 / 回收站 / 搜索 / 外观），搜索按钮在每个页面的右上角都有：在时间线等页面点击会跳到时间线并打开搜索面板，在设置页则用于搜索设置项并跳转到对应分区；访问令牌统一在「设置 → 访问令牌」里填/改；话题、回收站、章节、设置页与纪念册主界面使用同一套 hero、卡片与移动端版式。

### 聊天式记录

首页是一个聊天窗口：

- 直接说「去年冬天我妈住院那阵子，我每天下班都往医院跑」，AI 会先接一句，再问一个具体问题（比如「是在哪家医院？」），不会一次抛一堆问题。
- 每句话都保存为一条 `entries`，后台自动抽取事件、实体、章节并向量化；回复里不会有「已保存」之类的机械提示，语言上像朋友。
- 你不愿深聊时直接说「不想说了」，AI 就收住；信息已经够完整时也不会硬问。
- 重新打开应用（超过 6 小时）时，AI 会从数据里挑一个最自然的开场方向——未完成的线索（「上次说到 X，后来呢」）、AI 归纳出的主题、还没聊过/聊到一半的话题、时间线里的空白年份——用朋友式语气主动问一句；**如果上次的问题你还没答，它会接着那个问题问**（对话里显示「接着上次」分隔），不会从头打招呼。AstrBot 插件定时主动提问也走同一套 `POST /api/v1/chat/proactive` 引擎。
- 刷新页面不会丢对话：`chat_messages` 存了完整历史。
- 聊天页细节：没有对话时显示引导和示例句子；消息按天分隔；发送中显示省略号动画；发送失败出现「重试」；气泡可一键复制；往上翻后右下角出现「回到底部」。
- 接口：`POST /api/v1/chat/say`、`GET /api/v1/chat/messages`、`POST /api/v1/chat/open`、`POST /api/v1/chat/proactive`（外部端主动开场，带 `focus` 方向）。

### 配置模型

1. 安装并启动 [Ollama](https://ollama.com/)，拉取 embedding 模型：
   ```bash
   ollama pull qwen3-embedding:0.6b
   ```
2. 打开右上角 **⚙ 设置**（<http://127.0.0.1:8000/settings>）：
   - 页面分成 **「对话模型」** 和 **「嵌入模型」** 两块，各有一个添加按钮，互不影响；每块里已带一条默认项（`default-chat` 用 DeepSeek，`default-embedding` 用 Ollama）；
   - 「类型」下拉里有常见供应商：DeepSeek、OpenAI、Anthropic Claude、Google Gemini、Moonshot、阿里百炼、智谱、硅基流动、OpenRouter、Groq、xAI、Mistral、Ollama、LM Studio 与自定义 OpenAI 兼容；**切换类型会自动填好该家的 Base URL**；
   - 填写顺序就是弹窗里的顺序：**Base URL → API Key → 读取模型**。填好 Key 后点「读取模型」，会用你的账号现场拉取可用模型并放进下拉框，选一个即可（本机 Ollama / LM Studio 不用 Key）；没有想要的模型时选「其它（手动输入）」；
   - 展开「高级参数」可改温度、最大 token、超时与自定义请求体（JSON）；
   - 保存后点该条的「测试」，确认对话或嵌入连通；
   - 在「角色绑定」里指定主对话、备用对话（可勾多条做多级回退）与嵌入模型；
   - 每条提供商的 Key 单独保存：点「编辑」填 Key 再保存，会写入服务器本地 `.env` 的 `TREERING_KEY_<ID>`，数据库里没有明文，设置页只回显末四位。
3. 点右下角的「保存设置」即时生效，无需重启。维度变化会自动重建向量缓存（P7）。

> 云服务器部署可先看 [deploy/README.md](deploy/README.md)：`bash deploy/install.sh` 会装好 uv、生成 `.env` 与 `AUTH_TOKEN`、写 systemd 并做健康检查（`GET /health`）。

### 数据备份与迁移

设置页的「数据备份」小页有「数据导出与导入」，分两套：

- **完整备份（设置 + 数据）**：一个 JSON 文件同时包含全部模型/角色/界面设置和全部记忆数据，用于整机迁移或换服务器。导入时设置与数据一起恢复；导入前系统会自动把当前完整状态备份到服务器的 `data/backups/pre-import-<时间戳>.json`，然后事务替换并清空向量、后台自动重建。
- **仅数据**：只导出/导入记忆数据（记录、事件、实体、章节、话题、关联、追问、聊天与故事），不含模型设置、API Key 和向量缓存。导入只覆盖数据，当前设置与 Key 保持不变（可以导入完整备份，此时只恢复其中的数据）；导入前同样会自动备份当前数据，导入后向量在后台自动重建。

两种导出都会弹出导出对话框，默认要求设置至少 6 位的密码并重复输入；不想加密可以在对话框里单独勾选「不加密导出」（勾选后密码框会隐藏并禁用，同时显示醒目的红色安全提醒：文件是明文、请妥善保管并建议改用加密导出）：

- **默认加密导出**：整份备份用 AES-256-GCM 加密（PBKDF2-SHA256，60 万次迭代），文件名带 `.encrypted.json`。**只有加密导出的完整备份才会保存 API Key**；导入加密备份时会弹出密码框，密码错误或文件被改动会直接拒绝，数据不动。
- **勾选「不加密导出」**：导出明文 JSON 方便自己查看。**不加密就不保存 API Key**（完整备份里也只有设置值，没有密钥）；导入这种完整备份后仍使用当前环境的 API Key。不加密的备份请自己妥善保管。

为了防止暴力猜测密码：同一 IP 连续输错 5 次后会被锁定 15 分钟（接口返回 429 和需等待的秒数），锁定期间即使密码正确也会被拒绝；输错时还会提示「还可再试 N 次」，成功解密或冷却期结束后计数清零。

也可以直接调 API（`scope` 默认 `data`，完整备份传 `full`）：

```bash
curl -H "Authorization: Bearer $AUTH_TOKEN" -o treering-backup.json \
  "http://127.0.0.1:8000/api/v1/data/export?scope=data"
curl -H "Authorization: Bearer $AUTH_TOKEN" -H "Content-Type: application/json" \
  --data-binary @treering-backup.json \
  "http://127.0.0.1:8000/api/v1/data/import?scope=data"

# 带密码加密导出完整备份（只有这种导出会保存 API Key）
curl -H "Authorization: Bearer $AUTH_TOKEN" -H "Content-Type: application/json" \
  -d '{"scope":"full","password":"your-password"}' \
  -o treering-full-backup.encrypted.json \
  "http://127.0.0.1:8000/api/v1/data/export"
# 导入加密备份：需要把信封和密码一起提交
curl -H "Authorization: Bearer $AUTH_TOKEN" -H "Content-Type: application/json" \
  -d "{\"backup\": $(cat treering-full-backup.encrypted.json), \"password\": \"your-password\"}" \
  "http://127.0.0.1:8000/api/v1/data/import?scope=full"
```

### 检索

时间线页右上角的搜索按钮（所有页面顶栏都有；在设置页该按钮用于搜索设置项）会打开搜索面板。也可以直接调 API：

```bash
curl -H "Authorization: Bearer $AUTH_TOKEN" -H "Content-Type: application/json" \
  -d '{"query":"住院那段日子","limit":5}' \
  http://127.0.0.1:8000/api/v1/search/semantic
```

- `POST /api/v1/search/semantic`：向量 KNN，`scope` 可选 `both`（默认）/`entries`/`events`，返回 `{query, items}`，按 cosine 距离（`distance`）升序；每条带 `kind`（`entry`/`event`）与对应字段。
- `POST /api/v1/search/keyword`：`LIKE` 兜底（`{query, limit}`），向量缺失（模型没启动、还没重算）时也能用。
- **已知限制**：结果暂不带前后相邻事件的「上下文回放」字段（单事件可用 `GET /api/v1/events/{id}/context`），属待完善项。
- 切换 embedding 模型或维度后，跑 `uv run python scripts/reembed_all.py` 重算全部向量（P7）。

常用命令：

```bash
uv run pytest -q                         # 运行测试（当前 146 条）
uv run ruff check app tests scripts integrations   # 代码检查
uv run python scripts/smoke_vec.py       # 验证 sqlite-vec 可用（P7）
uv run python scripts/reembed_all.py     # 全量重算向量（切换 embedding 后）
uv run python scripts/reembed_all.py --status      # 只看向量缓存状态
```

> Windows 提示：若 `uv` 报缓存目录无权限，设置 `UV_CACHE_DIR=C:/Users/<you>/Desktop/TreeRing/.uv-cache`；本机 TLS 若经过代理，设置 `UV_SYSTEM_CERTS=1`。更多坑见 [DECISIONS.md](DECISIONS.md) §六。

### 安装为应用（PWA）

网页壳支持安装成独立应用与基础离线能力：

- 浏览器地址栏（Chrome / Edge）会出现「安装 TreeRing」入口，手机浏览器可「添加到主屏幕」；应用图标是绿底年轮，`manifest.webmanifest` 定义名称、主题色与 192/512 图标。
- `sw.js` 在首次访问后缓存页面外壳与静态资源（聊天、时间线、话题、设置、回收站、章节页、样式、脚本、图标）。断网时这些页面仍能打开并给出提示；**记录、聊天、搜索等数据操作始终走网络 `/api/v1/`，不缓存**，离线时不可用。
- 断网/恢复时页面右下角会弹出提示（由 `common.js` 统一处理）。
- Service Worker 需要安全上下文：用 `http://127.0.0.1:8000` 或 HTTPS 访问时生效；通过局域网 `http://192.168.x.x` 访问时浏览器不注册它（属浏览器限制），其他功能不受影响。
- 缓存策略：页面和静态资源都是**网络优先、失败回退缓存**，联网时会自动取到最新版本并写回缓存，断网时才用缓存；数据接口不缓存。若改了预缓存清单（`SHELL`），请同步修改 `sw.js` 里的 `VERSION` 常量让旧缓存失效。

## 文档

- [PROJECT.md](PROJECT.md) —— 架构文档：数据模型、API 规格、AI 管道、路线图
- [DECISIONS.md](DECISIONS.md) —— 决策记录：定了什么、为什么这么定、还有哪些未决

## 隐私

这是一个人生经历记录系统，数据敏感度极高，因此：

- **默认本地优先**：不配置云端 AI 时（例如对话也选本机 Ollama），数据不会发送到任何外部服务；但当前默认设置里的主对话是 DeepSeek 云端模型，配置后聊天内容、抽取所用原文会发往所选提供商。
- **数据出网透明**：`/api/v1/meta` 会返回当前 AI 提供商以及是否会把数据发出本机；README 与 UI 同样会标注。
- **密钥不入库**：密钥只存在于服务器 `.env`（`AUTH_TOKEN`、`TREERING_KEY_<ID>`、`AI_API_KEY`），设置页填写的 Key 会写回 `.env`；数据库只存非敏感设置与末四位提示。`.gitignore` 覆盖密钥文件；pre-commit 接入 `detect-secrets` 尚在计划中。导出备份时，只有**加密的完整备份**才包含 API Key。
- **日志不含原文**：日志只记录请求元信息、管道步骤与耗时，不打印用户原文。
- **删除可恢复**：默认软删除进回收站（默认保留 30 天，可调），到期每小时清理或手动清理。

## 维护者模式

本项目首先是为维护者自己使用而开发的，路线图以实际使用情况为准。

**Issue 与 PR 欢迎，但不承诺响应时间，也不承诺合并。** 如果你的需求与本项目的方向不一致，更推荐 fork 一份自己改——AGPL 允许你这么做。

## 许可

[AGPL-3.0](LICENSE)。如果你修改后以网络服务的形式提供给别人使用，需要公开修改后的源码。

## 记录后追问

时间线页「写一件新事」提交记录后会调用 `POST /api/v1/chat/start` 打开追问弹窗（聊天首页不弹，由 `/chat/say` 直接生成接话与至多一个问题）。后端判断信息缺口（时间/地点/人物/原因/结果，不设固定优先级），AI 结合原话自己决定先问哪个最关键的问题；回答落库为新 entry 继续抽事件，问满 3 个、你明确拒绝或连续两次短答就停下。**Worker 抽取完成后不再自动创建追问会话**，同一 entry 同时只允许一个 `status='open'` 的会话（重复调用 `/chat/start` 复用未关闭的会话）。

```bash
# 拿到 entry_id 后开启追问（重复调用会复用未关闭的会话）
curl -H "Authorization: Bearer $AUTH_TOKEN" -H "Content-Type: application/json" \
  -d '{"entry_id":"<entry_id>"}' http://127.0.0.1:8000/api/v1/chat/start

curl -H "Authorization: Bearer $AUTH_TOKEN" -H "Content-Type: application/json" \
  -d '{"session_id":"<session_id>","content":"在市中心医院，十二月二十号左右"}' \
  http://127.0.0.1:8000/api/v1/chat/message

curl -H "Authorization: Bearer $AUTH_TOKEN" -H "Content-Type: application/json" \
  -d '{"session_id":"<session_id>","reason":"user_skipped"}' \
  http://127.0.0.1:8000/api/v1/chat/close
```

时间线条目的 `chapters` 字段给出它所属的时期与主题，`GET /api/v1/chapters` 可按 `kind=period|theme` 浏览。

> 追问回答能补全原事件时会自动合并：只填空字段，AI 改动留 revision 快照；纯粹补充说明的新事件会折叠（`status='merged'`），时间线不会重复。
>
> 删除：在时间线里点开一条经历，点「删除这条经历」即可（`DELETE /api/v1/events/{id}`，软删除进回收站）。

## 章节故事

时间线上的章节标签可以点开（`/chapter?id=...`），AI 会把这一章里的事件写成一段叙事：

```bash
curl -H "Authorization: Bearer $AUTH_TOKEN" \
  http://127.0.0.1:8000/api/v1/chapters/<chapter_id>/story
```

故事按「章节 + 每个事件的 `id@updated_at`」做指纹缓存：事件改过或增删后自动重写，想立刻重写加 `?refresh=true`。模型不可用时会退化成按时间把标题连起来，不影响浏览。

## 数据一致性（P0）

为了让「记录 → 抽取 → 事件/章节/向量/故事」在失败、重启、并发下都不走样：

- **单写者**：所有写操作，即写入 SQLite 的操作，走同一条写连接并串行执行；读请求各用独立的只读连接。
- **一个 entry 一个事务**：事件、来源关系、实体、章节同进同退，不会留下半个事件。
- **任务可恢复**：任务存在 `pipeline_jobs` 表，重启后 `running → queued` 自动重跑；失败按指数退避重试，5 次后标记 `failed`，可 `POST /api/v1/tasks/{id}/retry` 手动重试。
- **幂等提交**：`POST /entries` 带 `idempotency_key`（或 `Idempotency-Key` 头）时重复提交只返回原记录。
- **派生数据跟着变**：事件改了时间/地点/实体后章节重算；合并事件会删掉旧向量；章节名或事件标题变了，故事缓存自动失效。
- **时区**：默认 `Asia/Shanghai`，可在设置页改；年份、季节、年份筛选都按本地时区算。没有时间的事件会进入「时间待定」区，不会消失。
- **向量缓存记模型**：换 embedding 模型（即使维度不变）也会全部标记为待重算；`uv run python scripts/reembed_all.py --status` 看状态，去掉 `--status` 执行重算。

## 回收站

删除的内容先进入回收站，不会立刻消失：

- 时间线里点开经历 → 「删除这条经历」，或 `DELETE /api/v1/events/{id}`；原始记录用 `DELETE /api/v1/entries/{id}`。
- 保留天数默认 30 天，可在「♻ 回收站」页面修改（`trash.retention_days`，`0` 表示永不自动清理，上限 3650）。
- 保留期内随时「恢复」；到期后后台每小时清理一次，也可在页面点「清理已过期」或 `POST /api/v1/trash/purge`。
- 页面 `http://127.0.0.1:8000/trash`；接口 `GET /api/v1/trash`、`POST /api/v1/trash/events/{id}/restore`、`DELETE /api/v1/trash/events/{id}` 等。
- 删除前是否二次确认可在「设置 → 界面与外观」调整（默认开启）；确认窗口里勾选「以后都不提示」会直接关掉它；回收站里的「彻底删除」始终保留确认。

## AstrBot 插件

`integrations/astrbot/astrbot_plugin_treering/` 是一个 AstrBot v4 插件：在 QQ / Telegram 等聊天里
`/记` 一条、`/查` 一段记忆、`/最近` 看时间线、`/桥接` 看外部记忆连接状态；普通消息默认也会静默记录（不打断 AI 对话，群聊默认关闭）。版本 0.3.0。

打包与安装：

```bash
uv run python scripts/pack_astrbot_plugin.py   # 生成 dist/astrbot_plugin_treering.zip
```

在 AstrBot WebUI「插件」页上传 zip，配置里填 TreeRing 的 `base_url` 与 `AUTH_TOKEN` 即可。
后端与 AstrBot 部署在同一台服务器的步骤见 `deploy/README.md`。

插件同时会把自己注册成「我会永远陪着你」(astrbot_plugin_private_companion) 的外部记忆 provider：
它回复你之前会按你的话检索时间线，主动联系、写日记、写梦境时也会带上你的过去；
它产生的日记和主动消息会以 `astrbot` 来源写回 TreeRing。已安装的陪伴插件不用改配置，
配置里 `/桥接` 可以查看连接状态。除此之外，插件还开放 `treering_search_timeline` 与
`treering_remember` 两个 LLM 工具，其他会用工具的插件也能检索/记录时间线。

**主动提问（默认关闭）**：打开插件的 `proactive_enabled`，并把 `proactive_session` 填成授权会话的 `unified_msg_origin`（例如 `aiocqhttp:FriendMessage:123456789`）后才会在满足条件时开口：距上次提问 ≥ `proactive_min_gap_hours`（默认 6）、当天 ≤ `proactive_max_per_day`（默认 2，范围 1–5）、不在 `proactive_quiet_start`–`proactive_quiet_end` 免打扰时段（默认 22:00–08:00）、不在拒绝退避期（`proactive_backoff_hours`，默认 48 小时）。问题优先调用后端 `POST /api/v1/chat/proactive`（与网页打开共享同一套朋友式提示词与方向选择），接口不可用时回退读取时间线里时间不完整的事件；写回时间线时带幂等 key，避免重复记录。

## 关联与话题

- 抽取出的跨事件关联先以 `proposed` 状态存在；时间线页顶部会出现「这两件事可能相关」的轻提示，可以「关联」或「忽略」，忽略过的不会再提。
- `/topics` 是话题聚合页，只做聚合浏览，不会改写事件。候选建议来自：未完成的追问线索、AI 从最近事件归纳的主题、时间线里的空白年份、实体、章节主题与常见人生关键词（没有任何数据时给几条冷启动问题）；点「加入」即可建为话题并自动带上前几件事，点「忽略」后不再出现。
- 话题状态会随挂载事件自动推进（还没聊过 / 聊到一半 / 聊得差不多），主动提问会优先挑最值得聊的方向。

## 已知限制与待完善

- **检索上下文回放**：语义检索结果暂不带前后相邻事件；单事件上下文可用 `GET /api/v1/events/{id}/context`。
- **录制样本回归**：`fakes/fixtures/` 与基于录制样本的回归测试尚未建立；当前测试使用 FakeProvider 固定脚本 + 临时 SQLite（146 条）。
- **Embedding**：开发期用本机 Ollama `qwen3-embedding:0.6b`（1024 维）；上线前需部署 `Qwen3-Embedding-8B`（4096 维）并做 20–30 对检索验收，切换后重建向量表并重算。
- **部署**：云服务器上的 TreeRing 后端实际安装尚未完成；HTTPS 反向代理与 `Dockerfile` / `docker-compose.yml` / `Caddyfile` 尚未落地（`deploy/install.sh` 与 systemd 模板已提供）。AstrBot 插件 0.3.0 需重新打包上传，主动提问默认关闭。
- **鸿蒙版**：ArkTS / Web 组件嵌入与原生重写评估未开始。
- **开源公开材料**：贡献指南、隐私说明、维护者模式声明（本 README 已有立场说明）、pre-commit/detect-secrets 与 CI 尚未补齐。
- **日志与监控**：JSON 结构化日志与监控待完善；`/health`、`/meta` 已可用。
- **PWA 离线**：只缓存页面壳与静态资源，记录/聊天/搜索等数据操作必须联网；完整离线写入与同步未实现。
- **其他**：多用户、图谱/统计可视化、插件生态等属远期不在当前范围（见 [PROJECT.md](PROJECT.md) §11）。
