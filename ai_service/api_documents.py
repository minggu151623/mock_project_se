"""API Section 3 (AI3): tải, trích xuất, kiểm tra và tóm tắt chứng từ."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, Header, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import Field, model_validator

from . import features, store
from .api_common import Body, CodeText, get_conn, now_of, user_dep
from .auth import AIUser
from .documents import files, processing, reviews, runs
from .errors import Conflict, ValidationFailed

router = APIRouter(prefix="/ai/documents", tags=["AI3 – Chứng từ thông minh"])
FEATURE = features.AI3_DOCUMENT_PROCESSING.name


class AnalyzeIn(Body):
    document_code: str | None = Field(None, pattern=r"^IDP-\d{6}$")
    attachment_code: str | None = Field(None, pattern=r"^ATT-\d{6}$")
    record_type: Literal["TRIP", "RENTAL", "WAREHOUSE", "ORDER", "QUOTE"] | None = None
    record_code: str | None = Field(None, min_length=4, max_length=40, pattern=r"^[A-Z]{3}-\d{6}$")
    incident_description: str | None = Field(None, max_length=3000)
    external_data_approved: bool = False

    @model_validator(mode="after")
    def validate_references(self):
        if bool(self.document_code) == bool(self.attachment_code):
            raise ValueError("Chọn đúng một chứng từ AI hoặc mã tệp core.")
        if bool(self.record_type) != bool(self.record_code):
            raise ValueError("record_type và record_code phải được gửi cùng nhau.")
        return self


class InternalNoteIn(Body):
    result_code: str = Field(pattern=r"^AIR-\d{6}$")
    summary_points: list[processing.SummaryPoint] = Field(min_length=1, max_length=12)


def _guard(request: Request, conn, user: AIUser, now):
    request.app.state.limiter.guard(conn, user, FEATURE, now)


@router.post("/upload", status_code=201)
async def upload_document(request: Request, file: UploadFile = File(...),
                          user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    now = now_of(request)
    _guard(request, conn, user, now)
    data = await file.read(files.MAX_BYTES + 1)
    if len(data) > files.MAX_BYTES:
        raise ValidationFailed("Tệp vượt quá 5 MB.", details={"field": "file"})
    saved = files.save(conn, request.app.state.settings.files_dir, filename=file.filename or "chung-tu",
                       data=data, username=user.username, now=now)
    return {k: saved[k] for k in ("code", "original_name", "content_type", "size_bytes", "sha256", "created_at")}


@router.get("/{document_code}/content")
def document_content(document_code: str, request: Request, user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    now = now_of(request)
    _guard(request, conn, user, now)
    doc, _ = files.load(conn, request.app.state.settings.files_dir, document_code,
                        username=user.username, roles=user.roles)
    path = Path(request.app.state.settings.files_dir) / "idp" / doc["stored_name"]
    return FileResponse(path, media_type=doc["content_type"], filename=doc["original_name"],
                        content_disposition_type="inline",
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})


@router.get("/{document_code}/notes")
def list_document_notes(document_code: CodeText, request: Request,
                        user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    now = now_of(request)
    _guard(request, conn, user, now)
    files.get(conn, document_code, username=user.username, roles=user.roles)
    return {"items": reviews.list_internal_notes(conn, document_code)}


@router.get("/{document_code}/runs")
def list_document_runs(document_code: CodeText, request: Request,
                       user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    now = now_of(request)
    _guard(request, conn, user, now)
    files.get(conn, document_code, username=user.username, roles=user.roles)
    return {"items": runs.get_for_source(conn, source_ref=document_code, username=user.username)}


@router.post("/{document_code}/notes", status_code=201)
def save_document_note(document_code: CodeText, body: InternalNoteIn, request: Request,
                       user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    now = now_of(request)
    _guard(request, conn, user, now)
    files.get(conn, document_code, username=user.username, roles=user.roles)
    return reviews.save_internal_note(
        conn, document_code=document_code, result_code=body.result_code,
        username=user.username, summary_points=[point.model_dump() for point in body.summary_points], now=now,
    )


@router.post("/analyze")
def analyze_document(body: AnalyzeIn, request: Request,
                     idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=16, max_length=100),
                     user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    now = now_of(request)
    st = request.app.state
    _guard(request, conn, user, now)
    if st.gateway.provider.name == "gemini" and not body.external_data_approved:
        raise ValidationFailed(
            "Cần xác nhận chứng từ đã được phép gửi tới Gemini trước khi phân tích.",
            details={"field": "external_data_approved"},
        )

    source_ref = body.document_code or body.attachment_code
    fingerprint = hashlib.sha256(json.dumps(body.model_dump(), ensure_ascii=False,
                                            sort_keys=True).encode("utf-8")).hexdigest()
    run = runs.start(conn, source_ref=source_ref, username=user.username,
                     prompt_version=processing.PROMPT_VERSION, rule_version=processing.RULE_VERSION, now=now,
                     request_key=idempotency_key, request_fingerprint=fingerprint)
    if run.get("replay"):
        if run["status"] == "SUCCEEDED" and run.get("result_code"):
            result = store.get_result(conn, run["result_code"])
            return {"result": result, "extraction": result["output"], "run": run}
        if run["status"] == "FAILED":
            raise Conflict("Lần gọi này đã thất bại; dùng Idempotency-Key mới để thử lại.",
                           code="IDP_REQUEST_ALREADY_FAILED", details={"run_code": run["code"]})
        raise Conflict("Lần gọi này vẫn đang chạy.", code="IDP_RUN_IN_PROGRESS", details={"run_code": run["code"]})
    try:
        response = processing.tom_tat_chung_tu(
            conn, core=st.core, gateway=st.gateway, user=user, settings=st.settings, now=now,
            document_code=body.document_code, attachment_code=body.attachment_code,
            incident_description=body.incident_description, record_type=body.record_type,
            record_code=body.record_code, external_data_approved=body.external_data_approved,
        )
        run = runs.finish(conn, run["code"], now=now, result_code=response["result"]["code"])
        return {**response, "run": run}
    except Exception as exc:
        error_code = getattr(exc, "code", type(exc).__name__)
        runs.finish(conn, run["code"], now=now, error_code=str(error_code)[:100])
        raise
