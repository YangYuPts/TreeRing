# 决策记录（DECISIONS）

> **作用**：这是给 AI 助手的"项目记忆"。每次开新对话，先读 `PROJECT.md` + 本文件。
> **规则**：每定一件事追加一行，**不改旧行**。被推翻的决策标 `~~删除线~~` 并注明被哪条取代。
> **权威性**：`PROJECT.md` 描述"现在是什么"，本文件记录"为什么是这样"。二者冲突时以本文件的最新记录为准，并回改 PROJECT.md。

## 记录格式

| 字段 | 含义 |
|---|---|
| 编号 | `D001` 递增，不复用 |
| 日期 | `YYYY-MM-DD` |
| 决策 | 一句话说清定了什么 |
| 理由 | 为什么这么定（**这一列最重要**，没有理由的决策无法被后人评估） |
| 来源 | `v0.1`/`v0.2` 文档、讨论、复盘 |

---

## 一、项目级决策（来自 PROJECT.md v0.2）

| 编号 | 日期 | 决策 | 理由 | 来源 |
|---|---|---|---|---|
| D001 | 2026-12-03 | 开源协议定为 **AGPL-3.0** | 保证衍生服务开源，与"自托管 + 隐私优先"的价值观一致；SaaS 化必须回流代码 | v0.2 §1.3 |
| D002 | 2026-12-03 | 采用**维护者模式**：路线图以维护者本人实际使用为准，Issue/PR 欢迎但不承诺响应时间 | 个人项目，避免被外部需求拖死；README 第一天即声明 | v0.2 §1.5 |
| D003 | 2026-12-03 | **不做导出功能**，不列为需求 | 数据本就在本地 SQLite 单文件里，导出可由使用者自行完成；避免为一次性需求写接口 | v0.2 变更说明 |
| D004 | 2026-12-03 | 隐私底线：默认**本地优先**，不配云端 AI 则不向外部发数据；API key 只存 env/`secrets.env` | 人生经历是最高敏感数据，信任是产品前提 | v0.2 §1.4 |
| D005 | 2026-12-03 | 后端 = **P1 纯 RESTful JSON API**，不为任何端写专属逻辑 | 网页/鸿蒙/AstrBot 是三个平级消费者，共享同一契约；端专属逻辑会让契约腐烂 | v0.2 §2 P1 |
| D006 | 2026-12-03 | **时间线是数据层原生结构**（events 表 + 结构化时间字段），不是事后生成的视图 | AI 整理的本质是持续抽取/更新 events，而非每次重读全文 | v0.2 §2 P2 |
| D007 | 2026-12-03 | **原文只追加不修改**（entries），AI 抽取结果（events）可人工修正并保留 revision 快照 | AI 记错却不可改，信任会崩塌；原文保留保证可追溯 | v0.2 §2 P3 |
| D008 | 2026-12-03 | 离线优先 + **服务端权威（LWW）**，不做实时协同 | 个人规模不需要 CRDT/WebSocket；`updated_at` 定胜负足够 | v0.2 §2 P4 |
| D009 | 2026-12-03 | **异步管道**：提交记录立即返回 202，后台 Worker 抽取 | LLM 调用秒级到数十秒，同步会阻塞 API | v0.2 §2 P5 |
| D010 | 2026-12-03 | **向量是缓存不是数据源**（P7）：`vec_*` 可随时删除并从原文全量重算 | 切换 embedding 模型是必然事件；embedding 逻辑必须幂等、可全量重跑 | v0.2 §2 P7 |
| D011 | 2026-12-03 | 技术栈：**Python 3.12 + FastAPI + SQLite(WAL) + sqlite-vec** | AI 生态成熟、异步原生、单文件零运维、向量检索进程内完成 | v0.2 §3.1 |
| D012 | 2026-12-03 | 异步任务 MVP 用**进程内 asyncio 队列**，预留升级 arq/Redis 的接口 | 个人规模无需重型队列；先简单后扩展，接口不变 | v0.2 §3.1/§6.3 |
| D013 | 2026-12-03 | AI 接入抽象为 `AIProvider` 协议（`complete` / `embed`），实现 OpenAI 兼容 + Ollama + Fake | 管道代码只依赖协议，不绑厂商 SDK；本地/云端可切换 | v0.2 §3.1/§6.4 |
| D014 | 2026-12-03 | Embedding 选型 **Qwen3-Embedding-8B GGUF Q4_K_M**，`EMBED_DIM=4096`，独立部署于 8GB 显卡 | FP16 需 15.14GB 装不下 8GB；Q4_K_M 约 4.68GB 有余量；中文检索 C-MTEB ≈73.83 领先 bge-m3 | v0.2 §6.5 |
| D015 | 2026-12-03 | Embedding 以 **llama-server / OpenAI 兼容端点**暴露，后端只认 `EMBED_BASE_URL` | 不依赖具体推理框架，便于换实现 | v0.2 §6.5 |
| D016 | 2026-12-03 | 部署形态 **Docker Compose + Caddy 自动 HTTPS** | 一键部署；生产不允许明文 HTTP 暴露公网 | v0.2 §3.1/§10.1 |
| D017 | 2026-12-03 | 网页端 **React 或 Svelte + Vite + PWA**，不做 WebSocket，轮询/手动刷新足够 | 零安装成本、迭代最快，同时是鸿蒙混合开发的跳板 | v0.2 §8.2 |
| D018 | 2026-12-03 | 鸿蒙端**分阶段**：阶段一用 Web 组件嵌入网页版 + JSBridge 调原生能力 | 一条代码路径服务两端；原生体验不足再考虑 Taro/ArkTS 重写 | v0.2 §8.3 |
| D019 | 2026-12-03 | **AstrBot 插件优先级提前到与后端并行**，排在鸿蒙之前 | 聊天窗口随手记的摩擦远低于开 App；它同时是 API 契约的第一个真实消费者，能尽早暴露设计问题 | v0.2 §8.4 |
| D020 | 2026-12-03 | 开发全程使用 **DeepSeek Harness** | 插件化心智模型与 AstrBot 同构；接入路径现成 | v0.2 §3.1/§12.4 |
| D021 | 2026-12-03 | **假 AI 先行**：阶段零用 `FakeProvider` + 固定脚本跑通"对话→存储→时间线→修正"全链路，再接真 LLM | 让 AI 的不确定性不掩盖 UI 与数据流的 bug；先锁定管道两端契约 | v0.2 §11 阶段零 |
| D022 | 2026-12-03 | 认证 = **单用户长期 token**（`AUTH_TOKEN`），所有 `/api/v1/*` 除 `/health` 外校验 Bearer | 个人自托管，无需账号体系；多设备签发留到以后 | v0.2 §9.1 |
| D023 | 2026-12-03 | 分页统一 **cursor-based**（`next_cursor`），不用 offset 做深分页 | 时间线按时间倒序增长，offset 深分页会越翻越慢 | v0.2 §12.5 |
| D024 | 2026-12-03 | MVP 主动提问用**模板 + 变量填充**（30–50 条），而非 LLM 零样本生成 | 保证前两周提问质量；模板跑顺后再引入自由生成 | v0.2 §7.3 |
| D025 | 2026-12-03 | 主动提问必须**引用具体旧记录**（`context_event_ids` 非空），否则降级为开放式引入并降低优先级 | 无上下文的问题会退化成随机搭讪 | v0.2 §7.2 |

