/* eslint-disable no-undef */
"use strict";

const $ = (id) => document.getElementById(id);
const esc = (text) => TR.escapeHtml(text);

function setState(text, isError = false) {
  const el = $("state");
  el.textContent = text || "";
  el.classList.toggle("error", Boolean(isError));
}

function fmtWhen(item) {
  if (!item.start_time) return item.time_raw || "时间待定";
  const date = new Date(item.start_time);
  if (Number.isNaN(date.getTime())) return item.time_raw || "时间待定";
  const year = date.getFullYear();
  const month = date.getMonth() + 1;
  const day = date.getDate();
  if (item.time_precision === "year") return `${year} 年`;
  if (item.time_precision === "month") return `${year} 年 ${month} 月`;
  return `${year} 年 ${month} 月 ${day} 日`;
}

function eventMarkup(event) {
  return (
    '<span class="dot" aria-hidden="true"></span>' +
    `<span class="when">${esc(fmtWhen(event))}</span>` +
    '<div class="item-main">' +
    `<div class="title">${esc(event.title || "（未命名）")}</div>` +
    (event.summary ? `<div class="summary">${esc(event.summary)}</div>` : "") +
    "</div>"
  );
}

async function loadTopics() {
  const data = await TR.api("/api/v1/topics");
  const list = $("topic-list");
  list.textContent = "";
  $("topics-empty").hidden = data.items.length > 0;
  for (const topic of data.items) {
    const card = document.createElement("article");
    card.className = "chapter-card topic-card";
    card.tabIndex = 0;
    card.setAttribute("role", "button");
    card.innerHTML =
      '<span class="chapter-kind">话题</span>' +
      `<h3 class="chapter-name">${esc(topic.name)}</h3>` +
      `<p class="count">${topic.event_count} 件经历${topic.source ? ` · ${esc(topic.source)}` : ""}</p>` +
      '<span class="chapter-go">查看话题<span data-icon="chevron"></span></span>';
    const open = () => openTopic(topic.id);
    card.addEventListener("click", open);
    card.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        open();
      }
    });
    list.appendChild(card);
  }
}

async function loadSuggestions() {
  const data = await TR.api("/api/v1/topics/suggestions?limit=25");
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
      `<div><strong>${esc(item.name)}</strong>` +
      `<div class="meta">${esc(item.reason)} · ${item.event_count} 件</div></div>` +
      '<button type="button" class="primary small">加入</button>';
    row.querySelector("button").addEventListener("click", () =>
      addSuggestion(item.name, item.source, row.querySelector("button"))
    );
    box.appendChild(row);
  }
}

async function addSuggestion(name, source, button) {
  button.disabled = true;
  try {
    await TR.api("/api/v1/topics", {
      method: "POST",
      body: JSON.stringify({ name, source }),
    });
    setState(`已创建话题「${name}」`);
    await Promise.all([loadTopics(), loadSuggestions()]);
  } catch (err) {
    setState(err.status === 401 ? "认证失败：请到「设置 → 访问令牌」填写 AUTH_TOKEN" : `创建失败：${err.message}`, true);
  } finally {
    button.disabled = false;
  }
}

async function openTopic(topicId) {
  try {
    const detail = await TR.api(`/api/v1/topics/${topicId}`);
    $("topic-detail").hidden = false;
    $("topic-title").textContent = detail.name;
    $("topic-meta").textContent = `${detail.events.length} 件经历 · 来源 ${detail.source || "手动"}`;
    $("topic-event-detail").hidden = true;
    const list = $("topic-events");
    list.textContent = "";
    if (!detail.events.length) {
      list.innerHTML = '<li class="hint">这个话题下还没有事件。</li>';
    }
    for (const event of detail.events) {
      const li = document.createElement("li");
      li.className = "item";
      li.tabIndex = 0;
      li.innerHTML = eventMarkup(event);
      const open = () => openEvent(event.event_id);
      li.addEventListener("click", open);
      li.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          open();
        }
      });
      list.appendChild(li);
    }
    $("topic-detail").scrollIntoView({ behavior: "smooth", block: "nearest" });
  } catch (err) {
    setState(err.status === 401 ? "认证失败：请到「设置 → 访问令牌」填写 AUTH_TOKEN" : `打开失败：${err.message}`, true);
  }
}

async function openEvent(eventId) {
  const box = $("topic-event-detail");
  box.hidden = false;
  box.textContent = "正在读取…";
  try {
    const data = await TR.api(`/api/v1/events/${eventId}`);
    box.innerHTML =
      `<div class="section-head"><h3>${esc(data.title || "（未命名）")}</h3>` +
      `<span class="hint">${esc(fmtWhen(data))}</span></div>` +
      (data.description ? `<p class="summary">${esc(data.description)}</p>` : "") +
      `<div class="actions"><a class="ghost small" href="/timeline">在时间线里查看</a></div>`;
  } catch (err) {
    box.textContent = err.status === 401 ? "认证失败：请到「设置 → 访问令牌」填写 AUTH_TOKEN" : `读取失败：${err.message}`;
  }
}

async function main() {
  if (!TR.token()) {
    setState("还没有设置访问令牌，请到「设置 → 访问令牌」填写 AUTH_TOKEN。", true);
    return;
  }
  try {
    await Promise.all([loadTopics(), loadSuggestions()]);
  } catch (err) {
    setState(err.status === 401 ? "认证失败：请到「设置 → 访问令牌」填写 AUTH_TOKEN" : `加载失败：${err.message}`, true);
  }
}

main();
