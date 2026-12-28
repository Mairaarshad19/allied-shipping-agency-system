"""POST /chat/message: understand a message and turn a clear answer into a PROPOSAL.

The chat never writes business data. It only inserts chat_proposals rows; saving happens
through the existing confirm endpoint (apply_chat_proposal), so audit and checks still run.
"""
import json
import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..read_models import json_safe
from ..write_routes import _context, _transaction
from .jobs import MAX_MATCHES, find_jobs, job_facts, load_job, open_items
from .provider import ProviderError, ProviderMessage, ProviderResult, get_provider
from .search import current_info_query, search_public_web
from .settings import chat_provider_name, jina_api_key
from .validation import ACTION_WHITELIST, APPLY_SUPPORTED, Question, Valid, validate_proposal

logger = logging.getLogger(__name__)
router = APIRouter()

NOT_SET_UP = "Chat is not set up."
UNAVAILABLE = "The chat assistant is unavailable right now. Nothing was saved."
ASK_JOB = "Which job is this about? Give a job number, booking ID, container number or client name."
HISTORY_LIMIT = 6


def _provider_failure_reply(error: ProviderError | None) -> str:
    if error is None:
        return UNAVAILABLE
    provider = error.service_name or {
        "grok": "Grok",
        "xai": "Grok",
        "ollama": "Ollama",
    }.get(chat_provider_name(), "Gemini")
    if error.transient or error.http_status in {408, 429, 500, 502, 503, 504}:
        return (
            f"{provider} is temporarily busy or slow. Please try again in a minute. "
            f"No shipment changes were made. If this keeps happening, check {provider} availability and quota."
        )
    if error.http_status in {401, 403}:
        return f"{provider} rejected the API credentials or access. Ask the system owner to check the API key and project access. No shipment changes were made."
    if error.http_status == 404:
        return f"The configured {provider} model is not available. Ask the system owner to set an active model ID and restart the backend. No shipment changes were made."
    if error.http_status == 400:
        return f"{provider} rejected the request configuration. Ask the system owner to check the backend settings. No shipment changes were made."
    if provider == "Ollama" and error.http_status is None:
        return "Ollama is not reachable. Start Ollama and make sure the configured model is installed. No shipment changes were made."
    if error.service_name and error.http_status is None:
        return f"{provider} is not configured. Ask the system owner to check the backend settings. No shipment changes were made."
    return UNAVAILABLE


class ChatMessageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=2000)
    session_id: UUID | None = None
    job_id: UUID | None = None

    @field_validator("text")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text must not be blank")
        return value.strip()


def _reply(status_code: int, status: str, reply: str, session_id: UUID | None, job: dict[str, Any] | None = None,
           proposal: dict[str, Any] | None = None) -> JSONResponse:
    body: dict[str, Any] = {"status": status, "reply": reply, "session_id": session_id, "job": job, "proposal": proposal}
    return JSONResponse(status_code=status_code, content=json_safe(body))


def _store(connection, org_id: UUID, session_id: UUID, role: str, content: str, payload: dict[str, Any] | None = None) -> UUID:
    return connection.execute(
        "INSERT INTO chat_messages (org_id, session_id, role, content, tool_payload) "
        "VALUES (%s, %s, %s, %s, %s) RETURNING id",
        (org_id, session_id, role, content, Jsonb(json_safe(payload)) if payload is not None else None),
    ).fetchone()["id"]


def _job_view(connection, org_id: UUID, job: dict[str, Any]) -> dict[str, Any]:
    return {"id": job["id"], "job_number": job["job_number"], **open_items(connection, org_id, job["id"])}


def _next_question(view: dict[str, Any]) -> str:
    """Ask only for what is missing, from the job's open reminders and missing documents."""
    if view["open_reminders"]:
        return f"{view['job_number']}: {view['open_reminders'][0]} What is the update?"
    if view["missing_documents"]:
        return f"{view['job_number']}: still missing {view['missing_documents'][0]}. Do you have an update on it?"
    return f"What happened on {view['job_number']}?"


