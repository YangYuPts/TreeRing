# 在云服务器上部署 TreeRing

目标：TreeRing 后端与 AstrBot 跑在同一台 Linux 机器上，AstrBot 插件用
`http://127.0.0.1:8000` 访问它，不暴露到公网。

## 1. 安装依赖

```bash
# uv（Python 版本由仓库里的 .python-version 锁定为 3.12）
curl -LsSf https://astral.sh/uv/install.sh | sh

# 拉代码
sudo mkdir -p /opt/treering && sudo chown "$USER" /opt/treering
git clone https://github.com/YangYuPts/TreeRing.git /opt/treering
cd /opt/treering
uv sync
```

## 2. 配置

```bash
cp .env.example .env
# 生成一个 token
uv run python -c "import secrets; print(secrets.token_urlsafe(32))"
```

编辑 `.env`：

| 变量 | 说明 |
| --- | --- |
| `AUTH_TOKEN` | 上面生成的 token，之后填进 AstrBot 插件 |
| `AI_PROVIDER=deepseek` | 对话/抽取走 DeepSeek |
| `AI_API_KEY` | DeepSeek Key（也可以启动后在网页设置页填，会写回 `.env`） |
| `AI_MODEL=deepseek-chat` | 主模型 |
| `EMBED_DIM=1024` | 与下面装的 embedding 模型一致 |
| `DB_PATH=/opt/treering/data/life.db` | 数据库位置 |

## 3. embedding（服务器上没有 Ollama 的话）

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen3-embedding:0.6b
```

然后在网页 `/settings` 里把 embedding 设为：
provider=`ollama`、base_url=`http://127.0.0.1:11434`、
model=`qwen3-embedding:0.6b`、dim=`1024`。

## 4. 用 systemd 常驻

```bash
sudo useradd --system --home /opt/treering --shell /usr/sbin/nologin treering
sudo chown -R treering:treering /opt/treering
sudo cp deploy/treering.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now treering
curl -s http://127.0.0.1:8000/healthz
```

## 5. 装 AstrBot 插件

```bash
uv run python scripts/pack_astrbot_plugin.py
# 产物：dist/astrbot_plugin_treering.zip
```

在 AstrBot WebUI「插件」页上传该 zip，然后在插件配置里填：

- `base_url`：`http://127.0.0.1:8000`
- `token`：与 `.env` 的 `AUTH_TOKEN` 一致

## 6. 验证

```bash
TOKEN=$(grep '^AUTH_TOKEN=' /opt/treering/.env | cut -d= -f2)
curl -s -X POST http://127.0.0.1:8000/api/v1/entries \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"content":"今天部署了 TreeRing","source_channel":"astrbot"}'
```

在 AstrBot 里发 `/最近`，应能看到刚才这条。
