import logging
from typing import List, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.gateways.payment_gateway import JuntosSeFazGateway, PaymentGatewayError
from app.models.payment import Payment, PaymentStatus
from app.schemas.payment import PaymentCreateRequest

logger = logging.getLogger(__name__)


class PaymentService:
    def __init__(self, db: Session, gateway: Optional[JuntosSeFazGateway] = None) -> None:
        self.db = db
        self.gateway = gateway or JuntosSeFazGateway()

    def create_payment(self, payload: PaymentCreateRequest) -> Payment:
        payment = Payment(
            order_reference=payload.order_reference,
            amount_cents=payload.amount_cents,
            currency=payload.currency.upper(),
            payment_method=payload.payment_method.upper(),
            customer_name=payload.customer.name,
            customer_email=payload.customer.email,
            customer_document=payload.customer.document,
            status=PaymentStatus.PENDING,
            provider="juntos_se_faz",
        )
        self.db.add(payment)
        self.db.commit()
        self.db.refresh(payment)

        logger.info(
            "Pagamento registrado localmente | payment_id=%s order_reference=%s status=%s",
            payment.id,
            payment.order_reference,
            payment.status.value if hasattr(payment.status, "value") else payment.status,
        )

        try:
            result = self.gateway.create_payment(
                internal_id=payment.id,
                order_reference=payment.order_reference,
                amount_cents=payment.amount_cents,
                currency=payment.currency,
                payment_method=payment.payment_method,
                customer_name=payment.customer_name,
                customer_email=payment.customer_email,
                customer_document=payment.customer_document,
            )
            payment.external_id = result.external_id
            payment.provider_status = result.provider_status
            payment.status = result.mapped_status
            self.db.commit()
            self.db.refresh(payment)

            logger.info(
                "Pagamento atualizado após resposta do gateway | payment_id=%s external_id=%s status=%s",
                payment.id,
                payment.external_id,
                payment.status.value if hasattr(payment.status, "value") else payment.status,
            )
            return payment
        except PaymentGatewayError as exc:
            payment.status = PaymentStatus.FAILED
            payment.error_message = exc.message
            self.db.commit()
            logger.error(
                "Falha ao processar pagamento | payment_id=%s order_reference=%s status_code=%s motivo=%s",
                payment.id,
                payment.order_reference,
                exc.status_code,
                exc.message,
            )
            raise

    def get_payment(self, payment_id: str, sync_provider: bool = False) -> Optional[Payment]:
        payment = self.db.query(Payment).filter(Payment.id == payment_id).first()
        if not payment:
            logger.warning("Pagamento não encontrado | payment_id=%s", payment_id)
            return None

        if sync_provider and payment.status == PaymentStatus.PENDING:
            logger.info("Sincronizando status do pagamento com gateway | payment_id=%s", payment.id)
            try:
                result = self.gateway.get_payment_status(
                    internal_id=payment.id,
                    external_id=payment.external_id,
                )
                payment.external_id = result.external_id or payment.external_id
                payment.provider_status = result.provider_status
                payment.status = result.mapped_status
                self.db.commit()
                self.db.refresh(payment)
                logger.info(
                    "Status sincronizado com sucesso | payment_id=%s status=%s",
                    payment.id,
                    payment.status.value if hasattr(payment.status, "value") else payment.status,
                )
            except PaymentGatewayError as exc:
                logger.warning(
                    "Falha na sincronização com gateway; mantendo estado local | payment_id=%s motivo=%s",
                    payment.id,
                    exc.message,
                )

        return payment

    def list_payments(self, status: Optional[PaymentStatus] = None) -> List[Payment]:
        query = self.db.query(Payment).order_by(Payment.created_at.desc())
        if status:
            query = query.filter(Payment.status == status)
        payments = query.all()
        logger.info("Listagem de pagamentos concluída | total=%d filtro_status=%s", len(payments), status)
        return payments

    def get_payments_by_customer_name(self, customer_name: str) -> List[Payment]:
        search_term = f"%{customer_name.strip()}%"
        payments = (
            self.db.query(Payment)
            .filter(Payment.customer_name.ilike(search_term))
            .order_by(Payment.created_at.desc())
            .all()
        )
        if not payments:
            logger.warning("Nenhum pagamento encontrado para o filtro de cliente informado.")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Nenhum pagamento encontrado para o nome informado.",
            )
        logger.info("Busca por cliente concluída | total=%d", len(payments))
        return payments