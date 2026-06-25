# FitFlow — как всё устроено и как деплоить

## Сервер

Данные в `server.md`:
- IP: `138.124.126.24`
- OS: Ubuntu 24.04, 4 vCPU / 6 GB RAM / 60 GB NVMe
- Пользователь: `root`
- Путь на сервере: `/opt/fitflow`

Подключение: `ssh root@138.124.126.24`

---

## Архитектура

```
Telegram Bot API
      │
      │ webhook POST /webhook/
      ▼
   Nginx (80/443)
      │
      ├── /webhook/   → bot:8080       (Telegram bot, aiogram)
      ├── /admin      → admin:8000     (FastAPI admin dashboard)
      ├── /webapp/api → admin:8000     (REST API для Telegram Mini App)
      └── /webapp     → admin:8000     (React SPA, static files)

База данных: Supabase (PostgreSQL, внешний)
Redis: локальный Docker-контейнер
```

### Контейнеры Docker (docker-compose.prod.yml)

| Контейнер      | Образ                  | Что делает                              |
|----------------|------------------------|-----------------------------------------|
| `bot`          | docker/bot.Dockerfile  | Telegram-бот (aiogram 3, webhook)       |
| `admin`        | docker/admin.Dockerfile| FastAPI: /admin + /webapp/api + /webapp |
| `celery_worker`| docker/bot.Dockerfile  | Фоновые задачи (напоминания, бэкапы)    |
| `celery_beat`  | docker/bot.Dockerfile  | Планировщик Celery                      |
| `redis`        | redis:7-alpine         | Очереди Celery, кеш                     |
| `nginx`        | nginx:alpine           | Reverse proxy, SSL                      |

---

## Деплой

### Автоматический (GitHub Actions)

При каждом пуше в ветку `main` срабатывает `.github/workflows/deploy.yml`:

```
git push origin main  →  GitHub Actions  →  SSH на сервер  →  git pull + docker build + up
```

**Что именно происходит на сервере:**
```bash
cd /opt/fitflow
git pull origin main
docker compose -f docker-compose.prod.yml build --no-cache
docker compose -f docker-compose.prod.yml up -d
docker compose -f docker-compose.prod.yml exec -T bot alembic upgrade head
```

Секреты в GitHub (`Settings → Secrets → Actions`):
- `SERVER_HOST` — IP сервера
- `SERVER_USER` — `root`
- `SERVER_PASSWORD` — пароль из server.md

### Ручной деплой

Если нужно обновить без git push (например, поменял файл напрямую):

```bash
ssh root@138.124.126.24
cd /opt/fitflow
git pull origin main                                          # получить изменения
docker compose -f docker-compose.prod.yml build --no-cache   # пересобрать образы
docker compose -f docker-compose.prod.yml up -d              # перезапустить
docker compose -f docker-compose.prod.yml exec -T bot alembic upgrade head  # миграции БД
```

### Если менял только webapp/static/index.html

Фронтенд — это один статический файл. Можно деплоить быстро без пересборки:

```bash
ssh root@138.124.126.24
cd /opt/fitflow
git pull origin main
# Достаточно перезапустить только admin (он отдаёт статику)
docker compose -f docker-compose.prod.yml restart admin
```

---

## База данных

**Supabase** (внешний облачный PostgreSQL).

Три URL в `.env`:
| Переменная           | Для чего                          |
|----------------------|-----------------------------------|
| `DATABASE_URL`       | asyncpg — основное приложение     |
| `DATABASE_URL_SYNC`  | psycopg2 — Alembic миграции       |
| `DATABASE_URL_POOLER`| asyncpg через session pooler      |

Миграции запускаются автоматически при деплое (`alembic upgrade head`).

Создать миграцию вручную:
```bash
docker compose -f docker-compose.prod.yml exec bot alembic revision --autogenerate -m "описание"
```

---

## Nginx и SSL

Конфиг: `docker/nginx/fitflow.conf`

- HTTP (80) → редирект на HTTPS
- HTTPS (443) → SSL через Let's Encrypt (`/etc/letsencrypt/`)

**Важно:** в `fitflow.conf` нужно заменить `YOURDOMAIN.COM` на реальный домен.
Сейчас nginx проксирует `/admin` и `/webhook/`. Маршруты `/webapp` и `/webapp/api`
тоже нужны — добавь в fitflow.conf:

```nginx
location /webapp {
    proxy_pass         http://admin:8000;
    proxy_set_header   Host $host;
    proxy_set_header   X-Real-IP $remote_addr;
    proxy_set_header   X-Forwarded-Proto $scheme;
}
```

---

## Переменные окружения (.env)

Шаблон в `.env.example`. На сервере лежит реальный `.env` в `/opt/fitflow/.env`.

Ключевые переменные:
```
BOT_TOKEN=          # @BotFather
WEBHOOK_HOST=       # https://yourdomain.com
DATABASE_URL=       # Supabase asyncpg URL
DATABASE_URL_SYNC=  # Supabase psycopg2 URL
REDIS_URL=          # redis://redis:6379/0
ANTHROPIC_API_KEY=  # Claude API (планы тренировок, питание)
OPENAI_API_KEY=     # OpenAI (только Whisper — голосовые сообщения)
ADMIN_USERNAME=     # логин для /admin
ADMIN_PASSWORD=     # пароль для /admin
```

---

## Логи

```bash
# Все контейнеры
docker compose -f docker-compose.prod.yml logs -f

# Конкретный сервис
docker compose -f docker-compose.prod.yml logs -f bot
docker compose -f docker-compose.prod.yml logs -f admin
docker compose -f docker-compose.prod.yml logs -f nginx
```

---

## Локальная разработка

Используется `docker-compose.dev.yml`. БД — та же Supabase, Redis — локальный.

```bash
cp .env.example .env    # заполнить переменные
docker compose -f docker-compose.dev.yml up
# admin доступен на http://localhost:8000
```

---

## Стек

- **Python 3.12**, aiogram 3.13, FastAPI 0.115, uvicorn
- **SQLAlchemy 2** async + Alembic
- **PostgreSQL** (Supabase) / **Redis 7** / **Celery 5**
- **Claude API** (Anthropic, claude-haiku-4-5) — AI планы
- **OpenAI** (Whisper) — голосовые сообщения
- **Telegram Mini App** — React 18 (Babel CDN, без build step), один файл `webapp/static/index.html`
