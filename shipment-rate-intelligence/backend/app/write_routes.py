import hashlib
import json
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, model_validator

from .read_models import json_safe
from .sessions import SessionClaims

router = APIRouter()


class WriteModel(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class JobCreate(WriteModel):
    client_id: UUID
    mode: Literal["sea", "air", "road"] = "sea"
    direction: Literal["import", "export"] = "import"
    origin: str | None = Field(default=None, max_length=200)
    destination: str | None = Field(default=None, max_length=200)
    pol: str | None = Field(default=None, max_length=200)
    pod: str | None = Field(default=None, max_length=200)
    legacy_booking_id: str | None = Field(default=None, max_length=200)
    shipper_name: str | None = Field(default=None, max_length=200)
    shipping_line_name: str | None = Field(default=None, max_length=200)
    container_count: int | None = None
    container_size: str | None = None

    @model_validator(mode="after")
    def validate_shipping_details(self):
        if self.destination is not None:
            self.destination = self.destination.strip()
            if not self.destination:
                raise ValueError("Destination cannot be blank.")
        if self.container_count is not None and not 1 <= self.container_count <= 999:
            raise ValueError("Container count must be between 1 and 999.")
        if self.container_size is not None:
            self.container_size = self.container_size.strip()
            if self.container_size not in {"20", "40"}:
                raise ValueError("Container size must be 20 or 40.")
        for field in ("shipper_name", "shipping_line_name"):
            value = getattr(self, field)
            if value is not None:
                value = value.strip()
                if not value:
                    raise ValueError("Party names cannot be blank.")
                setattr(self, field, value)
        return self


class JobStatusUpdate(BaseModel):
    status: str

    @model_validator(mode="after")
    def validate_status(self):
        if self.status not in {"in_transit", "at_port", "loaded"}:
            raise ValueError("Status must be in_transit, at_port, or loaded.")
        return self


class JobVesselUpdate(BaseModel):
    vessel_name: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_vessel_name(self):
        self.vessel_name = self.vessel_name.strip()
        if not self.vessel_name:
            raise ValueError("Vessel name cannot be blank.")
        return self


class JobOperationsUpdate(BaseModel):
    bl_status: Literal["draft", "checking_copy", "bl_confirmed"] | None = None
    gp_shared: bool | None = None
    bank_certificate_status: Literal["received", "delivered"] | None = None

    @model_validator(mode="after")
    def validate_changes(self):
        if not self.model_fields_set:
            raise ValueError("Supply at least one operations field.")
        if "gp_shared" in self.model_fields_set and self.gp_shared is None:
            raise ValueError("GP shared must be true or false.")
        return self


class JobPatch(WriteModel):
    version: int = Field(ge=1)
    origin: str | None = Field(default=None, max_length=200)
    destination: str | None = Field(default=None, max_length=200)
    pol: str | None = Field(default=None, max_length=200)
    pod: str | None = Field(default=None, max_length=200)
    operational_status: (
        Literal["new", "booked", "in_transit", "at_port", "arrived", "delivered", "closed", "cancelled"] | None
    ) = None
    notes: str | None = Field(default=None, max_length=5000)

    @model_validator(mode="after")
    def require_change(self):
        if not any(getattr(self, name) is not None for name in (
            "origin", "destination", "pol", "pod", "operational_status", "notes"
        )):
            raise ValueError("At least one job field must be supplied")
        return self


class ReferenceCreate(WriteModel):
    reference_type: Literal["legacy_booking_id", "bl_number", "shipping_line_booking_ref", "cro_ref", "other"]
    reference_value: str = Field(min_length=1, max_length=200)


class ContainerCreate(WriteModel):
    size_type: Literal["20", "40", "40HC", "other"]
    container_number: str | None = Field(default=None, max_length=20)
    seal_number: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=2000)


class ContainerPatch(WriteModel):
    container_number: str | None = Field(default=None, max_length=20)
    seal_number: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def require_change(self):
        if not any(getattr(self, name) is not None for name in ("container_number", "seal_number", "notes")):
            raise ValueError("At least one container field must be supplied")
        return self


