FROM python:3.13-alpine3.22
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 TZ=Asia/Shanghai
WORKDIR /app
RUN apk add --no-cache postgresql16-client tzdata && adduser -D -u 10001 folio && mkdir data backups && chown folio:folio data backups
COPY requirements.txt .
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt
COPY *.py alembic.ini ./
COPY migrations migrations
COPY templates templates
COPY static static
COPY deploy deploy
USER folio
CMD ["python","blog.py","web","--host","0.0.0.0","--port","8080"]
