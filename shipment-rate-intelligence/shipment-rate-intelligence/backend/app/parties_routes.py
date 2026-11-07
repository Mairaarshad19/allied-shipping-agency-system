from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, model_validator

from .read_models import json_safe
from .sessions import SessionClaims

router = APIRouter()
PartyType = Literal["client", "carrier", "shipper", "consignee", "agent", "supplier", "shipping_line"]


class PartyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    types: list[PartyType] = Field(min_length=1)
    phone: str | None = Field(default=None, max_length=100)
    email: str | None = Field(default=None, max_length=320)
    notes: str | None = Field(default=None, max_length=5000)

    @model_validator(mode="after")
    def validate_name_and_types(self):
        if not self.name.strip():
            raise ValueError("Name cannot be empty.")
        if len(set(self.types)) != len(self.types):
            raise ValueError("Party types must be unique.")
        return self


class PartyPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=300)
    types: list[PartyType] | None = Field(default=None, min_length=1)
    phone: str | None = Field(default=None, max_length=100)
    email: str | None = Field(default=None, max_length=320)
    notes: str | None = Field(default=None, max_length=5000)

    @model_validator(mode="after")
    def validate_changes(self):
        if not self.model_fields_set:
            raise ValueError("At least one party field must be supplied.")
        if self.name is not None and not self.name.strip():
            raise ValueError("Name cannot be empty.")
        if self.types is not None and len(set(self.types)) != len(self.types):
            raise ValueError("Party types must be unique.")
        return self


def _context(request: Request) -> tuple[object, SessionClaims]:
    return request.app.state.database, request.state.session


@router.get("/parties")
def list_parties(
    request: Request,
    type: PartyType | None = None,
    q: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    db, claims = _context(request)
    with db.transaction(org_id=claims.org_id, user_id=claims.user_id) as connection:
        rows = connection.execute(
            """
            SELECT id, name, party_types AS types, phone, email, notes, is_active, created_at, updated_at
            FROM parties
            WHERE org_id = %s AND deleted_at IS NULL
              AND (%s::text IS NULL OR party_types @> ARRAY[%s]::text[])
              AND (%s::text IS NULL OR lower(name) LIKE '%%' || lower(%s) || '%%')
            ORDER BY lower(name), id
            LIMIT %s OFFSET %s
            """,
            (claims.org_id, type, type, q, q, limit, offset),
        ).fetchall()
    return JSONResponse(content=json_safe({"items": rows, "limit": limit, "offset": offset}))


def _duplicate_name(connection, org_id: UUID, name: str, party_id: UUID | None = None) -> bool:
    return connection.execute(
        """
        SELECT 1 FROM parties
        WHERE org_id = %s AND deleted_at IS NULL
          AND lower(btrim(name)) = lower(btrim(%s))
          AND (%s::uuid IS NULL OR id <> %s)
        LIMIT 1
        """,
        (org_id, name, party_id, party_id),
    ).fetchone() is not None


@router.post("/parties", status_code=201)
def create_party(body: PartyCreate, request: Request):
    db, claims = _context(request)
    with db.transaction(
        org_id=claims.org_id,
        user_id=claims.user_id,
        request_id=request.headers.get("X-Request-Id"),
    ) as connection:
        if _duplicate_name(connection, claims.org_id, body.name):
            raise HTTPException(
                status_code=409,
                detail="A party with this name already exists. Choose a different name.",
                headers={"X-Duplicate-Name": "true"},
            )
        row = connection.execute(
            """
            INSERT INTO parties (org_id, name, party_types, phone, email, notes)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id, name, party_types AS types, phone, email, notes, is_active, created_at, updated_at
            """,
            (claims.org_id, body.name.strip(), body.types, body.phone, body.email, body.notes),
        ).fetchone()
    return JSONResponse(status_code=201, content=json_safe(dict(row)))


@router.patch("/parties/{party_id}")
def update_party(party_id: UUID, body: PartyPatch, request: Request):
    db, claims = _context(request)
    values = body.model_dump(exclude_unset=True)
    if "name" in values and values["name"] is not None:
        values["name"] = values["name"].strip()
    with db.transaction(
        org_id=claims.org_id,
        user_id=claims.user_id,
        request_id=request.headers.get("X-Request-Id"),
    ) as connection:
        current = connection.execute(
            "SELECT id FROM parties WHERE org_id = %s AND id = %s AND deleted_at IS NULL FOR UPDATE",
            (claims.org_id, party_id),
        ).fetchone()
        if current is None:
            raise HTTPException(status_code=404, detail="Party not found.")
        if "name" in values and _duplicate_name(connection, claims.org_id, values["name"], party_id):
            raise HTTPException(
                status_code=409,
                detail="A party with this name already exists. Choose a different name.",
                headers={"X-Duplicate-Name": "true"},
            )
        fields = {"name": "name", "types": "party_types", "phone": "phone", "email": "email", "notes": "notes"}
        assignments = [f"{fields[key]} = %s" for key in values]
        row = connection.execute(
            f"""
            UPDATE parties SET {", ".join(assignments)}, updated_at = now()
            WHERE org_id = %s AND id = %s AND deleted_at IS NULL
            RETURNING id, name, party_types AS types, phone, email, notes, is_active, created_at, updated_at
            """,
            (*values.values(), claims.org_id, party_id),
        ).fetchone()
    return JSONResponse(content=json_safe(dict(row)))


@router.get("/lookups")
def get_lookups(request: Request):
    db, claims = _context(request)
    with db.transaction(org_id=claims.org_id, user_id=claims.user_id) as connection:
        organization = connection.execute(
            "SELECT base_currency, job_prefix FROM organizations WHERE id = %s",
            (claims.org_id,),
        ).fetchone()
        charge_types = connection.execute(
            "SELECT code, name FROM charge_types WHERE org_id = %s AND is_active ORDER BY code",
            (claims.org_id,),
        ).fetchall()
        document_types = connection.execute(
            """
            SELECT code, name, required_import, required_export
            FROM document_types WHERE org_id = %s AND is_active ORDER BY code
            """,
            (claims.org_id,),
        ).fetchall()
        event_types = connection.execute(
            "SELECT code, name FROM event_types WHERE org_id = %s AND is_active ORDER BY code",
            (claims.org_id,),
        ).fetchall()
        reminder_rules = connection.execute(
            "SELECT code, enabled, params FROM reminder_rules WHERE org_id = %s ORDER BY code",
            (claims.org_id,),
        ).fetchall()
        exchange_rates = connection.execute(
            """
            SELECT DISTINCT ON (quote) quote AS currency, rate, source, fetched_at
            FROM exchange_rates
            WHERE base = %s
            ORDER BY quote, fetched_at DESC, id DESC
            """,
            (organization["base_currency"],),
        ).fetchall()
    return JSONResponse(content=json_safe({
        "charge_types": charge_types,
        "document_types": document_types,
        "event_types": event_types,
        "reminder_rules": reminder_rules,
        "base_currency": organization["base_currency"],
        "job_number_prefix": organization["job_prefix"],
        "exchange_rates": exchange_rates,
    }))
