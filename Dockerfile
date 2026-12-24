FROM python:3.14-slim
WORKDIR /app
RUN groupadd --gid 10001 directbot && useradd --uid 10001 --gid 10001 --no-create-home directbot \
    && install -d -m 700 -o directbot -g directbot /data
COPY bot.py panel.html ./
ENV DIRECTBOT_DATA=/data WEBHOOK_HOST=0.0.0.0 ADMIN_HOST=0.0.0.0 ADMIN_PORT=8791
USER 10001:10001
EXPOSE 8789
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8789/healthz', timeout=3).close()"]
CMD ["python", "-B", "-u", "bot.py"]