---

## 二、开发环境与工程约定决策（本次会话）

| 编号 | 日期 | 决策 | 理由 | 来源 |
|---|---|---|---|---|
| D026 | 2026-12-03 | `DECISIONS.md` 与 `PROJECT.md` **同置仓库根目录**，暂不建 `docs/` | 与现状一致（PROJECT.md 已在根目录），少一层路径；等文档变多再迁 `docs/` 并同步改 §3.3 目录结构 | 本次讨论 |
| D027 | 2026-12-03 | 开发用 **Python 3.12.16（uv 管理）**，不使用系统自带 3.14 | 文档锁定 3.12；3.14 上 `sqlite-vec`、`pydantic-core` 等可能无预编译轮子。`uv python install 3.12` 已装好，项目内用 `.python-version` 固定 | 本次讨论 |
| D028 | 2026-12-03 | **Embedding 服务部署暂缓**，不作为阶段零/一的前置阻塞项 | 假 AI 阶段完全不碰向量；先跑通链路，服务起在哪台机器（本机 RTX 5060 Laptop 8GB vs 独立 3060 Ti Linux）留待 §6.5 验收时决定 | 本次讨论 |
| D029 | 2026-12-03 | 开发期**先不装 Docker**，用 `uv run uvicorn` 原生跑；容器化在需要部署时补 | 本机无 Docker/WSL2，且 Docker Desktop 需管理员权限与重启；原生跑对阶段零零阻碍。注意：Windows 原生跑 sqlite-vec 需确认扩展 .dll 可加载 | 本次讨论 |
| D030 | 2026-12-04 | **开发机不安装 Docker**；部署目标是"已经装好 Docker 的服务器"。仓库仍按 §10.1 交付 `Dockerfile` + `docker-compose.yml`，作为发布物在首次部署时编写并验证 | Docker 对开发期无收益（单进程 + 单 SQLite 文件，`uv run uvicorn` 更快、热重载与调试更直接）；它的真正价值在跨机器部署一致性，而目标机已具备。仓库仍提供容器化文件，满足 AGPL 项目 self-host 的交付预期 | 本次讨论（替代 D029 中"待定"部分） |
| D031 | 2026-12-04 | 仓库形态约定：默认分支 `main`；提交身份 `YangYuPts <YangYuPts@users.noreply.github.com>`；仓库内换行统一 **LF**（`.gitattributes` 用 `* text=auto eol=lf`，仅 Windows 脚本例外）；本机 `core.autocrlf=false` | 用 GitHub noreply 邮箱避免真实邮箱写进 commit 历史；部署目标是 Linux，仓库内 LF 可避免容器里出现 CRLF 噪音 | 本次讨论 |
| D032 | 2026-12-04 | 阶段零网页壳用 **FastAPI 直接托管静态 HTML + 原生 JS**，零构建、零 node 依赖；正式前端框架留到阶段二再定 | 阶段零目的是验证"提交→时间线→修正"数据链路，引入 Vite/React 只会增加构建链路与 `node_modules` 负担；纯静态页面最快暴露后端契约问题 | 本次讨论 |
| D033 | 2026-12-04 | 数据库迁移用 **手写 SQL + `schema_version` 版本表**（`models/migrations/NNN_*.sql` 按序执行），不用 Alembic | 单机单库、表结构由文档确定，手写迁移轻量可控、无额外依赖；Alembic 的 autogenerate 对 SQLite 约束支持有限 | 本次讨论 |
| D034 | 2026-12-04 | 阶段零**暂不交付** `Dockerfile` / `docker-compose.yml`，首次部署前再写；与 D030 一致 | 开发机无 Docker，提前写的文件没人验证；部署目标机已有 Docker，届时一次写好并实测即可 | 本次讨论 |
| D035 | 2026-12-04 | 在 PROJECT.md §5.2 之外**补两个端点**：`GET /health`（与 `/healthz` 同义，文档写 `/health`）、`GET /api/v1/tasks/{task_id}`（202 返回的 task_id 需要可查询，文档只写了"返回 202 + 任务 ID"未给查询端点） | 文档要求 202 + task_id 但不查任务状态则前端无法知道何时抽取完成；探针惯例用 `/health`，容器里 `/healthz` 也保留 | 本次实现 |
| D036 | 2026-12-05 | 模型设置存数据库 `app_settings` 表（JSON 覆盖层），优先级「DB > env > 默认值」；设置页 PATCH 后**热重建 ProviderBundle**，不重启进程 | 用户要求界面可自定义主/回退/embedding 模型；env 只作默认与兜底，界面改动即时生效，不必改配置文件再重启 | 本次讨论 |
| D037 | 2026-12-05 | **API Key 只在设置页填写，写入服务器 `.env` 的 `AI_API_KEY`，绝不入库**；接口只回显「已配置 + 末四位」 | 数据库文件会被备份/拷走，密钥存库即明文风险；`.env` 已在 `.gitignore`，与 P 类隐私要求一致 | 本次讨论 |
| D038 | 2026-12-05 | 回退模型**由用户在设置页自选**（可留空）；主模型异常（超时/HTTP 错误）时自动尝试回退 | 用户明确要求"给用户提供设置界面，让用户可以自己设置" | 本次讨论 |
| D039 | 2026-12-05 | 开发期 embedding 用本机 Ollama `qwen3-embedding:0.6b`（**1024 维**），替代目标 Qwen3-Embedding-8B（4096 维）；维度由 `EMBED_DIM` / `app_settings.embedding.dim` 决定，变更时自动重建 vec 表（P7），上线目标模型时跑 `reembed_all` | 8B 需约 8GB 显存独显，开发机 5060 Laptop 8GB 同时跑对话与向量会挤；0.6B 对中文短文本足够阶段一验证，且完全本地、无 GPU 争抢 | 本次讨论 |
| D040 | 2026-12-05 | 检索走两条路：`POST /api/v1/search/semantic`（向量 KNN，`scope`=both/entries/events，距离用 cosine）与 `POST /api/v1/search/keyword`（LIKE 兜底，转义 `%`/`_`）；向量表统一声明 `distance_metric=cosine`，维度或度量不匹配自动丢弃重建（P7） | embedding 输出未归一化，L2 会偏向长文本；关键词兜底在向量缺失（模型未启动/未重算）时仍可用 | 本次实现 |
| D041 | 2026-12-05 | 抽取步骤 3 与事件抽取合并为一次调用：事件对象内带 `entities[{name, entity_type, role}]`，Worker 按 `(name, entity_type)` 去重写入 `entities` 并关联 `event_entities`；别名与跨事件消歧暂不做 | 少一次模型往返、少一次 JSON 解析；精确同名 + 实体类型合并足够阶段一，误合并风险低 | 本次实现 |
| D042 | 2026-12-05 | **`events` 是唯一存储单位**；`entries` 是其原始来源，「故事」是基于事件与章节的**阅读视图**，不是存储单元（`story_views` 仅作叙事缓存，可重建） | 用户定稿：故事是阅读单位不是存储单位，底层仍以事件为唯一基本单位。叙事打磨不改事实，事实仍落在 events | 本次讨论 |
| D043 | 2026-12-05 | 新增 `chapters`（`kind`=period/theme）与 `event_chapters`：事件可同时归属时期章节与主题章节；时期由开始时间与精度推导（年/季），主题由实体类型启发式映射，后续可人工调整 | 用户要求「时期 + 主题」两种章节都做：时期让时间线成形，主题让「家庭/健康/职业」这类线索可浏览 | 本次讨论 |
| D044 | 2026-12-05 | 追问引擎 = **记录后追问**：抽取完成后规则标记信息缺口，再由 AI 决策 `continue/questions/closing`；**一次只问一个问题**，问满 3 个或用户明确不想聊/连续短答即停止，写入 `followup_sessions.stop_reason` | 用户要求 AI 判断信息是否齐全、用户是否还想聊，而不是固定追问；必须有明确停止判据，不能靠猜语气无限追问 | 本次讨论 |
| D045 | 2026-12-05 | 叙事打磨**只改表达**（语序/结构/标点/去重/口语转书面），禁止新增事实；打磨稿存 `story_views.narrative`，默认展示；用户原话永久保存在 `entries`，界面默认隐藏、可展开对照 | 用户要求 AI 只优化语言、保留原话但默认隐藏；事实字段（时间/地点/人物）只能来自用户原话 | 本次讨论 |
| D046 | 2026-12-05 | 跨故事关联由 AI **提议** `timeline_links`（`caused/precedes/part_of/contrast/related` + `evidence` + `confidence`），状态 `proposed`，用户确认后才 `confirmed`；`rejected` 保留防止重复提议 | 用户希望 AI 思考故事之间的因果与关联，但不能替用户断言「因为…所以…」 | 本次讨论 |
| D047 | 2026-12-05 | 追问回答合并回原事件：AI 只补**空**字段，已有值的字段不覆盖；时间字段只有回答给出的精度更细时才改写；合并写 `event_revisions(changed_by='ai')` 且 `revision+1`；被完全吸收的新事件标 `status='merged'`，从时间线隐藏，实体与来源 entry 改挂原事件 | 用户要求「AI 帮我优化/补全，但不要改我确认过的事实」；同一次经历不能因为追问散成两个事件 | 本次讨论 |
| D048 | 2026-12-05 | 新增 `DELETE /api/v1/events/{id}`：事件软删除（`status='deleted'`），同时删 `event_chapters` 与 `vec_events` 行；原始 `entries` 保留，`/events/{id}` 返回 404，时间线/章节/检索不再出现 | 用户反馈「记录的经历删不掉」：`DELETE /entries` 只删原始记录、事件仍留在时间线；删除按钮要作用在用户看到的那条经历（事件）上 | 本次修复 |
| D049 | 2026-12-05 | 追问改为**严格一次一问、只问缺口**：AI 每次只返回 `question`（单个），问题必须引用本条原话/待补字段；不再把其他记录摘要喂给模型当素材，禁止空泛的感受/意义类问题；下一问基于最新回答实时生成，不预排问题队列（**优先级部分已由 D051 修订**：不设固定顺序，由 AI 判断） | 用户反馈「追问内容非常离谱，关键的时间地点人物反而没问」：原因是模型一次预生成多个问题且被无关记录分散；收紧输入与输出格式 | 本次修复 |
| D050 | 2026-12-05 | 新增**回收站**：事件软删写入 `deleted_at`（`status='deleted'`），原始记录仍用 `status` 语义软删；保留天数存 `app_settings` 的 `trash.retention_days`（默认 30，0=永不清理，上限 3650），后台每小时清理一次过期内容，也可手动 `POST /trash/purge`；恢复事件时重挂章节并补向量；彻底删除会连带清 `event_*`、`timeline_links`、`vec_*` 与追问会话 | 用户要求「增加回收站，可以自定义时间后再删除」：直接物理删除不可逆、误删代价高；保留期让删除可回退，自动清理防止无限膨胀 | 本次实现 |
| D051 | 2026-12-05 | 追问**不设固定优先级**（修订 D049）：规则层只列出缺口事实（时间/地点/人物/原因/结果），先问哪一项由 AI 结合原话、上下文和用户语气自己判断；缺口清单在 prompt 里明确标注「不代表重要性」 | 用户要求「不要固定优先级，由 ai 自己决定」；固定顺序会让提问机械化，也容易错过对还原经历最关键的缺口 | 本次修订 |
| D052 | 2026-12-05 | 删除二次确认做成**可配置偏好** `ui.confirm_delete`（默认 `true`）：时间线删除先弹自定义确认框，可勾选「以后都不提示」，勾选即把偏好写库（PATCH `/settings`）；设置页「界面」卡片可重新开启 | 用户要求「第一次删除时弹出小窗口，可以勾选以后都不提示，然后在设置页里也可以调整」；偏好写库而非 localStorage，多端一致，且与回收站保留期同属 app_settings | 本次实现 |
| D053 | 2026-12-05 | 事件抽取默认**一段话 = 一个事件**：只有换时间点/地点、或明确出现「后来」「第二天」等新阶段才拆；同一件事的补充说明（谁、在哪、为什么、感受）并入该事件的 `description`，宁可合并不过度拆分；假 AI 同步不再按分号切句 | 用户反馈「去年冬天我妈住院那阵子，我每天下班都往医院跑」被拆成两个事件——同一段经历应是一个事件；原 prompt 没写拆分规则，模型按分句切 | 本次修复 |
| D054 | 2026-12-05 | 章节故事：`GET /chapters/{id}/story` 用该章节可见事件（排除 deleted/merged）合成叙事，存 `story_views` 缓存；指纹 = 章节 id + 每个事件的 `id@updated_at`，指纹变才重写；`?refresh=true` 强制重写；模型失败退化为按时间连接标题；网页 `/chapter?id=` 展示故事与事件清单 | 用户要「AI 总结完善时间线和故事」；故事只是阅读视图，缓存可丢（P7），避免每次浏览都调模型 | 本次实现 |
| D055 | 2026-12-05 | 首页改为**聊天式界面**（`/` → `chat.html`），原时间线页挪到 `/timeline`；新增 `chat_messages` 表与 `POST /chat/say`（一句话落 entry + 入队抽取 + 同步回应与至多一个追问）、`GET /chat/messages`、`POST /chat/open`（离开 6 小时后主动开场）；回应与追问由 `app/chat_engine.py` 一次生成，沿用 §7 缺口规则但不预排问题 | 用户要求「界面像在和一个朋友聊天一样，重点开发主动提问」；聊天降低记录门槛，AI 接话 + 单问比表单更自然；对话历史独立于 entries，事实仍只来自 entries | 本次实现 |
| D056 | 2026-12-05 | `/chat/open` 增加**续问**：最后一条消息是助手且带未答问题（`_pending_question`）时，走 `compose_resume` 接着该问题问（响应 `resumed=true`），而不是重新开场；6 小时内仍不打扰；助手消息带问题即视为待答，用户答完（或收住）后自然消失 | 用户要求「离开切回来时，如果上次的话题还没问完，AI 可以接着问，而不是重新开场」；同一话题被打断后重开会让对话割裂，也会丢掉刚建立的情境 | 本次实现 |
| D057 | 2026-12-05 | AstrBot 插件接入「我会永远陪着你」的 **external-memory-provider v1**：遍历 `get_all_stars()` 找 `astrbot_plugin_private_companion` → `star_cls.extension_api`，注册 `read/write` provider（前台回复、后台主动联系/日记共用），并开放 `treering_search_timeline` / `treering_remember` 两个 LLM 工具给其他插件；不改对方代码 | 用户要求直接接入陪伴插件实现主动提问，同时适配其他插件；这是对方公开的扩展契约，随其版本升级最稳；fork 或读对方数据库会耦合 | 本次实现 |
| D058 | 2026-12-05 | 设置页 v2：模型服务改为「提供商列表」+「角色绑定」（参考 AstrBot）。每条提供商含 `id/kind/type/name/base_url/model/enabled/params/note`，可增删改；`roles.chat_primary` + `chat_fallbacks`（≤5）+ `embedding` 指向提供商；Key 按提供商写 `.env` 的 `TREERING_KEY_<ID>`（旧 `AI_API_KEY` 兜底，接口只回显末四位）；PATCH 即时重建调用链，维度变化自动重建向量表 | 用户要求「参考 AstrBot 结构，自定义范围更大」；单一「主/备/嵌入」三件套无法表达多级回退与多个嵌入模型；逐提供商 Key 避免换模型时互相覆盖 | 本次实现 |
| D059 | 2026-12-06 | 启动兜底：`effective()` 迁移旧版 `primary/fallback/embedding` 时改用迁移出的角色，而不是环境默认角色；提供商/角色数据损坏或与默认值错配时记 warning 并回退（角色按提供商顺序重新推断），不让整个应用启动失败 | 旧库三件套 + `FAKE_AI=1` 混用会得到 `fake-chat` 角色配 `default-chat` 提供商，`normalize_roles` 抛错导致 uvicorn 启动失败；设置数据是可修复的配置，不应阻断服务 | 本次实现 |
| D060 | 2026-12-06 | 供应商类型改为 `app/vendors.py` 预设表（16 种：DeepSeek/OpenAI/Anthropic/Gemini/Moonshot/百炼/智谱/硅基流动/OpenRouter/Groq/xAI/Mistral/Ollama/LM Studio/自定义兼容/假模型），每项带协议、默认 Base URL、常见模型；切换类型自动切换 Base URL；`POST /settings/models/available` 用表单里的类型/地址/Key 现场读取账号模型（OpenAI 兼容 `/models`、Ollama `/api/tags`、Anthropic `/v1/models`、Gemini `/v1beta/models`），设置页用下拉选择而不是手写；新增原生 `AnthropicProvider`（Messages API）与 `GeminiProvider`（generateContent/embedContent） | 用户要求「类型包含常见供应商、切换类型同时切换 baseurl、填 Key 后可读取可用模型让用户选择」；手填模型名易错且各网关模型集不同；原生协议无法用 OpenAI 兼容层覆盖 | 本次实现 |
| D061 | 2026-12-06 | 设置页拆成「对话模型 / 嵌入模型」两块，各有独立添加入口；添加弹窗里用途由入口决定（弹窗内不再选用途），字段顺序改为 Base URL → API Key → 模型 | 用户要求「Key 输入框放到选模型下拉框前面」「嵌入模型和对话模型用两个不同区域和入口」；先填 Key 才能读模型，顺序应与之匹配；分区也减少把对话模型误配成嵌入 | 本次实现 |
| D062 | 2026-12-06 | 时间线页（`/timeline`）按「纪念册」方向重做：首屏先看**故事目录**（时期/主题章节卡片），下面才是按年份分组的全部记录；年份标题吸顶、cursor 无限滚动、点条目开右侧详情抽屉（来源原话/章节/修正次数）；`GET /timeline` 增加 `total`、`range`、`updated_at`，`GET /chapters` 增加 `preview`（最近一条事件标题） | 用户选定「年轮/纪念册」风格、首屏故事目录、移动端暂缓；原页面是扁平 50 条列表，无分组/无分页/编辑要手打 ISO；概览与预览需要后端补字段，避免前端多次请求 | 本次实现（P0+P1 的浏览部分） |
| D063 | 2026-12-06 | 时间线筛选做在服务端：`GET /timeline` 新增 `year`、`chapter_id`、`entity_id` 三个可组合参数，同时作用于分页与 `total/range` 统计，并回显 `filters`；前端「年份 chip」是**筛选式跳转**（点某年只看那年，再点回全部），章节下拉按 kind 分组，抽屉里的实体 chip 点击即按该实体筛选 | cursor 分页下"滚动到某年"不可靠（目标年份可能未加载）；筛选语义与统计一致，实现简单且可复用；用户要的是"快速到达某一年"，筛选比滚动更确定 | 本次实现；年份 chip 的按下态即当前筛选 |

