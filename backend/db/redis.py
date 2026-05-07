import json
import logging
import redis.asyncio as redis

logger = logging.getLogger(__name__)

class RedisDB:
    def __init__(self, url: str):
        self.client = redis.from_url(url, decode_responses=True)
        self.ttl = 86400  # 24 часа

    def _key(self, session_id: str) -> str:
        return f"chat:session:{session_id}:messages"
    
    async def open(self):
        try:
            await self.client.ping()
            logger.info("Redis connected")
        except Exception:
            logger.exception("Redis connection failed")
            raise

    async def get_messages(self, session_id: str, limit: int):
        try:
            if limit <= 0:
                return[]
            
            key = self._key(session_id)
            # Транзакционный пайплайн для проверки наличия и получения данных
            pipe = self.client.pipeline(transaction=True)
            pipe.exists(key)
            pipe.lrange(key, -limit, -1)
            results = await pipe.execute()
            
            key_exists = results[0]
            data = results[1]

            # Если ключа нет -> Cache Miss. Идем в Postgres.
            # Если ключ есть, но пуст -> Cache Hit. Чат действительно пустой.
            if not key_exists:
                return None
                
            return[json.loads(x) for x in data]
        except Exception:
            logger.exception("Redis get_messages error for session: %s", session_id)
            # В случае любой ошибки кэша притворяемся, что это Cache Miss
            return None

    async def append_message(self, session_id: str, msg: dict, limit: int):
        key = self._key(session_id)
        try:
            pipe = self.client.pipeline(transaction=True)
            pipe.rpush(key, json.dumps(msg))
            pipe.ltrim(key, -limit, -1)  # храним только N элементов
            pipe.expire(key, self.ttl)   # Продлеваем TTL
            await pipe.execute()
        except Exception:
            logger.exception("Redis append_message error for session: %s", session_id)
            # Если записать не смогли, удаляем кэш. Следующий read достанет всё из БД.
            try:
                await self.client.delete(key)
            except Exception:
                pass

    async def set_messages(self, session_id: str, messages: list[dict], limit: int):
        key = self._key(session_id)
        try:
            pipe = self.client.pipeline(transaction=True)
            pipe.delete(key)
            
            if messages:
                # Если пришли данные, сохраняем только последние 'limit' штук
                pipe.rpush(key, *[json.dumps(m) for m in messages[-limit:]])
            else:
                # Сессия существует, но пустая. Создаем маркер пустого чата
                pipe.set(key, "[]")
                # LTRIM на '[]' сломается, так как это string, а не list. 
                # Поэтому в пустом чате мы просто удаляем ключ: первый запрос 
                # пойдет в PG, это дешево для пустого списка.
                pipe.delete(key)
                
            pipe.expire(key, self.ttl)
            await pipe.execute()
        except Exception:
            logger.exception("Redis set_messages error for session: %s", session_id)

    async def delete_session(self, session_id: str) -> None:
        """Удаляет все ключи кэша, относящиеся к сессии."""
        try:
            await self.client.delete(self._key(session_id))
        except Exception:
            logger.exception("Redis delete_session error for session: %s", session_id)

    async def close(self):
        await self.client.aclose()