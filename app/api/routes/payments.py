import logging
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.gateways.payment_gateway import PaymentGatewayError
from app.models.payment import PaymentStatus
from app.schemas.payment import ErrorResponse, PaymentCreateRequest, PaymentResponse
from app.services.payment_service import PaymentService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/payments", tags=["Payments"])


@router.post(
    "",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar transação de pagamento",
    description="Registra uma transação local e envia a cobrança para o ambiente de staging da Juntos Se Faz.",
    responses={
        400: {"model": ErrorResponse, "description": "Transação rejeitada pelo provedor"},
        422: {"description": "Erro de validação nos dados enviados"},
        502: {"model": ErrorResponse, "description": "Falha de comunicação com a Juntos Se Faz"},
    },
)
def create_payment(payload: PaymentCreateRequest, db: Session = Depends(get_db)):
    service = PaymentService(db)
    try:
        return service.create_payment(payload)
    except PaymentGatewayError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/{payment_id}",
    response_model=PaymentResponse,
    summary="Consultar pagamento por ID",
    responses={
        404: {"model": ErrorResponse, "description": "Pagamento não encontrado"},
    },
)
def get_payment(
    payment_id: str,
    sync: bool = Query(default=False, description="Se true, consulta status atualizado na Juntos Se Faz"),
    db: Session = Depends(get_db),
):
    service = PaymentService(db)
    payment = service.get_payment(payment_id=payment_id, sync_provider=sync)
    if not payment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pagamento não encontrado.")
    return payment


@router.get(
    "",
    response_model=List[PaymentResponse],
    summary="Listar histórico de pagamentos",
)
def list_payments(
    status_filter: Optional[PaymentStatus] = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
):
    service = PaymentService(db)
    return service.list_payments(status=status_filter)


@router.get(
    "/by-customer/{customer_name}",
    response_model=List[PaymentResponse],
    summary="Buscar pagamentos por nome do cliente",
    description="Retorna as transações associadas ao nome (ou trecho do nome) informado.",
    responses={
        404: {"model": ErrorResponse, "description": "Nenhum pagamento encontrado para o nome informado"},
    },
)
def get_payments_by_customer_name(
    customer_name: str,
    db: Session = Depends(get_db),
):
    if not customer_name.strip():
        logger.warning("Busca por nome de cliente rejeitada: parâmetro vazio.")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="O nome do cliente não pode estar vazio.",
        )

    service = PaymentService(db)
    payments = service.get_payments_by_customer_name(customer_name)
    if not payments:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nenhum pagamento encontrado para o nome informado.",
        )
    return payments