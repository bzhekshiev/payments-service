from faststream.rabbit import (
    ExchangeType,
    RabbitBroker,
    RabbitExchange,
    RabbitQueue,
)

from app.config import settings

QUEUE_NEW = "payments.new"
QUEUE_DLQ = "payments.dlq"
EXCHANGE_DLX = "payments.dlx"

broker = RabbitBroker(settings.rabbitmq_url)

dlx_exchange = RabbitExchange(EXCHANGE_DLX, type=ExchangeType.FANOUT, durable=True)

# основная очередь
new_queue = RabbitQueue(
    QUEUE_NEW,
    durable=True,
    arguments={"x-dead-letter-exchange": EXCHANGE_DLX},
)

dlq_queue = RabbitQueue(QUEUE_DLQ, durable=True)


async def declare_topology() -> None:
    """Идемпотентно объявляет очереди и обменники (вызывается на старте сервисов)."""
    dlx = await broker.declare_exchange(dlx_exchange)
    await broker.declare_queue(new_queue)
    dlq = await broker.declare_queue(dlq_queue)
    await dlq.bind(dlx)
