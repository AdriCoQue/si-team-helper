# Etapa 1: compila el frontend React (JSX -> pulso/static)
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
# build.mjs escribe en ../pulso/static, es decir /pulso/static
RUN mkdir -p /pulso && node build.mjs

# Etapa 2: servidor Python (biblioteca estándar) + frontend ya compilado
FROM python:3.13-slim
WORKDIR /app
COPY pulso ./pulso
COPY --from=web /pulso/static ./pulso/static

# La base SQLite vive en un volumen para que los datos sobrevivan a los reinicios.
ENV PULSO_DB=/data/pulso.db PORT=8000 HOST=0.0.0.0 PYTHONUNBUFFERED=1
RUN useradd --system --uid 10001 pulso && mkdir /data && chown pulso /data
USER pulso
VOLUME /data
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s \
  CMD python -c "import urllib.request,os; urllib.request.urlopen('http://127.0.0.1:%s/api/health' % os.environ['PORT'])"

CMD ["python", "-m", "pulso"]