class VoyageCreate(WriteModel):
    carrier_id: UUID | None = None
    vessel_name: str | None = Field(default=None, max_length=200)
    voyage_number: str | None = Field(default=None, max_length=100)
    pol: str | None = Field(default=None, max_length=200)
    pod: str | None = Field(default=None, max_length=200)
    etd: datetime | None = None
    eta: datetime | None = None


class EventCreate(WriteModel):
    event_type: str = Field(min_length=1, max_length=100)
    occurred_at: datetime
    container_id: UUID | None = None
    voyage_id: UUID | None = None
    notes: str | None = Field(default=None, max_length=5000)


class EventCorrection(EventCreate):
    pass


class ChargeCreate(WriteModel):
    charge_code: str = Field(min_length=1, max_length=100)
    side: Literal["buy", "sell"]
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    unit_amount: Decimal = Field(ge=0, max_digits=18, decimal_places=4)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    party_id: UUID | None = None
    description: str | None = Field(default=None, max_length=500)
    status: Literal["estimate", "confirmed"] = "estimate"
    container_id: UUID | None = None
    voyage_id: UUID | None = None
    notes: str | None = Field(default=None, max_length=2000)


class ChargePatch(WriteModel):
    version: int = Field(ge=1)
    quantity: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=4)
    unit_amount: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=4)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    status: Literal["estimate", "confirmed"] | None = None
    description: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def require_change(self):
        if not any(getattr(self, name) is not None for name in ("quantity", "unit_amount", "currency", "status", "description")):
            raise ValueError("At least one charge field must be supplied")
        return self


class ExchangeRateCreate(WriteModel):
    base: str = Field(pattern=r"^[A-Z]{3}$")
    quote: str = Field(pattern=r"^[A-Z]{3}$")
    rate: Decimal = Field(gt=0, max_digits=18, decimal_places=8)
    fetched_at: datetime | None = None

    @model_validator(mode="after")
    def currencies_must_differ(self):
        if self.base == self.quote:
            raise ValueError("Base and quote currencies must differ")
        return self


def _context(request: Request):
    claims: SessionClaims = request.state.session
    return request.app.state.database, claims


def _transaction(db, claims: SessionClaims, request: Request, reason: str | None):
    return db.transaction(
        org_id=claims.org_id,
        user_id=claims.user_id,
        change_reason=reason,
        request_id=request.headers.get("X-Request-Id"),
    )


def _request_hash(request: Request, body: BaseModel) -> str:
    payload = {"path": request.url.path, "body": body.model_dump(mode="json")}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _idempotency_start(connection, claims: SessionClaims, request: Request, key: str, body: BaseModel):
    if not 8 <= len(key) <= 128:
        raise HTTPException(status_code=400, detail="Idempotency-Key must be 8 to 128 characters.")
    request_hash = _request_hash(request, body)
    inserted = connection.execute(
        """
        INSERT INTO idempotency_keys (org_id, key, user_id, request_hash)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (org_id, key) DO NOTHING
        RETURNING key
        """,
        (claims.org_id, key, claims.user_id, request_hash),
    ).fetchone()
    if inserted:
        return None
    prior = connection.execute(
        "SELECT user_id, request_hash, response_status, response_body "
        "FROM idempotency_keys WHERE org_id = %s AND key = %s FOR UPDATE",
        (claims.org_id, key),
    ).fetchone()
    if prior is None or prior["request_hash"] != request_hash or prior["user_id"] != claims.user_id:
        raise HTTPException(status_code=409, detail="This idempotency key was already used for a different request.")
    if prior["response_status"] is None or prior["response_body"] is None:
        raise HTTPException(status_code=409, detail="The original request is still being processed.")
    return JSONResponse(
        status_code=prior["response_status"],
        content=json_safe(prior["response_body"]),
    )


def _idempotency_finish(connection, claims: SessionClaims, key: str, status: int, body: dict[str, Any]) -> None:
    connection.execute(
        "UPDATE idempotency_keys SET response_status = %s, response_body = %s "
        "WHERE org_id = %s AND key = %s AND user_id = %s",
        (status, json.dumps(json_safe(body)), claims.org_id, key, claims.user_id),
    )


