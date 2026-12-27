/* 章节故事页：读 ?id= 章节，取叙事 + 事件列表；可重新生成。 */
"use strict";

const $ = (id) => document.getElementById(id);

function chapterId() {
  return new URLSearchParams(window.location.search).get("id") || "";
}

function fmtTime(item) {
  const raw = item.start_time;
  if (!raw) return item.time_raw || "时间不详";
  const date = new Date(raw);
  if (Number.isNaN(date.getTime())) return item.time_raw || "时间不详";
  const precision = item.time_precision || "unknown";
  const year = date.getFullYear();
  const month = date.getMonth() + 1;
  const day = date.getDate();
  const pad = (n) => String(n).padStart(2, "0");
  if (precision === "year") return `${year} 年`;
  if (precision === "month") return `${year} 年 ${month} 月`;
  if (precision === "day") return `${year} 年 ${month} 月 ${day} 日`;
  if (precision === "exact") return `${year}-${pad(month)}-${pad(day)} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
  return `${year} 年 ${month} 月 ${day} 日`;
}

function errorText(err) {
  if (err && err.status === 401) return "认证失败：请到「设置 → 访问令牌」填写 AUTH_TOKEN";
  return (err && err.message) || "出错了";
}

function renderEvents(events) {
  const list = $("story-events");
  list.textContent = "";
  for (const item of events) {
    const li = document.createElement("li");
    li.className = "item";
    const dot = document.createElement("span");
    dot.className = "dot";
    const when = document.createElement("span");
    when.className = "when";
    when.textContent = fmtTime(item);
    const body = document.createElement("div");
    body.className = "item-main";
    const title = document.createElement("div");
    title.className = "title";
    title.textContent = item.title || "（无标题）";
    body.appendChild(title);
    if (item.summary) {
      const summary = document.createElement("div");
      summary.className = "summary";
      summary.textContent = item.summary;
      body.appendChild(summary);
    }
    li.append(dot, when, body);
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
  $("need-token").hidden = true;

  if (!id) {
    state.textContent = "缺少章节 id。";
    return;
  }
  if (!TR.token()) {
    $("need-token").hidden = false;
    state.textContent = "";
    return;
  }

  state.textContent = refresh ? "正在重新生成这一章的故事…" : "正在生成这一章的故事…";
  $("story-refresh").disabled = true;
  try {
    const query = refresh ? "?refresh=true" : "";
    const data = await TR.api(`/api/v1/chapters/${encodeURIComponent(id)}/story${query}`);
    state.textContent = "";
    $("chapter-name").textContent = data.chapter.name;
    $("chapter-kind").textContent =
      `章节故事 · ${data.chapter.kind === "theme" ? "主题" : "时期"} · ${data.events.length} 个事件`;
    $("story-title").textContent = data.story.title || data.chapter.name;
    renderNarrative(data.story.narrative);
    $("story-card").hidden = false;
    $("events-card").hidden = data.events.length === 0;
    renderEvents(data.events);
  } catch (err) {
    state.textContent = "";
    error.hidden = false;
    error.textContent = errorText(err);
  } finally {
    $("story-refresh").disabled = false;
  }
}

$("story-refresh").addEventListener("click", () => load(true));
load(false);
