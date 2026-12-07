"""Dịch vụ AI. Chạy: uvicorn ai_service.main:create_app --factory --port 8800

Tắt dịch vụ này thì phần mềm Stage 1 vẫn chạy bình thường.
"""

from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Callable

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import api_analytics, api_demo, api_documents, api_intake, api_knowledge, api_platform, api_waa, demo, intake
from .waa import change as waa_change, complaint as waa_complaint, incident as waa_incident, \\
    reconcile as waa_reconcile, request_completion as waa_request

from .knowledge import compare as knowledge_compare
from .knowledge import context_assistant as knowledge_context
from .knowledge import qa as knowledge_qa
from .knowledge import templates as knowledge_templates
from .analytics.bulletin_worker import BulletinWorker
from .analytics import query
from .documents import processing as documents_processing
from .config import Settings
from .core_client import CoreClient
from .db import connect, init_db
from .errors import AIError
from .limits import Limiter
from .llm import FakeProvider, LLMGateway, LLMProvider, build_provider
from .timeutil import system_now

log = logging.getLogger("ai_service")


def _error(status: int, code: str, message: str, details: dict | None = None) -> JSONResponse:
    return JSONResponse(status_code=status,
                        content={"error": {"code": code, "message": message, "details": details or {}}})


def create_app(settings: Settings | None = None, *, core: CoreClient | None = None,
               provider: LLMProvider | None = None, clock: Callable[[], datetime] | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    conn = connect(settings.db_path)
    try:
        init_db(conn)
    finally:
        conn.close()

    provider = provider or build_provider(settings)
    if isinstance(provider, FakeProvider):
        provider.handlers.setdefault(demo.FEATURE, demo.fake_handler)
        for mod in (waa_reconcile, waa_incident, waa_change, waa_complaint, waa_request):
            provider.handlers.setdefault(mod.FEATURE, mod.fake_handler)
        provider.handlers.setdefault(intake.FEATURE, intake.fake_handler)
        provider.handlers.setdefault(knowledge_qa.FEATURE, knowledge_qa.fake_handler)
        provider.handlers.setdefault(knowledge_templates.FEATURE, knowledge_templates.fake_handler)
        provider.handlers.setdefault(knowledge_context.FEATURE, knowledge_context.fake_handler)
        provider.handlers.setdefault(knowledge_compare.FEATURE, knowledge_compare.fake_handler)
        provider.handlers.setdefault(query.FEATURE, query.fake_handler)
        provider.handlers.setdefault(documents_processing.FEATURE, documents_processing.fake_handler)

    @asynccontextmanager
    async def lifespan(app):
        app.state.bulletin_worker.start()
        try:
            yield
        finally:
            app.state.bulletin_worker.stop()

    app = FastAPI(title="Mock Project – Dịch vụ AI", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.core = core or CoreClient.from_settings(settings)
    app.state.limiter = Limiter(settings)
    app.state.gateway = LLMGateway(provider, settings, app.state.limiter)
    app.state.clock = clock or system_now
    app.state.bulletin_worker = BulletinWorker(settings, app.state.core, clock=app.state.clock)

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        request.state.request_id = uuid.uuid4().hex[:16]
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(AIError)
    async def ai_error(request: Request, exc: AIError):
        return _error(exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        fields = [{"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()]
        return _error(422, "VALIDATION_ERROR", "Dữ liệu không hợp lệ. Kiểm tra các trường được nêu.",
                      {"fields": fields})

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        rid = getattr(request.state, "request_id", "-")
        log.exception("Unhandled error request_id=%s", rid)
        return _error(500, "INTERNAL_ERROR", f"Lỗi dịch vụ AI. Mã tra cứu: {rid}.")

    app.include_router(api_platform.router)
    app.include_router(api_demo.router)
    app.include_router(api_waa.router)
    app.include_router(api_intake.router)
    app.include_router(api_knowledge.router)
    app.include_router(api_analytics.router)
    app.include_router(api_documents.router)
    return app
