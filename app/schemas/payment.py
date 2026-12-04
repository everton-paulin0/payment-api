import re
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.payment import PaymentStatus

PaymentMethodType = Literal["PIX", "BOLETO", "CARD", "CREDIT_CARD", "DEBIT_CARD"]


class CustomerInput(BaseModel):
    name: str = Field(..., min_length=2, max_length=120, examples=["Maria Silva"])
    email: EmailStr = Field(..., examples=["maria.silva@exemplo.com"])
    document: str = Field(..., min_length=11, max_length=18, examples=["12345678909"])

    @field_validator("document")
    @classmethod
    def validate_document(cls, value: str) -> str:
        digits_only = re.sub(r"\D", "", value)
        if len(digits_only) not in (11, 14):
            raise ValueError("Documento deve ser um CPF (11 dígitos) ou CNPJ (14 dígitos) válido.")
        if len(set(digits_only)) == 1:
            raise ValueError("Documento inválido: dígitos repetidos não são permitidos.")
        return digits_only


class PaymentCreateRequest(BaseModel):
    order_reference: str = Field(..., min_length=3, max_length=100, examples=["PED-2026-0001"])
    amount_cents: int = Field(..., gt=0, description="Valor em centavos (ex: 15000 = R$ 150,00)", examples=[15000])
    currency: str = Field(default="BRL", min_length=3, max_length=3, examples=["BRL"])
    payment_method: PaymentMethodType = Field(default="PIX", examples=["PIX"])
    customer: CustomerInput

    @field_validator("payment_method", mode="before")
    @classmethod
    def normalize_payment_method(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "order_reference": "PED-2026-0001",
                "amount_cents": 15000,
                "currency": "BRL",
                "payment_method": "PIX",
                "customer": {
                    "name": "Maria Silva",
                    "email": "maria.silva@exemplo.com",
                    "document": "12345678909",
                },
            }
        }
    )


class PaymentResponse(BaseModel):
    id: str
    external_id: Optional[str] = None
    order_reference: str
    amount_cents: int
    currency: str
    payment_method: str
    customer_name: str
    customer_email: str
    status: PaymentStatus
    provider: str
    provider_status: Optional[str] = None
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ErrorResponse(BaseModel):
    detail: str