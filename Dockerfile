FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY src /app/src
COPY server.py /app/server.py
COPY skills /app/skills
COPY agents /app/agents
COPY rules /app/rules

ENV PYTHONPATH=/app
ENV PYTHONUNBUFFERED=1
ENV HOME=/tmp

EXPOSE 8321

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8321/health', timeout=3)" || exit 1

CMD ["python", "-m", "src.server", "--http", "--host=0.0.0.0"]
