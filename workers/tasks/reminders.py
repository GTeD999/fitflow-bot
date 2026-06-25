from workers.celery_app import celery
import logging

logger = logging.getLogger(__name__)


@celery.task(name="workers.tasks.reminders.send_daily_reminders")
def send_daily_reminders():
    # TODO: Phase 6 — найти пользователей у которых сегодня тренировка, отправить напоминание
    logger.info("send_daily_reminders triggered")


@celery.task(name="workers.tasks.reminders.send_rest_timer")
def send_rest_timer(chat_id: int, seconds: int, next_exercise: str):
    import time
    time.sleep(seconds)
    # TODO: Phase 4 — отправить сообщение через bot.send_message
    logger.info(f"Rest timer done for {chat_id}, next: {next_exercise}")
