import logging
from dataclasses import dataclass
from typing import Any, Dict, Optional

import httpx

from app.core.config import settings
from app.models.payment import PaymentStatus

logger = logging.getLogger(__name__)


class PaymentGatewayError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


@dataclass
class GatewayChargeResult:
    external_id: Optional[str]
    provider_status: str
    mapped_status: PaymentStatus
    pix_code: Optional[str]
    raw_data: Dict[str, Any]


class JuntosSeFazGateway:
    """
    Cliente responsável pela comunicação com a API de staging da Juntos Se Faz.
    """

    STATUS_MAP = {
        "PENDING": PaymentStatus.PENDING,
        "APPROVED": PaymentStatus.PAID,
        "PAID": PaymentStatus.PAID,
        "DECLINED": PaymentStatus.FAILED,
        "FAILED": PaymentStatus.FAILED,
        "CANCELED": PaymentStatus.CANCELED,
        "CANCELLED": PaymentStatus.CANCELED,
    }

    def __init__(self) -> None:
        self.base_url = settings.juntos_base_url.rstrip("/")
        self.api_token = settings.juntos_api_token
        self.timeout = settings.juntos_timeout_seconds

    def _build_headers(self) -> Dict[str, str]:
        if not self.api_token:
            logger.error("Token da Juntos Se Faz não configurado no ambiente.")
            raise PaymentGatewayError(
                "Token da Juntos Se Faz não configurado no ambiente.",
                status_code=500,
            )
        return {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def map_status(self, provider_status: Optional[str]) -> PaymentStatus:
        if not provider_status:
            return PaymentStatus.PENDING
        return self.STATUS_MAP.get(provider_status.upper(), PaymentStatus.PENDING)

    def create_payment(
        self,
        *,
        internal_id: str,
        order_reference: str,
        amount_cents: int,
        currency: str,
        payment_method: str,
        customer_name: str,
        customer_email: str,
        customer_document: str,
    ) -> GatewayChargeResult:
        amount_value = round(amount_cents / 100, 2)

        payload = {
            "amount": amount_value,
            "currency": currency.upper(),
            "reference": order_reference,
            "method": payment_method.lower(),
            "description": f"Pedido {order_reference} ({internal_id})",
            "name": customer_name,
            "email": customer_email,
            "metadata": {
                "internal_payment_id": internal_id,
                "customer_document": customer_document,
            },
        }

        endpoint = f"{self.base_url}/payments"
        logger.info(
            "Enviando cobrança ao gateway | internal_id=%s order_reference=%s method=%s amount=%.2f %s",
            internal_id,
            order_reference,
            payment_method.lower(),
            amount_value,
            currency.upper(),
        )

        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(endpoint, json=payload, headers=self._build_headers())
        except PaymentGatewayError:
            raise
        except httpx.TimeoutException as exc:
            logger.error("Timeout ao comunicar com Juntos Se Faz para transação %s", internal_id)
            raise PaymentGatewayError("Timeout na comunicação com o provedor de pagamento.") from exc
        except httpx.RequestError as exc:
            logger.error("Erro de rede ao comunicar com Juntos Se Faz: %s", str(exc))
            raise PaymentGatewayError("Falha de conexão com o provedor de pagamento.") from exc

        if response.status_code >= 500:
            logger.error("Juntos Se Faz retornou erro interno HTTP %s para transação %s", response.status_code, internal_id)
            raise PaymentGatewayError("Provedor de pagamento indisponível no momento.")

        try:
            data = response.json()
        except ValueError as exc:
            logger.error("Resposta não-JSON da Juntos Se Faz: HTTP %s para transação %s", response.status_code, internal_id)
            raise PaymentGatewayError("Resposta inválida recebida do provedor de pagamento.") from exc

        if response.status_code >= 400:
            provider_msg = data.get("message") or data.get("error") or "Transação rejeitada pelo provedor."
            logger.warning("Juntos Se Faz rejeitou transação %s (HTTP %s): %s", internal_id, response.status_code, provider_msg)
            raise PaymentGatewayError(f"Erro Juntos Se Faz: {provider_msg}", status_code=400)

        external_id = data.get("id")
        raw_status = data.get("status") or "pending"
        mapped_status = self.map_status(raw_status)

        logger.info(
            "Cobrança criada no gateway | internal_id=%s external_id=%s provider_status=%s mapped_status=%s",
            internal_id,
            external_id,
            raw_status,
            mapped_status.value if hasattr(mapped_status, "value") else mapped_status,
        )

        return GatewayChargeResult(
            external_id=external_id,
            provider_status=raw_status,
            mapped_status=mapped_status,
            pix_code=data.get("pix_code"),
            raw_data=data,
        )

    def get_payment_status(self, *, internal_id: str, external_id: Optional[str]) -> GatewayChargeResult:
        target_id = external_id or internal_id
        endpoint = f"{self.base_url}/payments/{target_id}"
        logger.info("Consultando status no gateway | internal_id=%s target_id=%s", internal_id, target_id)

        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.get(endpoint, headers=self._build_headers())
            data = response.json()
        except PaymentGatewayError:
            raise
        except (httpx.RequestError, ValueError) as exc:
            logger.warning("Não foi possível consultar status na Juntos Se Faz para %s: %s", target_id, str(exc))
            raise PaymentGatewayError("Falha ao consultar status no provedor de pagamento.") from exc

        if response.status_code >= 400:
            provider_msg = data.get("message") or data.get("error") or "Erro ao consultar pagamento."
            logger.warning("Erro ao consultar status na Juntos Se Faz para %s (HTTP %s): %s", target_id, response.status_code, provider_msg)
            raise PaymentGatewayError(f"Erro Juntos Se Faz: {provider_msg}", status_code=502)

        raw_status = data.get("status") or "pending"
        mapped_status = self.map_status(raw_status)
        logger.info(
            "Status obtido no gateway | internal_id=%s external_id=%s provider_status=%s mapped_status=%s",
            internal_id,
            data.get("id") or external_id,
            raw_status,
            mapped_status.value if hasattr(mapped_status, "value") else mapped_status,
        )

        return GatewayChargeResult(
            external_id=data.get("id") or external_id,
            provider_status=raw_status,
            mapped_status=mapped_status,
            pix_code=data.get("pix_code"),
            raw_data=data,
        )