// ── State ─────────────────────────────────────────────────────────────────────
const inputField = document.getElementById('inputField');
const sendBtn    = document.getElementById('sendBtn');
const chatArea   = document.getElementById('chatArea');
const chatList   = document.getElementById('chatList');

let isBusy          = false;
let aborted         = false;
let streamTimer     = null;
let fetchController = null;

let dialogCode          = null;
let lastQuestion        = '';
let lastAnswer          = '';
let lastSources         = [];
let currentSessionNamed = true;

function genId() {
  if (typeof crypto !== 'undefined' && crypto.randomUUID) return crypto.randomUUID();
  return 'msg-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 10);
}

// ── Input helpers ─────────────────────────────────────────────────────────────
function autoResize(el) {
  el.style.height = 'auto';
  el.style.height = Math.min(el.scrollHeight, 160) + 'px';
  updateSendBtn();
}

function updateSendBtn() {
  const hasText = inputField.value.trim().length > 0;
  if (!isBusy) sendBtn.classList.toggle('active', hasText);
}

function handleKey(e) {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    handleSendOrStop();
  }
}

// ── Send / Stop ───────────────────────────────────────────────────────────────
function handleSendOrStop() {
  if (isBusy) {
    stopGeneration();
  } else {
    const text = inputField.value.trim();
    if (text) sendMessage(text);
  }
}

function stopGeneration() {
  aborted = true;
  if (fetchController) fetchController.abort();
  if (streamTimer) clearInterval(streamTimer);
  setBusy(false);
}

function setBusy(busy) {
  isBusy = busy;
  inputField.disabled = busy;

  if (busy) {
    sendBtn.classList.remove('active');
    sendBtn.classList.add('stopping');
    sendBtn.title = 'Остановить';
    sendBtn.innerHTML = `<div class="stop-ring"></div><div class="stop-square"></div>`;
  } else {
    sendBtn.classList.remove('stopping');
    sendBtn.title = 'Отправить';
    sendBtn.innerHTML = `
      <svg id="sendIcon" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round">
        <line x1="9" y1="14" x2="9" y2="4"/>
        <polyline points="5,8 9,4 13,8"/>
      </svg>`;
    updateSendBtn();
  }
}

// ── Core chat flow ────────────────────────────────────────────────────────────
async function sendMessage(text) {
  if (isBusy) return;

  aborted = false;
  lastQuestion = text;
  const clientMsgId = genId();

  appendUserMessage(text);
  inputField.value = '';
  inputField.style.height = 'auto';
  setBusy(true);

  const { msgRow, pipelineWrap, botBody, botMsg } = createBotShell();
  chatArea.appendChild(msgRow);
  scrollDown();

  const texts = [
  'Ищу подходящий ответ...',
  'Анализирую вопрос...',
  'Собираю информацию...',
  'Секундочку, уже ищу...',
  'Спрашиваю базу знаний...',
  'Думаю над лучшим ответом...',
  'Подождите, пожалуйста, ведется мыслительный процесс...',
  'Рассуждаю...'
  ];

  const stepStatus = addPipelineStep(pipelineWrap, texts[Math.floor(Math.random() * texts.length)]);


  fetchController = new AbortController();

  try {
    const data = await apiAskChat(text, dialogCode, clientMsgId, fetchController.signal);

    dialogCode = data.session_id || dialogCode;
    lastAnswer = data.answer;
    lastSources = data.sources || [];

    // Привязываем идентификаторы к конкретному сообщению — нужны для фидбэка
    botMsg.dataset.sessionId = dialogCode || '';
    botMsg.dataset.userMessageId = data.user_message_id ?? '';
    botMsg.dataset.botMessageId = data.bot_message_id ?? '';
    botMsg.dataset.question = text;
    botMsg.dataset.answer = data.answer || '';

    resolveStep(stepStatus, 'ok', 'Информация получена');

    setTimeout(() => {
      fadePipeline(pipelineWrap, () => {
        if (aborted) { handleAbort(msgRow, pipelineWrap, botBody); return; }
        startStreaming(botBody, data.answer, msgRow, lastSources);
      });
    }, 500);

  } catch (err) {
    if (err.name === 'AbortError') {
      handleAbort(msgRow, pipelineWrap, botBody);
    } else {
      resolveStep(stepStatus, 'fail', 'Ошибка при получении данных');
      setTimeout(() => {
        fadePipeline(pipelineWrap, () => {
          botBody.style.display = 'block';
          botBody.innerHTML = `<p style="color:var(--text-secondary)">Произошла ошибка: ${err.message}</p>`;
          showBotActions(msgRow);
          setBusy(false);
        });
      }, 1000);
    }
  }
}

