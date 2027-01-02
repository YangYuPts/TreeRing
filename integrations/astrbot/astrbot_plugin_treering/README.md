# TreeRing 记忆插件（AstrBot v4）

把聊天记进 TreeRing 的人生时间线；作为「我会永远陪着你」的外部记忆，让它的回复和主动联系带上你的过去。

## 安装

1. 确保 TreeRing 后端已在这台机器上运行（或插件能访问到它的地址）。
2. 在 AstrBot WebUI「插件」页点击「安装」，上传 `astrbot_plugin_treering.zip`
   （压缩包根目录需包含 `metadata.yaml`）。
3. 安装后在插件配置里填：
   - `base_url`：TreeRing 地址，同机用 `http://127.0.0.1:8000`
   - `token`：与后端 `.env` 的 `AUTH_TOKEN` 一致
4. 启用插件；已安装的「我会永远陪着你」不用改任何配置，30 秒内会自动连上。

## 用法

| 消息 | 作用 |
| --- | --- |
| `/记 去年冬天我妈住院，我每天下班都往医院跑` | 记录一条经历，返回抽取结果 |
| `/查 医院` | 语义检索时间线 |
| `/最近` | 最近 10 条事件 |
| `/桥接` | 查看和「我会永远陪着你」的连接状态 |
| 普通消息 | 默认也自动记录（不打断 AI 对话），可在配置里关闭 |

群聊默认不自动记录，只有 `/记` 会写入；需要的话把「群聊里的普通消息也记录」打开。

## 和「我会永远陪着你」联动

插件会把自己注册成「我会永远陪着你」的外部记忆 provider（接口版本
`companion.external-memory.v1`），于是：

- **它准备回复你时**：按你刚说的话检索时间线，把相关的经历（以及「时间只记到大概、
  可以追问具体是哪天」的线索）放进它的上下文；
- **它主动联系、写日记、写梦境时**：同样读取这些经历，并用你的过去决定聊什么；
- **它产生日记、梦境、主动消息时**：以 `astrbot` 来源写回 TreeRing，成为时间线的一部分。

对方插件重载后会自动重连；配置里可以关掉 `enable_memory_bridge`。

## LLM 工具

开启 `enable_tools` 后，其他会用工具的插件可以调用：

- `treering_search_timeline(query)`：检索用户的人生经历；
- `treering_remember(content)`：把用户讲的一段经历写进时间线。

## 注意事项

- 插件只调用 REST API，不做 AI 处理；抽取、追问、章节都在 TreeRing 后端完成。
- 自动记录不会调用 `stop_event()`，所以 AstrBot 仍会照常回复；`/记`、`/查`、`/最近`、`/桥接` 不会。
- 「我会永远陪着你」自己的长期记忆（它自己的数据库）仍然存在；TreeRing 提供的是
  可追溯、可追问的人生时间线，两者不冲突。

## 主动提问（0.3.0）

默认关闭。打开 `proactive_enabled`，并把 `proactive_session` 填成要提问的会话 `unified_msg_origin`（例如 `aiocqhttp:FriendMessage:123456789`），插件才会在满足条件时开口：

- 距上次提问 ≥ `proactive_min_gap_hours`（默认 6 小时）；
- 当天不超过 `proactive_max_per_day` 次（默认 2，范围 1–5）；
- 不在 `proactive_quiet_start`–`proactive_quiet_end` 免打扰时段（默认 22:00–08:00）；
- 不在拒绝退避期（`proactive_backoff_hours`，默认 48 小时；你回复「算了 / 不想聊」等拒绝词后进入退避）。

闸门状态保存在插件数据目录的 `proactive_state.json`，重启后不会重复开口或丢失退避。

**问题来源（与网页共享同一引擎）**：插件每 10 分钟检查一次；满足条件时优先调用后端
`POST /api/v1/chat/proactive`（与网页「打开应用」共享方向选择与朋友式提示词，由它决定
「未完成线索 / AI 归纳主题 / 话题 / 空白年份」等方向，并返回 `{greeting, question, focus}`），
组合后推到 `proactive_session`，同时传 `record=true` 让它写入对话历史。

- 接口不可用或返回无问题时，回退为读取 `GET /api/v1/timeline` 里时间只记到年/月（或没有时间）的
  近期事件提问，例如「想起你提过『我妈住院』，后来还记得是哪个月吗？」；再没有可问的就问「最近过得怎么样」。
- 通过 `/记` 写入或回复问题产生的记录会写入 TreeRing；主动提问触发的写入带幂等 key
  `proactive:<umo>:<日期>:<序号>`，重试不会重复记录。
- 只对配置的 `proactive_session` 生效，未配置则永不主动提问。
