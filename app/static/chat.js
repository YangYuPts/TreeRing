/* 聊天式首页：一句话进来，AI 接住并追问。 */
const state = { token: "", sending: false, failed: null };

const el = {
  messages: document.getElementById("messages"),
  input: document.getElementById("chat-input"),
  composer: document.getElementById("composer"),
  send: document.getElementById("chat-send"),
  status: document.getElementById("chat-state"),
  gate: document.getElementById("token-gate"),
  tokenForm: document.getElementById("token-form"),
  tokenInput: document.getElementById("token-input"),
};

const EXAMPLES = [
  "去年冬天我妈住院那阵子，我每天下班都往医院跑",
  "我刚换了工作，有点不适应",
  "想起小时候在老家的一个夏天",
];

let lastDay = null;
let retryNode = null;
let scrollButton = null;

function loadToken() {
  return TR.token();
}

function saveToken(value) {
  TR.saveToken(value);
}

function setStatus(text, isError = false) {
  el.status.textContent = text || "";
  el.status.classList.toggle("error", Boolean(isError));
}

function reducedMotion() {
  return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function nearBottom() {
  return el.messages.scrollHeight - el.messages.scrollTop - el.messages.clientHeight < 80;
}

function scrollToBottom(force = true) {
  if (!force && !nearBottom()) {
    updateScrollButton();
    return;
  }
  el.messages.scrollTo({
    top: el.messages.scrollHeight,
    behavior: reducedMotion() ? "auto" : "smooth",
  });
  updateScrollButton();
}

function updateScrollButton() {
  if (!scrollButton) return;
  scrollButton.hidden = nearBottom();
}

function fmtTime(iso) {
  const date = iso ? new Date(iso) : new Date();
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });
}

function dayKey(iso) {
  const date = iso ? new Date(iso) : new Date();
  if (Number.isNaN(date.getTime())) return "";
  return `${date.getFullYear()}-${date.getMonth()}-${date.getDate()}`;
}

function dayLabel(iso) {
  const date = iso ? new Date(iso) : new Date();
  const now = new Date();
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const startOfThat = new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
  const diff = Math.round((startOfToday - startOfThat) / 86400000);
  if (diff === 0) return "今天";
  if (diff === 1) return "昨天";
  if (date.getFullYear() === now.getFullYear()) return `${date.getMonth() + 1} 月 ${date.getDate()} 日`;
  return `${date.getFullYear()} 年 ${date.getMonth() + 1} 月 ${date.getDate()} 日`;
}

function ensureDayDivider(iso) {
  const key = dayKey(iso);
  if (!key || key === lastDay) return;
  lastDay = key;
  divider(dayLabel(iso), "day-divider");
}

function copyText(text) {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    return navigator.clipboard.writeText(text);
  }
  const area = document.createElement("textarea");
  area.value = text;
  area.style.position = "fixed";
  area.style.opacity = "0";
  document.body.appendChild(area);
  area.select();
  try {
    document.execCommand("copy");
  } finally {
    area.remove();
  }
  return Promise.resolve();
}

function bubble(role, text, question, createdAt, quiet = false) {
  ensureDayDivider(createdAt);
  const article = document.createElement("article");
  article.className = `msg ${role}`;
  const p = document.createElement("p");
  p.textContent = text;
  article.appendChild(p);
  if (question && question.text) {
    const q = document.createElement("p");
    q.className = "msg-q";
    q.textContent = question.text;
    article.appendChild(q);
  }
  const time = document.createElement("time");
  time.textContent = fmtTime(createdAt);
  article.appendChild(time);
  const copy = document.createElement("button");
  copy.type = "button";
  copy.className = "msg-copy";
  copy.title = "复制";
  copy.setAttribute("aria-label", "复制这条消息");
  copy.innerHTML = TR.icon("copy", 14);
  copy.addEventListener("click", () => {
    const value = [text, question && question.text ? question.text : ""].filter(Boolean).join("\n");
    Promise.resolve(copyText(value)).then(() => {
      copy.innerHTML = TR.icon("check", 14);
      copy.classList.add("done");
      TR.toast("已复制");
      setTimeout(() => {
        copy.innerHTML = TR.icon("copy", 14);
        copy.classList.remove("done");
      }, 1500);
    });
  });
  article.appendChild(copy);
  el.messages.appendChild(article);
  if (!quiet) scrollToBottom();
  return article;
}

function typingBubble() {
  const article = document.createElement("article");
  article.className = "msg assistant typing";
  article.setAttribute("aria-label", "对方正在输入");
  const dots = document.createElement("span");
  dots.className = "typing-dots";
  dots.innerHTML = "<i></i><i></i><i></i>";
  article.appendChild(dots);
  el.messages.appendChild(article);
  scrollToBottom();
  return article;
}