---

## 三、未决事项（Pending，需人工输入或验证）

| 编号 | 事项 | 阻塞什么 | 备注 |
|---|---|---|---|
| Q001 | Embedding 跑在哪台机器：本机 RTX 5060 Laptop（8GB, sm_120）或独立 3060 Ti Linux | 阶段一向量化步骤 | 5060 属 Blackwell，llama.cpp 需较新 CUDA 构建；8GB 装 4.68GB 权重可行但 batch 要小。**开发期已先用本机 Ollama `qwen3-embedding:0.6b`（1024 维，见 D039），上线 8B 前再定机器** |
| Q002 | 话题图谱初始树（童年/成长/事业/家庭/转折/感悟…） | 阶段二主动提问 | 需人工整理一份初始话题树 |
| Q003 | 事件合并策略（相似度阈值 + 用户确认？） | `POST /events/{id}/merge` | v0.2 附录 2 |
| Q004 | 多设备 token 管理是否 MVP 后立即做 | 认证层演进 | 当前单 token |
| Q005 | 是否需要独立情感浓度评估步骤 | 话题打分 w4 权重 | v0.2 附录 4 |
| Q006 | 云端/本地 AI 的"绝不出网"边界是否写进产品承诺 | `/meta` 与隐私声明 | v0.2 附录 5 |
| Q007 | Docker + Caddy + 域名何时接入 | 部署与 HTTPS | 开发期本地 HTTP 即可 |
| Q008 | AstrBot 实例与聊天平台适配器（QQ/Telegram…） | 阶段一验收 | 需现成实例 + 插件配置 |
| Q009 | GitHub 仓库名与可见性（建议 `TreeRing`，公开） | 发布 | 公开才符合 AGPL 与 self-host 定位；发布时确认无密钥泄露 |

