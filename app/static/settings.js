/* 设置页：多提供商（对话/嵌入）+ 角色绑定 + 参数与 Key。
   参考 AstrBot 的「服务提供商」结构，但保持单文件零构建。 */
"use strict";

const $ = (selector) => document.querySelector(selector);

const state = {
  providers: [],
  roles: { chat_primary: null, chat_fallbacks: [], embedding: null },
  types: [],
  vendors: [],
  catalog: { chat: [], embedding: [] },
  tab: "models",
  dirty: false,
};
let editingId = null;
let pendingDeleteId = null;

function token() {
  return window.TR ? TR.token() : "";
}

async function api(path, options = {}) {
  try {
    return await TR.api(path, options);
  } catch (error) {
    if (error.status === 401) openTokenDialog("认证失败：请重新填写 AUTH_TOKEN");
    throw error;
  }
}

function status(text, isError = false) {
  const el = $("#status");
  if (!el) return;
  el.textContent = text || "";
  el.classList.toggle("error", Boolean(isError));
}

function providerStatus(text, isError = false) {
  const el = $("#p-status");
  if (!el) return;
  el.textContent = text || "";
  el.classList.toggle("error", Boolean(isError));
}

function dataStatus(scope, text, isError = false) {
  const el = $(scope === "full" ? "#data-full-status" : "#data-status");
  if (!el) return;
  el.textContent = text || "";
  el.classList.toggle("error", Boolean(isError));
}

/* ---------- 数据导出与导入（完整备份 / 仅数据；可选密码加密） ---------- */

const DATA_INPUTS = { data: "#import-file", full: "#import-full-file" };
let exportScope = "data";
let pendingImport = null;

function describeCounts(counts) {
  return (
    `记录 ${counts.entries || 0}、事件 ${counts.events || 0}、` +
    `实体 ${counts.entities || 0}、话题 ${counts.topics || 0}`
  );
}

function syncExportPasswordFields() {
  const noEncrypt = $("#export-no-encrypt").checked;
  for (const id of ["#export-password-row", "#export-password2-row"]) {
    const row = $(id);
    row.hidden = noEncrypt;
    const input = row.querySelector("input");
    input.disabled = noEncrypt;
    if (noEncrypt) input.value = "";
  }
  $("#export-encrypt-hint").hidden = noEncrypt;
  $("#export-no-encrypt-warning").hidden = !noEncrypt;
}

function openExportDialog(scope = "data") {
  if (!token()) {
    openTokenDialog();
    return;
  }
  exportScope = scope;
  $("#export-title").textContent =
    scope === "full" ? "导出完整备份（设置 + 数据）" : "导出仅数据备份";
  $("#export-hint").textContent =
    scope === "full"
      ? "包含全部设置与记忆数据：选择加密导出并设置密码时，会一并保存 API Key；勾选「不加密导出」则只导出设置与数据，不含 API Key。"
      : "只包含记忆数据，不包含设置与 API Key：选择加密导出并设置密码时，备份文件会整份加密；勾选「不加密导出」则导出明文 JSON。";
  $("#export-no-encrypt").checked = false;
  $("#export-password").value = "";
  $("#export-password2").value = "";
  syncExportPasswordFields();
  const statusEl = $("#export-status");
  statusEl.textContent = "";
  statusEl.classList.remove("error");
  $("#export-dialog").showModal();
}

