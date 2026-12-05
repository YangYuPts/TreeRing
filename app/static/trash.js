/* 回收站：列表、恢复、彻底删除、保留天数（全部走 /api/v1/trash）。 */
"use strict";

const TOKEN_KEY = "treering.token";
const $ = (id) => document.getElementById(id);

function token() {
  return localStorage.getItem(TOKEN_KEY) || "";
}

function setStatus(text, isError = false) {
  const el = $("status");
  el.textContent = text;
  el.classList.toggle("error", isError);
}

async function api(path, options = {}) {
  const headers = Object.assign(
    { "Content-Type": "application/json" },
    options.headers || {},
  );
  if (token()) headers.Authorization = "Bearer " + token();
  const response = await fetch(path, Object.assign({}, options, { headers }));
  if (response.status === 401) {
    throw new Error("认证失败：请先在上方填入 AUTH_TOKEN");
  }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error((body.error && body.error.message) || response.statusText);
  }
  return body;
}

function fmtDeleted(item) {
  const when = item.deleted_at ? new Date(item.deleted_at) : null;
  const stamp = when ? when.toLocaleString("zh-CN") : "未知";
  if (item.days_left === null || item.days_left === undefined) {
    return `删除于 ${stamp} · 不自动清理`;
  }
  return `删除于 ${stamp} · 还剩 ${item.days_left} 天`;
}

function eventItem(item) {
  const li = document.createElement("li");
  const title = document.createElement("strong");
  title.textContent = item.title || "(无标题)";
  const meta = document.createElement("span");
  meta.className = "meta";
  meta.textContent = `${item.start_time || "时间未知"} · ${fmtDeleted(item)}`;
  const actions = document.createElement("div");
  actions.className = "row-actions";
  const restore = document.createElement("button");
  restore.type = "button";
  restore.textContent = "恢复";
  restore.addEventListener("click", async () => {
    try {
      await api(`/api/v1/trash/events/${item.event_id}/restore`, { method: "POST" });
      setStatus("已恢复，回到时间线了");
      await load();
    } catch (error) {
      setStatus(error.message, true);
    }
  });
  const purge = document.createElement("button");
  purge.type = "button";
  purge.className = "ghost danger";
  purge.textContent = "彻底删除";
  purge.addEventListener("click", async () => {
    if (!window.confirm(`彻底删除「${item.title || "(无标题)"}」？不可恢复。`)) return;
    try {
      await api(`/api/v1/trash/events/${item.event_id}`, { method: "DELETE" });
      setStatus("已彻底删除");
      await load();
    } catch (error) {
      setStatus(error.message, true);
    }
  });
  actions.append(restore, purge);
  li.append(title, meta, actions);
  return li;
}

function entryItem(item) {
  const li = document.createElement("li");
  const text = document.createElement("p");
  text.className = "entry-text";
  text.textContent = item.content;
  const meta = document.createElement("span");
  meta.className = "meta";
  meta.textContent = `${item.source_channel || "web"} · ${fmtDeleted(item)}`;
  const actions = document.createElement("div");
  actions.className = "row-actions";
  const restore = document.createElement("button");
  restore.type = "button";
  restore.textContent = "恢复";
  restore.addEventListener("click", async () => {
    try {
      await api(`/api/v1/trash/entries/${item.entry_id}/restore`, { method: "POST" });
      setStatus("已恢复原始记录");
      await load();
    } catch (error) {
      setStatus(error.message, true);
    }
  });
  const purge = document.createElement("button");
  purge.type = "button";
  purge.className = "ghost danger";
  purge.textContent = "彻底删除";
  purge.addEventListener("click", async () => {
    if (!window.confirm("彻底删除这条原始记录？不可恢复。")) return;
    try {
      await api(`/api/v1/trash/entries/${item.entry_id}`, { method: "DELETE" });
      setStatus("已彻底删除");
      await load();
    } catch (error) {
      setStatus(error.message, true);
    }
  });
  actions.append(restore, purge);
  li.append(text, meta, actions);
  return li;
}

async function load() {
  try {
    const data = await api("/api/v1/trash");
    $("retention").value = data.retention_days;
    const events = data.events || [];
    const entries = data.entries || [];
    $("event-count").textContent = events.length ? `(${events.length})` : "";
    $("entry-count").textContent = entries.length ? `(${entries.length})` : "";
    $("empty-events").hidden = events.length > 0;
    $("empty-entries").hidden = entries.length > 0;
    $("trash-events").replaceChildren(...events.map(eventItem));
    $("trash-entries").replaceChildren(...entries.map(entryItem));
  } catch (error) {
    setStatus(error.message, true);
  }
}

async function saveRetention() {
  const days = Number.parseInt($("retention").value, 10);
  if (!Number.isFinite(days) || days < 0 || days > 3650) {
    setStatus("保留天数需要是 0 到 3650 之间的整数", true);
    return;
  }
  try {
    await api("/api/v1/settings", {
      method: "PATCH",
      body: JSON.stringify({ trash: { retention_days: days } }),
    });
    setStatus(`已保存：保留 ${days} 天${days === 0 ? "（永不自动清理）" : ""}`);
    await load();
  } catch (error) {
    setStatus(error.message, true);
  }
}

async function purgeNow() {
  try {
    const result = await api("/api/v1/trash/purge", { method: "POST" });
    setStatus(`已清理过期内容：事件 ${result.events} 条、记录 ${result.entries} 条`);
    await load();
  } catch (error) {
    setStatus(error.message, true);
  }
}

function init() {
  $("token").value = token();
  $("save-token").addEventListener("click", () => {
    const value = $("token").value.trim();
    localStorage.setItem(TOKEN_KEY, value);
    $("auth-state").textContent = value ? "已保存" : "已清空";
    load();
  });
  $("save-retention").addEventListener("click", saveRetention);
  $("purge-now").addEventListener("click", purgeNow);
  $("retention").addEventListener("keydown", (event) => {
    if (event.key === "Enter") saveRetention();
  });
  if (!token()) {
    setStatus("先填入 AUTH_TOKEN 再加载回收站");
    return;
  }
  load();
}

document.addEventListener("DOMContentLoaded", init);