---

## 四、本机环境基线（2026-12-03 实测）

| 组件 | 版本 / 路径 | 说明 |
|---|---|---|
| OS | Windows（x64） | 开发机 |
| git | 2.56.0.windows.4 | ✅ |
| Python（项目） | **3.12.16** · `C:\Users\YangYu\AppData\Roaming\uv\python\cpython-3.12.16-windows-x86_64-none\python.exe` | uv 安装，**项目用这个**，不用系统 3.14.3 |
| uv | 0.13.10 | ✅ 依赖与解释器管理。注意：DSH 沙箱默认只允许写工作区，`uv` 默认缓存 `%LOCALAPPDATA%\uv\cache` 会被拒绝 → 项目内设 `UV_CACHE_DIR=.uv-cache`（加进 .gitignore）即可免审批 |
| Node | v24.13.0 / npm 11.6.2 | ✅ |
| pnpm | 12.26.0 | ✅ 阶段二前端用 |
| sqlite3 CLI | 3.54.1 · `C:\Users\YangYu\AppData\Local\Programs\sqlite3` | ✅ 已加入用户 PATH（新开终端生效） |
| sqlite-vec | 0.1.9（PyPI 轮子，自带 .dll） | ✅ **已验证**：`sqlite_vec.load()` + `vec0` 建表 + KNN 查询在 Win + Py3.12 正常 |
| GPU | RTX 5060 Laptop，8151 MiB，驱动 621.47 | Blackwell / sm_120，跑 llama.cpp 需较新 CUDA 构建 |
| DevEco Studio | `C:\Program Files\Huawei\DevEco Studio\bin` | ✅ 已装（阶段三鸿蒙用） |
| Docker / WSL2 | **均未安装** | 见 D030（开发机不装） |
| Ollama | **0.40.21** · `C:\\Users\\YangYu\\AppData\\Local\\Programs\\Ollama` | ✅ 已装并运行（`127.0.0.1:11434`）；已拉 `qwen3-embedding:0.6b`（639 MB，1024 维，见 D039） |

