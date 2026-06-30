# Асинхронный сервис процессинга платежей

Микросервис принимает запросы на оплату, публикует событие через **Outbox pattern**,
асинхронно обрабатывает платёж в отдельном consumer-процессе (эмуляция внешнего шлюза)
и уведомляет клиента через webhook с повторными попытками и Dead Letter Queue.

## Стек

- **FastAPI** + **Pydantic v2** — HTTP API
- **SQLAlchemy 2.0** (async) + **asyncpg** — доступ к БД
- **PostgreSQL** — хранение платежей и outbox
- **RabbitMQ** + **FastStream** — брокер сообщений
- **Alembic** — миграции
- **Docker** + **docker-compose** — окружение

## Архитектура

```
                 POST /payments
client ───────────────────────────►  API (FastAPI)
                                       │  одна транзакция:
                                       │   1) INSERT payments (pending)
                                       │   2) INSERT outbox
                                       ▼
                                   PostgreSQL
                                       ▲
                  Outbox relay (фоновая задача в API)
                  читает неотправленные события и публикует
                                       │
                                       ▼
                            RabbitMQ: payments.new
                                       │
                                       ▼
                                   Consumer
                       1) эмуляция обработки (2–5 c, 90/10)
                       2) UPDATE статуса в БД
                       3) отправка webhook
                       4) retry с экспон. задержкой
                       │ после 3 неудач
                       ▼
                  payments.dlx ──► payments.dlq
```

### Outbox pattern

При создании платежа в **одной транзакции** записываются строка в `payments`
и событие в `outbox`. Фоновый relay (`app/outbox/relay.py`, запускается в составе
API) периодически выбирает неопубликованные события
(`SELECT ... FOR UPDATE SKIP LOCKED`), публикует их в очередь `payments.new` и
проставляет `published_at`. Это гарантирует, что событие не потеряется, даже если
брокер был недоступен в момент создания платежа (at-least-once доставка).

### Идемпотентность

- **На уровне API**: заголовок `Idempotency-Key` обязателен. Повторный запрос с тем
  же ключом возвращает уже созданный платёж (200), а не создаёт новый. Уникальный
  индекс в БД защищает от гонки одновременных запросов.
- **На уровне consumer**: эмуляция выполняется только пока статус `pending`, а webhook
  повторно не отправляется при выставленном `webhook_delivered_at`. Поэтому повторная
  доставка одного и того же сообщения безопасна.

### Retry и Dead Letter Queue

Очередь `payments.new` объявлена с аргументом `x-dead-letter-exchange = payments.dlx`.

- При ошибке доставки webhook сообщение **переотправляется** в `payments.new` с
  заголовком `x-attempt` и экспоненциальной задержкой (`retry_base_delay * 2^(n-1)`,
  по умолчанию 2 c, 4 c).
- После `MAX_ATTEMPTS` (3) попыток сообщение отклоняется (`reject`, без requeue) и
  RabbitMQ через `payments.dlx` направляет его в **`payments.dlq`** для ручного разбора.

## Запуск

```bash
docker compose up --build
```

Поднимаются: `postgres`, `rabbitmq`, одноразовый `migrate` (применяет миграции),
`api` и `consumer`.

- API: http://localhost:8000 (Swagger — http://localhost:8000/docs)
- RabbitMQ management: http://localhost:15672 (guest / guest)

Статический API-ключ по умолчанию: `local-dev-api-key` (заголовок `X-API-Key`).

## Примеры запросов

### Создание платежа

```bash
curl -i -X POST http://localhost:8000/api/v1/payments \
  -H "X-API-Key: local-dev-api-key" \
  -H "Idempotency-Key: 7c9e6679-7425-40de-944b-e07fc1f90ae7" \
  -H "Content-Type: application/json" \
  -d '{
    "amount": "199.90",
    "currency": "RUB",
    "description": "Подписка Pro",
    "metadata": {"order_id": 42},
    "webhook_url": "https://webhook.site/your-uuid"
  }'
```

Ответ `202 Accepted`:

```json
{
  "payment_id": "0a1b2c3d-...",
  "status": "pending",
  "created_at": "2026-06-29T12:00:00+00:00"
}
```

Повторный запрос с тем же `Idempotency-Key` вернёт `200 OK` и тот же `payment_id`.

### Получение платежа

```bash
curl http://localhost:8000/api/v1/payments/0a1b2c3d-... \
  -H "X-API-Key: local-dev-api-key"
```

```json
{
  "id": "0a1b2c3d-...",
  "amount": "199.90",
  "currency": "RUB",
  "description": "Подписка Pro",
  "metadata": {"order_id": 42},
  "status": "succeeded",
  "idempotency_key": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "webhook_url": "https://webhook.site/your-uuid",
  "created_at": "2026-06-29T12:00:00+00:00",
  "processed_at": "2026-06-29T12:00:03+00:00"
}
```

### Проверка webhook

Удобно использовать https://webhook.site — создайте URL и подставьте его в
`webhook_url`. После обработки придёт POST вида:

```json
{
  "event": "payment.processed",
  "payment_id": "0a1b2c3d-...",
  "status": "succeeded",
  "amount": "199.90",
  "currency": "RUB",
  "processed_at": "2026-06-29T12:00:03+00:00"
}
```

Чтобы увидеть работу retry/DLQ, укажите заведомо недоступный `webhook_url`
(например, `http://localhost:9/none`): после 3 попыток сообщение окажется в
`payments.dlq` (видно в RabbitMQ management UI).

## Конфигурация

Все параметры читаются из переменных окружения (см. `.env.example` и
`app/config.py`): URL БД и брокера, `API_KEY`, размер пачки outbox, частота опроса,
длительность эмуляции, доля ошибок, число попыток и базовая задержка retry.

## Структура проекта

```
app/
  api/payments.py        # эндпоинты создания и получения платежа
  consumer/
    app.py               # FastStream-приложение: consumer + retry/DLQ-маршрутизация
    processor.py         # эмуляция обработки + обновление статуса + webhook
    webhook.py           # отправка webhook
  outbox/relay.py        # фоновый публикатор событий outbox
  services/payments.py   # бизнес-логика создания/получения платежа
  config.py              # настройки
  db.py                  # async engine и сессии
  enums.py               # Currency, PaymentStatus
  events.py              # схема события payment.created
  main.py                # FastAPI-приложение + lifespan (relay, брокер)
  messaging.py           # топология RabbitMQ (очереди, обменники, DLQ)
  models.py              # модели payments и outbox
  schemas.py             # Pydantic-схемы запросов/ответов
  security.py            # проверка X-API-Key
alembic/                 # миграции
docker-compose.yml
Dockerfile
```

## Локальный запуск без Docker

```bash
python -m venv .venv && source .venv/bin/activate   # Python 3.12
pip install -r requirements.txt
cp .env.example .env                                # при необходимости поправьте URL
# поднимите postgres и rabbitmq (например, через docker compose up postgres rabbitmq)
alembic upgrade head
uvicorn app.main:app --reload          # терминал 1: API + outbox relay
faststream run app.consumer.app:app    # терминал 2: consumer
```
