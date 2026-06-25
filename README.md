# FitFlow — AI Fitness Coach (Telegram)

A **full-stack AI fitness coach** delivered as a Telegram bot — personalized workout plans, live guided sessions, progress tracking, and subscription tiers via Telegram Stars. Includes a FastAPI admin dashboard, PostgreSQL persistence, Redis queues, and Claude-powered coaching.

## Highlights

- **AI workout planner** — 4–8 week programs from goals, level, equipment, and schedule  
- **Live workout mode** — rest timers, set logging, exercise substitutions  
- **500+ exercise library** — muscle groups, equipment filters, animated references  
- **AI coach chat** — context-aware answers using recent workouts and user profile  
- **Progress analytics** — history, PRs, volume trends, streaks  
- **Subscriptions** — Free / PRO / TEAM via Telegram Stars (XTR)  
- **Admin webapp** — FastAPI dashboard for users, exercises, broadcasts  
- **Background jobs** — Celery workers for reminders, plan generation, analytics  

## Architecture

```
Telegram ──► aiogram bot (FSM, routers)
                  │
                  ▼
            FastAPI (webhooks + admin API)
                  │
      ┌───────────┼───────────┐
      ▼           ▼           ▼
 PostgreSQL    Redis      Celery workers
 (Supabase)   cache/queue   AI · notify
      │
      ▼
 Claude API (Anthropic) — plans & chat
```

## Tech stack

| Layer | Technology |
|-------|------------|
| Bot | Python 3.12, aiogram 3 |
| API | FastAPI, Uvicorn |
| ORM | SQLAlchemy 2, Alembic migrations |
| Database | PostgreSQL 16 (Supabase-compatible URLs) |
| Cache / queue | Redis 7, Celery |
| AI | Anthropic Claude API |
| Payments | Telegram Stars (XTR) |
| Infra | Docker Compose, Nginx, GitHub Actions |

## Project structure

```
bot/           Telegram handlers, FSM states, inline keyboards
core/          Domain logic, plan builders, subscription rules
db/            SQLAlchemy models, Alembic versions
services/      AI client, payments, notifications
workers/       Celery tasks (plans, reminders, stats)
webapp/        Admin UI routes & templates
admin/         CLI utilities
docker/        Compose files, Nginx config
tests/         Unit & integration tests
```

## Getting started

### Quick start (Docker)

```bash
cp .env.example .env
# Edit .env — BOT_TOKEN, DATABASE_URL, REDIS_URL, ANTHROPIC_API_KEY

docker compose -f docker-compose.dev.yml up -d
```

The bot runs in webhook or polling mode depending on your `WEBHOOK_HOST` configuration.

### Local development (without Docker)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn webapp.main:app --reload
# Separate terminal: celery -A workers.app worker -l info
# Separate terminal: python -m bot.main
```

## Environment variables

| Variable | Required | Description |
|----------|----------|-------------|
| `BOT_TOKEN` | Yes | Telegram bot token |
| `DATABASE_URL` | Yes | Async Postgres (SQLAlchemy) |
| `DATABASE_URL_SYNC` | Yes | Sync URL for Alembic |
| `REDIS_URL` | Yes | Cache and session storage |
| `CELERY_BROKER_URL` | Yes | Celery broker |
| `ANTHROPIC_API_KEY` | Yes | Claude API |
| `WEBHOOK_HOST` | Prod | Public HTTPS URL for webhook mode |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | Admin | Dashboard login |

See `.env.example` for pooler URLs when using Supabase.

## Bot commands (overview)

| Command | Action |
|---------|--------|
| `/start` | Onboarding, goal selection |
| `/plan` | View or regenerate training plan |
| `/workout` | Start live session |
| `/stats` | Progress summary |
| `/coach` | Ask the AI trainer |
| `/subscribe` | Manage Stars subscription |

## Admin dashboard

FastAPI serves a lightweight admin UI for:

- User search and subscription status  
- Exercise CRUD and moderation  
- Broadcast messages to segments  
- Viewing Celery task health  

Access at `/admin` with credentials from env.

## Database migrations

```bash
alembic revision --autogenerate -m "describe change"
alembic upgrade head
```

Migrations live in `db/versions/`.

## Deployment

- Use `docker-compose.yml` for production with Nginx TLS termination  
- Set `WEBHOOK_PATH` and register webhook with Telegram  
- Run Celery worker + beat as separate containers  
- Configure Supabase connection pooler URLs for serverless-friendly Postgres  

## Security

- Repository contains **source code only** — no tokens or DB passwords  
- `.env` is gitignored; use secrets manager in production  
- Validate Telegram webhook signatures and admin auth on all write endpoints  

## License

Portfolio / pet project.
