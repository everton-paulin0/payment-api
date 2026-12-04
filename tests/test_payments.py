import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.gateways.payment_gateway import GatewayChargeResult, JuntosSeFazGateway, PaymentGatewayError
from app.main import app
from app.models.payment import PaymentStatus

SQLALCHEMY_TEST_DATABASE_URL = "sqlite://"
engine = create_engine(
    SQLALCHEMY_TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(autouse=True)
def setup_database():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)


def test_create_and_get_payment_success(monkeypatch):
    def fake_create_payment(self, **kwargs):
        return GatewayChargeResult(
            external_id="payments_0123456789abcdef",
            provider_status="pending",
            mapped_status=PaymentStatus.PENDING,
            pix_code="SIMULATED_PIX_NOT_PAYABLE_payments_0123456789abcdef",
            raw_data={
                "id": "payments_0123456789abcdef",
                "status": "pending",
                "pix_code": "SIMULATED_PIX_NOT_PAYABLE_payments_0123456789abcdef",
            },
        )

    monkeypatch.setattr(JuntosSeFazGateway, "create_payment", fake_create_payment)

    payload = {
        "order_reference": "PED-100",
        "amount_cents": 3990,
        "currency": "BRL",
        "payment_method": "PIX",
        "customer": {
            "name": "Maria Silva",
            "email": "maria@exemplo.com",
            "document": "12345678909",
        },
    }

    response = client.post("/payments", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert data["external_id"] == "payments_0123456789abcdef"
    assert data["status"] == "PENDING"

    get_response = client.get(f"/payments/{data['id']}")
    assert get_response.status_code == 200
    assert get_response.json()["id"] == data["id"]

    by_customer_response = client.get("/payments/by-customer/Maria")
    assert by_customer_response.status_code == 200
    assert len(by_customer_response.json()) == 1


def test_create_payment_invalid_payload():
    response = client.post("/payments", json={"amount_cents": -10})
    assert response.status_code == 422


def test_get_payment_not_found():
    response = client.get("/payments/non-existent-id")
    assert response.status_code == 404


def test_create_payment_gateway_failure(monkeypatch):
    def fake_failure(self, **kwargs):
        raise PaymentGatewayError("Timeout na comunicação com o provedor de pagamento.", status_code=502)

    monkeypatch.setattr(JuntosSeFazGateway, "create_payment", fake_failure)

    payload = {
        "order_reference": "PED-101",
        "amount_cents": 5000,
        "currency": "BRL",
        "payment_method": "PIX",
        "customer": {
            "name": "Carlos Lima",
            "email": "carlos@exemplo.com",
            "document": "12345678909",
        },
    }

    response = client.post("/payments", json=payload)
    assert response.status_code == 502