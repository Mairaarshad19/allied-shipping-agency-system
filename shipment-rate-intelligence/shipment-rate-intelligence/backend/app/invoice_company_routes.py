from typing import Annotated

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from .sessions import SessionClaims

router = APIRouter()

INVOICE_COMPANY_FIELDS = (
    "invoice_company_name",
    "invoice_address",
    "invoice_phone",
    "invoice_bank_details",
    "invoice_footer",
)


class InvoiceCompanySettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invoice_company_name: Annotated[str, StringConstraints(max_length=500)]
    invoice_address: Annotated[str, StringConstraints(max_length=500)]
    invoice_phone: Annotated[str, StringConstraints(max_length=500)]
    invoice_bank_details: Annotated[str, StringConstraints(max_length=500)]
    invoice_footer: Annotated[str, StringConstraints(max_length=500)]

    @field_validator("*", mode="before")
    @classmethod
    def trim_values(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip()
        return value


def _settings_response(connection, org_id) -> dict[str, str]:
    rows = connection.execute(
        "SELECT key, value FROM org_settings WHERE org_id = %s AND key = ANY(%s)",
        (org_id, list(INVOICE_COMPANY_FIELDS)),
    ).fetchall()
    values = {row["key"]: row["value"] for row in rows}
    return {
        key: values.get(key, "") if isinstance(values.get(key, ""), str) else str(values[key])
        for key in INVOICE_COMPANY_FIELDS
    }


def _context(request: Request) -> tuple[object, SessionClaims]:
    claims = getattr(request.state, "session", None)
    if claims is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return request.app.state.database, claims


@router.get("/settings/invoice-company")
def get_invoice_company_settings(request: Request):
    db, claims = _context(request)
    with db.transaction(
        org_id=claims.org_id,
        user_id=claims.user_id,
        request_id=request.headers.get("X-Request-Id"),
    ) as connection:
        return _settings_response(connection, claims.org_id)


@router.put("/settings/invoice-company")
def update_invoice_company_settings(body: InvoiceCompanySettings, request: Request):
    db, claims = _context(request)
    with db.transaction(
        org_id=claims.org_id,
        user_id=claims.user_id,
        request_id=request.headers.get("X-Request-Id"),
    ) as connection:
        for key in INVOICE_COMPANY_FIELDS:
            connection.execute(
                """
                INSERT INTO org_settings (org_id, key, value)
                VALUES (%s, %s, to_jsonb(%s::text))
                ON CONFLICT (org_id, key) DO UPDATE SET value = EXCLUDED.value
                """,
                (claims.org_id, key, getattr(body, key)),
            )
        return _settings_response(connection, claims.org_id)
