import asyncio
import logging
import random
import uuid
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import settings
from app.consumer.webhook import WebhookDeliveryError, send_webhook
from app.enums import PaymentStatus
from app.models import Payment

logger = logging.getLogger("consumer.processor")


async def _emulate_processing() -> PaymentStatus:
    """Эмуляция внешнего шлюза: задержка 2-5 сек и 90% успеха."""
    delay = random.uniform(
        settings.processing_min_seconds, settings.processing_max_seconds
    )
    await asyncio.sleep(delay)
    if random.random() < settings.failure_rate:
        return PaymentStatus.FAILED
    return PaymentStatus.SUCCEEDED


async def process_payment(
    session_factory: async_sessionmaker, payment_id: uuid.UUID
) -> None:
    """Обрабатывает платёж и отправляет webhook.
    """
    async with session_factory() as session:
        payment = await session.get(Payment, payment_id)
        if payment is None:
            logger.warning("payment %s not found, skipping", payment_id)
            return

        if payment.status == PaymentStatus.PENDING:
            status = await _emulate_processing()
            payment.status = status
            payment.processed_at = datetime.now(timezone.utc)
            await session.commit()
            await session.refresh(payment)

        if payment.webhook_delivered_at is not None:
            return

        await send_webhook(payment)
        payment.webhook_delivered_at = datetime.now(timezone.utc)
        await session.commit()
