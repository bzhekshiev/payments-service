import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.schemas import PaymentCreate, PaymentCreated, PaymentRead
from app.security import require_api_key
from app.services import payments as service

router = APIRouter(
    prefix="/api/v1/payments",
    tags=["payments"],
    dependencies=[Depends(require_api_key)],
)


@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=PaymentCreated)
async def create_payment(
    data: PaymentCreate,
    response: Response,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    session: AsyncSession = Depends(get_session),
) -> PaymentCreated:
    existing = await service.get_by_idempotency_key(session, idempotency_key)
    if existing is not None:
        response.status_code = status.HTTP_200_OK
        return PaymentCreated(
            payment_id=existing.id,
            status=existing.status,
            created_at=existing.created_at,
        )

    try:
        payment = await service.create_payment(session, data, idempotency_key)
    except IntegrityError:
        await session.rollback()
        existing = await service.get_by_idempotency_key(session, idempotency_key)
        if existing is None:
            raise
        response.status_code = status.HTTP_200_OK
        return PaymentCreated(
            payment_id=existing.id,
            status=existing.status,
            created_at=existing.created_at,
        )

    return PaymentCreated(
        payment_id=payment.id,
        status=payment.status,
        created_at=payment.created_at,
    )


@router.get("/{payment_id}", response_model=PaymentRead)
async def get_payment(
    payment_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> PaymentRead:
    payment = await service.get_payment(session, payment_id)
    if payment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found"
        )
    return PaymentRead.model_validate(payment)