## 五、待办提醒（安装类）

| 项 | 状态 | 备注 |
|---|---|---|
| Docker Desktop | **决定不装**（见 D030） | 部署目标机已装 Docker；开发用 `uv run uvicorn` 原生跑，容器文件首次部署时补 |
| 鸿蒙 SDK / 真机签名 | 待定 | DevEco 已装，SDK 是否下载完需在 IDE 内确认 |
| Ollama | ✅ 已装（2026-12-05） | 服务 `127.0.0.1:11434`；已拉 `qwen3-embedding:0.6b`（1024 维） |
| DeepSeek API Key | **待填写** | 打开 `/settings` 页在对应提供商里填入并保存，写入 `.env` 的 `TREERING_KEY_<ID>`（见 D058） |

---

## 六、Windows 开发环境坑（2026-12-04 实测）

| 现象 | 原因 | 处理 |
|---|---|---|
| `uv` 初始化缓存报 `拒绝访问 (os error 5)` | `UV_CACHE_DIR` 传了 MSYS 风格 `/c/...`，uv 是 Windows 程序，会解析成 `C:\c\...`（无权限） | 用 Windows 路径：`UV_CACHE_DIR=C:/Users/YangYu/Desktop/TreeRing/.uv-cache` |
| `uv` 下载依赖报 TLS 证书错误 | 本机 TLS 经 Watt Toolkit 中间人，Mozilla CA 包不认它的根证书 | 设 `UV_SYSTEM_CERTS=1`（`UV_NATIVE_TLS` 已弃用）；git 侧用 `http.sslBackend=schannel` 走 Windows 证书库 |
| `sqlite3.OperationalError: not authorized` | Python `sqlite3` 默认禁止加载扩展，`sqlite_vec.load()` 不会自动开启 | 先 `conn.enable_load_extension(True)`，加载完再关掉（见 `models/vector.py`） |
| pytest 在临时目录报 `PermissionError` | pytest 的 tmpdir 用 `mkdir(mode=0o700)`，本机沙箱会把 0700 落成不可访问的 ACL；系统 Temp（`C:\Users\YangYu\AppData\Local\Temp\dsh-*`）也被拒绝创建子目录 | 禁用 pytest 内置 tmpdir（`-p no:tmpdir`），测试用自建 `.tmp/runs` fixture（`mkdir(mode=0o777)`）；`.tmp/` 已 gitignore |
| 写 `pyproject.toml` 偶发 `ReplaceFileW EIO (Win32 1175)` | 原子替换失败 | 直接重试即可 |

---

## 七、P0 数据可信性（2026-12-06）

| 编号 | 决定 | 理由 |
|---|---|---|
| D064 | **单写者**：全进程只有一条写连接，写操作持 `RLock` 且显式 `BEGIN IMMEDIATE`；读请求各开独立只读连接（WAL 下读写不阻塞） | 消除 Worker 并发 2 时 await 之间的事务交错；读不再与写抢同一连接 |
| D065 | 一个 entry 的 `events`、`event_entries`、`entities`、`event_entities`、`chapters` 在**同一个事务**内提交，任何一步失败整体回滚 | 不留「事件写了一半」的半成品 |
| D066 | 新增 `pipeline_jobs` 持久化任务表；启动时 `running → queued`；失败按 `5s × 2^(n-1)`（上限 300s）指数退避，5 次后 `failed`；提供 `POST /api/v1/tasks/{id}/retry` | 进程重启不丢任务，失败可人工重试 |
| D067 | `POST /entries` 支持 `idempotency_key`（请求体或 `Idempotency-Key` 头），重复请求返回原 entry 与最近任务，不再新建记录 | AstrBot / 客户端网络重试不会产生重复记忆 |
| D068 | 事件时间、地点、实体或状态变化后重算 `event_chapters`；merge 时迁实体、删旧章节、**删 vec_events**；故事指纹包含章节 `name/kind/updated_at` 与事件标题 | 派生数据（章节、向量、故事缓存）始终与源事件一致，旧向量不可被召回 |
| D069 | 用户时区 `ui.timezone`（默认 `Asia/Shanghai`）；年份分组、季节、`/timeline?year=` 均按本地时区计算；`start_time` 为空的事件进入「时间待定」区而不是消失 | 避免 UTC 把 12 月 31 日晚上的事算到次年；无时间的事件也必须可见 |
| D070 | 向量缓存记录 embedding 模型名与维度（`vec_meta` 表）；同维度换模型也触发重建；`scripts/reembed_all.py --status` 报告 `needs_reembed` 与各表 model/dim/count | 防止新旧模型向量混用导致检索异常 |
| D071 | 设置 PATCH 先「构建 provider 并校验」（含角色引用 provider 必须 enabled、时区必须可解析），全部通过后才落库；失败返回 400 且不改变任何设置 | 不出现「设置已保存、运行态没变」的不一致 |

> 依赖变化：新增 `tzdata`（Windows 自带 zoneinfo 缺 `Asia/Shanghai`，缺它会抛 `ZoneInfoNotFoundError`）。

---

## 八、关联确认、话题与主动提问（2026-12-06）

| 编号 | 决定 | 理由 |
|---|---|---|
| D072 | `timeline_links` 保持原表，新增 `decided_at`；`/links` 只读 `proposed` 列表，accept/reject 后改状态；已决策的不能再改（409）；已拒绝的 from/to/relation 不再提议 | 用户要「关联 / 忽略」的闭环，但不做复杂图谱；拒绝要能记住 |
| D073 | 话题 MVP 只做「聚合与浏览」：`topics` + `topic_events`，候选来自实体、章节主题（`kind='theme'`）与人生关键词；不做无限层级、不自动改写事件 | 先让用户能按话题翻经历，避免过早引入话题树与自动归类 |
| D074 | 移除 worker 自动创建 followup 会话；追问只由 `/chat/start`（时间线「写一件新事」）按需创建；同一 entry 只允许一个 `status='open'` 会话（部分唯一索引 + IntegrityError 复用） | 首页聊天与时间线两套追问会重复调用模型；用户要求统一入口并修复「答完第一问返回空问题」 |
| D075 | AstrBot 主动提问走「定时检查 + 闸门」：限频（最小间隔 / 每日上限）、免打扰时段、拒绝退避、只对配置的授权会话生效；问题写入时间线时带幂等 key | 主动打扰必须有边界；幂等 key 防止重试重复记录 |

