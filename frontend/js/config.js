// Конфигурация приложения
const CONFIG = {
  // Базовый URL API (проксируется через Nginx в Docker)
  API_BASE: '/api',

  // Заголовки пользователя (имитация SSO ЕП ИД для тестирования)
  HEADERS: {
    'Content-Type': 'application/json',
    'X-User-Id': 'dev-user-001',
    'X-User-Name': 'Dev User'
  }
};