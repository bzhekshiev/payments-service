import uuid

from pydantic import BaseModel

PAYMENT_CREATED = "payment.created"


class PaymentCreatedEvent(BaseModel):
    """Тело сообщения в очереди payments.new."""

    event_type: str = PAYMENT_CREATED
    payment_id: uuid.UUID
    idempotency_key: str