## 九、用户数据导入导出（2026-12-26）

| 编号 | 决定 | 理由 |
|---|---|---|
| D076 | ~~用户数据导出为 JSON 快照（`format: treering-export`，`version: 1`），只含用户数据表……不含 `app_settings`、API Key（`.env`）、向量缓存与 pipeline 任务；导入为整体覆盖……模型设置与 API Key 保持原样~~（已被 D077 细化：仍保留「仅数据」范围作为默认） | P6 用户数据可带走；导入失败不能破坏现有数据；向量是可丢弃缓存（P7）；入口放在设置页，不引入新的运维依赖 |
| D077 | 数据备份/恢复分两个范围，用 `scope=data\|full` 区分（默认 `data`）：「仅数据」只含用户数据表（entries、entities、events、chapters、event_chapters、event_entries、event_entities、event_revisions、timeline_links、topics、topic_events、topic_probes、followup_sessions、chat_messages、story_views），导入只替换数据、设置与密钥保持不变（允许导入完整备份，只取数据）；「完整备份」额外带 `settings: {values, secrets}`（值取 `app_settings` 的全部已知配置项，密钥取 `.env` 的 `TREERING_KEY_*` 与 `AI_API_KEY` 明文；**密钥部分已由 D078 细化：只有加密导出的完整备份才带 secrets，未加密导出一律不含密钥**），导入必须用完整备份，并同时恢复设置与密钥。完整导入校验：未知配置项、非法值、secrets 变量名不匹配 `AI_API_KEY`/`TREERING_KEY_*`、角色缺失或提供商类型未知 → 400 且不改数据/设置/`.env`；校验通过后先停 worker、备份当前状态（完整导入备份含设置与密钥）、单事务替换数据（完整时同事务替换 `app_settings`）、再写密钥并重建 AI bundle、应用时区、必要时重建向量表，后台重嵌入。 | 用户需要「整机迁移」与「只迁移记忆」两种用途；密钥必须可随完整备份恢复，但仅数据导出绝不能泄露密钥；写入其他 `.env` 变量会扩大攻击面，所以只允许 AI 密钥变量；完整导入也要先整体校验，避免恢复一半 |
| D078 | 导出备份支持用户自设密码（至少 6 位，可留空）：`POST /api/v1/data/export` 接收 `{"scope", "password"}`；有密码时整份明文备份（完整备份此时才含 `settings.secrets`）经 AES-256-GCM 加密（PBKDF2-SHA256、60 万次迭代、16 字节随机盐、12 字节 nonce、AAD 绑定 `format/version/kdf/iterations/cipher/salt`），输出 `treering-export-encrypted` 信封（`format`/`version`/`exported_at`/`kdf`/`iterations`/`cipher`/`salt`/`nonce`/`ciphertext`）；无密码时等同 GET，不加密且不保存 API Key。`GET /data/export` 与不带密码的 POST 导出永远不含 `settings.secrets`。导入时识别信封：请求体为 `{"backup": 信封, "password": "..."}`（或把 password 放顶层不含 tables 的包装里）；缺失/错误密码、GCM 校验失败返回 400 `invalid_backup_password`（数据不动），解密后的明文走原有校验与流程。完整导入时若备份没有密钥（未加密完整备份），保留当前环境 API Key 并在响应里 `secrets_restored=false`。前端：导出弹窗输入两次密码（一致性/长度校验），导入加密文件时弹密码框再确认覆盖；只有加密完整备份的提示里说明包含 API Key。依赖新增 `cryptography>=43`。 | 用户要求「导出备份增加密码加密，同时提供不加密选项，不加密不保存 API Key」：明文备份文件里放 API Key 风险大，把密钥绑定到「整份加密」而不是「完整备份范围」；密文整体认证防篡改；不加密/仅数据导出不含密钥，导入 incomplete 完整备份不覆盖现有 Key，避免误清空 Key |
| D079 | 导出弹窗（`app/static/settings.html` + `settings.js`）把「不加密导出」做成独立复选框：默认不勾选=加密，必须输入两次至少 6 位密码；勾选后隐藏并禁用两个密码框、清空密码，以 `password: null` 调 `POST /data/export`，导出明文且不含 API Key。导入密码防暴力：新增 `app/attempt_limit.py` 的 `ImportPasswordLimiter(max_attempts=5, cooldown_seconds=900, clock=time.monotonic)`（线程安全，进程内内存计数，按客户端 IP）；加密导入失败（`BackupPasswordError`）计一次失败，成功解密或冷却结束清零；第 5 次失败起锁定 15 分钟，返回 429 `too_many_attempts` 且 `Retry-After` 头（秒），锁定期间不尝试解密、正确密码也拒绝；未达上限时 400 `invalid_backup_password` 消息附「还可再试 N 次」。`api_error` 增加可选 `headers`。前端导入加密文件失败时保留密码弹窗并提示错误（不重新选文件），成功后关闭。 | 用户要求「在输入密码的界面单独设置一个不加密的选项，同时导入时如果输入密码错误次数太多，应该有相应的措施」：明文选项显式可见避免误解；导入接口无需登录以外的凭据即可被外部请求，需限制在线猜密码；用固定冷却窗口而非递增延迟，行为可预测且实现简单；进程内计数对单用户自托管足够，重启即清零 |

## 十、界面整体打磨（2026-12-27）

