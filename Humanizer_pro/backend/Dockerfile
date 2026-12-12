# Backend image with LibreOffice for reliable Word -> PDF export.
# Render's native Python runtime ignores apt.txt, so use this image (Render: Runtime = Docker,
# Root Directory = backend) if PDF downloads fail with "LibreOffice (soffice) is not installed".
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

RUN apt-get update \
    && apt-get install -y --no-install-recommends libreoffice-writer-nogui fonts-liberation fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
# Bundled metric-compatible fonts (Tinos = Times New Roman, Arimo = Arial) keep PDF layout close to Word.
RUN mkdir -p /usr/share/fonts/truetype/humanizer && cp fonts/*.ttf /usr/share/fonts/truetype/humanizer/ && fc-cache -f

EXPOSE 8000
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT}"]