// ── Pipeline & animations ─────────────────────────────────────────────────────
function addPipelineStep(wrap, label) {
  const step = document.createElement('div');
  step.className = 'pipeline-step';
  step.innerHTML = `<div class="step-spinner"></div><span class="step-label">${label}</span>`;
  wrap.appendChild(step);
  scrollDown();
  return step;
}

function resolveStep(step, type, label) {
  const icon = type === 'ok'
    ? `<div class="step-icon-ok"><svg viewBox="0 0 10 8"><polyline points="1,4 4,7 9,1"/></svg></div>`
    : `<div class="step-icon-fail"><svg viewBox="0 0 10 10"><line x1="1" y1="1" x2="9" y2="9"/><line x1="9" y1="1" x2="1" y2="9"/></svg></div>`;
  step.classList.add(type === 'ok' ? 'done' : 'failed');
  step.innerHTML = `${icon}<span class="step-label">${label}</span>`;
  scrollDown();
}

function fadePipeline(wrap, cb) {
  wrap.style.transition = 'opacity .35s, max-height .4s';
  wrap.style.overflow = 'hidden';
  wrap.style.maxHeight = wrap.scrollHeight + 'px';
  requestAnimationFrame(() => { wrap.style.opacity = '0'; wrap.style.maxHeight = '0'; });
  setTimeout(() => { wrap.remove(); cb(); }, 500);
}

function handleAbort(msgRow, pipelineWrap, botBody) {
  pipelineWrap.remove();
  botBody.style.display = 'block';
  botBody.innerHTML = '<p style="color:var(--text-muted);font-style:italic">Генерация остановлена.</p>';
  showBotActions(msgRow);
  setBusy(false);
}

// ── Streaming ─────────────────────────────────────────────────────────────────
function startStreaming(bodyEl, fullText, msgRow, sources) {
  bodyEl.style.display = 'block';
  bodyEl.innerHTML = '<span id="streamText"></span><span class="stream-cursor"></span>';
  const textEl = bodyEl.querySelector('#streamText');
  const cursor = bodyEl.querySelector('.stream-cursor');
  let i = 0;

  streamTimer = setInterval(() => {
    if (aborted) {
      clearInterval(streamTimer);
      cursor.remove();
      showBotActions(msgRow);
      setBusy(false);
      return;
    }
    const chunk = fullText.slice(i, i + Math.floor(Math.random() * 4) + 1);
    textEl.textContent += chunk;
    i += chunk.length;
    scrollDown();

    if (i >= fullText.length) {
      clearInterval(streamTimer);
      cursor.remove();
      bodyEl.innerHTML = fullText.split('\n').map(p => `<p>${p}</p>`).join('');
      bodyEl.insertAdjacentHTML('beforeend', renderSources(sources));
      showBotActions(msgRow);
      setBusy(false);
      scrollDown();
    }
  }, 15);
}