| 编号 | 决定 | 理由 |
|---|---|---|
| D080 | 新增 `app/static/common.js` 作为所有静态页共享的前端公共层：统一访问令牌读写（`treering.token`）、`TR.api` 封装（自动带 Bearer、401 触发令牌弹窗）、`TR.toast`、线性 SVG 图标（`TR.icon`/`TR.hydrateIcons`）、主题（`treering.theme` = auto/light/dark，落到 `<html data-theme>`，auto 跟随 `prefers-color-scheme`）以及共享顶栏（聊天/时间线/话题/设置 + 外观切换 + 钥匙按钮）和令牌弹窗。所有页面（聊天、时间线、话题、设置、回收站、章节）统一使用 `<header id="app-header">`，移除页面内手写旧顶栏与独立「返回聊天/回时间线」链接，不引入任何 CDN/外部字体/构建工具。 | 之前各页各自实现标题栏、令牌和图标（emoji），入口互相跳转不一致、回收站缺令牌入口；共享一层后改一处全站生效，仍是「零构建」静态壳 |
| D081 | 聊天页打磨：无消息时显示欢迎语与 3 条可点击示例；历史与实时消息按本地日期插入「今天/昨天/日期」分隔；AI 回复改用三点动画而不是「…」；发送按钮显示 spinner 并禁用；发送失败在消息流内保留「重试」按钮（复用同一条用户消息文本，不重复插入气泡；不生成 entry 的失败重试不会产生重复记录，超时但后端已落库的极端情况可能重复一次，可接受）；气泡悬停/聚焦显示复制按钮；消息区滚动离底后右下角出现「回到底部」。 | 聊天是主入口，要像聊天软件：有引导、有反馈、失败可恢复、长对话能快速回到底部 |
| D082 | 时间线与纪念册打磨：加载时显示骨架屏（首屏骨架 + 章节卡片骨架）而不是空白；章节卡片增加「翻开这一章 ›」入口；搜索词在结果标题中 `<mark>` 高亮并标注「事件/原文 · 语义匹配 · 距离」；编辑弹窗的开始时间改为本机 `datetime-local`（`toLocalInput`/`fromLocalInput` 转 ISO），时间精度选项改中文（精确时刻/具体某天/某月/某年/一段时间/不确定）；≤640px 时详情抽屉全屏、章节单列。 | 消除白屏闪烁，日期编辑不用手写 ISO 字符串，移动端可正常使用 |
| D083 | 设置页打磨：顶部新增粘性分区导航（模型/角色绑定/主动提问/界面与数据/外观/备份）；新增「外观」卡片（跟随系统/浅色/深色，与顶栏按钮共用 `TR.theme`）；底部操作条改为粘性 `.save-bar` 并显示「有未保存的更改」提示（角色/主动提问/界面控件变更时出现，保存或重新加载后消失）；提供商弹窗的温度/最大 token/top_p/超时/自定义请求体/备注收进折叠的「高级参数（可选）」；数据导入按钮加 `ghost danger` 样式，数据块卡片化。 | 设置项变多后需要目录与「是否已保存」反馈；常用项保持简单，高级项默认收起 |
| D084 | 本次只改 `app/static/*` 与文档，不改后端接口与迁移。验证：`node --check` 全部静态 JS 通过；`uv run ruff check app tests scripts integrations` 通过；`uv run pytest -q` 124 passed。真实浏览器截图自查未能在沙箱内完成（无头 Edge 的 IPC 被沙箱拒绝），改为临时 Fake AI 服务 + API 播种数据核对接口与静态页内容。 | 纯前端改动保持后端零回归风险 |
| D085 | PWA 离线壳：新增 `app/static/manifest.webmanifest`（name/short_name/start_url=/ /scope=/ /display=standalone /theme_color=#3e6b4f /192+512 图标，512 同时声明 `maskable`）、`app/static/sw.js` 与 `app/static/icons/icon-192.png`、`icon-512.png`（纯 Python stdlib 生成，绿底年轮图案）。`app/main.py` 新增 `GET /manifest.webmanifest`（`application/manifest+json`）与 `GET /sw.js`（`Service-Worker-Allowed: /`、`Cache-Control: no-cache`），使 Service Worker 能控制根作用域；六个静态页 `<head>` 统一加 manifest/theme-color/favicon/apple-touch-icon。`common.js` 在安全上下文注册 sw、监听 offline/online 弹 toast。SW 缓存策略：`VERSION` 常量 + 安装时预缓存 `SHELL`（六个页面路由、静态 HTML/JS/CSS、manifest、图标）；导航请求网络优先、失败回退缓存（`ignoreSearch`）；`/static/` 资源与 manifest 同样网络优先、失败回退缓存并写回（避免静态资源更新后长期命中旧缓存）；`/api/`、`/health`、`/healthz`、`/sw.js` 与非 GET 一律不缓存。更新静态资源不需要改 VERSION，但改了缓存清单需升 `VERSION`。 | 阶段三「PWA 离线能力完善」：零构建、零新依赖、不改数据契约；离线只保壳，记忆数据始终以服务器为准，避免离线写入冲突与密钥缓存风险 |
| D086 | 新增 `tests/test_pwa.py`（7 条）：manifest 字段与图标可达、`/sw.js` 根作用域头与内容、SHELL 条目全部 200、图标 PNG 头与尺寸、六个页面都链接 manifest/theme-color/apple-touch-icon/common.js、common.js 注册 sw 与网络监听、manifest JSON 合法。已知限制：Service Worker 只在安全上下文生效（localhost/HTTPS），局域网 HTTP 不生效；离线时数据操作不可用。 | 保证缓存清单与页面引用不会漏项或 404 |
| D087 | 访问令牌入口迁入设置页：`common.js` 新增 `TOKEN_SETUP_KEY = "treering.tokenSetupDone"`、`tokenSetupDone()`、`markTokenSetupDone()` 与动态创建的一次性引导弹窗 `openTokenDialog`（三步说明、AUTH_TOKEN 输入、稍后再说/保存并继续）；`maybeFirstRunTokenSetup()` 在无令牌且未完成首次引导时自动弹出，已有令牌则静默标记完成，保存或关闭后不再出现。六个页面移除顶栏钥匙按钮、页面内 `#token-dialog`/`#token-gate`/`.token-box`；`settings.html` 新增 `#sec-token` 卡片（`#settings-token`、`#save-settings-token`、`#token-state`）并置于设置目录首位；`settings.js` 改用 `TR.token()`/`TR.saveToken`/`TR.openTokenDialog`，无令牌时不再自动弹窗而是提示到设置页填写；各页无令牌提示统一为「设置 → 访问令牌」。令牌仍保存在浏览器 localStorage（`treering.token`），不随备份导出。 | 令牌是每台浏览器各自保存的一次性配置，不常改，不应占主界面顶栏；首次使用经弹窗完成引导，之后统一在设置页管理 |
| D088 | 其余内页与纪念册主界面视觉统一：聊天/时间线/话题/回收站/章节/设置统一 `<header class="topbar">`（品牌、tagline、导航含回收站、主题按钮）；话题、回收站、章节、设置页改为 `body.book-body` + `main.book.*`，统一顶部 hero（kicker、衬线标题、说明）；`style.css` 追加统一层（内页容器 900px、`.book .card` 圆角阴影与衬线标题、章节故事事件列表按 `.item` 时间线样式、话题卡片/建议行/详情卡、回收站列表/保留设置行、设置令牌卡片与引导弹窗样式，以及 640px 移动端适配）。不引入任何构建工具或外部资源。 | 主界面（纪念册）的纸感已经定下，其余页面沿用同一套版式，避免各页各一套风格 |
| D089 | 设置页拆分为六个小页（访问令牌 / 模型 / 角色绑定 / 主动提问 / 界面与外观 / 数据备份）：`settings.html` 改用 `nav.settings-tabs[role="tablist"]` + `button.settings-tab[data-settings-tab]`，各卡片加 `data-settings-tab`，同一分区的卡片（两个模型卡、界面与外观两卡）共用一个标签；`settings.js` 新增 `switchTab`/`initTabs`/`TAB_ALIASES`/`TAB_HASH`/`SAVE_TABS`/`syncSaveVisibility`，只显示当前小页卡片，支持 URL hash 深链接（旧 `#sec-*`/`#data-card` 锚点仍映射到对应分区）、左右方向键切换；无令牌时强制停在「访问令牌」小页，保存令牌后跳到「模型」。测试按钮移入「角色绑定」卡片。保存按钮从底部粘性条改为固定右下角的 `.save-fab`（三处可保存表单所在小页常显、其它小页仅在「有未保存的更改」时显示），状态提示与未保存提示并入该悬浮条；`.settings-main` 底部留白加大，避免遮挡内容。 | 设置项越来越多，单页滚动不易找到目标；按类别分页后每页只关心一类设置，保存按钮固定在右下角不挡表单 |

