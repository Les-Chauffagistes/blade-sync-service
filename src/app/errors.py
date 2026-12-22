from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.sync.merge import MAX_BODY_BYTES, SyncValidationError
from app.sync.store import ConflictError


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(SyncValidationError)
    async def sync_validation_handler(_: Request, exc: SyncValidationError):
        return JSONResponse(status_code=400, content={"error": exc.message})

    # FastAPI répond 422 par défaut ; la spec de synchronisation prévoit 400 pour tout corps invalide.
    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(_: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(p) for p in first.get("loc", ()) if p != "body")
        return JSONResponse(status_code=400, content={"error": f"corps invalide : {where} {first.get('msg', '')}".strip()})

    @app.exception_handler(ConflictError)
    async def conflict_handler(_: Request, __: ConflictError):
        return JSONResponse(status_code=503, headers={"Retry-After": "1"}, content={"error": "conflit d'écriture, réessayer"})


class _BodyTooLarge(Exception):
    pass


class BodyLimitMiddleware:
    """413 au-delà de `limit` octets de corps (Content-Length, ou décompte en flux sans Content-Length)."""

    def __init__(self, app: ASGIApp, limit: int = MAX_BODY_BYTES):
        self.app = app
        self.limit = limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None and declared.isdigit() and int(declared) > self.limit:
            await self._reject(scope, receive, send)
            return

        received = 0
        exceeded = False

        async def counting_receive() -> Message:
            nonlocal received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.limit:
                    exceeded = True
                    raise _BodyTooLarge()
            return message

        async def guarded_send(message: Message) -> None:
            if not exceeded:  # FastAPI transforme l'exception de lecture en 400 : on remplace sa réponse par le 413
                await send(message)

        try:
            await self.app(scope, counting_receive, guarded_send)
        except _BodyTooLarge:
            pass
        if exceeded:
            await self._reject(scope, receive, send)

    @staticmethod
    async def _reject(scope: Scope, receive: Receive, send: Send) -> None:
        response = JSONResponse(status_code=413, content={"error": "corps trop volumineux (1 Mio maximum)"})
        await response(scope, receive, send)