// ── Sources block ─────────────────────────────────────────────────────────────
function renderSources(sources) {
  if (!Array.isArray(sources) || sources.length === 0) return '';
  const fmt = iso => {
    if (!iso) return '';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    return d.toLocaleDateString('ru', { day: '2-digit', month: '2-digit', year: 'numeric' });
  };
  const items = sources.map((s, idx) => {
    const titleText = s.title && s.title.trim() ? s.title : (s.source || s.link_url || 'Документ');

    // Ссылки: для local_document — одна на source; иначе — отдельно «Сайт» (страница) и «Документ».
    // encodeURI — для корректной отдачи имён файлов с кириллицей и пробелами.
    const links = [];
    if (s.type === 'local_document') {
      if (s.source) links.push(`<a class="source-link" href="${esc(encodeURI(s.source))}" target="_blank" rel="noopener">Открыть</a>`);
    } else {
      if (s.source)   links.push(`<a class="source-link" href="${esc(encodeURI(s.source))}"   target="_blank" rel="noopener">Сайт</a>`);
      if (s.link_url) links.push(`<a class="source-link" href="${esc(encodeURI(s.link_url))}" target="_blank" rel="noopener">Документ</a>`);
    }
    const fresh = fmt(s.processed_at);
    const metaParts = [...links];
    if (fresh) metaParts.push(`<span class="source-date">загружено в базу знаний: ${esc(fresh)}</span>`);
    const metaHtml = metaParts.length ? `<div class="source-meta">${metaParts.join(' · ')}</div>` : '';

    return `
      <div class="source-item">
        <div class="source-title-row">
          <span class="source-index">${idx + 1}.</span>
          <span class="source-title">${esc(titleText)}</span>
        </div>
        ${metaHtml}
      </div>`;
  }).join('');
  return `<div class="sources-block"><div class="sources-title">Источники:</div>${items}</div>`;
}

// ── DOM builders ──────────────────────────────────────────────────────────────
function appendUserMessage(text) {
  const row = document.createElement('div');
  row.className = 'msg-row user';
  row.innerHTML = `<div class="user-bubble">${esc(text)}</div>`;
  chatArea.appendChild(row);
  scrollDown();
  addToSidebarOnce(text);
}

function createBotShell() {
  const now = new Date().toLocaleTimeString('ru', { hour: '2-digit', minute: '2-digit' });
  const msgRow = document.createElement('div');
  msgRow.className = 'msg-row bot';
  const botMsg = document.createElement('div');
  botMsg.className = 'bot-msg';
  botMsg.innerHTML = `
    <div class="bot-header">
      <div class="bot-avatar">
        <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="10" cy="7" r="3.5"/><path d="M3 17c0-3.87 3.13-7 7-7s7 3.13 7 7"/></svg>
      </div>
      <span class="bot-name">Чат-бот Дивизиона</span>
      <span class="bot-time">${now}</span>
    </div>`;
  const pipelineWrap = document.createElement('div');
  pipelineWrap.className = 'pipeline-wrap';
  botMsg.appendChild(pipelineWrap);
  const botBody = document.createElement('div');
  botBody.className = 'bot-body';
  botBody.style.cssText = 'display:none;margin-left:38px';
  botMsg.appendChild(botBody);
  msgRow.appendChild(botMsg);
  return { msgRow, pipelineWrap, botBody, botMsg };
}

function showBotActions(msgRow) {
  const botMsg = msgRow.querySelector('.bot-msg');
  const actions = document.createElement('div');
  actions.className = 'bot-actions';
  actions.innerHTML = `
    <button class="action-btn" onclick="copyMsg(this)" title="Копировать">
      <svg viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="6" y="6" width="10" height="10" rx="2"/><path d="M4 12H3a1 1 0 01-1-1V3a1 1 0 011-1h8a1 1 0 011 1v1"/></svg>
    </button>
    <button class="action-btn" onclick="rateMsg(this,'up')" title="Полезно">
      <svg viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M5 10V16H2V10h3zm0 0l3-7a2 2 0 014 0v3h4l-1.5 7H8V10H5z"/></svg>
    </button>
    <button class="action-btn" onclick="rateMsg(this,'down')" title="Не полезно">
      <svg viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M13 8V2h3v6h-3zm0 0l-3 7a2 2 0 01-4 0v-3H2l1.5-7H10V8h3z"/></svg>
    </button>`;
  botMsg.appendChild(actions);
}

// ── Sidebar & session management ──────────────────────────────────────────────
function addToSidebarOnce(text) {
  if (currentSessionNamed || !chatList) return; 
  currentSessionNamed = true;
  const title = text.length > 28 ? text.slice(0, 28) + '...' : text;
  const item = document.createElement('div');
  item.className = 'chat-item active';
  item.innerHTML = `<span class="chat-item-text">${esc(title)}</span>
    <button class="chat-item-menu" onclick="event.stopPropagation()">···</button>`;
  
  // ДОБАВЛЕНА ПРОВЕРКА chatList ПЕРЕД ОБРАЩЕНИЕМ К НЕМУ
  if (chatList) {
      chatList.querySelectorAll('.chat-item').forEach(i => i.classList.remove('active'));
      chatList.insertBefore(item, chatList.firstChild);
  }
}


