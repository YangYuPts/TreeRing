/* TreeRing 阶段零网页壳：无构建、无依赖，只调后端 REST API。 */
"use strict";

const $ = (id) => document.getElementById(id);
const TOKEN_KEY = "treering.token";

let editing = null;
let pollTimer = null;
let pendingDeleteId = null;
let uiSettings = { confirm_delete: true };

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
    throw new Error("认证失败：请检查 AUTH_TOKEN");
  }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error((body.error && body.error.message) || response.statusText);
  }
  return body;
}

function fmtWhen(item) {
  if (!item.start_time) return "时间未知";
  const precision = item.time_precision;
  const iso = item.start_time;
  const year = iso.slice(0, 4);
  const month = iso.slice(5, 7);
  const day = iso.slice(8, 10);
  if (precision === "year") return year;
  if (precision === "month") return `${year}-${month}`;
  if (precision === "day") return `${year}-${month}-${day}`;
  return `${year}-${month}-${day} ${iso.slice(11, 16)}`;
}

function render(items) {
  const list = $("items");
  list.textContent = "";
  $("empty").hidden = items.length > 0;
  for (const item of items) {
    const li = document.createElement("li");
    li.className = "item";

    const when = document.createElement("div");
    when.className = "when";
    when.textContent = fmtWhen(item);

    const main = document.createElement("div");
    const title = document.createElement("div");
    title.className = "title";
    title.textContent = item.title;
    main.appendChild(title);

    if (item.summary) {
      const summary = document.createElement("div");
      summary.className = "summary";
      summary.textContent = item.summary;
      main.appendChild(summary);
    }

    if (item.entity_names && item.entity_names.length) {
      const chips = document.createElement("div");
      chips.className = "chips";
      for (const name of item.entity_names) {
        const chip = document.createElement("span");
        chip.className = "chip";
        chip.textContent = name;
        chips.appendChild(chip);
      }
      main.appendChild(chips);
    }

    if (item.chapters && item.chapters.length) {
      const chaps = document.createElement("div");
      chaps.className = "chips chapters";
      for (const chapter of item.chapters) {
        const tag = document.createElement("a");
        tag.className = "chapter " + chapter.kind;
        tag.href = "/chapter?id=" + encodeURIComponent(chapter.id);
        tag.textContent = chapter.name;
        tag.addEventListener("click", (event) => event.stopPropagation());
        chaps.appendChild(tag);
      }
      main.appendChild(chaps);
    }

    li.appendChild(when);
    li.appendChild(main);
    li.addEventListener("click", () => openEditor(item.event_id));
    list.appendChild(li);
  }
}

async function loadTimeline() {
  if (!token()) {
    setStatus("先填入 AUTH_TOKEN 并保存");
    return;
  }
  try {
    const data = await api("/api/v1/timeline?limit=50");
    render(data.items);
    setStatus("");
  } catch (error) {
    setStatus(error.message, true);
  }
}

function fmtDistance(item) {
  return typeof item.distance === "number" ? item.distance.toFixed(3) : "";
}

function renderSearch(items) {
  const list = $("search-results");
  list.textContent = "";
  $("search-clear").hidden = items.length === 0;
  for (const item of items) {
    const li = document.createElement("li");
    li.className = "item";

    const when = document.createElement("div");
    when.className = "when";
    when.textContent = item.kind === "event" ? fmtWhen(item) : "原文";

    const main = document.createElement("div");
    const title = document.createElement("div");
    title.className = "title";
    title.textContent = item.kind === "event" ? item.title : item.content;
    main.appendChild(title);

    const meta = document.createElement("div");
    meta.className = "summary";
    meta.textContent = `[${item.kind}] 距离 ${fmtDistance(item)}`;
    main.appendChild(meta);

    li.appendChild(when);
    li.appendChild(main);
    if (item.kind === "event") li.addEventListener("click", () => openEditor(item.id));
    list.appendChild(li);
  }
  $("search-state").textContent = items.length ? `找到 ${items.length} 条` : "没有匹配";
}

