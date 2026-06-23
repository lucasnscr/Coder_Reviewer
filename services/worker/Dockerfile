FROM python:3.11-slim

WORKDIR /app

COPY . .

RUN pip install --no-cache-dir .

ENV PYTHONPATH=/app/apps/api:/app/packages/core/src:/app/packages/integrations/src:/app/packages/reviewer/src:/app/services/worker

CMD ["python", "-m", "app.main"]
