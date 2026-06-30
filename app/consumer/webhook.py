import httpx

from app.config import settings
from app.models import Payment


class WebhookDeliveryError(Exception):
    """Сигнализирует о неудачной доставке webhook (повод для повторной попытки)."""


def build_payload(payment: Payment) -> dict:
    return {
        "event": "payment.processed",
        "payment_id": str(payment.id),
        "status": payment.status.value,
        "amount": str(payment.amount),
        "currency": payment.currency.value,
        "processed_at": payment.processed_at.isoformat()
        if payment.processed_at
        else None,
    }


async def send_webhook(payment: Payment) -> None:
    payload = build_payload(payment)
    try:
        async with httpx.AsyncClient(timeout=settings.webhook_timeout) as client:
            response = await client.post(payment.webhook_url, json=payload)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise WebhookDeliveryError(str(exc)) from exc