function renderHistory(messages) {
  for (const message of messages) {
    bubble(
      message.role === "user" ? "user" : "assistant",
      message.content || "",
      message.question,
      message.created_at,
      true,
    );
  }
}

function divider(label, extra = "") {
  const line = document.createElement("p");
  line.className = "chat-divider" + (extra ? ` ${extra}` : "");
  line.textContent = label;
  el.messages.appendChild(line);
  scrollToBottom();
}

function renderEmpty() {
  const box = document.createElement("section");
  box.className = "chat-empty";
  box.innerHTML =
    `<h2>今天想从哪里说起？</h2>` +
    `<p class="hint">随便说一件小事，我会接着问下去；想不起来也没关系，点一个例子试试。</p>` +
    `<div class="chat-examples"></div>`;
  const wrap = box.querySelector(".chat-examples");
  for (const example of EXAMPLES) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "chip chat-example";
    button.textContent = example;
    button.addEventListener("click", () => {
      el.input.value = example;
      resize();
      el.input.focus();
    });
    wrap.appendChild(button);
  }
  el.messages.appendChild(box);
  updateScrollButton();
}

async function opening() {
  const data = await TR.api("/chat/open", { method: "POST" });
  if (!data.greeting) return;
  if (data.resumed) divider("接着上次", "resume-divider");
  bubble("assistant", data.greeting, data.question);
}

async function boot() {
  setStatus("正在连接…");
  el.messages.textContent = "";
  lastDay = null;
  retryNode = null;
  try {
    const data = await TR.api("/chat/messages?limit=60");
    renderHistory(data.messages || []);
    await opening();
    if (!el.messages.children.length) renderEmpty();
    setStatus("");
  } catch (error) {
    if (error.status === 401) {
      setStatus("");
      promptToken();
      return;
    }
    setStatus(`连接失败：${error.message}`, true);
  }
  el.input.focus();
}

function promptToken() {
  if (!el.gate.open) el.gate.showModal();
  el.tokenInput.focus();
}

function setSending(active) {
  state.sending = active;
  el.send.disabled = active;
  el.send.classList.toggle("loading", active);
  el.send.innerHTML = active ? '<span class="btn-spinner" aria-hidden="true"></span>发送中' : "发送";
  el.composer.setAttribute("aria-busy", active ? "true" : "false");
}

function clearRetry() {
  if (retryNode) {
    retryNode.remove();
    retryNode = null;
  }
}

function showRetry(text) {
  clearRetry();
  retryNode = document.createElement("div");
  retryNode.className = "chat-retry";
  const label = document.createElement("span");
  label.textContent = "这条没发出去。";
  const button = document.createElement("button");
  button.type = "button";
  button.className = "ghost small";
  button.textContent = "重试";
  button.addEventListener("click", () => {
    if (state.sending) return;
    clearRetry();
    deliver(text);
  });
  retryNode.appendChild(label);
  retryNode.appendChild(button);
  el.messages.appendChild(retryNode);
  scrollToBottom();
}

async function deliver(text) {
  setSending(true);
  setStatus("");
  const typing = typingBubble();
  try {
    const data = await TR.api("/chat/say", {
      method: "POST",
      body: JSON.stringify({ content: text }),
    });
    typing.remove();
    bubble("assistant", data.reply, data.question);
    state.failed = null;
  } catch (error) {
    typing.remove();
    if (error.status === 401) {
      state.failed = text;
      promptToken();
    } else {
      state.failed = text;
      setStatus(`没发出去：${error.message}`, true);
      showRetry(text);
    }
  } finally {
    setSending(false);
    el.input.focus();
  }
}

async function send() {
  const text = el.input.value.trim();
  if (!text || state.sending) return;
  clearRetry();
  el.input.value = "";
  resize();
  bubble("user", text);
  await deliver(text);
}

function resize() {
  el.input.style.height = "auto";
  el.input.style.height = `${Math.min(el.input.scrollHeight, 160)}px`;
}

el.composer.addEventListener("submit", (event) => {
  event.preventDefault();
  send();
});

el.input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    send();
  }
});
el.input.addEventListener("input", resize);

el.messages.addEventListener("scroll", updateScrollButton, { passive: true });

scrollButton = document.createElement("button");
scrollButton.type = "button";
scrollButton.className = "scroll-bottom";
scrollButton.hidden = true;
scrollButton.title = "回到底部";
scrollButton.setAttribute("aria-label", "回到底部");
scrollButton.innerHTML = TR.icon("down", 16);
scrollButton.addEventListener("click", () => scrollToBottom(true));
document.querySelector(".chat-main").appendChild(scrollButton);

el.tokenForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const value = el.tokenInput.value.trim();
  if (!value) return;
  state.token = value;
  saveToken(value);
  el.gate.close();
  boot();
});

state.token = loadToken();
if (state.token) {
  boot();
} else {
  promptToken();
}
