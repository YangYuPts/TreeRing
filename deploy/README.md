# 在云服务器上部署 TreeRing

目标：TreeRing 后端与 AstrBot 跑在同一台 Linux 机器上，AstrBot 插件用
`http://127.0.0.1:8000` 访问它；后端默认只监听 `127.0.0.1`，不暴露到公网。

> 当前状态（2027-01-02）：`deploy/install.sh` 与 systemd 模板已提供；HTTPS 反向代理与
> `Dockerfile` / `docker-compose.yml` / `Caddyfile` **尚未落地**，公网访问请先自行加反代或使用 SSH 隧道。

## 一键部署（推荐）

在服务器上：

```bash
git clone https://github.com/YangYuPts/TreeRing.git ~/treering
cd ~/treering
bash deploy/install.sh
```

脚本会：装 uv → 拉代码 → `uv sync` → 生成 `.env` 和随机 `AUTH_TOKEN` →
写 systemd 服务（当前用户运行）→ `uvicorn app.main:app --host 127.0.0.1 --port 8000` →
健康检查 `GET /health` → 打印 `AUTH_TOKEN` 与后续步骤。

默认装到 `~/treering`；想放 `/opt` 就 `TREERING_DIR=/opt/treering bash deploy/install.sh`。

服务只监听 `127.0.0.1:8000`，从自己电脑访问网页设置页时先建 SSH 隧道：

```bash
ssh -L 8000:127.0.0.1:8000 <用户>@<服务器地址>
# 然后本机打开 http://127.0.0.1:8000/settings
```

装完把打印出来的 `AUTH_TOKEN` 填到 AstrBot 插件配置的 `token` 字段
（`base_url` 保持 `http://127.0.0.1:8000`）。

## 配置模型（设置页）

打开设置页后按「模型 → 角色绑定」配置：

- 默认已有 `default-chat`（类型 DeepSeek、模型 `deepseek-chat`）与 `default-embedding`（类型 Ollama）；
- 在「模型」里点每条提供商的「编辑」，填 Key 后保存——Key 会写入服务器 `.env` 的
  `TREERING_KEY_<ID>`（原有 `AI_API_KEY` 仅兼容旧配置），数据库不存明文，接口只回显末四位；
- 对话可在 OpenAI 兼容 / Anthropic / Gemini / Ollama / Fake 等供应商类型中选择，填好地址和 Key
  后点「读取模型」拉取可用模型；在「角色绑定」里设为主对话、备用对话（可多条回退）与嵌入模型；
- 点右下角「保存设置」即时生效，无需重启；模型或维度变化会自动重建向量缓存。

`.env` 中现在真正需要手改的主要是：

| 变量 | 说明 |
| --- | --- |
| `AUTH_TOKEN` | 脚本生成的访问令牌，也用于填写 AstrBot 插件 token |
| `TREERING_KEY_<ID>` / `AI_API_KEY` | 由设置页写入（或手动填）的 AI 提供商 Key；`AI_API_KEY` 仅旧配置兼容 |
| `DB_PATH` | SQLite 位置，默认 `./data/life.db` |
| `FAKE_AI` / `AI_*` | 仅开发/测试兼容用途；正常部署请用设置页配置提供商 |

## embedding

服务器上没有 Ollama 的话：

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen3-embedding:0.6b
```

然后在网页 `/settings` →「模型」把 `default-embedding` 设为：
类型 `ollama`、base_url=`http://127.0.0.1:11434`、
model=`qwen3-embedding:0.6b`，点「读取模型」确认后保存；
「角色绑定」里把它设为「嵌入模型」，维度保持 1024。
上线前建议切换到 `Qwen3-Embedding-8B`（4096 维，独立 GPU 部署），切换后运行
`uv run python scripts/reembed_all.py` 重算。

## 手动部署（与脚本等价，想自己控制时用）

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
sudo mkdir -p /opt/treering && sudo chown "$USER" /opt/treering
git clone https://github.com/YangYuPts/TreeRing.git /opt/treering
cd /opt/treering
uv sync
cp .env.example .env
uv run python -c "import secrets; print(secrets.token_urlsafe(32))"
# 把 token 写进 .env 的 AUTH_TOKEN=
mkdir -p data
```

常驻用 `deploy/treering.service`（按 `/opt/treering` 布局写好的模板）：

```bash
sudo useradd --system --home /opt/treering --shell /usr/sbin/nologin treering
sudo chown -R treering:treering /opt/treering
sudo cp deploy/treering.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now treering
curl -s http://127.0.0.1:8000/health
```

## 装 AstrBot 插件

插件包已生成：`dist/astrbot_plugin_treering.zip`（v0.3.0）。

```bash
uv run python scripts/pack_astrbot_plugin.py
```

在 AstrBot WebUI「插件」页上传该 zip，然后在插件配置里填：

- `base_url`：`http://127.0.0.1:8000`
- `token`：与 `.env` 的 `AUTH_TOKEN` 一致
- 可选开启「主动提问」：`proactive_enabled=true`、`proactive_session=<授权会话 unified_msg_origin>`，
  并可按需调整限频（`proactive_min_gap_hours=6`、`proactive_max_per_day=2`）、
  免打扰（`proactive_quiet_start=22`、`proactive_quiet_end=8`）与拒绝退避（`proactive_backoff_hours=48`）。
  主动提问默认关闭；问题优先调用后端 `POST /api/v1/chat/proactive`，写回带幂等 key。

## 验证

```bash
TOKEN=$(grep '^AUTH_TOKEN=' .env | cut -d= -f2-)
curl -s http://127.0.0.1:8000/health
curl -s -X POST http://127.0.0.1:8000/api/v1/entries \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"content":"今天部署了 TreeRing","source_channel":"astrbot"}'
```

在 AstrBot 里发 `/最近`，应能看到刚才这条。
