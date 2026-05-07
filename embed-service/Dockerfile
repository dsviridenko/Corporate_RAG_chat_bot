FROM ollama/ollama:0.23.0

# ── Аргументы сборки ─────────────────────────────────────────────────────────
ARG MODEL_NAME=frida

# Прямая ссылка на GGUF-файл модели на HuggingFace.
# ВАЖНО: URL должен вести на прямое скачивание (содержать /resolve/main/).
# Замените этот URL на реальный репозиторий, откуда вы берете FRIDA.
ARG MODEL_URL="https://huggingface.co/evilfreelancer/FRIDA-GGUF/resolve/main/FRIDA-q8_0.gguf"

# 1. Устанавливаем curl и корневые сертификаты (для работы HTTPS)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# 2. Скачивание, запекание и очистка (Всё в одном слое для экономии места!)
RUN echo ">>> Скачивание модели ${MODEL_NAME} с HuggingFace..." \
 && curl -L -o /tmp/model.gguf "${MODEL_URL}" \
 && echo "FROM /tmp/model.gguf" > /tmp/Modelfile \
 && echo ">>> Запуск временного сервера Ollama..." \
 && nohup bash -c "ollama serve &" \
 && echo ">>> Ожидание готовности сервера..." \
 && until curl -sf http://localhost:11434/api/tags > /dev/null; do sleep 1; done \
 && echo ">>> Запекание модели ${MODEL_NAME} во внутреннюю БД Ollama..." \
 && ollama create ${MODEL_NAME} -f /tmp/Modelfile \
 && echo ">>> Очистка временных файлов (экономим гигабайты)..." \
 && rm -f /tmp/model.gguf /tmp/Modelfile \
 && pkill ollama \
 && echo ">>> Готово."

# Порт по умолчанию для Ollama
EXPOSE 11434

# Стандартный запуск
ENTRYPOINT ["/bin/ollama"]
CMD ["serve"]