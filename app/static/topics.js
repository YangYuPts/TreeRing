/* eslint-disable no-undef */
"use strict";

const $ = (id) => document.getElementById(id);

function token() {
  return localStorage.getItem("treering.token") || localStorage.getItem("treering_token") || "";
}

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  headers.set("Authorization", `Bearer ${token()}`);
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(path, { ...options, headers });
  const text = await response.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }
  if (!response.ok) {
    const message = data && data.error ? data.error.message : text || response.statusText;
    throw new Error(message);
  }
  return data;
}

function setState(text) {
  $("state").textContent = text || "";
}

function fmtWhen(item) {
  if (!item.start_time) return "时间待定";
  const tz = "Asia/Shanghai";
  const parts = new Intl.DateTimeFormat("zh-CN", {
    timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit",
  }).formatToParts(new Date(item.start_time));
  const pick = (type) => (parts.find((p) => p.type === type) || {}).value;
  const year = pick("year");
  const month = Number(pick("month"));
  const day = Number(pick("day"));
  if (item.time_precision === "year") return `${year} 年`;
  if (item.time_precision === "month") return `${year} 年 ${month} 月`;
  return `${year} 年 ${month} 月 ${day} 日`;
}

function escapeHtml(text) {
  return String(text ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[ch]);
}

async function loadTopics() {
  const data = await api("/api/v1/topics");
  const list = $("topic-list");
  list.textContent = "";
  $("topics-empty").hidden = data.items.length > 0;
  for (const topic of data.items) {
    const card = document.createElement("article");
    card.className = "topic-card";
    card.innerHTML =
      `<h3>${escapeHtml(topic.name)}</h3>` +
      `<p class="count">${topic.event_count} 件经历${topic.source ? ` · ${escapeHtml(topic.source)}` : ""}</p>`;
    card.addEventListener("click", () => openTopic(topic.id));
    list.appendChild(card);
  }
}

async function loadSuggestions() {
  const data = await api("/api/v1/topics/suggestions?limit=25");
  const box = $("suggestions");
  box.textContent = "";
  if (!data.items.length) {
    box.innerHTML = '<p class="hint">暂时没有新建议。</p>';
    return;
  }
  for (const item of data.items) {
    const row = document.createElement("div");
    row.className = "suggestion-row";
    row.innerHTML =
      `<div><strong>${escapeHtml(item.name)}</strong>` +
      `<div class="meta">${escapeHtml(item.reason)} · ${item.event_count} 件</div></div>` +
      '<button type="button" class="primary">加入</button>';
    row.querySelector("button").addEventListener("click", () =>
      addSuggestion(item.name, item.source, row.querySelector("button"))
    );
    box.appendChild(row);
  }
}

async function addSuggestion(name, source, button) {
  button.disabled = true;
  try {
    await api("/api/v1/topics", {
      method: "POST",
      body: JSON.stringify({ name, source }),
    });
    setState(`已创建话题「${name}」`);
    await Promise.all([loadTopics(), loadSuggestions()]);
  } catch (err) {
    setState(`创建失败：${err.message}`);
  } finally {
    button.disabled = false;
  }
}

async function openTopic(topicId) {
  try {
    const detail = await api(`/api/v1/topics/${topicId}`);
    $("topic-detail").hidden = false;
    $("topic-title").textContent = detail.name;
    $("topic-meta").textContent = `${detail.events.length} 件经历 · 来源 ${detail.source || "手动"}`;
    const list = $("topic-events");
    list.textContent = "";
    for (const event of detail.events) {
      const li = document.createElement("li");
      li.innerHTML =
        `<span class="hint">${escapeHtml(fmtWhen(event))}</span>` +
        ` · ${escapeHtml(event.title)}`;
      li.style.cursor = "pointer";
      li.addEventListener("click", () => openEvent(event.event_id));
      list.appendChild(li);
    }
    $("topic-detail").scrollIntoView({ behavior: "smooth" });
  } catch (err) {
    setState(`打开失败：${err.message}`);
  }
}

async function openEvent(eventId) {
  try {
    const data = await api(`/api/v1/events/${eventId}`);
    setState(`${fmtWhen(data)} · ${data.title}（${(data.description || "").slice(0, 60)}）`);
  } catch (err) {
    setState(`读取失败：${err.message}`);
  }
}

async function main() {
  if (!token()) {
    setState("先到时间线页设置 AUTH_TOKEN（右上角 🔑）。");
    return;
  }
  try {
    await Promise.all([loadTopics(), loadSuggestions()]);
  } catch (err) {
    setState(`加载失败：${err.message}`);
  }
}

main();
