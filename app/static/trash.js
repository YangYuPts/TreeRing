/* 回收站：列表、恢复、彻底删除、保留天数（全部走 /api/v1/trash）。 */
"use strict";

const $ = (id) => document.getElementById(id);

function setStatus(text, isError = false) {
  const el = $("status");
  el.textContent = text;
  el.classList.toggle("error", isError);
}

function errorText(error) {
  if (error && error.status === 401) return "认证失败：请到「设置 → 访问令牌」填写 AUTH_TOKEN";
  return (error && error.message) || "请求失败";
}

function fmtDeleted(item) {
  const when = item.deleted_at ? new Date(item.deleted_at) : null;
  const stamp = when ? when.toLocaleString("zh-CN") : "未知";
  if (item.days_left === null || item.days_left === undefined) {
    return `删除于 ${stamp} · 不自动清理`;
  }
  return `删除于 ${stamp} · 还剩 ${item.days_left} 天`;
}

function actionButton(label, className, handler) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  if (className) button.className = className;
  button.addEventListener("click", handler);
  return button;
}

function eventItem(item) {
  const li = document.createElement("li");
  li.className = "trash-item";
  const head = document.createElement("div");
  head.className = "trash-head";
  const title = document.createElement("strong");
  title.className = "trash-title";
  title.textContent = item.title || "(无标题)";
  const meta = document.createElement("span");
  meta.className = "meta";
  meta.textContent = `${item.start_time || "时间未知"} · ${fmtDeleted(item)}`;
  head.append(title, meta);
  const actions = document.createElement("div");
  actions.className = "row-actions";
  const restore = actionButton("恢复", "small", async () => {
    try {
      await TR.api(`/api/v1/trash/events/${item.event_id}/restore`, { method: "POST" });
      setStatus("已恢复，回到时间线了");
      await load();
    } catch (error) {
      setStatus(errorText(error), true);
    }
  });
  const purge = actionButton("彻底删除", "ghost danger small", async () => {
    if (!window.confirm(`彻底删除「${item.title || "(无标题)"}」？不可恢复。`)) return;
    try {
      await TR.api(`/api/v1/trash/events/${item.event_id}`, { method: "DELETE" });
      setStatus("已彻底删除");
      await load();
    } catch (error) {
      setStatus(errorText(error), true);
    }
  });
  actions.append(restore, purge);
  li.append(head, actions);
  return li;
}

function entryItem(item) {
  const li = document.createElement("li");
  li.className = "trash-item";
  const head = document.createElement("div");
  head.className = "trash-head";
  const text = document.createElement("p");
  text.className = "entry-text trash-title";
  text.textContent = item.content;
  const meta = document.createElement("span");
  meta.className = "meta";
  meta.textContent = `${item.source_channel || "web"} · ${fmtDeleted(item)}`;
  head.append(text, meta);
  const actions = document.createElement("div");
  actions.className = "row-actions";
  const restore = actionButton("恢复", "small", async () => {
    try {
      await TR.api(`/api/v1/trash/entries/${item.entry_id}/restore`, { method: "POST" });
      setStatus("已恢复原始记录");
      await load();
    } catch (error) {
      setStatus(errorText(error), true);
    }
  });
  const purge = actionButton("彻底删除", "ghost danger small", async () => {
    if (!window.confirm("彻底删除这条原始记录？不可恢复。")) return;
    try {
      await TR.api(`/api/v1/trash/entries/${item.entry_id}`, { method: "DELETE" });
      setStatus("已彻底删除");
      await load();
    } catch (error) {
      setStatus(errorText(error), true);
    }
  });
  actions.append(restore, purge);
  li.append(head, actions);
  return li;
}

async function load() {
  try {
    const data = await TR.api("/api/v1/trash");
    $("retention").value = data.retention_days;
    const events = data.events || [];
    const entries = data.entries || [];
    $("event-count").textContent = events.length ? `· ${events.length}` : "";
    $("entry-count").textContent = entries.length ? `· ${entries.length}` : "";
    $("empty-events").hidden = events.length > 0;
    $("empty-entries").hidden = entries.length > 0;
    $("trash-events").replaceChildren(...events.map(eventItem));
    $("trash-entries").replaceChildren(...entries.map(entryItem));
  } catch (error) {
    setStatus(errorText(error), true);
  }
}

async function saveRetention() {
  const days = Number.parseInt($("retention").value, 10);
  if (!Number.isFinite(days) || days < 0 || days > 3650) {
    setStatus("保留天数需要是 0 到 3650 之间的整数", true);
    return;
  }
  try {
    await TR.api("/api/v1/settings", {
      method: "PATCH",
      body: JSON.stringify({ trash: { retention_days: days } }),
    });
    setStatus(`已保存：保留 ${days} 天${days === 0 ? "（永不自动清理）" : ""}`);
    await load();
  } catch (error) {
    setStatus(errorText(error), true);
  }
}

async function purgeNow() {
  try {
    const result = await TR.api("/api/v1/trash/purge", { method: "POST" });
    setStatus(`已清理过期内容：事件 ${result.events} 条、记录 ${result.entries} 条`);
    await load();
  } catch (error) {
    setStatus(errorText(error), true);
  }
}

function init() {
  $("save-retention").addEventListener("click", saveRetention);
  $("purge-now").addEventListener("click", purgeNow);
  $("retention").addEventListener("keydown", (event) => {
    if (event.key === "Enter") saveRetention();
  });
  if (!TR.token()) {
    setStatus("还没有设置访问令牌，请到「设置 → 访问令牌」填写 AUTH_TOKEN。", true);
    return;
  }
  load();
}

document.addEventListener("DOMContentLoaded", init);
