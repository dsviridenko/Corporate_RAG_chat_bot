# rerank-service/Dockerfile
ARG PYTHON_TAG=3.11-slim
FROM python:${PYTHON_TAG}

ARG TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu
ARG MODEL_ID=DiTy/cross-encoder-russian-msmarco
ARG MODEL_PATH=/app/model

ENV MODEL_PATH=${MODEL_PATH}
ENV PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*

# 1) Устанавливаем torch (CPU-only)
RUN python -m pip install --upgrade pip \
 && python -m pip install --no-cache-dir --extra-index-url ${TORCH_INDEX_URL} torch

# 2) Копируем requirements в безопасное место и ставим остальные зависимости
#    (копируем в /tmp чтобы последующий COPY . /app/ не мог перезаписать источник установки)
COPY requirements.txt /tmp/requirements.txt
RUN python -m pip install --no-cache-dir -r /tmp/requirements.txt

# 3) Скачиваем и сохраняем модель
RUN python - <<EOF
from transformers import AutoTokenizer
from sentence_transformers import CrossEncoder
MODEL_ID = "DiTy/cross-encoder-russian-msmarco"
MODEL_PATH = "/app/model"

# 1) загрузить токенизатор с фиксом
tok = AutoTokenizer.from_pretrained(MODEL_ID, fix_mistral_regex=True)
tok.save_pretrained(MODEL_PATH)

# 2) загрузить CrossEncoder (скачет веса) и сохранить остаток модели в ту же папку
ce = CrossEncoder(MODEL_ID)
ce.save(MODEL_PATH)

print("Saved tokenizer (fixed) and CrossEncoder to", MODEL_PATH)
EOF

# 4) Копируем код приложения (после установки deps)
COPY . /app/

EXPOSE 8003
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8003"]
