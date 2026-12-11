FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY pyproject.toml alembic.ini ./
COPY alembic ./alembic
COPY spiders ./spiders
COPY pipeline ./pipeline
COPY nlp ./nlp
COPY alerts ./alerts
COPY scheduler ./scheduler

RUN pip install --no-cache-dir .

CMD ["python", "-m", "scheduler.jobs"]
