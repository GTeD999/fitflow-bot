from celery import Celery
from celery.schedules import crontab
from core.config import settings

celery = Celery(
    "fitflow",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)

celery.conf.timezone = "Europe/Moscow"
celery.conf.enable_utc = True

celery.conf.beat_schedule = {
    "daily-reminders": {
        "task": "workers.tasks.reminders.send_daily_reminders",
        "schedule": crontab(hour=9, minute=0),
    },
    "deactivate-expired-subscriptions": {
        "task": "workers.tasks.subscriptions.deactivate_expired",
        "schedule": crontab(hour=0, minute=5),
    },
    "subscription-renewal-reminders": {
        "task": "workers.tasks.subscriptions.send_renewal_reminders",
        "schedule": crontab(hour=10, minute=0),
    },
}

celery.autodiscover_tasks(["workers.tasks"])
