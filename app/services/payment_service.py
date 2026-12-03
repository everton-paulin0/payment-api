from typing import List, Optional

from sqlalchemy.orm import Session

from app.gateways.payment_gateway import PagsmileGateway, PaymentGatewayError
from app.models.payment import Payment, PaymentStatus
from app.schemas.payment import PaymentCreateRequest


class PaymentService:
    def __init__(self, db: Session, gateway: Optional[PagsmileGateway] = None) -> None:
        self.db = db
        self.gateway = gateway or PagsmileGateway()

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
            provider="pagsmile",
        )
        self.db.add(payment)
        self.db.commit()
        self.db.refresh(payment)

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
            return payment
        except PaymentGatewayError as exc:
            payment.status = PaymentStatus.FAILED
            payment.error_message = exc.message
            self.db.commit()
            raise

    def get_payment(self, payment_id: str, sync_provider: bool = False) -> Optional[Payment]:
        payment = self.db.query(Payment).filter(Payment.id == payment_id).first()
        if not payment:
            return None

        if sync_provider and payment.status == PaymentStatus.PENDING:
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
            except PaymentGatewayError:
                # Mantém o último estado conhecido no banco caso o provedor oscile na consulta
                pass

        return payment

    def list_payments(self, status: Optional[PaymentStatus] = None) -> List[Payment]:
        query = self.db.query(Payment).order_by(Payment.created_at.desc())
        if status:
            query = query.filter(Payment.status == status)
        return query.all()