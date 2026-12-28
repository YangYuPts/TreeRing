/* TreeRing 公共前端层：令牌、接口、图标、主题、提示。所有页面共用。 */
(function () {
  "use strict";

  const TOKEN_KEY = "treering.token";
  const LEGACY_TOKEN_KEY = "treering_token";
  const TOKEN_SETUP_KEY = "treering.tokenSetupDone";
  const THEME_KEY = "treering.theme";
  const THEME_ORDER = ["auto", "light", "dark"];
  const THEME_LABELS = { auto: "跟随系统", light: "浅色", dark: "深色" };

  const ICONS = {
    chat: '<path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z"/>',
    book: '<path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/>',
    tag: '<path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"/><line x1="7" y1="7" x2="7.01" y2="7"/>',
    settings: '<line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="1" y1="14" x2="7" y2="14"/><line x1="9" y1="8" x2="15" y2="8"/><line x1="17" y1="16" x2="23" y2="16"/>',
    trash: '<polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/>',
    search: '<circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>',
    key: '<path d="M21 2l-2 2m-7.61 7.61a5.5 5.5 0 1 1-7.778 7.778 5.5 5.5 0 0 1 7.777-7.777zm0 0L15.5 7.5m0 0l3 3L22 7l-3-3m-3.5 3.5L19 4"/>',
    theme: '<circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/>',
    down: '<line x1="12" y1="5" x2="12" y2="19"/><polyline points="19 12 12 19 5 12"/>',
    copy: '<rect x="9" y="9" width="13" height="13" rx="2" ry="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    check: '<polyline points="20 6 9 17 4 12"/>',
    plus: '<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
    edit: '<path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>',
    link: '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
    star: '<polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>',
    send: '<line x1="22" y1="2" x2="11" y2="13"/><polygon points="22 2 15 22 11 13 2 9 22 2"/>',
    download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>',
    upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/>',
    x: '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
    refresh: '<polyline points="23 4 23 10 17 10"/><polyline points="1 20 1 14 7 14"/><path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"/>',
    sparkles: '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M19 15l.9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9z"/>',
    chevron: '<polyline points="6 9 12 15 18 9"/>',
  };

  function token() {
    return localStorage.getItem(TOKEN_KEY) || localStorage.getItem(LEGACY_TOKEN_KEY) || "";
  }

  function saveToken(value) {
    const text = String(value || "").trim();
    if (text) {
      localStorage.setItem(TOKEN_KEY, text);
      localStorage.removeItem(LEGACY_TOKEN_KEY);
    } else {
      localStorage.removeItem(TOKEN_KEY);
      localStorage.removeItem(LEGACY_TOKEN_KEY);
    }
  }

  async function api(path, options = {}) {
    const headers = { ...(options.headers || {}) };
    const body = options.body;
    if (body !== undefined && !(body instanceof FormData) && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
    const value = token();
    if (value && !headers.Authorization) headers.Authorization = `Bearer ${value}`;
    const url = path.startsWith("/api/v1") ? path : `/api/v1${path}`;
    const response = await fetch(url, { ...options, headers });
    const text = await response.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = null;
    }
    if (!response.ok) {
      const error = new Error(data && data.error && data.error.message ? data.error.message : `请求失败（${response.status}）`);
      error.status = response.status;
      error.code = data && data.error ? data.error.code : undefined;
      throw error;
    }
    return data;
  }

  function icon(name, size = 16) {
    const path = ICONS[name] || ICONS.star;
    return `<svg class="ico" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${path}</svg>`;
  }

  function hydrateIcons(root = document) {
    for (const node of root.querySelectorAll("[data-icon]")) {
      const name = node.getAttribute("data-icon");
      const size = Number(node.getAttribute("data-icon-size") || 16);
      node.removeAttribute("data-icon");
      node.removeAttribute("data-icon-size");
      node.innerHTML = icon(name, size);
    }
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

  /* ---------- 提示 toast ---------- */

  let toastWrap = null;
  function toast(message, kind = "info", duration = 2600) {
    if (!message) return;
    if (!toastWrap) {
      toastWrap = document.createElement("div");
      toastWrap.className = "toast-wrap";
      toastWrap.setAttribute("role", "status");
      toastWrap.setAttribute("aria-live", "polite");
      document.body.appendChild(toastWrap);
    }
    const item = document.createElement("div");
    item.className = "toast" + (kind === "error" ? " error" : "");
    item.textContent = message;
    toastWrap.appendChild(item);
    setTimeout(() => {
      item.classList.add("toast-out");
      setTimeout(() => item.remove(), 220);
    }, duration);
  }

  /* ---------- 主题 ---------- */

  function theme() {
    const value = localStorage.getItem(THEME_KEY) || "auto";
    return THEME_ORDER.includes(value) ? value : "auto";
  }

  function applyTheme(value) {
    const mode = THEME_ORDER.includes(value) ? value : "auto";
    if (mode === "auto") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = mode;
    for (const button of document.querySelectorAll("[data-theme-toggle]")) {
      button.title = `外观：${THEME_LABELS[mode]}（点击切换）`;
      button.setAttribute("aria-label", `切换外观，当前：${THEME_LABELS[mode]}`);
      button.dataset.theme = mode;
    }
  }

  function setTheme(value) {
    const mode = THEME_ORDER.includes(value) ? value : "auto";
    localStorage.setItem(THEME_KEY, mode);
    applyTheme(mode);
  }

  function cycleTheme() {
    const next = THEME_ORDER[(THEME_ORDER.indexOf(theme()) + 1) % THEME_ORDER.length];
    setTheme(next);
    toast(`外观：${THEME_LABELS[next]}`);
  }

  applyTheme(theme());

  /* ---------- 令牌弹窗 ---------- */

  function tokenSetupDone() {
    return localStorage.getItem(TOKEN_SETUP_KEY) === "1";
  }

  function markTokenSetupDone() {
    localStorage.setItem(TOKEN_SETUP_KEY, "1");
  }

  function tokenDialog() {
    let dialog = document.getElementById("tr-token-dialog");
    if (dialog) return dialog;
    dialog = document.createElement("dialog");
    dialog.id = "tr-token-dialog";
    dialog.className = "editor token-setup";
    dialog.innerHTML =
      '<form method="dialog" id="tr-token-form">' +
      '<p class="kicker">TREERING · 开始使用</p>' +
      "<h3>连接你的时间线</h3>" +
      '<p class="hint">输入服务端 <code>.env</code> 里的 <code>AUTH_TOKEN</code>。' +
      "它只保存在这台浏览器里，换设备或清空浏览器数据后需要重新填写。</p>" +
      '<ol class="token-steps">' +
      "<li>打开服务器上项目目录里的 <code>.env</code> 文件</li>" +
      "<li>找到 <code>AUTH_TOKEN=</code> 后面那一串并复制</li>" +
      "<li>粘贴到下面保存；以后可在「设置 → 访问令牌」里查看或修改</li>" +
      "</ol>" +
      '<label class="field">AUTH_TOKEN' +
      '<input id="tr-token-input" type="password" placeholder="粘贴 AUTH_TOKEN" autocomplete="off">' +
      "</label>" +
      '<p id="tr-token-note" class="status" role="status"></p>' +
      '<div class="editor-actions">' +
      '<button type="button" class="ghost" data-tr-token-skip>稍后再说</button>' +
      '<button type="submit" class="primary">保存并继续</button>' +
      "</div>" +
      "</form>";
    document.body.appendChild(dialog);
    dialog.querySelector("#tr-token-form").addEventListener("submit", (event) => {
      event.preventDefault();
      const input = dialog.querySelector("#tr-token-input");
      const note = dialog.querySelector("#tr-token-note");
      const value = input.value.trim();
      if (!value) {
        note.textContent = "请先粘贴 AUTH_TOKEN";
        note.classList.add("error");
        input.focus();
        return;
      }
      saveToken(value);
      markTokenSetupDone();
      dialog.close();
      location.reload();
    });
    dialog.querySelector("[data-tr-token-skip]").addEventListener("click", () => {
      markTokenSetupDone();
      dialog.close();
    });
    dialog.addEventListener("cancel", () => {
      markTokenSetupDone();
    });
    return dialog;
  }

  function openTokenDialog(note = "") {
    const dialog = tokenDialog();
    const input = dialog.querySelector("#tr-token-input");
    const status = dialog.querySelector("#tr-token-note");
    input.value = token();
    status.textContent = note || "";
    status.classList.toggle("error", Boolean(note));
    if (!dialog.open) dialog.showModal();
    input.focus();
    input.select();
  }

  function maybeFirstRunTokenSetup() {
    if (token()) {
      if (!tokenSetupDone()) markTokenSetupDone();
      return;
    }
    if (tokenSetupDone()) return;
    setTimeout(() => openTokenDialog(), 150);
  }

  /* ---------- 绑定 ---------- */

  function init() {
    hydrateIcons();
    for (const button of document.querySelectorAll("[data-theme-toggle]")) {
      if (!button.querySelector("svg")) button.innerHTML = icon("theme");
      button.addEventListener("click", cycleTheme);
    }
    for (const button of document.querySelectorAll("[data-open-search]")) {
      if (button.dataset.openSearch === "settings") continue;
      button.addEventListener("click", () => {
        location.href = "/timeline#search";
      });
    }
    maybeFirstRunTokenSetup();
    // 兼容异步渲染出来的带 data-icon 元素
    const observer = new MutationObserver(() => hydrateIcons());
    observer.observe(document.body, { childList: true, subtree: true });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }

  /* ---------- PWA：离线壳与网络状态 ---------- */

  if ("serviceWorker" in navigator && window.isSecureContext) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {});
    });
  }

  window.addEventListener("offline", () => {
    toast("网络已断开：已缓存的页面仍可打开，记录与查询需要联网", "error", 4200);
  });

  window.addEventListener("online", () => {
    toast("网络已恢复");
  });

  window.TR = {
    token,
    saveToken,
    api,
    icon,
    toast,
    escapeHtml,
    openTokenDialog,
    hydrateIcons,
    theme: { get: theme, set: setTheme, cycle: cycleTheme, labels: THEME_LABELS },
  };
})();
