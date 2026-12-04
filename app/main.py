import logging

from fastapi import FastAPI

from app.api.routes.payments import router as payments_router
from app.core.config import settings
from app.core.database import Base, engine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

logger = logging.getLogger(__name__)

Base.metadata.create_all(bind=engine)
logger.info("Banco de dados inicializado e tabelas verificadas.")

app = FastAPI(
    title=settings.app_name,
    description="API de pagamentos com integração ao ambiente de staging da Juntos Se Faz e persistência em SQLite.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)


@app.get("/health", tags=["Health"], summary="Verificar status da API")
def health_check():
    return {"status": "ok", "provider": "juntos_se_faz"}


app.include_router(payments_router)