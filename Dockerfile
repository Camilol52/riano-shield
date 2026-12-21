# Hugging Face Spaces (Docker SDK, free CPU). The shield API listens on 7860.
FROM python:3.12-slim
RUN useradd -m -u 1000 app
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Prompt-injection classifier (protectai, Apache 2.0), baked into the image so cold starts don't download it
RUN python -c "from huggingface_hub import hf_hub_download as d; [d('protectai/deberta-v3-base-prompt-injection-v2', f, local_dir='/app/models/pi-deberta') for f in ('onnx/model.onnx','onnx/tokenizer.json','onnx/config.json')]"
COPY backend/ /app/backend/
ENV CLASSIFIER_DIR=/app/models/pi-deberta/onnx DB_PATH=/tmp/shield.db PYTHONUNBUFFERED=1
USER app
EXPOSE 7860
CMD ["uvicorn", "--app-dir", "/app/backend", "shield.api:app", "--host", "0.0.0.0", "--port", "7860"]
