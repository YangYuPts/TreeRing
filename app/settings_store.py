"""设置存取：DB 覆盖 env，密钥只写 .env 不入库。

数据模型：
- `providers`：用户自定义的模型服务列表（对话 / 嵌入），每条带类型、地址、模型与参数；
- `roles`：把 provider 绑定到角色（主对话、备用对话、嵌入）；
- 其余 `ui` / `trash` / `proactive` 是普通设置项。

密钥不落库：每个 provider 的 Key 写在 `.env` 的 `TREERING_KEY_<ID>`，
旧版本兼容 `AI_API_KEY`（所有没有独立 Key 的 provider 共用它）。

优先级：app_settings 表 > 环境变量/`.env` > 代码默认值。
"""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.timeutil import now_iso
from app.vendors import VENDORS

if TYPE_CHECKING:
    from app.config import Settings
    from models.db import Database

log = logging.getLogger(__name__)

PROVIDER_TYPES = set(VENDORS)
TYPE_LABELS = {name: str(meta["label"]) for name, meta in VENDORS.items()}
DEFAULT_BASE_URL = {name: str(meta["base_url"]) for name, meta in VENDORS.items()}
KINDS = {"chat", "embedding"}
TRIGGERS = {"on_open", "daily", "weekly", "off"}

PARAM_KEYS = ("temperature", "max_tokens", "top_p", "timeout", "extra_body")
ENV_KEY = "AI_API_KEY"
KEY_PREFIX = "TREERING_KEY_"

ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")

# .env 里属于「设置」的密钥变量（导出完整备份时收集、导入时整体替换）
SECRET_NAME_RE = re.compile(r"^(?:AI_API_KEY|TREERING_KEY_[A-Za-z0-9_]+)$")
# 完整备份 settings.values 允许出现的配置项（与 app_settings 表的 key 对应）
SETTING_KEYS = frozenset(
    {"providers", "roles", "ui", "trash", "proactive", "primary", "fallback", "embedding"}
)

MAX_PROVIDERS = 30
MAX_FALLBACKS = 5


def provider_key_env(provider_id: str) -> str:
    """provider id → 环境变量名，如 `my-deepseek` → `TREERING_KEY_MY_DEEPSEEK`。"""
    return KEY_PREFIX + re.sub(r"[^A-Za-z0-9]", "_", provider_id).upper()


def _default_provider(settings: Settings, fake: bool) -> tuple[list[dict], dict]:
    if fake:
        providers = [
            {
                "id": "fake-chat",
                "kind": "chat",
                "type": "fake",
                "name": "假模型（开发）",
                "base_url": "",
                "model": "fake",
                "enabled": True,
                "params": {},
                "note": "FAKE_AI=1 时的确定性假模型",
            },
            {
                "id": "fake-embedding",
                "kind": "embedding",
                "type": "fake",
                "name": "假模型（开发）",
                "base_url": "",
                "model": "fake",
                "dim": settings.embed_dim,
                "enabled": True,
                "params": {},
                "note": "FAKE_AI=1 时的确定性伪向量",
            },
        ]
        roles = {
            "chat_primary": "fake-chat",
            "chat_fallbacks": [],
            "embedding": "fake-embedding",
        }
        return providers, roles

    provider = settings.ai_provider if settings.ai_provider in PROVIDER_TYPES else "deepseek"
    chat = {
        "id": "default-chat",
        "kind": "chat",
        "type": provider,
        "name": TYPE_LABELS.get(provider, provider),
        "base_url": settings.ai_base_url or DEFAULT_BASE_URL.get(provider, ""),
        "model": settings.ai_model,
        "enabled": True,
        "params": {},
        "note": "",
    }
    embedding = {
        "id": "default-embedding",
        "kind": "embedding",
        "type": "ollama",
        "name": "Ollama",
        "base_url": settings.embed_base_url or DEFAULT_BASE_URL["ollama"],
        "model": settings.embed_model,
        "dim": settings.embed_dim,
        "enabled": True,
        "params": {},
        "note": "",
    }
    roles = {
        "chat_primary": "default-chat",
        "chat_fallbacks": [],
        "embedding": "default-embedding",
    }
    return [chat, embedding], roles