async function runSearch() {
  const query = $("search-input").value.trim();
  if (!query) return;
  $("search-state").textContent = "搜索中…";
  try {
    const data = await api("/api/v1/search/semantic", {
      method: "POST",
      body: JSON.stringify({ query, limit: 10 }),
    });
    renderSearch(data.items);
  } catch (error) {
    $("search-state").textContent = error.message;
  }
}

function clearSearch() {
  $("search-results").textContent = "";
  $("search-state").textContent = "";
  $("search-input").value = "";
  $("search-clear").hidden = true;
}

async function submitEntry() {
  const content = $("content").value.trim();
  if (!content) return;
  const button = $("submit");
  button.disabled = true;
  setStatus("已提交，等待后台抽取…");
  try {
    const accepted = await api("/api/v1/entries", {
      method: "POST",
      body: JSON.stringify({ content, source_channel: "web" }),
    });
    $("content").value = "";
    await waitForTask(accepted.task_id);
    await loadTimeline();
    await maybeFollowup(accepted.entry_id);
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    button.disabled = false;
  }
}

function waitForTask(taskId, attempt = 0) {
  return new Promise((resolve, reject) => {
    const tick = async () => {
      try {
        const task = await api(`/api/v1/tasks/${taskId}`);
        if (task.status === "done") {
          setStatus(`抽取完成，新增 ${task.events_created} 个事件`);
          return resolve(task);
        }
        if (task.status === "failed") {
          return reject(new Error(task.error || "抽取失败"));
        }
        if (attempt++ > 100) return reject(new Error("等待超时"));
        pollTimer = setTimeout(tick, 200);
      } catch (error) {
        reject(error);
      }
    };
    tick();
  });
}

async function openEditor(eventId) {
  try {
    const event = await api(`/api/v1/events/${eventId}`);
    editing = event;
    $("edit-title").value = event.title || "";
    $("edit-start").value = event.start_time || "";
    $("edit-precision").value = event.time_precision || "unknown";
    $("edit-meta").textContent =
      `来源 ${event.entries.length} 条记录 · 修正历史 ${event.revisions.length} 条 · ` +
      `revision ${event.revision}`;
    $("editor").showModal();
  } catch (error) {
    setStatus(error.message, true);
  }
}

