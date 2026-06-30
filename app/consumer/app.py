import asyncio
import logging

from faststream import FastStream
from faststream.exceptions import RejectMessage
from faststream.rabbit import RabbitMessage

from app.config import settings
from app.consumer.processor import process_payment
from app.consumer.webhook import WebhookDeliveryError
from app.db import session_factory
from app.events import PaymentCreatedEvent
from app.messaging import QUEUE_NEW, broker, declare_topology, new_queue

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("consumer")

app = FastStream(broker)


@app.after_startup
async def on_startup() -> None:
    await declare_topology()


@broker.subscriber(new_queue)
async def consume_payment(event: PaymentCreatedEvent, message: RabbitMessage) -> None:
    attempt = int(message.headers.get("x-attempt", 0)) + 1
    try:
        await process_payment(session_factory, event.payment_id)
    except WebhookDeliveryError as exc:
        if attempt >= settings.max_attempts:
            logger.error(
                "payment %s: webhook failed after %d attempts, routing to DLQ",
                event.payment_id,
                attempt,
            )
            raise RejectMessage() from exc

        delay = settings.retry_base_delay * 2 ** (attempt - 1)
        logger.warning(
            "payment %s: webhook attempt %d failed (%s), retry in %.1fs",
            event.payment_id,
            attempt,
            exc,
            delay,
        )
        await asyncio.sleep(delay)
        await broker.publish(
            event.model_dump(mode="json"),
            queue=QUEUE_NEW,
            headers={"x-attempt": attempt},
        )
