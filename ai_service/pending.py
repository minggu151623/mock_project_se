"""pending_action: mọi thao tác ghi vào core đều phải qua đây.

AI chỉ tạo đề xuất (PENDING), kèm bản trước/sau. Người có quyền xác nhận thì dịch vụ AI mới gọi core,
bằng token của chính người đó và Idempotency-Key = mã pending_action. Core tự kiểm lại quyền và
trạng thái ngay lúc ghi.

Trạng thái:
    PENDING → EXECUTING → EXECUTED
                        → FAILED            (biết chắc core chưa ghi; xác nhận lại được)
                        → OUTCOME_UNKNOWN   (timeout ở thao tác không an toàn khi gửi lại; người dùng tự kiểm)
    PENDING → REJECTED | EXPIRED
"""

from __future__ import annotations

from datetime import datetime, timedelta

from .auth import AIUser
from .core_client import CoreClient, check_write
from .db import next_code, write_tx
from .errors import AIError, Conflict, CoreError, CoreUnavailable, Forbidden, NotFound, Unauthorized
from .store import dumps, loads
from .timeutil import from_db, to_db


def propose(conn, *, feature: str, subject_ref: str, method: str, path: str, body: dict, before: dict,
            after: dict, summary: str, user: AIUser, ttl_minutes: int, now: datetime,
            approver: str | None = None) -> dict:
    check_write(method, path, body)
    with write_tx(conn):
        code = next_code(conn, "PA")
        conn.execute(
            "INSERT INTO pending_actions(code, feature, subject_ref, method, path, body_json, before_json, after_json, "
            "summary, approver, created_by, created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (code, feature, subject_ref, method.upper(), path, dumps(body), dumps(before), dumps(after), summary,
             approver or user.username, user.username, to_db(now), to_db(now + timedelta(minutes=ttl_minutes))),
        )
    return get(conn, code)


def get(conn, code: str) -> dict:
    row = conn.execute("SELECT * FROM pending_actions WHERE code = ?", (code,)).fetchone()
    if row is None:
        raise NotFound("Không có đề xuất thao tác này.", details={"code": code})
    return _to_dict(row)


def list_for(conn, username: str, status: str | None = None) -> list[dict]:
    sql, args = "SELECT * FROM pending_actions WHERE approver = ?", [username]
    if status:
        sql += " AND status = ?"
        args.append(status)
    return [_to_dict(r) for r in conn.execute(sql + " ORDER BY id DESC LIMIT 100", args)]


def reject(conn, code: str, *, user: AIUser, now: datetime) -> dict:
    with write_tx(conn):
        row = _load_for(conn, code, user)
        if row["status"] != "PENDING":
            raise Conflict("Đề xuất không còn chờ xác nhận.", code="INVALID_STATE", details={"status": row["status"]})
        conn.execute("UPDATE pending_actions SET status='REJECTED', decided_at=? WHERE code=?", (to_db(now), code))
    return get(conn, code)


def confirm(conn, core: CoreClient, code: str, *, user: AIUser, now: datetime) -> dict:
    with write_tx(conn):
        row = _load_for(conn, code, user)
        status = row["status"]
        if status == "PENDING" and from_db(row["expires_at"]) <= now:
            conn.execute("UPDATE pending_actions SET status='EXPIRED', decided_at=? WHERE code=?", (to_db(now), code))
            status = "EXPIRED"
        if status in ("PENDING", "FAILED"):
            conn.execute("UPDATE pending_actions SET status='EXECUTING', decided_at=? WHERE code=?",
                         (to_db(now), code))
    if status == "EXECUTED":
        return _to_dict(row)  # bấm lại sau khi đã ghi: trả kết quả cũ, không ghi lần hai
    if status not in ("PENDING", "FAILED"):
        raise Conflict(_STATE_MESSAGES.get(status, "Đề xuất không còn xác nhận được."),
                       code="INVALID_STATE", details={"status": status})

    body = loads(row["body_json"])
    rule = check_write(row["method"], row["path"], body)
    try:
        resp = core.write(row["method"], row["path"], user.token, body, idempotency_key=code)
    except CoreUnavailable as exc:
        ambiguous = exc.details.get("reason") == "TIMEOUT" and not rule.retry_safe
        _finish(conn, code, "OUTCOME_UNKNOWN" if ambiguous else "FAILED", error=_err(exc))
        if ambiguous:
            raise Conflict("Không rõ hệ thống nghiệp vụ đã ghi hay chưa. Kiểm tra trên cổng nội bộ trước khi làm lại.",
                           code="OUTCOME_UNKNOWN", details={"code": code}) from exc
        raise
    except (CoreError, Unauthorized) as exc:
        _finish(conn, code, "FAILED", error=_err(exc))
        raise
    _finish(conn, code, "EXECUTED", result=resp.data)
    return get(conn, code)


_STATE_MESSAGES = {
    "EXECUTING": "Đề xuất đang được thực hiện.",
    "OUTCOME_UNKNOWN": "Chưa rõ kết quả lần thực hiện trước. Kiểm tra trên cổng nội bộ.",
    "REJECTED": "Đề xuất đã bị từ chối.",
    "EXPIRED": "Đề xuất đã hết hạn. Chạy lại tính năng AI để tạo đề xuất mới.",
}


def _load_for(conn, code: str, user: AIUser):
    row = conn.execute("SELECT * FROM pending_actions WHERE code = ?", (code,)).fetchone()
    if row is None:
        raise NotFound("Không có đề xuất thao tác này.", details={"code": code})
    if row["approver"] != user.username:
        raise Forbidden("Bạn không phải người được giao xác nhận đề xuất này.")
    return row


def _finish(conn, code: str, status: str, *, result=None, error=None) -> None:
    with write_tx(conn):
        conn.execute("UPDATE pending_actions SET status=?, result_json=?, error_json=? WHERE code=?",
                     (status, dumps(result) if result is not None else None,
                      dumps(error) if error is not None else None, code))


def _err(exc: AIError) -> dict:
    return {"code": exc.code, "message": exc.message, "details": exc.details}


def _to_dict(row) -> dict:
    return {
        "code": row["code"], "feature": row["feature"], "subject_ref": row["subject_ref"],
        "method": row["method"], "path": row["path"], "body": loads(row["body_json"]),
        "before": loads(row["before_json"]), "after": loads(row["after_json"]), "summary": row["summary"],
        "approver": row["approver"], "status": row["status"], "result": loads(row["result_json"]),
        "error": loads(row["error_json"]), "created_by": row["created_by"], "created_at": row["created_at"],
        "expires_at": row["expires_at"], "decided_at": row["decided_at"],
    }