@router.post("/chat/message")
def chat_message(body: ChatMessageIn, request: Request):
    db, claims = _context(request)
    provider = get_provider()
    if provider is None:
        return _reply(503, "not_set_up", NOT_SET_UP, None)

    # Step 1: session, job from the request or session, store the user message.
    with _transaction(db, claims, request, "Chat message") as connection:
        if body.session_id is not None:
            session = connection.execute(
                "SELECT id, job_id FROM chat_sessions WHERE org_id = %s AND id = %s AND user_id = %s",
                (claims.org_id, body.session_id, claims.user_id),
            ).fetchone()
            if session is None:
                raise HTTPException(status_code=404, detail="Chat session not found.")
        else:
            session = connection.execute(
                "INSERT INTO chat_sessions (org_id, user_id) VALUES (%s, %s) RETURNING id, job_id",
                (claims.org_id, claims.user_id),
            ).fetchone()
        session_id = session["id"]
        job = None
        if body.job_id is not None:
            job = load_job(connection, claims.org_id, body.job_id)
            if job is None:
                raise HTTPException(status_code=404, detail="Job not found.")
        elif session["job_id"] is not None:
            job = load_job(connection, claims.org_id, session["job_id"])
        history = connection.execute(
            "SELECT role, content FROM chat_messages WHERE org_id = %s AND session_id = %s AND role IN ('user','assistant') "
            "ORDER BY created_at DESC, id DESC LIMIT %s",
            (claims.org_id, session_id, HISTORY_LIMIT),
        ).fetchall()[::-1]
        message_id = _store(connection, claims.org_id, session_id, "user", body.text)
        context = {"job": None, "allowed_actions": list(ACTION_WHITELIST),
                   "event_types": [r["code"] for r in connection.execute(
                       "SELECT code FROM event_types WHERE org_id=%s AND is_active ORDER BY code", (claims.org_id,)
                   ).fetchall()],
                   "charge_codes": [r["code"] for r in connection.execute(
                       "SELECT code FROM charge_types WHERE org_id=%s AND is_active ORDER BY code", (claims.org_id,)
                   ).fetchall()]}
        if job is not None:
            context = {"job_number": job["job_number"], "job_id": str(job["id"]),
                       **open_items(connection, claims.org_id, job["id"]),
                       "allowed_actions": list(ACTION_WHITELIST)}
            facts = job_facts(connection, claims.org_id, job)
            context["containers"] = [{"id": str(c["id"]), "container_number": c["container_number"]} for c in facts.containers]
            context["voyages"] = json_safe(facts.voyages)
            context["event_types"] = sorted(facts.event_types)
            context["charge_codes"] = list(facts.charge_codes)
            context["invoices"] = json_safe(facts.invoices)
            context["bills"] = json_safe(facts.bills)

    # Step 2: call the provider outside any database transaction. Send only what is needed.
    result: ProviderResult | None = None
    provider_error: ProviderError | None = None
    try:
        search_query = current_info_query(body.text, has_job_context=job is not None)
        if search_query and chat_provider_name() in {"gemini", "grok", "xai", "ollama"}:
            context["public_web_search_results"] = search_public_web(search_query, jina_api_key())

        messages = [ProviderMessage("system", json.dumps(context if context else {"job": None, "allowed_actions": list(ACTION_WHITELIST)}))]
        messages += [ProviderMessage(row["role"], row["content"]) for row in history]
        messages.append(ProviderMessage("user", body.text))
        result = provider.complete(messages)
        if not isinstance(result, ProviderResult):
            raise ProviderError("provider returned an unexpected result")
    except ProviderError as exc:
        logger.warning("chat provider failed: %s", exc, exc_info=True)
        result = None
        provider_error = exc
    except Exception:  # provider failure must never crash the API or save anything
        logger.warning("chat provider failed", exc_info=True)
        result = None

    # Step 3: decide. Create at most one pending proposal, or ask a question.
    with _transaction(db, claims, request, "Chat message") as connection:
        if result is None:
            failure_reply = _provider_failure_reply(provider_error)
            _store(connection, claims.org_id, session_id, "assistant", failure_reply)
            return _reply(503, "unavailable", failure_reply, session_id)

        def answer(status: str, text: str, job_row=None, proposal=None, tool=None, code: int = 200):
            view = _job_view(connection, claims.org_id, job_row) if job_row else None
            _store(connection, claims.org_id, session_id, "assistant", text, tool)
            return _reply(code, status, text, session_id, view, proposal)

        if result.job_query:
            matches = find_jobs(connection, claims.org_id, result.job_query)
            if len(matches) == 1:
                job = {"id": matches[0]["id"], "job_number": matches[0]["job_number"]}
                connection.execute(
                    "UPDATE chat_sessions SET job_id = %s WHERE org_id = %s AND id = %s",
                    (job["id"], claims.org_id, session_id),
                )
            elif matches:
                names = ", ".join(f"{m['job_number']} ({m['client_name'] or 'no client'})" for m in matches[:MAX_MATCHES])
                more = " and more" if len(matches) > MAX_MATCHES else ""
                return answer("question", f"More than one job matches: {names}{more}. Which one do you mean?")
            else:
                return answer("question", f"I could not find a job for \"{result.job_query}\". Please check it and try again.")
        if job is None:
            # System/how-to answers and polite unknown-topic replies do not need a shipment.
            # Preserve the model's answer instead of forcing every conversation to start with a job.
            if result.kind == "question" and result.question:
                return answer("question", result.question.strip())
            return answer("question", ASK_JOB)

        if result.kind == "question":
            view = _job_view(connection, claims.org_id, job)
            text = (result.question or "").strip() or _next_question(view)
            return answer("question", text, job)
        if result.kind != "proposal" or result.action_type not in ACTION_WHITELIST:
            text = "I can only propose these changes: " + ", ".join(ACTION_WHITELIST) + ". Nothing was created."
            return answer("refused", text, job)

        facts = job_facts(connection, claims.org_id, job)
        checked = validate_proposal(result.action_type, result.payload, facts)
        if isinstance(checked, Question):
            return answer("question", checked.text, job)
        assert isinstance(checked, Valid)
        if result.action_type not in APPLY_SUPPORTED:
            text = "I understood this, but saving this type of change is not available yet. Nothing was created."
            return answer("not_supported", text, job)

        existing = connection.execute(
            "SELECT id FROM chat_proposals WHERE org_id = %s AND job_id = %s AND status = 'pending' "
            "AND action_type = %s AND payload = %s::jsonb LIMIT 1",
            (claims.org_id, job["id"], result.action_type, json.dumps(checked.payload)),
        ).fetchone()
        if existing:
            proposal_id = existing["id"]
        else:
            proposal_id = connection.execute(
                "INSERT INTO chat_proposals (org_id, session_id, message_id, action_type, job_id, payload, summary) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (claims.org_id, session_id, message_id, result.action_type, job["id"],
                 Jsonb(checked.payload), checked.summary),
            ).fetchone()["id"]
        proposal = {"id": proposal_id, "action_type": result.action_type, "summary": checked.summary,
                    "status": "pending", "confirm": f"/chat/proposals/{proposal_id}/confirm",
                    "reject": f"/chat/proposals/{proposal_id}/reject"}
        return answer("proposal", checked.summary, job, proposal, {"proposal_id": str(proposal_id)})
