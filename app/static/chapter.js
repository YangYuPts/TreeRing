/* 章节故事页：读 ?id= 章节，取叙事 + 事件列表；可重新生成。 */
"use strict";

const TOKEN_KEY = "treering.token";
const LEGACY_TOKEN_KEY = "treering_token";
const $ = (id) => document.getElementById(id);

function token() {
  return (
    localStorage.getItem(TOKEN_KEY) ||
    localStorage.getItem(LEGACY_TOKEN_KEY) ||
    ""
  );
}

function chapterId() {
  return new URLSearchParams(window.location.search).get("id") || "";
}

function fmtTime(item) {
  const raw = item.start_time;
  if (!raw) return "时间不详";
  const text = String(raw).replace("T", " ").slice(0, 16);
  const precision = item.time_precision || "unknown";
  if (precision === "year") return text.slice(0, 4);
  if (precision === "month") return text.slice(0, 7);
  if (precision === "day" || precision === "exact") return text;
  return text;
}

async function api(path) {
  const headers = { "Content-Type": "application/json" };
  if (token()) headers.Authorization = "Bearer " + token();
  const response = await fetch(path, { headers });
  if (response.status === 401) throw new Error("认证失败：请先回时间线页填入 AUTH_TOKEN");
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error((body.error && body.error.message) || response.statusText);
  }
  return body;
}

function renderEvents(events) {
  const list = $("story-events");
  list.textContent = "";
  for (const item of events) {
    const li = document.createElement("li");
    const when = document.createElement("span");
    when.className = "when";
    when.textContent = fmtTime(item);
    const body = document.createElement("div");
    body.className = "body";
    const title = document.createElement("strong");
    title.textContent = item.title || "(无标题)";
    body.appendChild(title);
    if (item.summary) {
      const summary = document.createElement("p");
      summary.textContent = item.summary;
      body.appendChild(summary);
    }
    li.appendChild(when);
    li.appendChild(body);
    list.appendChild(li);
  }
}

function renderNarrative(text) {
  const wrap = $("story-narrative");
  wrap.textContent = "";
  const paragraphs = String(text || "").split(/\n{2,}/).filter(Boolean);
  for (const paragraph of paragraphs) {
    const p = document.createElement("p");
    p.textContent = paragraph.trim();
    wrap.appendChild(p);
  }
}

async function load(refresh = false) {
  const id = chapterId();
  const state = $("story-state");
  const error = $("story-error");
  error.hidden = true;

  if (!id) {
    state.textContent = "缺少章节 id。";
    return;
  }
  if (!token()) {
    $("need-token").hidden = false;
    state.textContent = "";
    return;
  }

  state.textContent = refresh ? "正在重新生成这一章的故事…" : "正在生成这一章的故事…";
  $("story-refresh").disabled = true;
  try {
    const query = refresh ? "?refresh=true" : "";
    const data = await api(`/api/v1/chapters/${encodeURIComponent(id)}/story${query}`);
    state.textContent = "";
    $("chapter-name").textContent = data.chapter.name;
    $("chapter-kind").textContent = `${data.chapter.kind === "theme" ? "主题" : "时期"} · ${data.events.length} 个事件`;
    $("story-title").textContent = data.story.title || data.chapter.name;
    renderNarrative(data.story.narrative);
    $("story-card").hidden = false;
    $("events-card").hidden = data.events.length === 0;
    renderEvents(data.events);
  } catch (err) {
    state.textContent = "";
    error.hidden = false;
    error.textContent = err.message;
  } finally {
    $("story-refresh").disabled = false;
  }
}

$("story-refresh").addEventListener("click", () => load(true));
load(false);