验证：`node --check` 全部静态 JS 通过；`uv run ruff check app tests scripts integrations` 通过；`uv run pytest -q` 137 passed（`tests/test_token_ui.py` 6 条，覆盖设置页令牌卡片、旧令牌 UI 已移除、各页统一顶栏与 hero、首次引导脚本标记、设置/应用/聊天 JS 使用共享令牌层，以及设置页六个分区标签与右下角悬浮保存条）。

## 十一、阶段二：朋友式主动提问与数据驱动话题（2026-12-27）

| 编号 | 决定 | 理由 |
|---|---|---|
| D090 | 话题候选数据驱动，不做固定模板库：`app/topics.py` 重写，`suggestions` 合并「未完成追问线索 / AI 归纳主题 / 空白年份 / 实体 / 章节主题 / 关键词」，无数据时给 3 条冷启动种子；新增迁移 `009_topic_suggestions.sql`（`topic_suggestions` 表：name、kind、reason、source、event_ids、status pending/accepted/dismissed、decided_at）。`POST /topics/suggestions/dismiss` 可忽略（规则候选落 dismissed 记录，之后不再出现）。 | 固定 30–50 条模板难贴合个人经历；从真实事件缺口、实体与 AI 归纳里长出的候选才有温度。用户 m05911 明确重点是「给 AI 准确的提示词」。 |
| D091 | AI 归纳主题：抽取管道末尾（步骤 6）`_suggest_topics` 在未删/未合并事件 ≥3 时（10 分钟节流、pending 建议 <5）调用 `generate_theme_candidates`（`step="topic_suggest"`），让模型从最近事件归纳 3–5 个口语化主题+原因+关联事件，落为 `ai_theme` 建议；被加入话题后自动标 accepted。 | 让话题贴着用户的真实经历长出来，而不是通用目录。 |
| D092 | 话题状态自动推进：`recompute_status` 按挂载事件数 0→unexplored、1–5→partial、≥6（覆盖度 ≥0.6）→covered，暂停为 paused；`select_next` 打分选主动方向：未完成线索 90 > AI 主题 80 > 未探索/聊到一半话题 75/70（12 小时内问过不再问）> 空白年份 60 > 实体/章节/关键词 40 > 冷启动；提问写 `topic_probes`、更新 `last_probed_at`。 | 让「话题」不只是列表，而是主动提问时真正会用的记忆结构。 |
| D093 | 提示词改为朋友式：`CHAT_PROMPT` 先接住情绪和具体细节、不用套话、只问一个最自然且带刚听到细节的问题、情绪重先陪伴；`PROACTIVE_PROMPT` 自然化用「开场方向」（来源/方向/原因/事件/空白年份），不提「根据记录」。`/chat/open` 在无待回答问题（resume）时用 `select_next` 选方向传给 `compose_opening`；新增 `POST /chat/proactive` 返回 `{greeting, question, focus, resumed, recorded}`，`record=true` 时写入 `chat_messages`，供 AstrBot 等外部端推送。AstrBot 插件 `_pick_proactive_question` 改为优先调 `/chat/proactive`，失败再回退旧的「时间线提问」逻辑，两边共享同一引擎。 | 避免网页与聊天软件各一套提示词、重复调用模型；用户在聊天软件里也应像朋友一样被温和地引导。 |
| D094 | 验证：`uv run ruff check app tests scripts integrations` 通过；`uv run pytest -q` 144 passed（新增 `tests/test_topics_stage2.py` 6 条与插件主动提问 1 条）；`node --check` 静态 JS 通过。 | 阶段二收尾保持回归安全。 |

## 十二、导航一致性补丁（2026-12-28）

| 编号 | 决定 | 理由 |
|---|---|---|
| D095 | 所有页面右上角导航统一补齐与时间线一致的搜索按钮：`chat/topics/settings/trash/chapter.html` 增加 `data-open-search` 幽灵图标按钮，`common.js` 绑定点击跳转 `/timeline#search`，`app.js` 初始化时识别 `#search` 打开搜索面板并用 `history.replaceState` 清掉 hash；新增 `tests/test_token_ui.py::test_every_page_has_nav_search_button`。 | 用户反馈聊天页、话题页右上角 UI 与其它页面不一致；之前只有时间线有搜索按钮。统一后六个页面右上角完全一致。验证：`pytest -q` 145 passed，`ruff`、`node --check` 通过。 |
| D096 | 设置页的搜索按钮改为搜索设置项：`settings.html` 的按钮标记 `data-open-search="settings"` 并新增 `#settings-search-dialog`；`common.js` 对 `settings` 值跳过跳转绑定；`settings.js` 新增 `SETTINGS_SEARCH_INDEX`（令牌、模型、角色绑定、主动提问、界面与外观、数据备份共 22 个条目）与 `matchSettingsEntries / renderSettingsSearch / openSettingEntry / openSettingsSearch / initSettingsSearch`，点击结果会切到对应小页、滚到目标并短暂高亮聚焦，回车打开第一项；CSS 补充搜索弹窗与高亮动画。 | 用户在设置页搜索时更合理的是查找设置项而不是跳到时间线搜记忆。新增测试 `test_settings_page_has_own_settings_search`，`pytest -q` 146 passed。 |

## 十三、文档同步更新（2027-01-02）

| 编号 | 决定 | 理由 |
|---|---|---|
| D097 | 按 2026-12-28 前的实现同步文档：`PROJECT.md` 升至 v0.3（技术选型、拓扑、目录树、数据模型补迁移 002–009 的列/表、API 修正检索响应结构与系统端点前缀、管道与 Worker 实况、AstrBot 0.3.0 主动提问走 `/chat/proactive` 共享引擎、前端六页与 PWA、安全/密钥/备份说明、路线图 146 条测试并新增「已知待完善」清单、待决事项注记）；`README.md` 更新当前状态、技术栈、目录、检索、隐私、记录后追问（worker 不再自动建会话）、AstrBot 主动提问并新增「已知限制与待完善」；`deploy/README.md` 与 `deploy/install.sh` 把健康检查从错误的 `/api/v1/health` 改为 `/health`；`deploy/README.md` 更新为设置页配置模型 + SSH 隧道访问；插件 README 主动提问节同步 `/chat/proactive` 优先与回退逻辑；`.env.example` 改为当前变量（`TREERING_KEY_<ID>`、`FAKE_AI` 仅开发、其它设置存 `app_settings`）。 | 文档与实现出现多处漂移（v0.2 仍写 React/Svelte、Docker+Caddy 已交付、检索带上下文等），会把后续协作带偏；顺便修复部署脚本健康检查 URL 必然失败的问题。验证：`uv run ruff check app tests scripts integrations`、`node --check` 与 `uv run pytest -q`（146 passed）。 |

## 附：本文件维护清单

- [ ] 每次架构变更 → 追加一行，并回改 `PROJECT.md` 对应章节
- [ ] 决策被推翻 → 旧行加删除线 + 指向新编号，不删除历史
- [ ] 新对话开场 → Harness 先读 `PROJECT.md` + 本文件（PROJECT.md §12.4 要求）

*最后更新：2027-01-02**
