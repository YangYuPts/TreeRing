/* 设置页：模型选择、Key、embedding 维度，全部走 /api/v1/settings。 */
"use strict";

const TOKEN_KEY = "treering.token";
const LEGACY_TOKEN_KEY = "treering_token";
const $ = (id) => document.getElementById(id);

const state = { catalog: null, settings: null };

const PROVIDER_LABEL = {
  deepseek: "DeepSeek 云端",
  ollama: "Ollama 本地",
  openai_compat: "OpenAI 兼容",
  fake: "假 AI（测试）",
};

function token() {
  return (
    localStorage.getItem(TOKEN_KEY) ||
    localStorage.getItem(LEGACY_TOKEN_KEY) ||
    ""
  );
}

async function api(path, options = {}) {
  const resp = await fetch(path, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token()}`,
      ...(options.headers || {}),
    },
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    const message = data && data.error ? data.error.message : `HTTP ${resp.status}`;
    throw new Error(message);
  }
  return data;
}

function status(elementId, message, isError = false) {
  const el = $(elementId);
  if (!el) return;
  el.textContent = message;
  el.classList.toggle("error", isError);
}

function specValue(spec) {
  if (!spec) return "";
  return JSON.stringify({
    provider: spec.provider,
    model: spec.model || "",
    base_url: spec.base_url || "",
  });
}

function parseValue(value) {
  return value ? JSON.parse(value) : null;
}

function ensureOption(select, value, label) {
  if (!value) return;
  const exists = Array.from(select.options).some((o) => o.value === value);
  if (!exists) {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = label;
    select.appendChild(option);
  }
}

function fillGrouped(select, items, allowNone) {
  select.textContent = "";
  if (allowNone) {
    const none = document.createElement("option");
    none.value = "";
    none.textContent = "不设回退";
    select.appendChild(none);
  }
  const groups = new Map();
  for (const item of items) {
    if (!groups.has(item.provider)) {
      const group = document.createElement("optgroup");
      group.label = PROVIDER_LABEL[item.provider] || item.provider;
      groups.set(item.provider, group);
      select.appendChild(group);
    }
    const option = document.createElement("option");
    option.value = JSON.stringify({
      provider: item.provider,
      model: item.model,
      base_url: item.base_url || "",
    });
    option.textContent = item.label || item.model;
    if (item.dim) option.textContent += `（${item.dim} 维）`;
    groups.get(item.provider).appendChild(option);
  }
}

function render() {
  const s = state.settings;
  const cat = state.catalog;

  fillGrouped($("primary-model"), cat.chat, false);
  fillGrouped($("fallback-model"), cat.chat, true);
  fillGrouped($("embed-model"), cat.embedding, false);

  $("primary-model").value = specValue(s.primary);
  ensureOption($("primary-model"), specValue(s.primary), `已配置：${s.primary.model || s.primary.provider}`);

  const fallbackValue = specValue(s.fallback);
  $("fallback-model").value = fallbackValue;
  if (s.fallback) {
    ensureOption(
      $("fallback-model"),
      fallbackValue,
      `已配置：${s.fallback.model || s.fallback.provider}`
    );
  }

  const embedValue = specValue(s.embedding);
  $("embed-model").value = embedValue;
  ensureOption(
    $("embed-model"),
    embedValue,
    `已配置：${s.embedding.model || s.embedding.provider}`
  );

  $("primary-base").value = (s.primary && s.primary.base_url) || "";
  $("fallback-base").value = (s.fallback && s.fallback.base_url) || "";
  $("embed-base").value = (s.embedding && s.embedding.base_url) || "";
  $("embed-dim").value = (s.embedding && s.embedding.dim) || "";

  $("proactive-trigger").value = s.proactive.trigger;
  $("proactive-limit").value = s.proactive.limit;
  $("confirm-delete-pref").checked = !!(s.ui && s.ui.confirm_delete);

  $("api-key-state").textContent = s.api_key.configured
    ? `已配置（${s.api_key.hint || ""}）`
    : "未配置";

  if (!cat.ollama_online) {
    status("status", "提示：Ollama 未启动或不可达，embedding 下拉可能为空", true);
  } else if (!s.api_key.configured) {
    status("status", "提示：还没有 API Key，云端模型暂时不可用");
  }
}

function syncEmbedDim() {
  const spec = parseValue($("embed-model").value);
  if (!spec) return;
  const item = (state.catalog.embedding || []).find(
    (m) => m.provider === spec.provider && m.model === spec.model
  );
  if (item && item.dim) $("embed-dim").value = item.dim;
}

function modelBaseFor(spec) {
  if (!spec) return "";
  if (spec.provider === "deepseek") return "https://api.deepseek.com";
  if (spec.provider === "ollama") return "http://127.0.0.1:11434";
  return "";
}

async function load() {
  if (!token()) {
    $("need-token").hidden = false;
    $("token-dialog").showModal();
    return;
  }
  $("need-token").hidden = true;
  try {
    const [catalog, settings] = await Promise.all([
      api("/api/v1/settings/models"),
      api("/api/v1/settings"),
    ]);
    state.catalog = catalog;
    state.settings = settings;
    render();
  } catch (err) {
    if (String(err.message).includes("unauthorized") || String(err.message).includes("401")) {
      localStorage.removeItem(TOKEN_KEY);
      $("need-token").hidden = false;
      $("token-dialog").showModal();
      return;
    }
    status("status", `加载失败：${err.message}`, true);
  }
}

async function save(extra = {}, statusId = "status") {
  const primary = parseValue($("primary-model").value);
  const fallback = parseValue($("fallback-model").value);
  const embedding = parseValue($("embed-model").value);
  if (!primary) throw new Error("请先选择主对话模型");
  if (!embedding) throw new Error("请先选择 embedding 模型");

  primary.base_url = $("primary-base").value.trim();
  if (fallback) fallback.base_url = $("fallback-base").value.trim();
  embedding.base_url = $("embed-base").value.trim();
  embedding.dim = Number($("embed-dim").value);

  const body = {
    primary,
    fallback: fallback || null,
    embedding,
    proactive: {
      trigger: $("proactive-trigger").value,
      limit: Number($("proactive-limit").value),
    },
    ui: { confirm_delete: $("confirm-delete-pref").checked },
    ...extra,
  };
  const data = await api("/api/v1/settings", {
    method: "PATCH",
    body: JSON.stringify(body),
  });
  state.settings = data;
  status(statusId, "已保存，立即生效");
  return data;
}

async function testChat() {
  status("status", "测试对话中…");
  try {
    const data = await api("/api/v1/settings/test-chat", { method: "POST" });
    status("status", `对话正常：${data.sample}`);
  } catch (err) {
    status("status", `对话失败：${err.message}`, true);
  }
}

async function testEmbed() {
  status("status", "测试 embedding 中…（首次调用需加载模型，可能要几十秒）");
  try {
    const data = await api("/api/v1/settings/test-embedding", { method: "POST" });
    status("status", `Embedding 正常：${data.dim} 维`);
  } catch (err) {
    status("status", `Embedding 失败：${err.message}`, true);
  }
}

async function main() {
  $("save").addEventListener("click", () => {
    save().catch((err) => status("status", `保存失败：${err.message}`, true));
  });

  $("save-key").addEventListener("click", async () => {
    const key = $("api-key").value.trim();
    if (!key) {
      status("key-status", "请输入 Key", true);
      return;
    }
    try {
      const data = await save({ api_key: key }, "key-status");
      $("api-key").value = "";
      $("api-key-state").textContent = data.api_key.configured
        ? `已配置（${data.api_key.hint}）`
        : "未配置";
      status("key-status", "Key 已写入 .env");
    } catch (err) {
      status("key-status", `保存失败：${err.message}`, true);
    }
  });

  $("test-chat").addEventListener("click", testChat);
  $("test-embed").addEventListener("click", testEmbed);
  $("embed-model").addEventListener("change", syncEmbedDim);

  $("primary-model").addEventListener("change", () => {
    const spec = parseValue($("primary-model").value);
    $("primary-base").value = spec && spec.base_url ? spec.base_url : modelBaseFor(spec);
  });
  $("fallback-model").addEventListener("change", () => {
    const spec = parseValue($("fallback-model").value);
    $("fallback-base").value = spec && spec.base_url ? spec.base_url : modelBaseFor(spec);
  });

  $("token-save").addEventListener("click", () => {
    const value = $("token-input").value.trim();
    if (!value) return;
    localStorage.setItem(TOKEN_KEY, value);
    $("token-dialog").close();
    location.reload();
  });

  await load();
}

main();