def _defaults(settings: Settings) -> dict[str, Any]:
    fake = bool(settings.fake_ai or settings.ai_provider == "fake")
    providers, roles = _default_provider(settings, fake)
    return {
        "providers": providers,
        "roles": roles,
        "proactive": {"trigger": "on_open", "limit": 1},
        "trash": {"retention_days": 30},
        "ui": {"confirm_delete": True, "timezone": "Asia/Shanghai"},
    }


def normalize_provider(provider: dict) -> dict:
    """补齐默认值并做基础清洗；不合法时抛 ValueError。"""
    out = dict(provider or {})
    pid = str(out.get("id") or "").strip()
    if not ID_RE.match(pid):
        raise ValueError(f"提供商 id 不合法：{pid!r}（小写字母/数字/-/_，最长 32）")
    kind = str(out.get("kind") or "chat")
    if kind not in KINDS:
        raise ValueError(f"提供商 {pid}: kind 必须是 chat 或 embedding")
    ptype = str(out.get("type") or "")
    if ptype not in PROVIDER_TYPES:
        raise ValueError(f"提供商 {pid}: 未知类型 {ptype!r}")
    model = str(out.get("model") or "").strip()
    if ptype != "fake" and not model:
        raise ValueError(f"提供商 {pid}: 请填写模型名称")
    base_url = str(out.get("base_url") or "").strip()
    if base_url and not base_url.startswith(("http://", "https://")):
        raise ValueError(f"提供商 {pid}: base_url 需要以 http(s) 开头")
    if not base_url:
        base_url = DEFAULT_BASE_URL.get(ptype, "")

    params_in = out.get("params") or {}
    params: dict[str, Any] = {}
    for key in PARAM_KEYS:
        value = params_in.get(key)
        if value is None or value == "":
            continue
        if key == "extra_body":
            if isinstance(value, str):
                try:
                    value = json.loads(value)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"提供商 {pid}: extra_body 不是合法 JSON") from exc
            if not isinstance(value, dict):
                raise ValueError(f"提供商 {pid}: extra_body 必须是 JSON 对象")
            params["extra_body"] = value
        elif key == "max_tokens":
            params["max_tokens"] = max(1, min(int(value), 200_000))
        elif key == "timeout":
            params["timeout"] = max(1.0, min(float(value), 1800.0))
        else:  # temperature / top_p
            params[key] = max(0.0, min(float(value), 2.0))

    result = {
        "id": pid,
        "kind": kind,
        "type": ptype,
        "name": str(out.get("name") or "").strip() or TYPE_LABELS.get(ptype, ptype),
        "base_url": base_url,
        "model": model,
        "enabled": bool(out.get("enabled", True)),
        "params": params,
        "note": str(out.get("note") or "").strip()[:200],
    }
    if kind == "embedding":
        dim = out.get("dim")
        if dim is not None:
            result["dim"] = max(8, min(int(dim), 16384))
    return result


def normalize_roles(providers: list[dict], roles: dict) -> dict:
    """校验角色绑定：必须是存在、启用且类型匹配的 provider。"""
    by_id = {p["id"]: p for p in providers}

    def check(pid: str, kind: str, label: str) -> dict:
        provider = by_id.get(pid)
        if provider is None or provider["kind"] != kind:
            raise ValueError(f"{label}不存在或类型不匹配：{pid!r}")
        if not provider.get("enabled", True):
            raise ValueError(f"{label}未启用：{pid!r}")
        return provider

    primary = roles.get("chat_primary")
    if primary:
        check(primary, "chat", "主对话模型")
    fallbacks = [pid for pid in roles.get("chat_fallbacks") or [] if pid]
    for pid in fallbacks:
        check(pid, "chat", "备用对话模型")
    if primary in fallbacks:
        fallbacks = [pid for pid in fallbacks if pid != primary]
    embedding = roles.get("embedding")
    if embedding:
        check(embedding, "embedding", "嵌入模型")
    return {
        "chat_primary": primary or None,
        "chat_fallbacks": fallbacks[:MAX_FALLBACKS],
        "embedding": embedding or None,
    }