def _job(connection, org_id: UUID, job_id: UUID, lock: bool = False):
    suffix = " FOR UPDATE" if lock else ""
    row = connection.execute(
        "SELECT id, version FROM jobs WHERE org_id = %s AND id = %s AND deleted_at IS NULL" + suffix,
        (org_id, job_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return row


def _find_or_create_party(connection, org_id: UUID, name: str, party_type: str):
    return connection.execute(
        """
        INSERT INTO parties AS existing_party (org_id, name, party_types)
        VALUES (%s, %s, ARRAY[%s]::text[])
        ON CONFLICT (org_id, lower(name)) WHERE deleted_at IS NULL
        DO UPDATE SET party_types = (
            SELECT array_agg(DISTINCT party_type ORDER BY party_type)
            FROM unnest(existing_party.party_types || EXCLUDED.party_types) AS party_types(party_type)
        )
        RETURNING id
        """,
        (org_id, name, party_type),
    ).fetchone()["id"]


def _link_job_party(connection, org_id: UUID, job_id: UUID, party_id: UUID, role: str):
    connection.execute(
        """
        INSERT INTO job_parties (org_id, job_id, party_id, role)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (job_id, party_id, role) DO NOTHING
        """,
        (org_id, job_id, party_id, role),
    )


def _outbox(connection, org_id: UUID, event_type: str, aggregate_type: str, aggregate_id: UUID, payload: dict[str, Any]):
    connection.execute(
        "INSERT INTO outbox_events (org_id, event_type, aggregate_type, aggregate_id, payload) "
        "VALUES (%s, %s, %s, %s, %s)",
        (org_id, event_type, aggregate_type, aggregate_id, json.dumps(json_safe(payload))),
    )


def _created(connection, claims: SessionClaims, key: str, body: dict[str, Any]):
    _idempotency_finish(connection, claims, key, 201, body)
    return JSONResponse(status_code=201, content=json_safe(body))


@router.post("/jobs", status_code=201)
def create_job(
    body: JobCreate,
    request: Request,
    idempotency_key: str = Header(alias="Idempotency-Key"),
):
    db, claims = _context(request)
    with _transaction(db, claims, request, body.reason) as connection:
        replay = _idempotency_start(connection, claims, request, idempotency_key, body)
        if replay is not None:
            return replay
        client = connection.execute(
            "SELECT id FROM parties WHERE org_id = %s AND id = %s AND deleted_at IS NULL AND is_active",
            (claims.org_id, body.client_id),
        ).fetchone()
        if client is None:
            raise HTTPException(status_code=404, detail="Client not found.")
        row = connection.execute(
            """
            INSERT INTO jobs (
                org_id, client_id, mode, direction, origin, destination, pol, pod,
                operational_status, container_count, container_size, created_by
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'at_port', %s, %s, %s)
            RETURNING id, job_number, version, operational_status, financial_status
            """,
            (
                claims.org_id, body.client_id, body.mode, body.direction, body.origin,
                body.destination, body.pol, body.pod, body.container_count,
                body.container_size, claims.user_id,
            ),
        ).fetchone()
        if body.shipper_name:
            shipper_id = _find_or_create_party(connection, claims.org_id, body.shipper_name, "shipper")
            _link_job_party(connection, claims.org_id, row["id"], shipper_id, "shipper")
        if body.shipping_line_name:
            shipping_line_id = _find_or_create_party(
                connection, claims.org_id, body.shipping_line_name, "shipping_line"
            )
            _link_job_party(connection, claims.org_id, row["id"], shipping_line_id, "shipping_line")
        connection.execute(
            "INSERT INTO job_operations (org_id, job_id) VALUES (%s, %s)",
            (claims.org_id, row["id"]),
        )
        if body.legacy_booking_id:
            connection.execute(
                "INSERT INTO job_references (org_id, job_id, reference_type, reference_value) "
                "VALUES (%s, %s, 'legacy_booking_id', %s)",
                (claims.org_id, row["id"], body.legacy_booking_id),
            )
        _outbox(connection, claims.org_id, "job.created", "job", row["id"], {"job_number": row["job_number"]})
        return _created(connection, claims, idempotency_key, dict(row))


@router.put("/jobs/{job_id}/operations")
def update_job_operations(job_id: UUID, body: JobOperationsUpdate, request: Request):
    db, claims = _context(request)
    values = body.model_dump(exclude_unset=True)
    with _transaction(db, claims, request, None) as connection:
        _job(connection, claims.org_id, job_id, lock=True)
        connection.execute(
            "INSERT INTO job_operations (org_id, job_id) VALUES (%s, %s) ON CONFLICT (org_id, job_id) DO NOTHING",
            (claims.org_id, job_id),
        )
        assignments = [f"{column} = %s" for column in values]
        row = connection.execute(
            f"""
            UPDATE job_operations
            SET {', '.join(assignments)}
            WHERE org_id = %s AND job_id = %s
            RETURNING bl_status, gp_shared, bank_certificate_status
            """,
            (*values.values(), claims.org_id, job_id),
        ).fetchone()
    return JSONResponse(content=json_safe(dict(row)))


@router.patch("/jobs/{job_id}")
def update_job(job_id: UUID, body: JobPatch, request: Request):
    db, claims = _context(request)
    values = body.model_dump(exclude={"reason", "version"}, exclude_unset=True)
    columns = {
        "origin": "origin",
        "destination": "destination",
        "pol": "pol",
        "pod": "pod",
        "operational_status": "operational_status",
        "notes": "cargo_description",
    }
    assignments = [f"{columns[field]} = %s" for field in values]
    assignments.extend(("version = version + 1", "updated_at = now()"))
    with _transaction(db, claims, request, body.reason) as connection:
        _job(connection, claims.org_id, job_id, lock=True)
        row = connection.execute(
            f"UPDATE jobs SET {', '.join(assignments)} "
            "WHERE org_id = %s AND id = %s AND version = %s "
            "RETURNING id, job_number, version, operational_status, financial_status",
            (*values.values(), claims.org_id, job_id, body.version),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=409, detail="The job was changed by someone else. Reload and try again.")
        _outbox(connection, claims.org_id, "job.updated", "job", job_id, {"version": row["version"]})
    return JSONResponse(content=json_safe(dict(row)))


@router.patch("/jobs/{job_id}/status")
def update_job_status(job_id: UUID, body: JobStatusUpdate, request: Request):
    db, claims = _context(request)
    status = "closed" if body.status == "loaded" else body.status
    with _transaction(db, claims, request, None) as connection:
        _job(connection, claims.org_id, job_id, lock=True)
        row = connection.execute(
            """
            UPDATE jobs
            SET operational_status = %s, version = version + 1
            WHERE org_id = %s AND id = %s
            RETURNING id, job_number, version, operational_status
            """,
            (status, claims.org_id, job_id),
        ).fetchone()
        _outbox(connection, claims.org_id, "job.status.updated", "job", job_id, {"status": status})
    return JSONResponse(content=json_safe(dict(row)))


@router.patch("/jobs/{job_id}/vessel")
def update_job_vessel(job_id: UUID, body: JobVesselUpdate, request: Request):
    db, claims = _context(request)
    with _transaction(db, claims, request, None) as connection:
        _job(connection, claims.org_id, job_id, lock=True)
        voyage = connection.execute(
            """
            SELECT id FROM voyages
            WHERE org_id = %s AND job_id = %s
            ORDER BY created_at DESC, id DESC
            LIMIT 1
            FOR UPDATE
            """,
            (claims.org_id, job_id),
        ).fetchone()
        if voyage is None:
            row = connection.execute(
                """
                INSERT INTO voyages (org_id, job_id, vessel_name)
                VALUES (%s, %s, %s)
                RETURNING id, vessel_name
                """,
                (claims.org_id, job_id, body.vessel_name),
            ).fetchone()
        else:
            row = connection.execute(
                """
                UPDATE voyages SET vessel_name = %s
                WHERE org_id = %s AND id = %s
                RETURNING id, vessel_name
                """,
                (body.vessel_name, claims.org_id, voyage["id"]),
            ).fetchone()
        _outbox(connection, claims.org_id, "job.vessel.updated", "job", job_id, dict(row))
    return JSONResponse(content=json_safe(dict(row)))


@router.post("/jobs/{job_id}/references", status_code=201)
def create_reference(
    job_id: UUID,
    body: ReferenceCreate,
    request: Request,
    idempotency_key: str = Header(alias="Idempotency-Key"),
):
    db, claims = _context(request)
    with _transaction(db, claims, request, body.reason) as connection:
        _job(connection, claims.org_id, job_id)
        replay = _idempotency_start(connection, claims, request, idempotency_key, body)
        if replay is not None:
            return replay
        row = connection.execute(
            """
            INSERT INTO job_references (org_id, job_id, reference_type, reference_value)
            VALUES (%s, %s, %s, %s)
            RETURNING id, reference_type, reference_value, created_at
            """,
            (claims.org_id, job_id, body.reference_type, body.reference_value),
        ).fetchone()
        _outbox(connection, claims.org_id, "job.reference.created", "job", job_id, dict(row))
        return _created(connection, claims, idempotency_key, dict(row))


@router.post("/jobs/{job_id}/containers", status_code=201)
def create_container(
    job_id: UUID,
    body: ContainerCreate,
    request: Request,
    idempotency_key: str = Header(alias="Idempotency-Key"),
):
    db, claims = _context(request)
    with _transaction(db, claims, request, body.reason) as connection:
        _job(connection, claims.org_id, job_id)
        replay = _idempotency_start(connection, claims, request, idempotency_key, body)
        if replay is not None:
            return replay
        row = connection.execute(
            """
            INSERT INTO containers (org_id, job_id, size_type, container_number, seal_number, notes)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id, size_type, container_number, seal_number, notes
            """,
            (claims.org_id, job_id, body.size_type, body.container_number, body.seal_number, body.notes),
        ).fetchone()
        _outbox(connection, claims.org_id, "job.container.created", "job", job_id, dict(row))
        return _created(connection, claims, idempotency_key, dict(row))


@router.patch("/containers/{container_id}")
def update_container(container_id: UUID, body: ContainerPatch, request: Request):
    db, claims = _context(request)
    values = body.model_dump(exclude={"reason"}, exclude_unset=True)
    assignments = [f"{field} = %s" for field in values]
    assignments.append("updated_at = now()")
    with _transaction(db, claims, request, body.reason) as connection:
        row = connection.execute(
            f"UPDATE containers SET {', '.join(assignments)} "
            "WHERE org_id = %s AND id = %s RETURNING id, job_id, container_number, seal_number, notes",
            (*values.values(), claims.org_id, container_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Container not found.")
        _outbox(connection, claims.org_id, "job.container.updated", "job", row["job_id"], dict(row))
    return JSONResponse(content=json_safe(dict(row)))


@router.post("/jobs/{job_id}/voyages", status_code=201)
def create_voyage(
    job_id: UUID,
    body: VoyageCreate,
    request: Request,
    idempotency_key: str = Header(alias="Idempotency-Key"),
):
    db, claims = _context(request)
    with _transaction(db, claims, request, body.reason) as connection:
        _job(connection, claims.org_id, job_id)
        replay = _idempotency_start(connection, claims, request, idempotency_key, body)
        if replay is not None:
            return replay
        if body.carrier_id and connection.execute(
            "SELECT 1 FROM parties WHERE org_id = %s AND id = %s AND deleted_at IS NULL",
            (claims.org_id, body.carrier_id),
        ).fetchone() is None:
            raise HTTPException(status_code=404, detail="Carrier not found.")
        row = connection.execute(
            """
            INSERT INTO voyages (org_id, job_id, carrier_id, vessel_name, voyage_number, pol, pod, etd, eta)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id, vessel_name, voyage_number, pol, pod, etd, eta
            """,
            (claims.org_id, job_id, body.carrier_id, body.vessel_name, body.voyage_number, body.pol, body.pod, body.etd, body.eta),
        ).fetchone()
        _outbox(connection, claims.org_id, "job.voyage.created", "job", job_id, dict(row))
        return _created(connection, claims, idempotency_key, dict(row))


def _require_event_type(connection, org_id: UUID, event_type: str) -> None:
    if connection.execute(
        "SELECT 1 FROM event_types WHERE org_id = %s AND code = %s AND is_active",
        (org_id, event_type),
    ).fetchone() is None:
        raise HTTPException(status_code=422, detail="Event type is not available for this organization.")


def _optional_job_child(connection, org_id: UUID, table: str, child_id: UUID | None, job_id: UUID):
    if child_id is None:
        return
    row = connection.execute(
        f"SELECT 1 FROM {table} WHERE org_id = %s AND id = %s AND job_id = %s",
        (org_id, child_id, job_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=f"{table[:-1].capitalize()} not found.")


@router.post("/jobs/{job_id}/events", status_code=201)
def create_event(
    job_id: UUID,
    body: EventCreate,
    request: Request,
    idempotency_key: str = Header(alias="Idempotency-Key"),
):
    db, claims = _context(request)
    with _transaction(db, claims, request, body.reason) as connection:
        _job(connection, claims.org_id, job_id)
        replay = _idempotency_start(connection, claims, request, idempotency_key, body)
        if replay is not None:
            return replay
        _require_event_type(connection, claims.org_id, body.event_type)
        _optional_job_child(connection, claims.org_id, "containers", body.container_id, job_id)
        _optional_job_child(connection, claims.org_id, "voyages", body.voyage_id, job_id)
        row = connection.execute(
            """
            INSERT INTO shipment_events
                (org_id, job_id, container_id, voyage_id, event_type, occurred_at, recorded_by, source, notes)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'manual', %s)
            RETURNING id, event_type, occurred_at, recorded_at, source, notes
            """,
            (claims.org_id, job_id, body.container_id, body.voyage_id, body.event_type,
             body.occurred_at, claims.user_id, body.notes),
        ).fetchone()
        _outbox(connection, claims.org_id, "shipment.event.created", "job", job_id, dict(row))
        return _created(connection, claims, idempotency_key, dict(row))


@router.post("/events/{event_id}/correct", status_code=201)
def correct_event(
    event_id: UUID,
    body: EventCorrection,
    request: Request,
    idempotency_key: str = Header(alias="Idempotency-Key"),
):
    db, claims = _context(request)
    with _transaction(db, claims, request, body.reason) as connection:
        original = connection.execute(
            "SELECT id, job_id, container_id, voyage_id FROM shipment_events WHERE org_id = %s AND id = %s",
            (claims.org_id, event_id),
        ).fetchone()
        if original is None:
            raise HTTPException(status_code=404, detail="Event not found.")
        replay = _idempotency_start(connection, claims, request, idempotency_key, body)
        if replay is not None:
            return replay
        _require_event_type(connection, claims.org_id, body.event_type)
        container_id = body.container_id or original["container_id"]
        voyage_id = body.voyage_id or original["voyage_id"]
        _optional_job_child(connection, claims.org_id, "containers", container_id, original["job_id"])
        _optional_job_child(connection, claims.org_id, "voyages", voyage_id, original["job_id"])
        row = connection.execute(
            """
            INSERT INTO shipment_events
                (org_id, job_id, container_id, voyage_id, event_type, occurred_at, recorded_by,
                 source, notes, corrects_event_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'manual', %s, %s)
            RETURNING id, event_type, occurred_at, recorded_at, source, notes, corrects_event_id
            """,
            (claims.org_id, original["job_id"], container_id, voyage_id, body.event_type,
             body.occurred_at, claims.user_id, body.notes, event_id),
        ).fetchone()
        _outbox(connection, claims.org_id, "shipment.event.corrected", "job", original["job_id"], dict(row))
        return _created(connection, claims, idempotency_key, dict(row))


@router.post("/jobs/{job_id}/charges", status_code=201)
def create_charge(
    job_id: UUID,
    body: ChargeCreate,
    request: Request,
    idempotency_key: str = Header(alias="Idempotency-Key"),
):
    db, claims = _context(request)
    amount = (body.quantity * body.unit_amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    with _transaction(db, claims, request, body.reason) as connection:
        _job(connection, claims.org_id, job_id)
        replay = _idempotency_start(connection, claims, request, idempotency_key, body)
        if replay is not None:
            return replay
        charge_type = connection.execute(
            "SELECT id FROM charge_types WHERE org_id = %s AND code = %s AND is_active",
            (claims.org_id, body.charge_code),
        ).fetchone()
        if charge_type is None:
            raise HTTPException(status_code=422, detail="Charge type is not available for this organization.")
        if body.party_id and connection.execute(
            "SELECT 1 FROM parties WHERE org_id = %s AND id = %s AND deleted_at IS NULL",
            (claims.org_id, body.party_id),
        ).fetchone() is None:
            raise HTTPException(status_code=404, detail="Charge party not found.")
        _optional_job_child(connection, claims.org_id, "containers", body.container_id, job_id)
        _optional_job_child(connection, claims.org_id, "voyages", body.voyage_id, job_id)
        row = connection.execute(
            """
            INSERT INTO job_charges
                (org_id, job_id, charge_type_id, side, party_id, description, quantity,
                 unit_amount, amount, currency, status, container_id, voyage_id, notes, created_by)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id, side, description, quantity, unit_amount, amount, currency, amount_base,
                      exchange_rate_to_base, status, version, rate_locked_at
            """,
            (claims.org_id, job_id, charge_type["id"], body.side, body.party_id, body.description,
             body.quantity, body.unit_amount, amount, body.currency, body.status, body.container_id,
             body.voyage_id, body.notes, claims.user_id),
        ).fetchone()
        _outbox(connection, claims.org_id, "job.charge.created", "job", job_id, dict(row))
        return _created(connection, claims, idempotency_key, dict(row))


@router.patch("/charges/{charge_id}")
def update_charge(charge_id: UUID, body: ChargePatch, request: Request):
    db, claims = _context(request)
    values = body.model_dump(exclude={"reason", "version"}, exclude_unset=True)
    with _transaction(db, claims, request, body.reason) as connection:
        charge = connection.execute(
            "SELECT job_id, version, quantity, unit_amount, currency FROM job_charges "
            "WHERE org_id = %s AND id = %s FOR UPDATE",
            (claims.org_id, charge_id),
        ).fetchone()
        if charge is None:
            raise HTTPException(status_code=404, detail="Charge not found.")
        if connection.execute(
            """
            SELECT 1 FROM invoice_lines l JOIN invoices i ON i.org_id = l.org_id AND i.id = l.invoice_id
            WHERE l.org_id = %s AND l.job_charge_id = %s AND i.status = 'issued'
            """,
            (claims.org_id, charge_id),
        ).fetchone():
            raise HTTPException(status_code=409, detail="An invoiced charge cannot be edited.")
        if charge["version"] != body.version:
            raise HTTPException(status_code=409, detail="The charge was changed by someone else. Reload and try again.")
        quantity = values.get("quantity", charge["quantity"])
        unit_amount = values.get("unit_amount", charge["unit_amount"])
        currency = values.get("currency", charge["currency"])
        amount = (quantity * unit_amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        currency_changed = currency != charge["currency"]
        values["quantity"] = quantity
        values["unit_amount"] = unit_amount
        values["amount"] = amount
        values["currency"] = currency
        if currency_changed:
            values["exchange_rate_to_base"] = None
            values["rate_locked_at"] = None
            values["amount_base"] = None
        assignments = [f"{field} = %s" for field in values]
        assignments.extend(("version = version + 1", "updated_at = now()"))
        row = connection.execute(
            f"UPDATE job_charges SET {', '.join(assignments)} "
            "WHERE org_id = %s AND id = %s AND version = %s "
            "RETURNING id, job_id, side, quantity, unit_amount, amount, currency, amount_base, "
            "status, version, rate_locked_at",
            (*values.values(), claims.org_id, charge_id, body.version),
        ).fetchone()
        _outbox(connection, claims.org_id, "job.charge.updated", "job", row["job_id"], dict(row))
    return JSONResponse(content=json_safe(dict(row)))


@router.post("/charges/{charge_id}/void")
def void_charge(charge_id: UUID, body: WriteModel, request: Request):
    db, claims = _context(request)
    with _transaction(db, claims, request, body.reason) as connection:
        charge = connection.execute(
            "SELECT id, job_id FROM job_charges WHERE org_id = %s AND id = %s FOR UPDATE",
            (claims.org_id, charge_id),
        ).fetchone()
        if charge is None:
            raise HTTPException(status_code=404, detail="Charge not found.")
        issued = connection.execute(
            """
            SELECT 1 FROM invoice_lines l JOIN invoices i ON i.org_id = l.org_id AND i.id = l.invoice_id
            WHERE l.org_id = %s AND l.job_charge_id = %s AND i.status = 'issued'
            """,
            (claims.org_id, charge_id),
        ).fetchone()
        if issued:
            raise HTTPException(status_code=409, detail="An invoiced charge cannot be voided.")
        row = connection.execute(
            "UPDATE job_charges SET status = 'void', version = version + 1, updated_at = now() "
            "WHERE org_id = %s AND id = %s RETURNING id, job_id, status, version",
            (claims.org_id, charge_id),
        ).fetchone()
        _outbox(connection, claims.org_id, "job.charge.voided", "job", charge["job_id"], dict(row))
    return JSONResponse(content=json_safe(dict(row)))


@router.post("/charges/{charge_id}/lock-rate")
def lock_charge_rate(charge_id: UUID, request: Request, body: WriteModel = WriteModel()):
    db, claims = _context(request)
    with _transaction(db, claims, request, body.reason) as connection:
        charge = connection.execute(
            "SELECT id, job_id FROM job_charges WHERE org_id = %s AND id = %s FOR UPDATE",
            (claims.org_id, charge_id),
        ).fetchone()
        if charge is None:
            raise HTTPException(status_code=404, detail="Charge not found.")
        locked = connection.execute(
            "SELECT lock_charge_exchange_rate(%s, now()) AS locked",
            (charge_id,),
        ).fetchone()["locked"]
        if not locked:
            raise HTTPException(status_code=409, detail="No exchange rate for that date.")
        row = connection.execute(
            "SELECT id, exchange_rate_to_base, amount_base, rate_locked_at "
            "FROM job_charges WHERE org_id = %s AND id = %s",
            (claims.org_id, charge_id),
        ).fetchone()
        _outbox(connection, claims.org_id, "job.charge.rate_locked", "job", charge["job_id"], dict(row))
    return JSONResponse(content=json_safe(dict(row)))


@router.post("/exchange-rates", status_code=201)
def create_exchange_rate(
    body: ExchangeRateCreate,
    request: Request,
    idempotency_key: str = Header(alias="Idempotency-Key"),
):
    db, claims = _context(request)
    if claims.role != "owner":
        raise HTTPException(status_code=403, detail="Only owners can add manual exchange rates.")
    with _transaction(db, claims, request, body.reason) as connection:
        replay = _idempotency_start(connection, claims, request, idempotency_key, body)
        if replay is not None:
            return replay
        row = connection.execute(
            """
            INSERT INTO exchange_rates (base, quote, rate, source, fetched_at)
            VALUES (%s, %s, %s, 'manual', coalesce(%s, now()))
            RETURNING id, base, quote, rate, source, fetched_at
            """,
            (body.base, body.quote, body.rate, body.fetched_at),
        ).fetchone()
        connection.execute(
            """
            INSERT INTO audit_log
                (org_id, actor_user_id, action, entity_type, after_data, request_id, reason)
            VALUES (%s, %s, 'insert', 'exchange_rates', %s, nullif(current_setting('app.request_id', true), ''),
                    nullif(current_setting('app.change_reason', true), ''))
            """,
            (claims.org_id, claims.user_id, json.dumps(json_safe(dict(row)))),
        )
        return _created(connection, claims, idempotency_key, dict(row))
