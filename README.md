# FitFlow — AI Fitness Coach Telegram Bot

A full-stack Telegram bot that generates personalized workout plans using Claude AI, tracks training sessions, and manages subscriptions via Telegram Stars.

## Features

- **AI workout planner** — personalized 4–8 week plans based on goals, level, and equipment
- **Live workout mode** — guided sessions with rest timers and set logging
- **Progress tracking** — stats, personal records, workout history
- **AI coach** — ask training questions with context-aware responses
- **Subscriptions** — Free / PRO / TEAM tiers via Telegram Stars (XTR)
- **Admin panel** — FastAPI-based web dashboard
- **Exercise library** — 500+ exercises with muscle group filters

## Tech stack

| Layer | Technology |
|-------|-----------|
| Bot | Python 3.12, aiogram 3 |
| API | FastAPI |
| Database | PostgreSQL 16 (Supabase), SQLAlchemy 2, Alembic |
| Cache / Queue | Redis 7, Celery |
| AI | Claude API (Anthropic) |
| Payments | Telegram Stars |
| Infra | Docker Compose, Nginx, GitHub Actions |

## Project structure

```
bot/          Telegram handlers, FSM, routers
core/         Business logic
db/           SQLAlchemy models, Alembic migrations
services/     AI, payments, notifications
workers/      Celery background tasks
webapp/       Admin dashboard
admin/        Admin utilities
docker/       Docker configs
```

## Getting started

```bash
cp .env.example .env
# Fill in your values (never commit .env)

docker compose -f docker-compose.dev.yml up -d
```

## Environment variables

See `.env.example` for the full list. Required:

- `BOT_TOKEN` — Telegram bot token
- `DATABASE_URL` — PostgreSQL connection string
- `REDIS_URL` — Redis connection string
- `ANTHROPIC_API_KEY` — Claude API key

## Security

This repository contains **source code only**. No API keys, database credentials, or client data are included. All secrets are managed via environment variables.

## License

Private / portfolio project.
