from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.errors import AppError
from app.routes import audit, auth, purchase_orders, rfqs, settings, users, vendors

app = FastAPI(title="Vendor portal", version="0.8.0")


def _error(status: int, code: str, message: str, details: dict):
    return JSONResponse({"code": code, "message": message, "details": details}, status_code=status)


@app.exception_handler(AppError)
def app_error(_: Request, e: AppError):
    return _error(e.status, e.code, e.message, e.details)


@app.exception_handler(RequestValidationError)
def validation_error(_: Request, e: RequestValidationError):
    fields = {".".join(str(p) for p in err["loc"][1:]): err["msg"] for err in e.errors()}
    return _error(422, "validation_error", "Check the highlighted fields", fields)


@app.get("/api/v1/health", tags=["platform"])
def health():
    return {"status": "ok"}


for router in (auth.router, users.router, vendors.router, rfqs.router, purchase_orders.router, settings.router, audit.router):
    app.include_router(router, prefix="/api/v1")
