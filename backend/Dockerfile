# Docker, because Render's native Python runtime does not include Tesseract.
FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OMP_THREAD_LIMIT=1 MALLOC_ARENA_MAX=2
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*
# More OCR languages: add packages such as tesseract-ocr-fra above, then set OCR_LANGUAGES=eng+fra.

WORKDIR /app
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
COPY . .
RUN useradd --create-home folio
USER folio

CMD ["./start.sh"]