async function saveEdit() {
  if (!editing) return;
  const payload = { title: $("edit-title").value.trim() || editing.title };
  const start = $("edit-start").value.trim();
  if (start) payload.start_time = start;
  payload.time_precision = $("edit-precision").value;
  try {
    await api(`/api/v1/events/${editing.id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
    $("editor").close();
    setStatus("已保存修正（历史已留档）");
    await loadTimeline();
  } catch (error) {
    setStatus(error.message, true);
  }
}

async function deleteEvent(eventId) {
  try {
    await api(`/api/v1/events/${eventId}`, { method: "DELETE" });
    $("editor").close();
    setStatus("已删除这条经历，可在回收站恢复");
    await loadTimeline();
  } catch (error) {
    setStatus(error.message, true);
  }
}

function deleteEditing() {
  if (!editing) return;
  if (!uiSettings.confirm_delete) {
    deleteEvent(editing.id);
    return;
  }
  pendingDeleteId = editing.id;
  $("confirm-delete-text").textContent =
    `删除「${editing.title}」？删除后进入回收站，保留期内可以恢复。`;
  $("confirm-delete-remember").checked = false;
  $("confirm-delete").showModal();
}

async function confirmDelete() {
  if (!pendingDeleteId) return;
  const remember = $("confirm-delete-remember").checked;
  const eventId = pendingDeleteId;
  pendingDeleteId = null;
  $("confirm-delete").close();
  if (remember) {
    uiSettings.confirm_delete = false;
    try {
      await api("/api/v1/settings", {
        method: "PATCH",
        body: JSON.stringify({ ui: { confirm_delete: false } }),
      });
      setStatus("已记住：以后删除不再询问，可在设置页重新开启");
    } catch (error) {
      setStatus(`已删除，但记住偏好失败：${error.message}`, true);
    }
  }
  await deleteEvent(eventId);
}

async function loadUiSettings() {
  try {
    const data = await api("/api/v1/settings");
    if (data && data.ui) uiSettings = Object.assign(uiSettings, data.ui);
  } catch (error) {
    // 读不到设置时保持默认：仍然二次确认
  }
}

let followupSession = null;

async function maybeFollowup(entryId) {
  try {
    const data = await api("/api/v1/chat/start", {
      method: "POST",
      body: JSON.stringify({ entry_id: entryId }),
    });
    if (data.status !== "open" || !data.question) return;
    followupSession = data.session_id;
    $("followup-question").textContent = data.question;
    $("followup-answer").value = "";
    $("followup-note").textContent = "";
    $("followup-send").disabled = false;
    $("followup-skip").disabled = false;
    $("followup").showModal();
  } catch (error) {
    // 追问是增强能力，失败不打断记录流程
  }
}

async function sendFollowup() {
  const content = $("followup-answer").value.trim();
  if (!content || !followupSession) return;
  $("followup-send").disabled = true;
  try {
    const data = await api("/api/v1/chat/message", {
      method: "POST",
      body: JSON.stringify({ session_id: followupSession, content }),
    });
    $("followup-answer").value = "";
    if (data.status === "open" && data.question) {
      $("followup-question").textContent = data.question;
      $("followup-send").disabled = false;
    } else {
      $("followup-question").textContent = data.closing || "好，先记到这里。";
      $("followup-note").textContent = "这段已经补进时间线";
      $("followup-send").disabled = true;
      $("followup-skip").disabled = true;
      setTimeout(() => $("followup").close(), 1600);
    }
    await loadTimeline();
  } catch (error) {
    $("followup-note").textContent = error.message;
    $("followup-send").disabled = false;
  }
}

async function skipFollowup() {
  if (followupSession) {
    try {
      await api("/api/v1/chat/close", {
        method: "POST",
        body: JSON.stringify({ session_id: followupSession, reason: "user_skipped" }),
      });
    } catch (error) {
      // 关闭失败也不影响
    }
  }
  followupSession = null;
  $("followup").close();
}

function init() {
  const saved = token();
  if (saved) $("token").value = saved;
  $("auth-state").textContent = saved ? "" : "未设置";

  $("save-token").addEventListener("click", () => {
    localStorage.setItem(TOKEN_KEY, $("token").value.trim());
    $("auth-state").textContent = "已保存";
    loadTimeline();
  });
  $("submit").addEventListener("click", submitEntry);
  $("refresh").addEventListener("click", loadTimeline);
  $("edit-cancel").addEventListener("click", () => $("editor").close());
  $("edit-delete").addEventListener("click", deleteEditing);
  $("edit-save").addEventListener("click", saveEdit);
  $("content").addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") submitEntry();
  });
  $("search-btn").addEventListener("click", runSearch);
  $("search-clear").addEventListener("click", clearSearch);
  $("search-input").addEventListener("keydown", (event) => {
    if (event.key === "Enter") runSearch();
  });
  $("followup-send").addEventListener("click", sendFollowup);
  $("followup-skip").addEventListener("click", skipFollowup);
  $("followup-answer").addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") sendFollowup();
  });
  $("confirm-delete-ok").addEventListener("click", confirmDelete);
  $("confirm-delete-cancel").addEventListener("click", () => {
    pendingDeleteId = null;
    $("confirm-delete").close();
  });

  loadUiSettings();
  loadTimeline();
}

document.addEventListener("DOMContentLoaded", init);
