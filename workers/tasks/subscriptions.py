from workers.celery_app import celery
import logging

logger = logging.getLogger(__name__)


@celery.task(name="workers.tasks.subscriptions.deactivate_expired")
def deactivate_expired():
    # TODO: Phase 5 — вызвать services.subscription.deactivate_expired
    logger.info("deactivate_expired triggered")


@celery.task(name="workers.tasks.subscriptions.send_renewal_reminders")
def send_renewal_reminders():
    # TODO: Phase 5 — найти подписки которые истекают через 3 дня, отправить напоминание
    logger.info("send_renewal_reminders triggered")
