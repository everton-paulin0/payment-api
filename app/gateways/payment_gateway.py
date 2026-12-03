import base64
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
    raw_data: Dict[str, Any]


class PagsmileGateway:
    """
    Cliente responsável pela comunicação com a API Sandbox da Pagsmile.
    Ajuste o path do endpoint, headers e mapeamento conforme a versão da documentação Pagsmile utilizada.
    """

    STATUS_MAP = {
        "INITIAL": PaymentStatus.PENDING,
        "PROCESSING": PaymentStatus.PENDING,
        "PENDING": PaymentStatus.PENDING,
        "SUCCESS": PaymentStatus.PAID,
        "PAID": PaymentStatus.PAID,
        "COMPLETED": PaymentStatus.PAID,
        "FAILED": PaymentStatus.FAILED,
        "REFUSED": PaymentStatus.FAILED,
        "CANCELED": PaymentStatus.CANCELED,
        "EXPIRED": PaymentStatus.CANCELED,
    }

    def __init__(self) -> None:
        self.base_url = settings.pagsmile_base_url.rstrip("/")
        self.app_id = settings.pagsmile_app_id
        self.security_key = settings.pagsmile_security_key
        self.timeout = settings.pagsmile_timeout_seconds

    def _build_headers(self) -> Dict[str, str]:
        if not self.app_id or not self.security_key:
            raise PaymentGatewayError(
                "Credenciais da Pagsmile não configuradas no ambiente.",
                status_code=500,
            )
        token = base64.b64encode(f"{self.app_id}:{self.security_key}".encode("utf-8")).decode("utf-8")
        return {
            "Authorization": f"Basic {token}",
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
        # Formato decimal comum em gateways de pagamento (ex: 15000 -> "150.00")
        amount_decimal = f"{amount_cents / 100:.2f}"

        payload = {
            "app_id": self.app_id,
            "out_trade_no": internal_id,
            "order_reference": order_reference,
            "method": payment_method.upper(),
            "order_amount": amount_decimal,
            "order_currency": currency.upper(),
            "subject": f"Pedido {order_reference}",
            "customer": {
                "name": customer_name,
                "email": customer_email,
                "identify_number": customer_document,
            },
        }

        endpoint = f"{self.base_url}/trade/create"

        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(endpoint, json=payload, headers=self._build_headers())
        except httpx.TimeoutException as exc:
            logger.error("Timeout ao comunicar com Pagsmile para transação %s", internal_id)
            raise PaymentGatewayError("Timeout na comunicação com o provedor de pagamento.") from exc
        except httpx.RequestError as exc:
            logger.error("Erro de rede ao comunicar com Pagsmile: %s", str(exc))
            raise PaymentGatewayError("Falha de conexão com o provedor de pagamento.") from exc

        if response.status_code >= 500:
            logger.error("Pagsmile retornou erro interno HTTP %s", response.status_code)
            raise PaymentGatewayError("Provedor de pagamento indisponível no momento.")

        try:
            data = response.json()
        except ValueError as exc:
            logger.error("Resposta não-JSON da Pagsmile: HTTP %s", response.status_code)
            raise PaymentGatewayError("Resposta inválida recebida do provedor de pagamento.") from exc

        if response.status_code >= 400:
            provider_msg = data.get("msg") or data.get("message") or "Transação rejeitada pelo provedor."
            logger.warning("Pagsmile rejeitou transação %s: %s", internal_id, provider_msg)
            raise PaymentGatewayError(f"Erro Pagsmile: {provider_msg}", status_code=400)

        external_id = data.get("trade_no") or data.get("id")
        raw_status = data.get("trade_status") or data.get("status") or "PENDING"

        return GatewayChargeResult(
            external_id=external_id,
            provider_status=raw_status,
            mapped_status=self.map_status(raw_status),
            raw_data=data,
        )

    def get_payment_status(self, *, internal_id: str, external_id: Optional[str]) -> GatewayChargeResult:
        endpoint = f"{self.base_url}/trade/query"
        payload = {
            "app_id": self.app_id,
            "out_trade_no": internal_id,
        }
        if external_id:
            payload["trade_no"] = external_id

        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(endpoint, json=payload, headers=self._build_headers())
            data = response.json()
        except (httpx.RequestError, ValueError) as exc:
            logger.warning("Não foi possível consultar status atualizado na Pagsmile: %s", str(exc))
            raise PaymentGatewayError("Falha ao consultar status no provedor de pagamento.") from exc

        if response.status_code >= 400:
            provider_msg = data.get("msg") or data.get("message") or "Erro ao consultar pagamento."
            raise PaymentGatewayError(f"Erro Pagsmile: {provider_msg}", status_code=502)

        raw_status = data.get("trade_status") or data.get("status") or "PENDING"
        return GatewayChargeResult(
            external_id=data.get("trade_no") or external_id,
            provider_status=raw_status,
            mapped_status=self.map_status(raw_status),
            raw_data=data,
        )