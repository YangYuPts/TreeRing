/* 聊天式首页：一句话进来，AI 接住并追问。 */
const TOKEN_KEY = "treering.token";
const LEGACY_TOKEN_KEY = "treering_token";
const API = "/api/v1";

const state = { token: "", sending: false };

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

function loadToken() {
  return localStorage.getItem(TOKEN_KEY) || localStorage.getItem(LEGACY_TOKEN_KEY) || "";
}

function saveToken(token) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(LEGACY_TOKEN_KEY, token);
}

function setStatus(text) {
  el.status.textContent = text || "";
}

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  const response = await fetch(API + path, { ...options, headers });
  const text = await response.text();
  let body = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    body = null;
  }
  if (!response.ok) {
    const error = new Error(body?.error?.message || `请求失败（${response.status}）`);
    error.status = response.status;
    throw error;
  }
  return body;
}

function scrollToBottom() {
  el.messages.scrollTop = el.messages.scrollHeight;
}

function fmtTime(iso) {
  const date = iso ? new Date(iso) : new Date();
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString("zh-CN", {
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function bubble(role, text, question, createdAt) {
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
  el.messages.appendChild(article);
  scrollToBottom();
  return article;
}

function typingBubble() {
  const article = document.createElement("article");
  article.className = "msg assistant typing";
  const p = document.createElement("p");
  p.textContent = "……";
  article.appendChild(p);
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
    );
  }
}

function divider(label) {
  const line = document.createElement("p");
  line.className = "chat-divider";
  line.textContent = label;
  el.messages.appendChild(line);
  scrollToBottom();
}

async function opening() {
  const data = await api("/chat/open", { method: "POST" });
  if (!data.greeting) return;
  if (data.resumed) divider("接着上次");
  bubble("assistant", data.greeting, data.question);
}

async function boot() {
  setStatus("正在连接…");
  try {
    const data = await api("/chat/messages?limit=60");
    renderHistory(data.messages || []);
    await opening();
    setStatus("");
  } catch (error) {
    if (error.status === 401) {
      promptToken();
      return;
    }
    setStatus(`连接失败：${error.message}`);
  }
  el.input.focus();
}

function promptToken() {
  el.gate.showModal();
  el.tokenInput.focus();
}

async function send() {
  const text = el.input.value.trim();
  if (!text || state.sending) return;
  state.sending = true;
  el.send.disabled = true;
  el.input.value = "";
  resize();
  bubble("user", text);
  const typing = typingBubble();
  try {
    const data = await api("/chat/say", {
      method: "POST",
      body: JSON.stringify({ content: text }),
    });
    typing.remove();
    bubble("assistant", data.reply, data.question);
    setStatus("");
  } catch (error) {
    typing.remove();
    if (error.status === 401) {
      promptToken();
    } else {
      setStatus(`没发出去：${error.message}`);
    }
  } finally {
    state.sending = false;
    el.send.disabled = false;
    el.input.focus();
  }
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

el.tokenForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const token = el.tokenInput.value.trim();
  if (!token) return;
  state.token = token;
  saveToken(token);
  el.gate.close();
  boot();
});

state.token = loadToken();
if (state.token) {
  boot();
} else {
  promptToken();
}
