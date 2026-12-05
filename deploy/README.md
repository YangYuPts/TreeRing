# 在云服务器上部署 TreeRing

目标：TreeRing 后端与 AstrBot 跑在同一台 Linux 机器上，AstrBot 插件用
`http://127.0.0.1:8000` 访问它，不暴露到公网。

## 一键部署（推荐）

在服务器上：

```bash
git clone https://github.com/YangYuPts/TreeRing.git ~/treering
cd ~/treering
bash deploy/install.sh
```

脚本会：装 uv → 拉代码 → `uv sync` → 生成 `.env` 和随机 `AUTH_TOKEN` →
写 systemd 服务（当前用户运行）→ 启动 → 健康检查，最后打印 `AUTH_TOKEN`。

默认装到 `~/treering`；想放 `/opt` 就 `TREERING_DIR=/opt/treering bash deploy/install.sh`。

装完把打印出来的 `AUTH_TOKEN` 填到 AstrBot 插件配置的 `token` 字段
（插件已装好并启用，`base_url` 保持 `http://127.0.0.1:8000`）。

## embedding

服务器上没有 Ollama 的话：

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen3-embedding:0.6b
```

然后在网页 `/settings` 里把 embedding 设为：
provider=`ollama`、base_url=`http://127.0.0.1:11434`、
model=`qwen3-embedding:0.6b`、dim=`1024`。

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
```

`.env` 里建议同时设置：

| 变量 | 说明 |
| --- | --- |
| `AUTH_TOKEN` | 上面生成的 token，之后填进 AstrBot 插件 |
| `AI_PROVIDER=deepseek` | 对话/抽取走 DeepSeek |
| `AI_API_KEY` | DeepSeek Key（也可以启动后在网页设置页填，会写回 `.env`） |
| `AI_MODEL=deepseek-chat` | 主模型 |
| `EMBED_DIM=1024` | 与装的 embedding 模型一致 |
| `DB_PATH=/opt/treering/data/life.db` | 数据库位置 |

常驻用 `deploy/treering.service`（按 `/opt/treering` 布局写好的模板）：

```bash
sudo useradd --system --home /opt/treering --shell /usr/sbin/nologin treering
sudo chown -R treering:treering /opt/treering
sudo cp deploy/treering.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now treering
curl -s http://127.0.0.1:8000/api/v1/health
```

## 装 AstrBot 插件

插件包已生成：`dist/astrbot_plugin_treering.zip`。

```bash
uv run python scripts/pack_astrbot_plugin.py
```

在 AstrBot WebUI「插件」页上传该 zip，然后在插件配置里填：

- `base_url`：`http://127.0.0.1:8000`
- `token`：与 `.env` 的 `AUTH_TOKEN` 一致

## 验证

```bash
TOKEN=$(grep '^AUTH_TOKEN=' .env | cut -d= -f2)
curl -s -X POST http://127.0.0.1:8000/api/v1/entries \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"content":"今天部署了 TreeRing","source_channel":"astrbot"}'
```

在 AstrBot 里发 `/最近`，应能看到刚才这条。
