# Juntos Se Faz Payment API

API REST desenvolvida com **FastAPI**, **SQLAlchemy**, **Pydantic** e **httpx** para registro, consulta e acompanhamento de transações de pagamento integradas ao ambiente de testes (**staging**) da **Juntos Se Faz**, com persistência local em **SQLite**, logs estruturados e testes automatizados com **pytest**.

---

## Visão geral da arquitetura

O projeto segue separação por responsabilidades em camadas para isolar regras de negócio, acesso a dados e comunicação HTTP externa:

```text
payment-api/
├── app/
│   ├── core/
│   │   ├── config.py          # Leitura de variáveis de ambiente (.env)
│   │   └── database.py        # Engine, SessionLocal e Base do SQLAlchemy
│   ├── gateways/
│   │   └── payment_gateway.py # Integração com Juntos Se Faz (Staging)
│   ├── models/
│   │   └── payment.py         # Modelo de transação no banco de dados
│   ├── schemas/
│   │   └── payment.py         # Schemas Pydantic de entrada, saída e exemplos
│   ├── services/
│   │   └── payment_service.py # Regras de negócio, estados e tratamento de erros
│   ├── api/
│   │   └── routes/
│   │       └── payments.py    # Endpoints HTTP (/payments)
│   └── main.py                # Aplicação FastAPI e configuração do OpenAPI/Swagger
├── tests/
│   └── test_payments.py       # Testes automatizados com pytest e mocks
├── .env.example
├── .gitignore
├── docker-compose.yml         # Opcional
├── README.md
└── requirements.txt
```

### Fluxo entre camadas

```text
Cliente / Swagger UI (/docs)
        │
        ▼
[app/api/routes/payments.py]       -> Validações HTTP, status codes e exceções
        │
        ▼
[app/services/payment_service.py]  -> Regras de negócio, estados e sincronização
   │                        │
   ▼                        ▼
[SQLite / SQLAlchemy]   [app/gateways/payment_gateway.py]
(payments.db)                     │
                                  ▼
                    API Staging Juntos Se Faz (HTTPS)
```

* **`app/main.py`:** inicializa a aplicação FastAPI, configura o `logging`, cria as tabelas via SQLAlchemy, expõe o endpoint `/health` e registra as rotas da API (`/docs` e `/redoc`).
* **`app/core/`:** concentra as configurações via variáveis de ambiente (`config.py` com `pydantic-settings`) e a sessão/engine do banco (`database.py` com SQLAlchemy e SQLite).
* **`app/api/routes/payments.py`:** define os endpoints HTTP de pagamentos, valida parâmetros de rota/query e traduz exceções de domínio ou gateway em respostas HTTP adequadas.
* **`app/services/payment_service.py`:** orquestra o fluxo de negócio (criação local com status `PENDING`, envio ao gateway, atualização de estado para `PAID`/`FAILED`/`CANCELED`, consultas por ID ou nome do cliente e sincronização opcional de status).
* **`app/gateways/payment_gateway.py`:** encapsula a integração HTTP com `https://www.juntosefaz.com.br/gateway/api/v1` usando `httpx`, mapeia status do provedor para o domínio interno e trata timeouts, erros de rede, respostas inválidas e falhas do gateway.
* **`app/models/payment.py` e `app/schemas/payment.py`:** definem o modelo relacional `Payment` e os contratos Pydantic de entrada (`PaymentCreateRequest`), saída (`PaymentResponse`) e erro (`ErrorResponse`).
* **`tests/test_payments.py`:** valida cenários de sucesso, erros de validação/não encontrado e falhas do gateway com `TestClient` e `monkeypatch`.

---

## Pré-requisitos

* **Python 3.11+** (testado em ambiente virtual `.venv`).
* **`pip`** para instalação de dependências.
* Credenciais/token de acesso ao ambiente de testes (**staging**) da **Juntos Se Faz**.

---

## Como rodar a API

1. **Crie e ative o ambiente virtual:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. **Instale as dependências:**
   ```powershell
   pip install -r requirements.txt
   ```

3. **Configure as variáveis de ambiente:**
   Copie `.env.example` para `.env` e preencha `JUNTOS_API_TOKEN` com o seu token de staging:
   ```env
   APP_NAME=Juntos Se Faz Payment API
   APP_ENV=development
   DATABASE_URL=sqlite:///./payments.db

   # Credenciais Staging Juntos Se Faz
   JUNTOS_BASE_URL=[https://www.juntosefaz.com.br/gateway/api/v1](https://www.juntosefaz.com.br/gateway/api/v1)
   JUNTOS_API_TOKEN=seu_token_staging
   JUNTOS_TIMEOUT_SECONDS=10.0
   ```

4. **Inicie o servidor com Uvicorn:**
   ```powershell
   uvicorn app.main:app --reload
   ```

5. **Acesse a documentação interativa:**
   Abra `http://127.0.0.1:8000/docs` no navegador para testar os endpoints diretamente pelo Swagger UI.

---

## Como executar o pytest

Com o ambiente virtual ativo na raiz do projeto, execute:

```powershell
pytest -v
```

---

## Exemplos de payload e resposta

### Criar pagamento (`POST /payments`)

**Request (`201 Created`):**
```json
{
  "order_reference": "PED-2026-0001",
  "amount_cents": 15000,
  "currency": "BRL",
  "payment_method": "PIX",
  "customer": {
    "name": "Maria Silva",
    "email": "maria.silva@exemplo.com",
    "document": "12345678909"
  }
}
```

**Response (`201 Created`):**
```json
{
  "id": "8b6c7a4e-3c2d-4f1a-9e8b-7d6c5b4a3e2f",
  "external_id": "payments_0123456789abcdef",
  "order_reference": "PED-2026-0001",
  "amount_cents": 15000,
  "currency": "BRL",
  "payment_method": "PIX",
  "customer_name": "Maria Silva",
  "customer_email": "maria.silva@exemplo.com",
  "status": "PENDING",
  "provider": "juntos_se_faz",
  "provider_status": "pending",
  "error_message": null,
  "created_at": "2026-12-04T02:00:00Z",
  "updated_at": "2026-12-04T02:00:00Z"
}
```

### Consultar pagamento por ID (`GET /payments/{payment_id}`)

Suporta o parâmetro opcional `?sync=true` para consultar o estado atualizado no gateway quando o pagamento estiver `PENDING`.

**Response (`200 OK`):**
```json
{
  "id": "8b6c7a4e-3c2d-4f1a-9e8b-7d6c5b4a3e2f",
  "external_id": "payments_0123456789abcdef",
  "order_reference": "PED-2026-0001",
  "amount_cents": 15000,
  "currency": "BRL",
  "payment_method": "PIX",
  "customer_name": "Maria Silva",
  "customer_email": "maria.silva@exemplo.com",
  "status": "PENDING",
  "provider": "juntos_se_faz",
  "provider_status": "pending",
  "error_message": null,
  "created_at": "2026-12-04T02:00:00Z",
  "updated_at": "2026-12-04T02:00:00Z"
}
```

**Response de erro (`404 Not Found`):**
```json
{
  "detail": "Pagamento não encontrado."
}
```

---

## Uso de inteligência artificial no desenvolvimento

Ferramentas de inteligência artificial foram utilizadas como apoio técnico durante o desenvolvimento para padronização da integração com o gateway, revisar trechos de código, estruturar logs e cenários de testes e organizar esta documentação. Toda a implementação, execução de testes e validação final do comportamento da aplicação foram revisadas e verificadas manualmente.