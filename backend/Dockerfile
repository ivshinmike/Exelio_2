FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# deps first (better layer caching)
COPY requirements.txt /app/requirements.txt
RUN python -m pip install --no-cache-dir -U pip && \
    python -m pip install --no-cache-dir -r /app/requirements.txt

# project code will be bind-mounted in docker-compose for live reload

EXPOSE 8000

CMD ["watchmedo", "auto-restart", "--directory=.", "--pattern=*.py", "--recursive", "--", "python", "-m", "uvicorn", "backend.crm_api:app", "--host=0.0.0.0", "--port=8000"]

