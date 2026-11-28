FROM python:3.12-alpine
WORKDIR /app
RUN pip install --no-cache-dir "anthropic>=1.0,<2"
COPY server.py index.html ./
ENV PYTHONUNBUFFERED=1
CMD ["python3", "/app/server.py"]
