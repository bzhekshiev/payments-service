import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.payments import router as payments_router
from app.db import session_factory
from app.messaging import broker, declare_topology
from app.outbox.relay import run_relay

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await broker.connect()
    await declare_topology()

    stop_event = asyncio.Event()
    relay_task = asyncio.create_task(run_relay(session_factory, stop_event))
    try:
        yield
    finally:
        stop_event.set()
        await relay_task
        await broker.close()


app = FastAPI(title="Payments service", version="1.0.0", lifespan=lifespan)
app.include_router(payments_router)


@app.get("/health", tags=["system"])
async def health() -> dict:
    return {"status": "ok"}
