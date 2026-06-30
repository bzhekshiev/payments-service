import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import settings
from app.messaging import QUEUE_NEW, broker
from app.models import OutboxMessage

logger = logging.getLogger("outbox.relay")


async def _publish_batch(session_factory: async_sessionmaker) -> int:
    async with session_factory() as session:
        result = await session.execute(
            select(OutboxMessage)
            .where(OutboxMessage.published_at.is_(None))
            .order_by(OutboxMessage.created_at)
            .limit(settings.outbox_batch_size)
            .with_for_update(skip_locked=True)
        )
        messages = result.scalars().all()
        if not messages:
            return 0

        for message in messages:
            await broker.publish(message.payload, queue=QUEUE_NEW)
            message.published_at = datetime.now(timezone.utc)

        await session.commit()
        return len(messages)


async def run_relay(
    session_factory: async_sessionmaker, stop_event: asyncio.Event
) -> None:
    """Фоновый цикл: периодически вычитывает outbox и публикует события."""
    logger.info("outbox relay started")
    while not stop_event.is_set():
        try:
            sent = await _publish_batch(session_factory)
        except Exception:  # noqa: BLE001 — цикл не должен падать из-за одной ошибки
            logger.exception("outbox relay iteration failed")
            sent = 0
        if sent < settings.outbox_batch_size:
            try:
                await asyncio.wait_for(
                    stop_event.wait(), timeout=settings.outbox_poll_interval
                )
            except asyncio.TimeoutError:
                pass
    logger.info("outbox relay stopped")
