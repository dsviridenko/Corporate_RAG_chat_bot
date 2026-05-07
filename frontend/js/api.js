/**
 * Слой взаимодействия с Backend API
 */

// 1. Отправка вопроса в чат (RAG)
async function apiAskChat(question, sessionId, clientMsgId, signal) {
  const response = await fetch(`${CONFIG.API_BASE}/chat/ask`, {
    method: 'POST',
    headers: CONFIG.HEADERS,
    signal: signal,
    body: JSON.stringify({
      question: question,
      session_id: sessionId,
      client_msg_id: clientMsgId,
      n_results: 5
    })
  });

  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw new Error(err.detail || `Ошибка сервера: ${response.status}`);
  }

  return response.json();
}

// 2. Очистка сессии (Новый диалог)
async function apiDeleteSession(sessionId) {
  return fetch(`${CONFIG.API_BASE}/chat/session/${sessionId}`, {
    method: 'DELETE',
    headers: CONFIG.HEADERS
  });
}

// 3. Отправка обратной связи
async function apiSendFeedback(payload) {
  const response = await fetch(`${CONFIG.API_BASE}/feedback`, {
    method: 'POST',
    headers: CONFIG.HEADERS,
    body: JSON.stringify(payload)
  });
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw new Error(err.detail || `Ошибка сервера: ${response.status}`);
  }
  return response.json();
}
