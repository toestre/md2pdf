FROM python:3.13-alpine AS base

# Pandoc und Abhängigkeiten installieren
RUN apk add --no-cache pandoc curl

# Typst installieren
ARG TYPST_VERSION=0.13.1
RUN curl -fsSL "https://github.com/typst/typst/releases/download/v${TYPST_VERSION}/typst-x86_64-unknown-linux-musl.tar.xz" \
    | tar -xJ --strip-components=1 -C /usr/local/bin/ "typst-x86_64-unknown-linux-musl/typst" \
    && chmod +x /usr/local/bin/typst \
    && apk del curl

# Minimale Python-API installieren
RUN pip install --no-cache-dir flask gunicorn

# Font- und Template-Verzeichnisse
ENV TYPST_FONT_PATHS=/fonts
ENV PYTHONUNBUFFERED=1
RUN mkdir -p /fonts /templates /app

COPY templates/ /templates/
COPY fonts/ /fonts/
COPY app.py /app/app.py

WORKDIR /app
EXPOSE 3000

CMD ["gunicorn", "--bind", "0.0.0.0:3000", "--workers", "2", "--timeout", "30", "--access-logfile", "-", "app:app"]
