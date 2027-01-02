#!/usr/bin/env bash
# TreeRing 一键部署脚本（Linux 服务器，需要 sudo 安装 systemd 服务）
#
# 用法：
#   bash deploy/install.sh              # 默认装到 ~/treering
#   TREERING_DIR=/opt/treering bash deploy/install.sh
#
# 脚本做的事：
#   1. 检查 git / curl，缺 uv 就装 uv
#   2. 克隆或更新仓库
#   3. uv sync 安装依赖（Python 3.12 由 uv 自动下载）
#   4. 首次运行生成 .env 和随机 AUTH_TOKEN
#   5. 写 systemd 服务并启动，最后做一次健康检查
set -euo pipefail

REPO="https://github.com/YangYuPts/TreeRing.git"
DIR="${TREERING_DIR:-$HOME/treering}"

fail() { echo "错误：$*" >&2; exit 1; }

command -v git >/dev/null 2>&1 || fail "缺少 git，请先安装（apt install git / yum install git）"

if ! command -v uv >/dev/null 2>&1; then
  echo "==> 安装 uv"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  # shellcheck disable=SC1091
  [ -f "$HOME/.local/bin/env" ] && . "$HOME/.local/bin/env"
  export PATH="$HOME/.local/bin:$PATH"
fi
command -v uv >/dev/null 2>&1 || fail "uv 安装后仍找不到，请把 \$HOME/.local/bin 加入 PATH"

if [ -d "$DIR/.git" ]; then
  echo "==> 更新代码：$DIR"
  git -C "$DIR" pull --ff-only
else
  echo "==> 克隆代码到：$DIR"
  git clone "$REPO" "$DIR"
fi
cd "$DIR"

echo "==> 安装依赖（首次会下载 Python 3.12）"
uv sync

if [ ! -f .env ]; then
  echo "==> 生成 .env 和随机 AUTH_TOKEN"
  cp .env.example .env
  TOKEN="$(uv run --no-sync python -c 'import secrets; print(secrets.token_urlsafe(32))')"
  sed -i "s|^AUTH_TOKEN=.*|AUTH_TOKEN=${TOKEN}|" .env
fi
mkdir -p data

if ss -ltn 2>/dev/null | grep -q ':8000 '; then
  fail "端口 8000 已被占用，请先停掉占用进程，或改 deploy 脚本与 systemd 里的端口"
fi

echo "==> 写 systemd 服务（需要 sudo）"
sudo tee /etc/systemd/system/treering.service >/dev/null <<EOF
[Unit]
Description=TreeRing backend
After=network.target

[Service]
Type=simple
User=$(id -un)
WorkingDirectory=$DIR
EnvironmentFile=$DIR/.env
Environment=UV_CACHE_DIR=$DIR/.uv-cache
ExecStart=$DIR/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now treering
sudo systemctl restart treering
sleep 2

echo "==> 健康检查"
if curl -fsS "http://127.0.0.1:8000/health" >/dev/null 2>&1; then
  echo "服务已启动。"
else
  echo "服务没有响应，查看日志：sudo journalctl -u treering -n 80 --no-pager" >&2
  exit 1
fi

TOKEN="$(grep -E '^AUTH_TOKEN=' .env | cut -d= -f2-)"
cat <<EOF

部署完成。
  目录：$DIR
  systemd：sudo systemctl status treering
  AUTH_TOKEN=${TOKEN}

下一步：
  1. 装 embedding 模型：curl -fsSL https://ollama.com/install.sh | sh
     ollama pull qwen3-embedding:0.6b
  2. 服务只监听 127.0.0.1:8000。本机先建 SSH 隧道：
       ssh -L 8000:127.0.0.1:8000 <用户>@<服务器地址>
     再打开 http://127.0.0.1:8000/settings 配置对话与 embedding 模型（Key 会写回 .env）
  3. 把 AUTH_TOKEN 填到 AstrBot 插件配置的 token 字段
EOF