async function createNewChat() {
  if (isBusy) return;

  if (dialogCode) {
    try {
      await apiDeleteSession(dialogCode);
    } catch (e) {
      console.warn('Failed to delete session on backend:', e);
    }
    dialogCode = null;
  }

  chatArea.innerHTML = '';
  currentSessionNamed = false;
  
  if (chatList) { // <-- Добавлена проверка
    chatList.querySelectorAll('.chat-item').forEach(i => i.classList.remove('active'));
  }
  
  inputField.focus();
}

// ── Actions (copy / feedback) ─────────────────────────────────────────────────
function copyMsg(btn) {
  const body = btn.closest('.bot-msg').querySelector('.bot-body');
  navigator.clipboard?.writeText(body.innerText);
  showToast('Скопировано');
  btn.classList.add('active');
  setTimeout(() => btn.classList.remove('active'), 1800);
}

function rateMsg(btn, dir) {
  const rating = dir === 'up' ? 'helpful' : 'not_helpful';
  const actions = btn.closest('.bot-actions');
  actions.querySelectorAll('.action-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');

  const botMsg = btn.closest('.bot-msg');
  if (botMsg.dataset.feedbackSubmitted === '1') {
    showToast('Отзыв уже отправлен');
    return;
  }

  let form = botMsg.querySelector('.feedback-form');
  if (!form) {
    form = document.createElement('div');
    form.className = 'feedback-form';
    form.innerHTML = `
      <textarea class="feedback-input" rows="2" maxlength="4000"
                placeholder="Комментарий (необязательно)"></textarea>
      <div class="feedback-actions">
        <button class="feedback-cancel" type="button">Отмена</button>
        <button class="feedback-submit" type="button">Отправить</button>
      </div>`;
    botMsg.appendChild(form);
    form.querySelector('.feedback-cancel').addEventListener('click', () => closeFeedbackForm(botMsg));
    form.querySelector('.feedback-submit').addEventListener('click', () => submitFeedback(botMsg));
  }
  form.dataset.rating = rating;
  form.querySelector('.feedback-input').focus();
}

function closeFeedbackForm(botMsg) {
  const form = botMsg.querySelector('.feedback-form');
  if (form) form.remove();
  botMsg.querySelectorAll('.bot-actions .action-btn.active').forEach(b => b.classList.remove('active'));
}

async function submitFeedback(botMsg) {
  const form = botMsg.querySelector('.feedback-form');
  if (!form) return;
  const rating = form.dataset.rating;
  const comment = form.querySelector('.feedback-input').value.trim() || null;

  const submitBtn = form.querySelector('.feedback-submit');
  submitBtn.disabled = true;
  submitBtn.textContent = 'Отправка…';

  const payload = {
    session_id: botMsg.dataset.sessionId || dialogCode,
    user_message_id: botMsg.dataset.userMessageId ? Number(botMsg.dataset.userMessageId) : null,
    bot_message_id: botMsg.dataset.botMessageId ? Number(botMsg.dataset.botMessageId) : null,
    question: botMsg.dataset.question || '',
    answer: botMsg.dataset.answer || '',
    rating,
    comment,
  };

  try {
    const res = await apiSendFeedback(payload);
    if (!res || !res.ok) throw new Error('bad response');
    botMsg.dataset.feedbackSubmitted = '1';
    form.remove();
    showToast(rating === 'helpful' ? 'Спасибо за оценку!' : 'Спасибо, учтём замечание');
  } catch (e) {
    submitBtn.disabled = false;
    submitBtn.textContent = 'Отправить';
    showToast('Ошибка отправки оценки');
    console.error(e);
  }
}

// ── Utils ─────────────────────────────────────────────────────────────────────
function scrollDown() {
  requestAnimationFrame(() => { chatArea.scrollTop = chatArea.scrollHeight; });
}
function esc(s) {
  return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}
function showToast(msg) {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.classList.add('show');
  setTimeout(() => t.classList.remove('show'), 3000);
}
