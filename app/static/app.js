/* TreeRing 纪念册页面：无构建、无依赖，只调后端 REST API。 */
"use strict";

const $ = (id) => document.getElementById(id);
const TOKEN_KEY = "treering.token";

const state = {
  items: [],
  cursor: null,
  hasMore: true,
  loading: false,
  total: 0,
  chapters: [],
  chapterKind: "all",
  years: [],
  filters: { year: null, chapter_id: "", entity_id: "", entity_name: "" },
  timezone: "Asia/Shanghai",
  detail: null, // 抽屉里正在看的事件
};

let editing = null;
let pendingDeleteId = null;
let uiSettings = { confirm_delete: true };
let followupSession = null;

/* ---------- 基础 ---------- */

function token() {
  return localStorage.getItem(TOKEN_KEY) || "";
}

function setStatus(text, isError = false) {
  const el = $("status");
  if (!el) return;
  el.textContent = text;
  el.classList.toggle("error", isError);
}

function setTokenNote(text, isError = false) {
  const el = $("token-note");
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
    openTokenDialog("认证失败：请重新填写 AUTH_TOKEN");
    throw new Error("认证失败：请检查 AUTH_TOKEN");
  }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error((body.error && body.error.message) || response.statusText);
  }
  return body;
}

/* ---------- 时间格式 ---------- */