async function confirmExport() {
  const statusEl = $("#export-status");
  const fail = (message) => {
    statusEl.textContent = message;
    statusEl.classList.add("error");
  };
  const scope = exportScope;
  const noEncrypt = $("#export-no-encrypt").checked;
  let password = "";
  if (!noEncrypt) {
    password = $("#export-password").value;
    if (password.length < 6) {
      return fail("密码至少 6 位；不想加密请勾选「不加密导出」");
    }
    if (password !== $("#export-password2").value) {
      return fail("两次输入的密码不一致");
    }
  }
  const button = $("#export-confirm");
  button.disabled = true;
  statusEl.classList.remove("error");
  statusEl.textContent = "正在打包导出…";
  try {
    const resp = await fetch("/api/v1/data/export", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token()}`,
      },
      body: JSON.stringify({ scope, password: password || null }),
    });
    if (resp.status === 401) {
      openTokenDialog();
      throw new Error("未授权");
    }
    if (!resp.ok) {
      const data = await resp.json().catch(() => ({}));
      throw new Error((data && data.error && data.error.message) || `HTTP ${resp.status}`);
    }
    const blob = await resp.blob();
    const disposition = resp.headers.get("Content-Disposition") || "";
    const matched = /filename="([^"]+)"/.exec(disposition);
    const stamp = new Date().toISOString().replace(/[-:T]/g, "").slice(0, 14);
    const base = scope === "full" ? "treering-full-backup" : "treering-backup";
    const fallback = `${base}-${stamp}${password ? ".encrypted" : ""}.json`;
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = (matched && matched[1]) || fallback;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    $("#export-dialog").close();
    if (password) {
      dataStatus(
        scope,
        scope === "full"
          ? "已导出加密的完整备份（含设置、API Key 与数据，请记住密码）。"
          : "已导出加密的仅数据备份（导入时需要输入密码）。"
      );
    } else {
      dataStatus(
        scope,
        scope === "full"
          ? "已导出未加密的完整备份（含设置，不含 API Key）。"
          : "已导出未加密的仅数据备份，请查看浏览器下载的文件。"
      );
    }
  } catch (err) {
    fail(`导出失败：${err.message}`);
  } finally {
    button.disabled = false;
  }
}

function importPreviewMessage(payload, fileScope, scope, filename) {
  const tables = payload.tables || {};
  const lines = Object.entries(tables).map(
    ([name, rows]) => `${name}: ${Array.isArray(rows) ? rows.length : "?"}`
  );
  if (scope === "full") {
    const settings = payload.settings || {};
    const values = settings.values || {};
    const secrets = settings.secrets || {};
    const providerCount = Array.isArray(values.providers) ? values.providers.length : 0;
    const secretNames = Object.keys(secrets);
    const secretNote = secretNames.length
      ? `密钥 ${secretNames.join("、")}`
      : "密钥（无，导入后当前 API Key 保持不变）";
    return (
      `即将导入完整备份「${filename}」。\n\n` +
      "这会覆盖当前的全部设置（含模型提供商与 API Key）和全部记忆数据；导入前会自动备份当前的设置与数据。\n\n" +
      `设置：提供商 ${providerCount} 个，配置项 ${Object.keys(values).join("、") || "（无）"}，${secretNote}\n` +
      lines.join("\n") +
      "\n\n确定继续吗？"
    );
  }
  const note = fileScope === "full"
    ? "（该文件是完整备份；本次只导入其中的记忆数据，模型设置与 API Key 保持不变。）\n\n"
    : "";
  return (
    `即将导入备份「${filename}」。\n\n` + note +
    "这会覆盖当前全部记忆数据，模型设置与 API Key 保持不变；导入前会自动备份当前数据。\n\n" +
    lines.join("\n") +
    "\n\n确定继续吗？"
  );
}

async function submitImport(scope, payload, password, input, progressEl = null) {
  if (!token()) {
    openTokenDialog();
    input.value = "";
    throw new Error("需要先保存 AUTH_TOKEN");
  }
  const progress = (message) => {
    if (progressEl) {
      progressEl.classList.remove("error");
      progressEl.textContent = message;
    } else {
      dataStatus(scope, message);
    }
  };
  progress("正在导入并校验…");
  const body = password ? { backup: payload, password } : payload;
  const data = await api(`/api/v1/data/import?scope=${scope}`, {
    method: "POST",
    body: JSON.stringify(body),
  });
  const counts = (data && data.counts) || {};
  let restored = "记忆数据";
  if (data && data.settings_restored) {
    restored = data.secrets_restored
      ? "全部设置、API Key 与数据"
      : "全部设置与数据（API Key 保持不变）";
  }
  dataStatus(
    scope,
    `导入完成：已恢复${restored}（${describeCounts(counts)}）；` +
      `当前状态已备份为 ${data.backup_file || "（无）"}，向量正在后台重建。`
  );
  if (scope === "full") {
    await load().catch(() => {});
  }
  return data;
}

async function importData(scope = "data") {
  const input = $(DATA_INPUTS[scope] || DATA_INPUTS.data);
  const file = input && input.files && input.files[0];
  if (!file) return;
  try {
    const text = await file.text();
    let payload;
    try {
      payload = JSON.parse(text);
    } catch (_err) {
      throw new Error("文件不是合法的 JSON");
    }
    if (!payload || typeof payload !== "object") {
      throw new Error("这不是 TreeRing 导出的备份文件");
    }
    if (payload.format === "treering-export-encrypted") {
      pendingImport = { scope, payload, filename: file.name };
      $("#import-password").value = "";
      const statusEl = $("#import-password-status");
      statusEl.textContent = "";
      statusEl.classList.remove("error");
      $("#import-password-dialog").showModal();
      return;
    }
    if (payload.format !== "treering-export") {
      throw new Error("这不是 TreeRing 导出的备份文件");
    }
    const fileScope = payload.scope || "data";
    if (scope === "full" && fileScope !== "full") {
      throw new Error(
        "这份文件只包含数据、不含设置。请使用「仅导入数据」，或选择完整备份文件。"
      );
    }
    if (!window.confirm(importPreviewMessage(payload, fileScope, scope, file.name))) {
      return;
    }
    await submitImport(scope, payload, null, input);
  } catch (err) {
    dataStatus(scope, `导入失败：${err.message}`, true);
  } finally {
    input.value = "";
  }
}

async function confirmImportPassword() {
  if (!pendingImport) return;
  const statusEl = $("#import-password-status");
  const password = $("#import-password").value;
  if (!password) {
    statusEl.textContent = "请输入备份密码";
    statusEl.classList.add("error");
    return;
  }
  const { scope, payload, filename } = pendingImport;
  const input = $(DATA_INPUTS[scope] || DATA_INPUTS.data);
  if (!pendingImport.confirmed) {
    const note = scope === "full"
      ? "这会覆盖当前的全部设置（含模型提供商与 API Key）和全部记忆数据；导入前会自动备份当前状态。"
      : "这会覆盖当前全部记忆数据，模型设置与 API Key 保持不变；导入前会自动备份当前数据。";
    if (!window.confirm(`即将解密并导入备份「${filename}」。\n\n${note}\n\n确定继续吗？`)) {
      return;
    }
    pendingImport.confirmed = true;
  }
  const button = $("#import-password-confirm");
  button.disabled = true;
  statusEl.classList.remove("error");
  statusEl.textContent = "正在解密并导入…";
  try {
    await submitImport(scope, payload, password, input, statusEl);
    pendingImport = null;
    $("#import-password-dialog").close();
  } catch (err) {
    // 密码错误/次数过多等失败保留弹窗，方便直接重试；文件已在内存里，不用重选
    statusEl.textContent = `导入失败：${err.message}`;
    statusEl.classList.add("error");
    $("#import-password").value = "";
    $("#import-password").focus();
  } finally {
    button.disabled = false;
    input.value = "";
  }
}

/* ---------- 加载与渲染 ---------- */

async function load() {
  if (!token()) {
    $("#need-token").hidden = false;
    return;
  }
  $("#need-token").hidden = true;
  try {
    const [cfg, catalog] = await Promise.all([
      api("/api/v1/settings"),
      api("/api/v1/settings/models"),
    ]);
    state.providers = cfg.providers || [];
    state.roles = cfg.roles || state.roles;
    state.types = cfg.types || [];
    state.vendors = cfg.vendors || [];
    state.catalog = catalog || { chat: [], embedding: [] };
    renderVendors();
    renderModels();
    renderProviders();
    renderRoles();
    fillSettings(cfg);
    clearDirty();
    initThemeRadios();
  } catch (err) {
    status(`加载失败：${err.message}`, true);
  }
}

function initThemeRadios() {
  const current = window.TR ? TR.theme.get() : "auto";
  for (const radio of document.querySelectorAll('input[name="theme-pref"]')) {
    radio.checked = radio.value === current;
  }
}

function markDirty() {
  state.dirty = true;
  const note = $("#dirty-note");
  if (note) note.hidden = false;
  syncSaveVisibility();
}

function clearDirty() {
  state.dirty = false;
  const note = $("#dirty-note");
  if (note) note.hidden = true;
  syncSaveVisibility();
}

/* ---------- 设置分区（小页） ---------- */

const TAB_ALIASES = {
  "#sec-token": "token",
  "#sec-models": "models",
  "#sec-embedding": "models",
  "#sec-roles": "roles",
  "#sec-proactive": "proactive",
  "#sec-interface": "interface",
  "#sec-appearance": "interface",
  "#data-card": "data",
  "#sec-data": "data",
};
const TAB_HASH = {
  token: "#sec-token",
  models: "#sec-models",
  roles: "#sec-roles",
  proactive: "#sec-proactive",
  interface: "#sec-interface",
  data: "#data-card",
};
const SAVE_TABS = new Set(["roles", "proactive", "interface"]);

function tabFromHash() {
  return TAB_ALIASES[(location.hash || "").toLowerCase()] || null;
}

function syncSaveVisibility() {
  const button = $("#save");
  if (!button) return;
  button.hidden = !(state.dirty || SAVE_TABS.has(state.tab));
}

function switchTab(tab, updateHash = true) {
  const tabs = [...document.querySelectorAll("button.settings-tab")];
  if (!tabs.some((el) => el.dataset.settingsTab === tab)) tab = "models";
  state.tab = tab;
  for (const el of tabs) {
    const active = el.dataset.settingsTab === tab;
    el.classList.toggle("active", active);
    el.setAttribute("aria-selected", active ? "true" : "false");
    el.tabIndex = active ? 0 : -1;
  }
  for (const section of document.querySelectorAll(".settings-main section[data-settings-tab]")) {
    section.hidden = section.dataset.settingsTab !== tab;
  }
  if (updateHash && TAB_HASH[tab] && location.hash !== TAB_HASH[tab]) {
    history.replaceState(null, "", TAB_HASH[tab]);
  }
  syncSaveVisibility();
  const tabsEl = $("#settings-tabs");
  if (tabsEl) {
    const top = tabsEl.getBoundingClientRect().top + window.scrollY - 78;
    if (window.scrollY > top) window.scrollTo({ top: Math.max(top, 0) });
  }
}

function initTabs() {
  const tabs = [...document.querySelectorAll("button.settings-tab")];
  tabs.forEach((el, index) => {
    el.addEventListener("click", () => switchTab(el.dataset.settingsTab));
    el.addEventListener("keydown", (event) => {
      if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
      event.preventDefault();
      const step = event.key === "ArrowRight" ? 1 : -1;
      const next = tabs[(index + step + tabs.length) % tabs.length];
      next.focus();
      switchTab(next.dataset.settingsTab);
    });
  });
  window.addEventListener("hashchange", () => {
    const tab = tabFromHash();
    if (tab && tab !== state.tab) switchTab(tab, false);
  });
  const initial = token() ? tabFromHash() || "models" : "token";
  switchTab(initial, false);
}

function renderModels() {
  const datalist = $("#model-options");
  datalist.innerHTML = "";
  const seen = new Set();
  for (const item of [...state.catalog.chat, ...state.catalog.embedding]) {
    if (!item.model || seen.has(item.model)) continue;
    seen.add(item.model);
    const option = document.createElement("option");
    option.value = item.model;
    option.label = `${item.label || item.model}（${item.provider}）`;
    datalist.appendChild(option);
  }
}

function vendorOf(type) {
  return state.vendors.find((vendor) => vendor.type === type) || null;
}

function renderVendors() {
  const select = $("#p-type");
  select.innerHTML = "";
  for (const vendor of state.vendors) {
    const option = document.createElement("option");
    option.value = vendor.type;
    option.textContent = vendor.label;
    select.appendChild(option);
  }
}

function modelsForVendor(vendor) {
  const kind = $("#p-kind").value;
  const models = (vendor && vendor.models) || [];
  return models.filter((model) =>
    kind === "embedding" ? model.kind === "embedding" : model.kind !== "embedding",
  );
}

function populateModelOptions(models, current) {
  const select = $("#p-model");
  select.innerHTML = "";
  const placeholder = document.createElement("option");
  placeholder.value = "";
  placeholder.textContent = "（选择模型，或点右侧「读取模型」）";
  select.appendChild(placeholder);

  const seen = new Set();
  for (const model of models || []) {
    const id = String(model.id || "").trim();
    if (!id || seen.has(id)) continue;
    seen.add(id);
    const option = document.createElement("option");
    option.value = id;
    option.textContent = model.label && model.label !== id ? `${model.label}（${id}）` : id;
    select.appendChild(option);
  }

  const custom = document.createElement("option");
  custom.value = "__custom__";
  custom.textContent = "其它（手动输入）";
  select.appendChild(custom);

  if (current && !seen.has(current)) {
    const option = document.createElement("option");
    option.value = current;
    option.textContent = current;
    select.appendChild(option);
  }
  select.value = current || "";
  toggleCustomModel();
}

function toggleCustomModel() {
  const isCustom = $("#p-model").value === "__custom__";
  $("#p-model-custom").hidden = !isCustom;
  if (isCustom) $("#p-model-custom").focus();
}

function modelValue() {
  if ($("#p-model").value === "__custom__") return $("#p-model-custom").value.trim();
  return $("#p-model").value.trim();
}

function modelStatus(text, isError = false) {
  const el = $("#p-model-status");
  el.textContent = text || "";
  el.classList.toggle("error", Boolean(isError));
}

function applyVendorDefaults() {
  const vendor = vendorOf($("#p-type").value);
  if (!vendor) return;
  $("#p-base").value = vendor.base_url || "";
  modelStatus(vendor.note || "");
  populateModelOptions(modelsForVendor(vendor), "");
}

async function fetchModelsForForm() {
  const button = $("#p-fetch-models");
  const original = button.textContent;
  button.disabled = true;
  button.textContent = "读取中…";
  modelStatus("正在向供应商读取模型列表…");
  try {
    const data = await api("/api/v1/settings/models/available", {
      method: "POST",
      body: JSON.stringify({
        type: $("#p-type").value,
        base_url: $("#p-base").value.trim(),
        api_key: $("#p-key").value.trim() || null,
        provider_id: editingId || null,
      }),
    });
    if (data.error) {
      modelStatus(`读取失败：${data.error}`, true);
      return;
    }
    const kind = $("#p-kind").value;
    const models = (data.models || []).filter((model) =>
      kind === "embedding" ? model.kind === "embedding" : model.kind !== "embedding",
    );
    if (!models.length) {
      modelStatus("这个账号下没读到可用的模型", true);
      return;
    }
    populateModelOptions(models, modelValue());
    modelStatus(`已读取 ${models.length} 个模型，选一个即可`);
  } catch (err) {
    modelStatus(`读取失败：${err.message}`, true);
  } finally {
    button.disabled = false;
    button.textContent = original;
  }
}

function providerLabel(provider) {
  return `${provider.name || provider.id} · ${provider.model || provider.type_label || provider.type}`;
}

function renderProviders() {
  renderProviderGroup(
    $("#chat-provider-list"),
    "chat",
    state.providers.filter((provider) => provider.kind === "chat"),
  );
  renderProviderGroup(
    $("#embedding-provider-list"),
    "embedding",
    state.providers.filter((provider) => provider.kind === "embedding"),
  );
}

function renderProviderGroup(list, kind, items) {
  list.innerHTML = "";
  if (!items.length) {
    const empty = document.createElement("p");
    empty.className = "hint";
    empty.textContent =
      kind === "chat"
        ? "还没有对话模型，点右上角「添加对话模型」。"
        : "还没有嵌入模型，语义检索会不可用；点右上角「添加嵌入模型」。";
    list.appendChild(empty);
    return;
  }
  for (const provider of items) list.appendChild(providerRow(provider, kind));
}

function providerRow(provider, kind) {
  const row = document.createElement("div");
  row.className = "provider-row";
  row.dataset.id = provider.id;

  const isPrimary = state.roles.chat_primary === provider.id;
  const isFallback = (state.roles.chat_fallbacks || []).includes(provider.id);
  const isEmbedding = state.roles.embedding === provider.id;
  const badges = [];
  if (isPrimary) badges.push('<span class="pill accent">主对话</span>');
  if (isEmbedding) badges.push('<span class="pill accent">嵌入</span>');
  if (isFallback) badges.push('<span class="pill">备用</span>');
  if (!provider.enabled) badges.push('<span class="pill muted">已停用</span>');
  const keyText = provider.key && provider.key.configured ? `Key 已配置 ${provider.key.hint}` : "未配置 Key";

  row.innerHTML = `
    <div class="provider-main">
      <div class="provider-name">
        <strong>${escapeHtml(provider.name || provider.id)}</strong>
        <span class="pill">${escapeHtml(provider.type_label || provider.type)}</span>
        ${badges.join("")}
      </div>
      <div class="provider-meta">
        ${escapeHtml(provider.model || "（未填模型）")}
        ${provider.base_url ? " · " + escapeHtml(provider.base_url) : ""}
        · ${escapeHtml(keyText)}
      </div>
    </div>
    <div class="provider-actions">
      <button type="button" data-act="edit">编辑</button>
      <button type="button" data-act="test">测试</button>
      <button type="button" class="ghost" data-act="del">删除</button>
    </div>`;

  row.querySelector('[data-act="edit"]').addEventListener("click", () => openDialog(provider));
  row.querySelector('[data-act="test"]').addEventListener("click", (event) => testProvider(provider, event.currentTarget));
  row.querySelector('[data-act="del"]').addEventListener("click", () => removeProvider(provider));
  return row;
}

function renderRoles() {
  const chatProviders = state.providers.filter((p) => p.kind === "chat" && p.enabled);
  const embedProviders = state.providers.filter((p) => p.kind === "embedding" && p.enabled);

  fillSelect($("#role-primary"), chatProviders, "（未设置）", state.roles.chat_primary);
  fillSelect($("#role-embedding"), embedProviders, "（未设置）", state.roles.embedding);

  const box = $("#role-fallbacks");
  box.innerHTML = "";
  const fallbacks = state.roles.chat_fallbacks || [];
  for (const provider of chatProviders) {
    if (provider.id === state.roles.chat_primary) continue;
    const label = document.createElement("label");
    label.className = "check-row";
    label.innerHTML = `<input type="checkbox" value="${escapeHtml(provider.id)}" ${
      fallbacks.includes(provider.id) ? "checked" : ""
    }> ${escapeHtml(providerLabel(provider))}`;
    box.appendChild(label);
  }
  if (!box.children.length) {
    const hint = document.createElement("p");
    hint.className = "hint";
    hint.textContent = "添加多个对话模型后，可以在这里勾选备用顺序。";
    box.appendChild(hint);
  }
}

function fillSelect(select, providers, emptyLabel, current) {
  select.innerHTML = "";
  const empty = document.createElement("option");
  empty.value = "";
  empty.textContent = emptyLabel;
  select.appendChild(empty);
  for (const provider of providers) {
    const option = document.createElement("option");
    option.value = provider.id;
    option.textContent = providerLabel(provider);
    if (provider.id === current) option.selected = true;
    select.appendChild(option);
  }
}

function fillSettings(cfg) {
  $("#proactive-trigger").value = (cfg.proactive && cfg.proactive.trigger) || "on_open";
  $("#proactive-limit").value = (cfg.proactive && cfg.proactive.limit) || 1;
  $("#confirm-delete-pref").checked = Boolean(cfg.ui && cfg.ui.confirm_delete);
  $("#timezone").value = (cfg.ui && cfg.ui.timezone) || "Asia/Shanghai";
  $("#trash-days").value = (cfg.trash && cfg.trash.retention_days) ?? 30;
}

/* ---------- 提供商增删改 ---------- */

function openDialog(provider, kind = "chat") {
  const targetKind = provider ? provider.kind : kind;
  editingId = provider ? provider.id : null;
  $("#provider-title").textContent = `${provider ? "编辑" : "添加"}${
    targetKind === "embedding" ? "嵌入模型" : "对话模型"
  }`;
  $("#provider-subtitle").textContent =
    targetKind === "embedding"
      ? "嵌入模型不参与对话，只负责把文字变成向量。"
      : "对话模型用于聊天、追问与总结，可以配置多个做回退。";
  $("#p-id").value = provider ? provider.id : "";
  $("#p-id").disabled = Boolean(provider);
  $("#p-name").value = provider ? provider.name : "";
  $("#p-type").value = provider ? provider.type : "deepseek";
  $("#p-kind").value = targetKind;
  $("#p-base").value = provider ? provider.base_url : "";
  const vendor = vendorOf($("#p-type").value);
  populateModelOptions(modelsForVendor(vendor), provider ? provider.model : "");
  modelStatus(vendor ? vendor.note || "" : "");
  if (!provider && vendor) $("#p-base").value = vendor.base_url || "";
  $("#p-key").value = "";
  const params = (provider && provider.params) || {};
  $("#p-temp").value = params.temperature ?? "";
  $("#p-max").value = params.max_tokens ?? "";
  $("#p-topp").value = params.top_p ?? "";
  $("#p-timeout").value = params.timeout ?? "";
  $("#p-extra").value = params.extra_body ? JSON.stringify(params.extra_body, null, 2) : "";
  $("#p-note").value = provider ? provider.note || "" : "";
  $("#p-enabled").checked = provider ? provider.enabled : true;
  $("#p-dim").value = provider && provider.dim ? provider.dim : "";
  providerStatus("");
  syncDialogFields();
  $("#provider-dialog").showModal();
}

function syncDialogFields() {
  const kind = $("#p-kind").value;
  $("#p-dim-field").hidden = kind !== "embedding";
}

function onTypeChange() {
  applyVendorDefaults();
}

function slug(text) {
  const base = String(text || "")
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 24);
  return base;
}

async function saveProvider() {
  const kind = $("#p-kind").value;
  const type = $("#p-type").value;
  const model = modelValue();
  let id = ($("#p-id").value || slug($("#p-name").value) || `provider-${Date.now() % 10000}`).trim();
  if (!/^[a-z0-9][a-z0-9_-]{0,31}$/.test(id)) {
    providerStatus("ID 只能用开头小写字母/数字，后面可含 - 和 _，最长 32", true);
    return;
  }
  const provider = {
    id,
    kind,
    type,
    name: $("#p-name").value.trim(),
    base_url: $("#p-base").value.trim(),
    model,
    enabled: $("#p-enabled").checked,
    note: $("#p-note").value.trim(),
    params: {},
  };
  const temp = $("#p-temp").value.trim();
  const max = $("#p-max").value.trim();
  const topp = $("#p-topp").value.trim();
  const timeout = $("#p-timeout").value.trim();
  if (temp) provider.params.temperature = Number(temp);
  if (max) provider.params.max_tokens = Number(max);
  if (topp) provider.params.top_p = Number(topp);
  if (timeout) provider.params.timeout = Number(timeout);
  const extra = $("#p-extra").value.trim();
  if (extra) {
    try {
      provider.params.extra_body = JSON.parse(extra);
    } catch (err) {
      providerStatus("自定义请求体不是合法 JSON", true);
      return;
    }
  }
  if (kind === "embedding" && $("#p-dim").value.trim()) {
    provider.dim = Number($("#p-dim").value.trim());
  }

  if (type !== "fake" && !provider.model) {
    providerStatus("请先选择模型，或点「读取模型」后选一个", true);
    return;
  }

  const next = state.providers.filter((item) => item.id !== id);
  if (!editingId) {
    if (state.providers.some((item) => item.id === id)) {
      providerStatus("已存在同 ID 的提供商", true);
      return;
    }
  }
  next.push(provider);
  const payload = { providers: next };
  const key = $("#p-key").value.trim();
  if (key) payload.provider_keys = { [id]: key };
  try {
    providerStatus("保存中…");
    await patch(payload);
    $("#provider-dialog").close();
    status("已保存提供商");
  } catch (err) {
    providerStatus(`保存失败：${err.message}`, true);
  }
}

async function removeProvider(provider) {
  if (!confirm(`删除「${provider.name || provider.id}」？该模型的 Key 会留在 .env 里，不会自动清除。`)) return;
  try {
    await patch({ providers: state.providers.filter((item) => item.id !== provider.id) });
    status("已删除提供商");
  } catch (err) {
    status(`删除失败：${err.message}`, true);
  }
}

async function testProvider(provider, button) {
  const original = button.textContent;
  button.disabled = true;
  button.textContent = "测试中…";
  try {
    const path = provider.kind === "embedding" ? "/test-embedding" : "/test-chat";
    const result = await api(`/api/v1/settings${path}`, {
      method: "POST",
      body: JSON.stringify({ provider_id: provider.id }),
    });
    status(
      provider.kind === "embedding"
        ? `测试通过：${provider.name || provider.id}，维度 ${result.dim}`
        : `测试通过：${provider.name || provider.id}，回复「${result.sample}」`,
    );
  } catch (err) {
    status(`测试失败：${err.message}`, true);
  } finally {
    button.disabled = false;
    button.textContent = original;
  }
}

async function testPrimary(kind) {
  try {
    const path = kind === "embedding" ? "/test-embedding" : "/test-chat";
    const result = await api(`/api/v1/settings${path}`, { method: "POST", body: "{}" });
    status(kind === "embedding" ? `嵌入连通，维度 ${result.dim}` : `对话连通，回复「${result.sample}」`);
  } catch (err) {
    status(`测试失败：${err.message}`, true);
  }
}

async function patch(payload) {
  const cfg = await api("/api/v1/settings", { method: "PATCH", body: JSON.stringify(payload) });
  state.providers = cfg.providers || [];
  state.roles = cfg.roles || state.roles;
  renderProviders();
  renderRoles();
  fillSettings(cfg);
  clearDirty();
  return cfg;
}

/* ---------- 角色与普通设置 ---------- */

async function saveSettings() {
  const fallbacks = [...document.querySelectorAll("#role-fallbacks input:checked")].map((el) => el.value);
  const payload = {
    roles: {
      chat_primary: $("#role-primary").value || null,
      chat_fallbacks: fallbacks,
      embedding: $("#role-embedding").value || null,
    },
    proactive: {
      trigger: $("#proactive-trigger").value,
      limit: Number($("#proactive-limit").value) || 1,
    },
    trash: { retention_days: Number($("#trash-days").value) || 0 },
    ui: {
      confirm_delete: $("#confirm-delete-pref").checked,
      timezone: $("#timezone").value.trim() || "Asia/Shanghai",
    },
  };
  try {
    status("保存中…");
    await patch(payload);
    status("已保存");
  } catch (err) {
    status(`保存失败：${err.message}`, true);
  }
}

/* ---------- Token ---------- */

function openTokenDialog(note = "") {
  if (window.TR) TR.openTokenDialog(note || "");
}

function initTokenCard() {
  const input = $("#settings-token");
  const stateEl = $("#token-state");
  if (!input || !stateEl) return;
  input.value = token();
  stateEl.textContent = token() ? "令牌已保存在当前浏览器" : "还没有保存令牌";
  $("#save-settings-token").addEventListener("click", () => {
    const value = input.value.trim();
    TR.saveToken(value);
    stateEl.textContent = value ? "令牌已保存" : "令牌已清空";
    TR.toast(value ? "访问令牌已保存" : "访问令牌已清空");
    if (value) {
      if (state.tab === "token") switchTab("models");
      load();
    }
  });
}

/* ---------- 设置项搜索 ---------- */

const SETTINGS_SEARCH_INDEX = [
  {
    tab: "token",
    target: "#sec-token",
    title: "访问令牌 AUTH_TOKEN",
    hint: "填写、保存或清除当前浏览器里的访问令牌",
    keywords: "访问令牌 令牌 auth token token 认证 登录 密码 key 授权",
  },
  {
    tab: "models",
    target: "#chat-provider-list",
    title: "对话模型",
    hint: "添加、编辑、测试对话模型提供商（DeepSeek 等）",
    keywords: "对话模型 聊天模型 提供商 provider 模型 base url api key 温度 最大输出 超时 高级参数",
  },
  {
    tab: "models",
    target: "#embedding-provider-list",
    title: "嵌入模型",
    hint: "管理嵌入模型提供商与向量维度",
    keywords: "嵌入模型 嵌入 embedding 向量 维度 ollama 语义检索",
  },
  {
    tab: "models",
    target: "#add-chat-provider",
    title: "添加对话模型",
    hint: "新增一个对话模型提供商",
    keywords: "添加 对话模型 provider 新增 添加对话模型",
  },
  {
    tab: "models",
    target: "#add-embedding-provider",
    title: "添加嵌入模型",
    hint: "新增一个嵌入模型提供商",
    keywords: "添加 嵌入模型 embedding 新增 添加嵌入模型",
  },
  {
    tab: "roles",
    target: "#role-primary",
    title: "角色绑定 · 主对话模型",
    hint: "选择主对话模型",
    keywords: "角色绑定 主对话模型 主模型 primary 绑定 模型",
  },
  {
    tab: "roles",
    target: "#role-embedding",
    title: "角色绑定 · 嵌入模型",
    hint: "选择用于语义检索与向量维度的嵌入模型",
    keywords: "角色绑定 嵌入模型 embedding 绑定",
  },
  {
    tab: "roles",
    target: "#role-fallbacks",
    title: "角色绑定 · 备用对话模型",
    hint: "主对话失败时按勾选顺序自动回退",
    keywords: "备用 回退 备用对话模型 fallback 角色绑定",
  },
  {
    tab: "roles",
    target: "#test-chat",
    title: "测试主对话",
    hint: "验证当前主对话模型是否可用",
    keywords: "测试 主对话 测试主对话 test chat",
  },
  {
    tab: "roles",
    target: "#test-embed",
    title: "测试嵌入",
    hint: "验证当前嵌入模型是否可用",
    keywords: "测试 嵌入 test embedding",
  },
  {
    tab: "proactive",
    target: "#proactive-trigger",
    title: "主动提问 · 触发策略",
    hint: "打开页面时 / 每天一次 / 每周一次 / 关闭",
    keywords: "主动提问 触发策略 主动 触发 trigger 每天 每周 关闭",
  },
  {
    tab: "proactive",
    target: "#proactive-limit",
    title: "主动提问 · 每轮最多提问条数",
    hint: "限制每轮主动提问的数量",
    keywords: "主动提问 提问条数 条数 limit 数量 每轮",
  },
  {
    tab: "interface",
    target: "#confirm-delete-pref",
    title: "界面与数据 · 删除经历前二次确认",
    hint: "删除经历前是否弹出确认窗口",
    keywords: "删除 二次确认 确认 弹窗 delete confirm 界面与数据",
  },
  {
    tab: "interface",
    target: "#timezone",
    title: "界面与数据 · 时区",
    hint: "决定年份与季节归属的 IANA 时区",
    keywords: "时区 timezone 年份 季节 时间 界面与数据",
  },
  {
    tab: "interface",
    target: "#trash-days",
    title: "界面与数据 · 回收站保留天数",
    hint: "删除后保留多少天，0 表示不自动清理",
    keywords: "回收站 保留天数 保留 天数 清理 trash 过期 界面与数据",
  },
  {
    tab: "interface",
    target: "#sec-appearance",
    title: "外观",
    hint: "跟随系统 / 浅色 / 深色（仅当前浏览器）",
    keywords: "外观 主题 深色 浅色 跟随系统 暗色 亮色 theme 界面与外观",
  },
  {
    tab: "data",
    target: "#data-full-section",
    title: "完整备份（设置 + 数据）",
    hint: "导出或导入全部设置与记忆数据，可选密码加密",
    keywords: "完整备份 备份 导出 导入 设置 数据 加密 密码 full backup import export",
  },
  {
    tab: "data",
    target: "#export-full",
    title: "导出完整备份",
    hint: "把全部设置与数据导出为 JSON 备份",
    keywords: "导出 完整 备份 export full",
  },
  {
    tab: "data",
    target: "#import-full",
    title: "导入完整备份",
    hint: "用备份覆盖当前全部设置与记忆数据",
    keywords: "导入 完整 备份 import full",
  },
  {
    tab: "data",
    target: "#data-only-section",
    title: "仅数据备份",
    hint: "只导出或导入记忆数据，不含设置与 API Key",
    keywords: "仅数据 数据 备份 导出 导入 记忆 data backup import export",
  },
  {
    tab: "data",
    target: "#export-data",
    title: "仅导出数据",
    hint: "只导出记忆数据（不含设置与 API Key）",
    keywords: "导出 数据 export data",
  },
  {
    tab: "data",
    target: "#import-data",
    title: "仅导入数据",
    hint: "只导入记忆数据，模型设置与 API Key 保持不变",
    keywords: "导入 数据 import data",
  },
];

function matchSettingsEntries(query) {
  const terms = String(query || "").toLowerCase().split(/\s+/).filter(Boolean);
  if (!terms.length) return SETTINGS_SEARCH_INDEX.slice();
  return SETTINGS_SEARCH_INDEX.filter((entry) => {
    const haystack = `${entry.title} ${entry.hint} ${entry.keywords}`.toLowerCase();
    return terms.every((term) => haystack.includes(term));
  });
}

function renderSettingsSearch() {
  const input = $("#settings-search-input");
  const list = $("#settings-search-results");
  const stateEl = $("#settings-search-state");
  if (!input || !list || !stateEl) return;
  const query = input.value.trim();
  const matches = matchSettingsEntries(query);
  list.innerHTML = "";
  stateEl.textContent = matches.length
    ? `找到 ${matches.length} 项${query ? "，回车打开第一项" : ""}`
    : "没有找到相关设置项，换个关键词试试";
  for (const entry of matches) {
    const li = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "settings-search-result";
    button.innerHTML =
      `<span class="title">${escapeHtml(entry.title)}</span>` +
      `<span class="hint">${escapeHtml(entry.hint)}</span>`;
    button.addEventListener("click", () => openSettingEntry(entry));
    li.appendChild(button);
    list.appendChild(li);
  }
}

function openSettingEntry(entry) {
  const dialog = $("#settings-search-dialog");
  if (dialog && dialog.open) dialog.close();
  switchTab(entry.tab, true);
  const target = document.querySelector(entry.target);
  if (!target) return;
  target.scrollIntoView({ block: "center", behavior: "smooth" });
  target.classList.remove("settings-flash");
  void target.offsetWidth;
  target.classList.add("settings-flash");
  setTimeout(() => target.classList.remove("settings-flash"), 1800);
  if (/^(INPUT|SELECT|BUTTON|TEXTAREA)$/.test(target.tagName)) {
    setTimeout(() => target.focus({ preventScroll: true }), 60);
  }
}

function openSettingsSearch() {
  const dialog = $("#settings-search-dialog");
  const input = $("#settings-search-input");
  if (!dialog || !input) return;
  input.value = "";
  renderSettingsSearch();
  if (!dialog.open) dialog.showModal();
  input.focus();
}

function initSettingsSearch() {
  const button = document.querySelector('[data-open-search="settings"]');
  if (button) button.addEventListener("click", openSettingsSearch);
  const input = $("#settings-search-input");
  $("#settings-search-close").addEventListener("click", () => {
    $("#settings-search-dialog").close();
  });
  $("#settings-search-form").addEventListener("submit", (event) => {
    event.preventDefault();
  });
  input.addEventListener("input", renderSettingsSearch);
  input.addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    event.preventDefault();
    const first = $("#settings-search-results button");
    if (first) first.click();
  });
}

function escapeHtml(text) {
  return String(text ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[ch]);
}

/* ---------- 绑定 ---------- */

window.addEventListener("DOMContentLoaded", () => {
  $("#add-chat-provider").addEventListener("click", () => openDialog(null, "chat"));
  $("#add-embedding-provider").addEventListener("click", () => openDialog(null, "embedding"));
  $("#save").addEventListener("click", saveSettings);
  $("#test-chat").addEventListener("click", () => testPrimary("chat"));
  $("#test-embed").addEventListener("click", () => testPrimary("embedding"));
  $("#p-type").addEventListener("change", onTypeChange);
  $("#p-model").addEventListener("change", () => {
    toggleCustomModel();
    if ($("#p-kind").value !== "embedding") return;
    const match = state.catalog.embedding.find((item) => item.model === modelValue());
    if (match && match.dim) $("#p-dim").value = match.dim;
  });
  $("#p-fetch-models").addEventListener("click", fetchModelsForForm);
  $("#p-save").addEventListener("click", saveProvider);
  $("#p-cancel").addEventListener("click", () => $("#provider-dialog").close());
  $("#p-test").addEventListener("click", () => {
    const id = ($("#p-id").value || "").trim();
    if (!id) {
      providerStatus("先填 ID 才能测试（保存后也可测试）", true);
      return;
    }
    const provider = {
      id,
      kind: $("#p-kind").value,
      name: $("#p-name").value || id,
      type: $("#p-type").value,
      model: modelValue(),
    };
    testProvider(provider, $("#p-test"));
  });
  $("#export-data").addEventListener("click", () => openExportDialog("data"));
  $("#import-data").addEventListener("click", () => $("#import-file").click());
  $("#import-file").addEventListener("change", () => importData("data"));
  $("#export-full").addEventListener("click", () => openExportDialog("full"));
  $("#import-full").addEventListener("click", () => $("#import-full-file").click());
  $("#import-full-file").addEventListener("change", () => importData("full"));
  $("#export-cancel").addEventListener("click", () => $("#export-dialog").close());
  $("#export-no-encrypt").addEventListener("change", syncExportPasswordFields);
  $("#export-confirm").addEventListener("click", confirmExport);
  $("#export-form").addEventListener("submit", (event) => {
    event.preventDefault();
    confirmExport();
  });
  $("#import-password-cancel").addEventListener("click", () => {
    pendingImport = null;
    $("#import-password-dialog").close();
  });
  $("#import-password-confirm").addEventListener("click", confirmImportPassword);
  $("#import-password-form").addEventListener("submit", (event) => {
    event.preventDefault();
    confirmImportPassword();
  });
  for (const radio of document.querySelectorAll('input[name="theme-pref"]')) {
    radio.addEventListener("change", () => {
      if (radio.checked && window.TR) TR.theme.set(radio.value);
    });
  }
  for (const control of document.querySelectorAll(
    "#sec-roles input, #sec-roles select, #sec-proactive input, #sec-proactive select, #sec-interface input",
  )) {
    control.addEventListener("change", markDirty);
    if (control.type === "number" || control.type === "text") control.addEventListener("input", markDirty);
  }
  initTabs();
  initThemeRadios();
  initTokenCard();
  initSettingsSearch();
  load();
});