def _roles_from_providers(providers: list[dict]) -> dict:
    """角色绑定失效时的兜底：第一个对话 provider 当主模型，其余当备用。"""
    chat_ids = [p["id"] for p in providers if p["kind"] == "chat"]
    embed_ids = [p["id"] for p in providers if p["kind"] == "embedding"]
    return {
        "chat_primary": chat_ids[0] if chat_ids else None,
        "chat_fallbacks": chat_ids[1:],
        "embedding": embed_ids[0] if embed_ids else None,
    }


def _provider_view(provider: dict | None) -> dict | None:
    if not provider:
        return None
    view = {
        "id": provider["id"],
        "type": provider["type"],
        "provider": provider["type"],
        "model": provider["model"],
        "base_url": provider["base_url"],
        "params": provider.get("params") or {},
    }
    if provider.get("dim"):
        view["dim"] = provider["dim"]
    return view


class ConfigStore:
    def __init__(self, db: Database, settings: Settings, env_path: Path | None = None) -> None:
        self.db = db
        self.settings = settings
        self.env_path = Path(env_path or settings.env_file_path)

    # --- 读取 ---
    def _rows(self) -> dict[str, Any]:
        with self.db.read() as conn:
            return {
                row["key"]: json.loads(row["value"])
                for row in conn.execute("SELECT key, value FROM app_settings")
            }

    def effective(self) -> dict[str, Any]:
        return self._cfg_from_rows(self._rows())

    def _cfg_from_rows(self, rows: dict[str, Any], *, strict: bool = False) -> dict[str, Any]:
        cfg = _defaults(self.settings)

        saved_roles = rows.get("roles")
        try:
            if "providers" in rows:
                providers = [normalize_provider(p) for p in rows["providers"]]
            elif any(key in rows for key in ("primary", "fallback", "embedding")):
                providers, saved_roles = self._from_legacy(rows)
            else:
                providers = cfg["providers"]
        except (ValueError, TypeError, AttributeError) as exc:
            if strict:
                raise ValueError(f"模型提供商配置无效：{exc}") from exc
            log.warning("设置里的提供商配置不可用（%s），回退到默认提供商", exc)
            providers = cfg["providers"]
            saved_roles = None
        if saved_roles is None:
            saved_roles = cfg["roles"]
        try:
            roles = normalize_roles(providers, saved_roles)
        except (ValueError, TypeError, AttributeError) as exc:
            if strict:
                raise ValueError(f"模型角色配置无效：{exc}") from exc
            log.warning("角色绑定与提供商不一致（%s），按提供商顺序重新推断", exc)
            roles = _roles_from_providers(providers)
        cfg["providers"] = providers
        cfg["roles"] = roles

        for key in ("ui", "trash", "proactive"):
            if key in rows:
                saved = rows[key]
                if isinstance(saved, dict) and isinstance(cfg.get(key), dict):
                    merged = dict(cfg[key])
                    merged.update(saved)
                    cfg[key] = merged
                else:
                    cfg[key] = saved

        by_id = {p["id"]: p for p in providers}
        cfg["primary"] = _provider_view(by_id.get(roles["chat_primary"]))
        cfg["fallback"] = _provider_view(
            next((by_id[pid] for pid in roles["chat_fallbacks"] if pid in by_id), None)
        )
        embedding = by_id.get(roles["embedding"])
        embedding_view = _provider_view(embedding) or {"provider": None, "model": None, "dim": None}
        embedding_view["dim"] = (embedding or {}).get("dim") or self.settings.embed_dim
        cfg["embedding"] = embedding_view
        return cfg

    def _from_legacy(self, rows: dict[str, Any]) -> tuple[list[dict], dict]:
        """把旧版 primary/fallback/embedding 三件套迁移成 provider 列表。"""
        providers: list[dict] = []
        primary = rows.get("primary") or {}
        if primary:
            providers.append(
                normalize_provider(
                    {
                        "id": "default-chat",
                        "kind": "chat",
                        "type": primary.get("provider") or "deepseek",
                        "base_url": primary.get("base_url") or "",
                        "model": primary.get("model") or "",
                        "enabled": True,
                    }
                )
            )
        fallback = rows.get("fallback") or {}
        if fallback:
            providers.append(
                normalize_provider(
                    {
                        "id": "default-fallback",
                        "kind": "chat",
                        "type": fallback.get("provider") or "openai_compat",
                        "base_url": fallback.get("base_url") or "",
                        "model": fallback.get("model") or "",
                        "enabled": True,
                    }
                )
            )
        embedding = rows.get("embedding") or {}
        if embedding:
            providers.append(
                normalize_provider(
                    {
                        "id": "default-embedding",
                        "kind": "embedding",
                        "type": embedding.get("provider") or "ollama",
                        "base_url": embedding.get("base_url") or "",
                        "model": embedding.get("model") or "",
                        "dim": embedding.get("dim"),
                        "enabled": True,
                    }
                )
            )
        if not providers:
            providers, roles = _default_provider(self.settings, fake=False)
            return providers, roles
        chat_ids = [p["id"] for p in providers if p["kind"] == "chat"]
        embed_ids = [p["id"] for p in providers if p["kind"] == "embedding"]
        roles = {
            "chat_primary": chat_ids[0] if chat_ids else None,
            "chat_fallbacks": chat_ids[1:],
            "embedding": embed_ids[0] if embed_ids else None,
        }
        return providers, roles

    # --- 密钥 ---
    def key_for(self, provider_id: str) -> str:
        value = os.environ.get(provider_key_env(provider_id))
        if value:
            return value
        return os.environ.get(ENV_KEY) or self.settings.ai_api_key or ""

    def key_status(self, provider_id: str) -> dict[str, Any]:
        key = self.key_for(provider_id)
        if not key:
            return {"configured": False, "hint": None}
        return {"configured": True, "hint": "…" + key[-4:] if len(key) > 8 else "…"}

    def api_key(self) -> str:
        """旧版单 Key 接口，保留给兼容路径与脚本使用。"""
        return os.environ.get(ENV_KEY) or self.settings.ai_api_key or ""

    def api_key_status(self) -> dict[str, Any]:
        key = self.api_key()
        if not key:
            return {"configured": False, "hint": None}
        return {"configured": True, "hint": "…" + key[-4:] if len(key) > 8 else "…"}

    # --- 写入 ---
    def patch(
        self,
        changes: dict[str, Any],
        precheck: Any = None,
    ) -> dict[str, Any]:
        """部分更新；先验证、再落库（P0：构建失败不得留下半套设置）。

        `precheck(candidate_cfg, new_keys)` 抛异常时整个 PATCH 不生效。
        `provider_keys` / `api_key` 写 .env，不入库。
        """
        cfg = self.effective()
        now = now_iso()
        providers = cfg["providers"]
        roles = cfg["roles"]
        updates: dict[str, Any] = {}

        if "providers" in changes:
            providers = [normalize_provider(p) for p in changes["providers"]]
            if len(providers) > MAX_PROVIDERS:
                raise ValueError(f"提供商数量不能超过 {MAX_PROVIDERS} 个")
            ids = [p["id"] for p in providers]
            if len(ids) != len(set(ids)):
                raise ValueError("提供商 id 不能重复")
        if "roles" in changes:
            roles = normalize_roles(providers, dict(changes["roles"]))
        for key in ("ui", "trash", "proactive"):
            if key in changes:
                merged = dict(cfg.get(key) or {})
                if isinstance(changes[key], dict):
                    merged.update(changes[key])
                else:
                    raise ValueError(f"{key} 必须是对象")
                updates[key] = merged

        keys: dict[str, str] = {
            str(pid): str(value).strip()
            for pid, value in (changes.get("provider_keys") or {}).items()
            if str(value).strip()
        }
        legacy_key = changes.get("api_key")
        if legacy_key:
            keys["__legacy__"] = str(legacy_key).strip()
        known_ids = {p["id"] for p in providers}
        for provider_id in keys:
            if provider_id != "__legacy__" and provider_id not in known_ids:
                raise ValueError(f"未知提供商：{provider_id!r}")

        candidate = {**cfg, "providers": providers, "roles": roles, **updates}
        if precheck is not None:
            precheck(candidate, keys)

        with self.db.write(immediate=True) as conn:
            if "providers" in changes:
                self._save(conn, "providers", providers, now)
            if "roles" in changes:
                self._save(conn, "roles", roles, now)
            for key, value in updates.items():
                self._save(conn, key, value, now)
            for provider_id, key in keys.items():
                variable = (
                    ENV_KEY
                    if provider_id == "__legacy__"
                    else provider_key_env(provider_id)
                )
                self._write_env(variable, key)
        return self.effective()

    def _save(self, conn, key: str, value: Any, now: str) -> None:
        conn.execute(
            "INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET "
            "value=excluded.value, updated_at=excluded.updated_at",
            (key, json.dumps(value, ensure_ascii=False), now),
        )

    def _write_env(self, variable: str, value: str) -> None:
        """把某个变量写进 .env（保留其它行与注释），并同步当前进程环境变量。"""
        value = value.strip()
        if not value:
            return
        lines: list[str] = []
        if self.env_path.exists():
            lines = self.env_path.read_text(encoding="utf-8").splitlines()
        target = f"{variable}="
        replaced = False
        out: list[str] = []
        for line in lines:
            stripped = line.strip()
            if stripped.startswith(target) or stripped.startswith(f"# {target}"):
                out.append(f"{target}{value}")
                replaced = True
            else:
                out.append(line)
        if not replaced:
            out.append(f"{target}{value}")
        self.env_path.parent.mkdir(parents=True, exist_ok=True)
        self.env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
        os.environ[variable] = value
        log.info("已更新 %s 中的 %s（值不落日志）", self.env_path.name, variable)

    # --- 完整备份：设置 + 密钥 ---
    def export_settings(self, *, include_secrets: bool = True) -> dict[str, Any]:
        """导出全部设置项（app_settings 原样）；默认附带 .env 里的 AI 密钥。

        `include_secrets=False` 用于**不加密**的导出：只带设置值，绝不保存 API Key。
        需要携带密钥时必须先由调用方用用户密码加密整个备份。
        """
        section: dict[str, Any] = {"values": self._rows()}
        if include_secrets:
            section["secrets"] = self._env_secrets()
        return section

    def _env_secrets(self) -> dict[str, str]:
        """当前生效的 AI 密钥：.env 文件为底，进程环境变量覆盖。"""
        found: dict[str, str] = {}
        if self.env_path.exists():
            for line in self.env_path.read_text(encoding="utf-8").splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("#") or "=" not in stripped:
                    continue
                name, _, value = stripped.partition("=")
                name = name.strip()
                if not SECRET_NAME_RE.match(name):
                    continue
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                    value = value[1:-1]
                if value:
                    found[name] = value
        for name in [item for item in os.environ if SECRET_NAME_RE.match(item)]:
            value = (os.environ.get(name) or "").strip()
            if value:
                found[name] = value
            else:
                found.pop(name, None)
        if not found.get(ENV_KEY):
            legacy = (self.settings.ai_api_key or "").strip()
            if legacy:
                found[ENV_KEY] = legacy
        return found

    def validate_settings(self, section: Any) -> tuple[dict[str, Any], dict[str, str]]:
        """校验完整备份里的 settings 段，返回清洗后的 (values, secrets)；不落盘、不联网。"""
        if not isinstance(section, dict):
            raise ValueError("完整备份缺少 settings 设置段")
        values = section.get("values")
        secrets = section.get("secrets", {})
        if not isinstance(values, dict):
            raise ValueError("settings.values 必须是对象")
        if not isinstance(secrets, dict):
            raise ValueError("settings.secrets 必须是对象")
        unknown = [str(key) for key in values if key not in SETTING_KEYS]
        if unknown:
            raise ValueError(f"设置段含未知配置项：{', '.join(unknown[:3])}")

        cleaned_secrets: dict[str, str] = {}
        for name, value in secrets.items():
            if not isinstance(name, str) or not SECRET_NAME_RE.match(name):
                raise ValueError(f"settings.secrets 含不支持的变量名：{name!r}")
            if not isinstance(value, str):
                raise ValueError(f"settings.secrets.{name} 必须是文本")
            if value.strip():
                cleaned_secrets[name] = value.strip()

        if "roles" in values and not isinstance(values["roles"], dict):
            raise ValueError("settings.values.roles 必须是对象")
        ui = values.get("ui")
        if ui is not None:
            if not isinstance(ui, dict):
                raise ValueError("settings.values.ui 必须是对象")
            zone = ui.get("timezone")
            if zone:
                if not isinstance(zone, str):
                    raise ValueError("时区名称不合法")
                try:
                    ZoneInfo(zone)
                except (ZoneInfoNotFoundError, ValueError) as exc:
                    raise ValueError(f"时区名称不合法：{zone!r}") from exc
            if "confirm_delete" in ui and not isinstance(ui["confirm_delete"], bool):
                raise ValueError("ui.confirm_delete 必须是布尔值")
        trash = values.get("trash")
        if trash is not None:
            if not isinstance(trash, dict):
                raise ValueError("settings.values.trash 必须是对象")
            days = trash.get("retention_days", 30)
            if not isinstance(days, int) or isinstance(days, bool) or not 0 <= days <= 3650:
                raise ValueError("回收站保留天数必须是 0-3650 的整数")
        proactive = values.get("proactive")
        if proactive is not None:
            if not isinstance(proactive, dict):
                raise ValueError("settings.values.proactive 必须是对象")
            if proactive.get("trigger", "on_open") not in TRIGGERS:
                raise ValueError(f"主动提问触发方式不合法：{proactive.get('trigger')!r}")
            limit = proactive.get("limit", 1)
            if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 5:
                raise ValueError("主动提问条数必须是 1-5 的整数")

        try:
            cfg = self._cfg_from_rows(values, strict=True)
        except (ValueError, TypeError, AttributeError) as exc:
            if isinstance(exc, ValueError):
                raise
            raise ValueError(f"设置段格式不正确：{exc}") from exc

        from ai.bundle import build_provider

        by_id = {p["id"]: p for p in cfg["providers"]}
        roles = cfg["roles"]
        for provider_id in [
            roles.get("chat_primary"),
            *(roles.get("chat_fallbacks") or []),
            roles.get("embedding"),
        ]:
            if not provider_id or provider_id not in by_id:
                continue
            secret = (
                cleaned_secrets.get(provider_key_env(provider_id))
                or cleaned_secrets.get(ENV_KEY)
                or self.settings.ai_api_key
                or ""
            )
            try:
                build_provider(by_id[provider_id], secret, self.settings)
            except (ValueError, TypeError) as exc:
                raise ValueError(f"提供商 {provider_id!r} 配置无效：{exc}") from exc
        return values, cleaned_secrets

    def write_secrets(self, secrets: dict[str, str]) -> None:
        """用导入的密钥整体替换 .env 与进程环境里的 TREERING_KEY_* / AI_API_KEY。"""
        lines: list[str] = []
        if self.env_path.exists():
            for line in self.env_path.read_text(encoding="utf-8").splitlines():
                stripped = line.strip()
                name = stripped.partition("=")[0].strip() if "=" in stripped else ""
                if name and SECRET_NAME_RE.match(name):
                    continue
                lines.append(line)
        for name, value in secrets.items():
            lines.append(f"{name}={value}")
        self.env_path.parent.mkdir(parents=True, exist_ok=True)
        self.env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        for name in [item for item in os.environ if SECRET_NAME_RE.match(item)]:
            if name not in secrets:
                os.environ.pop(name, None)
        for name, value in secrets.items():
            os.environ[name] = value
        self.settings.ai_api_key = secrets.get(ENV_KEY, "")
        log.info("已用导入的密钥更新 %s 中的 AI 密钥变量（值不落日志）", self.env_path.name)