function tzParts(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  const formatter = new Intl.DateTimeFormat("zh-CN", {
    timeZone: state.timezone || "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
  const parts = {};
  for (const part of formatter.formatToParts(date)) parts[part.type] = part.value;
  return {
    year: parts.year,
    month: Number(parts.month),
    day: Number(parts.day),
    hour: parts.hour === "24" ? "00" : parts.hour,
    minute: parts.minute,
  };
}

function fmtWhen(item) {
  if (!item.start_time) return "时间未知";
  const t = tzParts(item.start_time);
  if (!t) return "时间未知";
  const precision = item.time_precision;
  if (precision === "year") return `${t.year} 年`;
  if (precision === "month") return `${t.year} 年 ${t.month} 月`;
  if (precision === "day") return `${t.year} 年 ${t.month} 月 ${t.day} 日`;
  if (precision === "range") return `${t.year} 年 ${t.month} 月起`;
  return `${t.year} 年 ${t.month} 月 ${t.day} 日 ${t.hour}:${t.minute}`;
}

function fmtShort(item) {
  if (!item.start_time) return "待定";
  const t = tzParts(item.start_time);
  if (!t) return "待定";
  if (item.time_precision === "year") return t.year;
  if (item.time_precision === "month") return `${t.month} 月`;
  return `${t.month} 月 ${t.day} 日`;
}

function relDate(iso) {
  if (!iso) return "";
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return "";
  const days = Math.floor((Date.now() - then) / 86400000);
  if (days < 0) return "未来";
  if (days === 0) return "今天";
  if (days === 1) return "昨天";
  if (days < 30) return `${days} 天前`;
  if (days < 365) return `${Math.floor(days / 30)} 个月前`;
  const years = Math.floor(days / 365);
  const rest = Math.floor((days % 365) / 30);
  return rest ? `${years} 年 ${rest} 个月前` : `${years} 年前`;
}

/* ---------- 顶部概览 ---------- */

function renderHero(data) {
  const total = data.total ?? state.total;
  const oldest = data.range && data.range.oldest;
  const newest = data.range && data.range.newest;
  const parts = [`共 ${total} 件事`];
  if (oldest && newest) {
    const from = oldest.slice(0, 4);
    const to = newest.slice(0, 4);
    parts.push(from === to ? `${from} 年` : `${from} – ${to}`);
  }
  if (data.updated_at) parts.push(`最近更新 ${relDate(data.updated_at)}`);
  $("hero-meta").textContent = parts.join(" · ");
  if (filtersActive()) {
    const labels = activeFilterLabels();
    $("timeline-count").textContent = `筛选中 · ${labels.join(" / ")} · ${total} 件`;
  } else {
    $("timeline-count").textContent = total ? `${total} 件` : "";
  }
}

/* ---------- 筛选 ---------- */

function filtersActive() {
  return Boolean(
    state.filters.year || state.filters.chapter_id || state.filters.entity_id,
  );
}

function activeFilterLabels() {
  const labels = [];
  if (state.filters.year) labels.push(`${state.filters.year} 年`);
  if (state.filters.chapter_id) {
    const chapter = state.chapters.find(
      (item) => item.id === state.filters.chapter_id,
    );
    labels.push(chapter ? chapter.name : "章节");
  }
  if (state.filters.entity_id) labels.push(state.filters.entity_name || "实体");
  return labels;
}

function renderYearChips() {
  const box = $("year-chips");
  box.textContent = "";
  const all = document.createElement("button");
  all.type = "button";
  all.className = "chip year-chip" + (state.filters.year ? "" : " active");
  all.textContent = "全部";
  all.addEventListener("click", () => {
    if (state.filters.year === null) return;
    state.filters.year = null;
    loadTimeline(true);
  });
  box.appendChild(all);
  for (const year of state.years) {
    const button = document.createElement("button");
    button.type = "button";
    button.className =
      "chip year-chip" + (state.filters.year === year ? " active" : "");
    button.textContent = String(year);
    button.addEventListener("click", () => {
      state.filters.year = state.filters.year === year ? null : year;
      loadTimeline(true);
    });
    box.appendChild(button);
  }
}

function populateChapterFilter() {
  const select = $("chapter-filter");
  const current = state.filters.chapter_id;
  select.textContent = "";
  const all = document.createElement("option");
  all.value = "";
  all.textContent = "全部章节";
  select.appendChild(all);
  for (const kind of ["period", "theme"]) {
    const group = document.createElement("optgroup");
    group.label = kind === "period" ? "时期" : "主题";
    for (const chapter of state.chapters.filter((c) => c.kind === kind)) {
      const option = document.createElement("option");
      option.value = chapter.id;
      option.textContent = chapter.name;
      group.appendChild(option);
    }
    if (group.childNodes.length) select.appendChild(group);
  }
  select.value = current;
}

function renderFilterBar() {
  const bar = $("filters");
  const visible =
    state.years.length > 0 ||
    state.chapters.length > 0 ||
    state.filters.entity_id;
  bar.hidden = !visible;
  renderYearChips();
  $("chapter-filter").value = state.filters.chapter_id;
  const entityButton = $("entity-filter");
  if (state.filters.entity_id) {
    entityButton.hidden = false;
    entityButton.textContent = `涉及：${state.filters.entity_name} ×`;
  } else {
    entityButton.hidden = true;
  }
  $("clear-filters").hidden = !filtersActive();
}

function selectYear(year) {
  state.filters.year = year;
  loadTimeline(true);
}

function selectChapter(chapterId) {
  state.filters.chapter_id = chapterId;
  loadTimeline(true);
}

function selectEntity(entityId, entityName) {
  state.filters.entity_id = entityId;
  state.filters.entity_name = entityName;
  closeDrawer();
  loadTimeline(true);
}

function clearFilters() {
  state.filters = { year: null, chapter_id: "", entity_id: "", entity_name: "" };
  $("chapter-filter").value = "";
  loadTimeline(true);
}

/* ---------- 时间线 ---------- */

function itemNode(item) {
  const li = document.createElement("li");
  li.className = "item";
  li.tabIndex = 0;

  const dot = document.createElement("span");
  dot.className = "dot";
  const firstChapter = (item.chapters || []).find((c) => c.kind === "theme");
  if (firstChapter) dot.classList.add("theme-" + slug(firstChapter.name));
  li.appendChild(dot);

  const when = document.createElement("div");
  when.className = "when";
  when.textContent = fmtShort(item);

  const main = document.createElement("div");
  main.className = "item-main";

  const title = document.createElement("div");
  title.className = "title";
  title.textContent = item.title || "（未命名）";
  main.appendChild(title);

  if (item.summary) {
    const summary = document.createElement("div");
    summary.className = "summary";
    summary.textContent = item.summary;
    main.appendChild(summary);
  }

  const chips = document.createElement("div");
  chips.className = "chips";
  for (const name of item.entity_names || []) {
    const chip = document.createElement("span");
    chip.className = "chip";
    chip.textContent = name;
    chips.appendChild(chip);
  }
  for (const chapter of item.chapters || []) {
    const tag = document.createElement("a");
    tag.className = "chapter " + chapter.kind;
    tag.href = "/chapter?id=" + encodeURIComponent(chapter.id);
    tag.textContent = chapter.name;
    tag.addEventListener("click", (event) => event.stopPropagation());
    chips.appendChild(tag);
  }
  if (chips.childNodes.length) main.appendChild(chips);

  li.appendChild(when);
  li.appendChild(main);
  li.addEventListener("click", () => openDrawer(item.event_id));
  li.addEventListener("keydown", (event) => {
    if (event.key === "Enter") openDrawer(item.event_id);
  });
  return li;
}

function renderTimeline() {
  const list = $("items");
  list.textContent = "";
  const unknown = state.items.filter((item) => item.time_unknown || !item.start_time);
  const known = state.items.filter((item) => !unknown.includes(item));
  if (unknown.length) {
    const marker = document.createElement("li");
    marker.className = "year-marker";
    marker.innerHTML = "<span>时间待定</span>";
    list.appendChild(marker);
    for (const item of unknown) list.appendChild(itemNode(item));
  }
  let lastYear = null;
  for (const item of known) {
    const year = tzParts(item.start_time)?.year || "未知时间";
    if (year !== lastYear) {
      const marker = document.createElement("li");
      marker.className = "year-marker";
      marker.innerHTML = `<span>${escapeHtml(year)}</span>`;
      list.appendChild(marker);
      lastYear = year;
    }
    list.appendChild(itemNode(item));
  }
  $("empty").hidden = state.items.length > 0;
  if (!state.items.length) {
    $("empty").textContent = filtersActive()
      ? "这个筛选条件下还没有记录，换个年份或章节看看。"
      : "还没有记录。写下第一件小事吧。";
  }
  $("sentinel").hidden = !state.hasMore;
}

async function loadTimeline(reset = false) {
  if (!token()) {
    setStatus("先设置访问令牌（点顶部钥匙按钮）");
    openTokenDialog();
    return;
  }
  if (state.loading) return;
  if (!reset && !state.hasMore) return;
  state.loading = true;
  if (reset) {
    state.items = [];
    state.cursor = null;
    state.hasMore = true;
    state.total = 0;
    $("items").textContent = "";
    renderTimelineSkeleton();
  }
  try {
    const params = new URLSearchParams({ limit: "40" });
    if (state.cursor) params.set("cursor", state.cursor);
    if (state.filters.year) params.set("year", String(state.filters.year));
    if (state.filters.chapter_id) {
      params.set("chapter_id", state.filters.chapter_id);
    }
    if (state.filters.entity_id) params.set("entity_id", state.filters.entity_id);
    const data = await api(`/api/v1/timeline?${params.toString()}`);
    if (data.timezone) state.timezone = data.timezone;
    state.items = state.items.concat(data.items);
    state.cursor = data.next_cursor;
    state.hasMore = Boolean(data.next_cursor);
    state.total = data.total ?? state.items.length;
    if (!filtersActive() && data.range && data.range.oldest && data.range.newest) {
      const newestYear = Number(data.range.newest.slice(0, 4));
      const oldestYear = Number(data.range.oldest.slice(0, 4));
      const years = [];
      for (let year = newestYear; year >= oldestYear && years.length < 80; year -= 1) {
        years.push(year);
      }
      state.years = years;
    }
    renderTimeline();
    renderHero(data);
    renderFilterBar();
    setStatus("");
  } catch (error) {
    if (!state.items.length) {
      $("items").textContent = "";
      $("empty").hidden = false;
      $("empty").textContent = "时间线加载失败，请稍后重试。";
    }
    setStatus(error.message, true);
  } finally {
    state.loading = false;
  }
}

function renderTimelineSkeleton() {
  const list = $("items");
  list.textContent = "";
  $("empty").hidden = true;
  const marker = document.createElement("li");
  marker.className = "year-marker";
  marker.innerHTML = '<span class="skeleton sk-chip"></span>';
  list.appendChild(marker);
  for (let index = 0; index < 4; index += 1) {
    const li = document.createElement("li");
    li.className = "item skeleton-row";
    li.innerHTML =
      '<span class="dot"></span>' +
      '<div class="when"><span class="skeleton sk-line w60"></span></div>' +
      '<div class="item-main">' +
      '<div class="skeleton sk-line w70"></div>' +
      '<div class="skeleton sk-line w90"></div>' +
      "</div>";
    list.appendChild(li);
  }
  $("sentinel").hidden = true;
}

function setupInfiniteScroll() {
  const sentinel = $("sentinel");
  if (!("IntersectionObserver" in window)) return;
  const observer = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (entry.isIntersecting && state.hasMore && !state.loading) {
        loadTimeline(false);
      }
    }
  }, { rootMargin: "240px" });
  observer.observe(sentinel);
}

