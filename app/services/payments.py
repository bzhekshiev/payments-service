import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.events import PAYMENT_CREATED, PaymentCreatedEvent
from app.models import OutboxMessage, Payment
from app.schemas import PaymentCreate


async def get_payment(session: AsyncSession, payment_id: uuid.UUID) -> Payment | None:
    return await session.get(Payment, payment_id)


async def get_by_idempotency_key(
    session: AsyncSession, idempotency_key: str
) -> Payment | None:
    result = await session.execute(
        select(Payment).where(Payment.idempotency_key == idempotency_key)
    )
    return result.scalar_one_or_none()


async def create_payment(
    session: AsyncSession, data: PaymentCreate, idempotency_key: str
) -> Payment:
    """Создаёт платёж и событие outbox в одной транзакции."""
    payment = Payment(
        amount=data.amount,
        currency=data.currency,
        description=data.description,
        meta=data.metadata,
        idempotency_key=idempotency_key,
        webhook_url=data.webhook_url,
    )
    session.add(payment)
    await session.flush()

    event = PaymentCreatedEvent(
        payment_id=payment.id, idempotency_key=idempotency_key
    )
    session.add(
        OutboxMessage(
            event_type=PAYMENT_CREATED,
            payload=event.model_dump(mode="json"),
        )
    )
    await session.commit()
    await session.refresh(payment)
    return payment