/* ---------- 故事目录 ---------- */

function slug(text) {
  return String(text || "")
    .replace(/[^\w\u4e00-\u9fa5]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

function chapterRange(chapter) {
  const from = chapter.time_start ? chapter.time_start.slice(0, 4) : null;
  const to = chapter.time_end ? chapter.time_end.slice(0, 4) : from;
  if (!from) return "时间待定";
  return from === to ? `${from} 年` : `${from} – ${to} 年`;
}

function renderChapters() {
  const grid = $("chapter-grid");
  grid.textContent = "";
  const items = state.chapters.filter(
    (chapter) => state.chapterKind === "all" || chapter.kind === state.chapterKind,
  );
  $("chapters-empty").hidden = items.length > 0;
  for (const chapter of items) {
    const card = document.createElement("a");
    card.className = `chapter-card ${chapter.kind}`;
    card.href = "/chapter?id=" + encodeURIComponent(chapter.id);
    const badge = chapter.kind === "period" ? "时期" : "主题";
    card.innerHTML = `
      <span class="chapter-kind">${badge}</span>
      <span class="chapter-name">${escapeHtml(chapter.name)}</span>
      <span class="chapter-meta">${escapeHtml(chapterRange(chapter))} · ${chapter.event_count} 件</span>
      <span class="chapter-preview">${escapeHtml(chapter.preview || chapter.summary || "还没有故事，先记几件事。")}</span>
      <span class="chapter-go">翻开这一章 <span data-icon="chevron"></span></span>
    `;
    if (window.TR) TR.hydrateIcons(card);
    grid.appendChild(card);
  }
}

function renderChaptersSkeleton() {
  const grid = $("chapter-grid");
  grid.textContent = "";
  for (let index = 0; index < 3; index += 1) {
    const card = document.createElement("div");
    card.className = "chapter-card skeleton-card";
    card.innerHTML =
      '<span class="skeleton sk-chip"></span>' +
      '<span class="skeleton sk-line w50"></span>' +
      '<span class="skeleton sk-line w70"></span>' +
      '<span class="skeleton sk-line w90"></span>';
    grid.appendChild(card);
  }
}

async function loadChapters() {
  if (!state.chapters.length) renderChaptersSkeleton();
  try {
    const data = await api("/api/v1/chapters");
    state.chapters = data.chapters || [];
    populateChapterFilter();
    renderChapters();
    renderFilterBar();
  } catch (error) {
    if (!state.chapters.length) {
      $("chapter-grid").textContent = "";
      $("chapters-empty").hidden = false;
    }
  }
}

/* ---------- 详情抽屉 ---------- */

function closeDrawer() {
  $("drawer").hidden = true;
  $("drawer-overlay").hidden = true;
  state.detail = null;
  document.body.classList.remove("drawer-open");
}

function openDrawerOverlay() {
  $("drawer").hidden = false;
  $("drawer-overlay").hidden = false;
  document.body.classList.add("drawer-open");
}

async function openDrawer(eventId) {
  try {
    const event = await api(`/api/v1/events/${eventId}`);
    state.detail = event;
    renderDrawer(event);
    openDrawerOverlay();
  } catch (error) {
    setStatus(error.message, true);
  }
}

function renderDrawer(event) {
  const body = $("drawer-body");
  const entityChips = (event.entities || [])
    .map(
      (entity) =>
        `<button type="button" class="chip entity-chip"` +
        ` data-entity-id="${escapeHtml(entity.id)}"` +
        ` data-entity-name="${escapeHtml(entity.name)}"` +
        ` title="只看和「${escapeHtml(entity.name)}」有关的记录">` +
        `${escapeHtml(entity.name)}</button>`,
    )
    .join("");
  const chapters = (event.chapters || [])
    .map((c) => `<a class="chapter ${c.kind}" href="/chapter?id=${encodeURIComponent(c.id)}">${escapeHtml(c.name)}</a>`)
    .join("");
  const entries = (event.entries || [])
    .map((entry) => {
      const when = entry.created_at ? entry.created_at.slice(0, 10) : "";
      return `<li><p class="entry-text">${escapeHtml(entry.content)}</p><p class="entry-meta">${escapeHtml(when)} · ${escapeHtml(entry.source_channel || "")}</p></li>`;
    })
    .join("");
  body.innerHTML = `
    <p class="kicker">${escapeHtml(fmtWhen(event))}</p>
    <h2>${escapeHtml(event.title || "（未命名）")}</h2>
    ${event.description ? `<p class="drawer-summary">${escapeHtml(event.description)}</p>` : ""}
    <div class="drawer-chips">${chapters}</div>
    <dl class="drawer-facts">
      ${entityChips ? `<div><dt>涉及</dt><dd class="entity-chips">${entityChips}</dd></div>` : ""}
      <div><dt>精度</dt><dd>${escapeHtml(event.time_precision || "unknown")}</dd></div>
      <div><dt>修正</dt><dd>${event.revision || 1} 版 · 历史 ${(event.revisions || []).length} 条</dd></div>
    </dl>
    <h3>来源原话</h3>
    <ul class="entry-list">${entries || "<li class='hint'>没有来源记录</li>"}</ul>
    <div class="drawer-actions">
      <button id="drawer-edit" type="button" class="primary">编辑</button>
      <button id="drawer-ask" type="button" class="ghost" ${event.entries && event.entries.length ? "" : "disabled"}>追问一句</button>
      <button id="drawer-delete" type="button" class="ghost danger">删除</button>
    </div>
  `;
  for (const button of body.querySelectorAll(".entity-chip")) {
    button.addEventListener("click", () => {
      selectEntity(button.dataset.entityId, button.dataset.entityName);
    });
  }
  $("drawer-edit").addEventListener("click", () => {
    closeDrawer();
    openEditor(event);
  });
  $("drawer-ask").addEventListener("click", () => {
    const entry = (event.entries || [])[0];
    if (entry) {
      closeDrawer();
      maybeFollowup(entry.id, true);
    }
  });
  $("drawer-delete").addEventListener("click", () => {
    editing = event;
    deleteEditing();
  });
}

/* ---------- 编辑器 ---------- */

function toLocalInput(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const pad = (value) => String(value).padStart(2, "0");
  return (
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}` +
    `T${pad(date.getHours())}:${pad(date.getMinutes())}`
  );
}

function fromLocalInput(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toISOString();
}

function openEditor(event) {
  editing = event;
  $("edit-title").value = event.title || "";
  $("edit-start").value = toLocalInput(event.start_time);
  $("edit-precision").value = event.time_precision || "unknown";
  $("edit-meta").textContent =
    `来源 ${(event.entries || []).length} 条记录 · 修正历史 ${(event.revisions || []).length} 条 · ` +
    `revision ${event.revision || 1}`;
  $("editor").showModal();
}

async function saveEdit() {
  if (!editing) return;
  const payload = { title: $("edit-title").value.trim() || editing.title };
  const start = fromLocalInput($("edit-start").value);
  if (start) payload.start_time = start;
  payload.time_precision = $("edit-precision").value;
  try {
    await api(`/api/v1/events/${editing.id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
    $("editor").close();
    setStatus("已保存修正（历史已留档）");
    await refreshAll();
  } catch (error) {
    setStatus(error.message, true);
  }
}

/* ---------- 删除 ---------- */

async function deleteEvent(eventId) {
  try {
    await api(`/api/v1/events/${eventId}`, { method: "DELETE" });
    $("editor").close();
    closeDrawer();
    setStatus("已删除这条经历，可在回收站恢复");
    await refreshAll();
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

/* ---------- 记录 ---------- */

async function submitEntry() {
  const content = $("content").value.trim();
  if (!content) return;
  const button = $("compose-submit");
  button.disabled = true;
  setStatus("已提交，等待后台抽取…");
  try {
    const accepted = await api("/api/v1/entries", {
      method: "POST",
      body: JSON.stringify({ content, source_channel: "web" }),
    });
    $("content").value = "";
    await waitForTask(accepted.task_id);
    $("compose-dialog").close();
    await refreshAll();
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
        setTimeout(tick, 200);
      } catch (error) {
        reject(error);
      }
    };
    tick();
  });
}

/* ---------- 追问 ---------- */

async function maybeFollowup(entryId, force = false) {
  try {
    const data = await api("/api/v1/chat/start", {
      method: "POST",
      body: JSON.stringify({ entry_id: entryId }),
    });
    if (data.status !== "open" || !data.question) {
      if (force) setStatus("这件事暂时没有可追问的缺口");
      return;
    }
    followupSession = data.session_id;
    $("followup-question").textContent = data.question;
    $("followup-answer").value = "";
    $("followup-note").textContent = "";
    $("followup-send").disabled = false;
    $("followup-skip").disabled = false;
    $("followup").showModal();
  } catch (error) {
    if (force) setStatus(error.message, true);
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
    await refreshAll();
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

/* ---------- 搜索 ---------- */

function highlightText(text, query) {
  const source = String(text || "");
  const terms = String(query || "")
    .split(/\s+/)
    .map((term) => term.trim())
    .filter(Boolean)
    .sort((a, b) => b.length - a.length);
  if (!terms.length) return escapeHtml(source);
  const pattern = new RegExp(
    `(${terms.map((term) => term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`,
    "gi",
  );
  return source
    .split(pattern)
    .map((part, index) => (index % 2 === 1 ? `<mark class="hl">${escapeHtml(part)}</mark>` : escapeHtml(part)))
    .join("");
}

function renderSearch(items) {
  const list = $("search-results");
  list.textContent = "";
  const query = state.lastQuery || "";
  for (const item of items) {
    const li = document.createElement("li");
    li.className = "item search-item";
    const when = document.createElement("div");
    when.className = "when";
    when.textContent = item.kind === "event" ? fmtWhen(item) : "原文";
    const main = document.createElement("div");
    const title = document.createElement("div");
    title.className = "title";
    const label = item.kind === "event" ? "事件" : "原文";
    const text = item.kind === "event" ? item.title : item.content;
    title.innerHTML = highlightText(text, query);
    const meta = document.createElement("div");
    meta.className = "summary";
    const distance = typeof item.distance === "number" ? ` · 距离 ${item.distance.toFixed(3)}` : "";
    meta.textContent = `${label} · 语义匹配${distance}`;
    main.appendChild(title);
    main.appendChild(meta);
    li.appendChild(when);
    li.appendChild(main);
    if (item.kind === "event") li.addEventListener("click", () => openDrawer(item.id));
    list.appendChild(li);
  }
  $("search-state").textContent = items.length ? `找到 ${items.length} 条` : "没有匹配";
}

async function runSearch() {
  const query = $("search-input").value.trim();
  if (!query) return;
  state.lastQuery = query;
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

function closeSearch() {
  $("search-panel").hidden = true;
  $("search-results").textContent = "";
  $("search-state").textContent = "";
}

/* ---------- 令牌 ---------- */

function openTokenDialog(note = "") {
  $("token-input").value = token();
  setTokenNote(note, Boolean(note));
  $("token-dialog").showModal();
}

function saveToken() {
  localStorage.setItem(TOKEN_KEY, $("token-input").value.trim());
  setTokenNote("已保存");
  $("token-dialog").close();
  refreshAll();
}

/* ---------- 关联确认 ---------- */

async function loadLinkPrompts() {
  const box = $("link-prompts");
  if (!token()) {
    box.hidden = true;
    return;
  }
  try {
    const data = await api("/api/v1/links?status=proposed&limit=3");
    renderLinkPrompts(data.items || []);
  } catch {
    box.hidden = true;
  }
}

function renderLinkPrompts(items) {
  const box = $("link-prompts");
  box.textContent = "";
  if (!items.length) {
    box.hidden = true;
    return;
  }
  box.hidden = false;
  const head = document.createElement("p");
  head.className = "link-head";
  head.textContent = "这两件事可能相关";
  box.appendChild(head);
  for (const link of items) {
    const card = document.createElement("article");
    card.className = "link-card";
    const confidence =
      link.confidence == null ? "" : ` · 置信度 ${Math.round(link.confidence * 100)}%`;
    const evidence = link.evidence ? ` · ${link.evidence}` : "";
    card.innerHTML =
      `<p class="link-pair">${escapeHtml(link.from.title)}` +
      ` <span class="link-arrow">↔</span> ${escapeHtml(link.to.title)}</p>` +
      `<p class="hint">${escapeHtml(link.relation_type)}${confidence}${escapeHtml(evidence)}</p>` +
      `<div class="link-actions">` +
      `<button type="button" class="primary" data-link="${link.id}" data-action="accept">关联</button>` +
      `<button type="button" class="ghost" data-link="${link.id}" data-action="reject">忽略</button>` +
      `</div>`;
    box.appendChild(card);
  }
  for (const button of box.querySelectorAll("button[data-link]")) {
    button.addEventListener("click", () =>
      decideLink(button.dataset.link, button.dataset.action)
    );
  }
}

async function decideLink(linkId, action) {
  try {
    await api(`/api/v1/links/${linkId}/${action}`, { method: "POST" });
  } catch (err) {
    setStatus(`操作失败：${err.message}`);
    return;
  }
  await loadLinkPrompts();
}

/* ---------- 启动 ---------- */

async function refreshAll() {
  await loadTimeline(true);
  await loadChapters();
  await loadLinkPrompts();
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

function init() {
  $("open-token").addEventListener("click", () => openTokenDialog());
  $("token-save").addEventListener("click", saveToken);
  $("token-cancel").addEventListener("click", () => $("token-dialog").close());
  $("open-compose").addEventListener("click", () => {
    setStatus("");
    $("compose-dialog").showModal();
    $("content").focus();
  });
  $("compose-cancel").addEventListener("click", () => $("compose-dialog").close());
  $("compose-submit").addEventListener("click", submitEntry);
  $("content").addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") submitEntry();
  });
  $("refresh").addEventListener("click", refreshAll);
  $("chapter-filter").addEventListener("change", (event) => {
    selectChapter(event.target.value);
  });
  $("entity-filter").addEventListener("click", () => {
    state.filters.entity_id = "";
    state.filters.entity_name = "";
    loadTimeline(true);
  });
  $("clear-filters").addEventListener("click", clearFilters);
  $("open-search").addEventListener("click", () => {
    $("search-panel").hidden = false;
    $("search-input").focus();
  });
  $("search-close").addEventListener("click", closeSearch);
  $("search-btn").addEventListener("click", runSearch);
  $("search-input").addEventListener("keydown", (event) => {
    if (event.key === "Enter") runSearch();
  });
  $("edit-cancel").addEventListener("click", () => $("editor").close());
  $("edit-delete").addEventListener("click", deleteEditing);
  $("edit-save").addEventListener("click", saveEdit);
  $("drawer-close").addEventListener("click", closeDrawer);
  $("drawer-overlay").addEventListener("click", closeDrawer);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeDrawer();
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
  for (const tab of document.querySelectorAll(".tab")) {
    tab.addEventListener("click", () => {
      state.chapterKind = tab.dataset.kind;
      for (const other of document.querySelectorAll(".tab")) {
        other.classList.toggle("active", other === tab);
      }
      renderChapters();
    });
  }

  loadUiSettings();
  setupInfiniteScroll();
  refreshAll();
}

document.addEventListener("DOMContentLoaded", init);
