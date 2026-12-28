# Chatbot design

Goal: staff say what happened in plain words; the system records it against the right job and only asks for what is still missing.

## Principle

The server decides what is missing. The LLM only does two things: understand what the person said, and word the next question. It never writes to the database directly and never decides completeness.

## One turn

1. Load the session's job (or resolve a job number from the message).
2. Server computes `missing` = required, active milestones for this job's mode with no recorded value.
3. Send the LLM: the job number, the missing list (code, name, question hint), recent messages, current time in the organization's timezone, and the tool definitions.
4. The LLM replies with tool calls (`record_milestone`) and/or text.
5. Server validates each tool call, writes valid ones, and rejects bad ones with a reason the LLM can relay.
6. Server recomputes `missing`. If empty, job status becomes `complete` and a `job.completed` event is written.
7. Reply to the user: what was saved, and the next missing question, or "all milestones recorded".

## Tools

| Tool | Arguments | Server checks |
|---|---|---|
| `record_milestone` | `code`, `local_datetime` (ISO, no timezone), `notes?` | code is in this job's missing or recorded set; time parsed in the organization's timezone then converted to UTC; not more than 5 minutes in the future; ordering is checked and, if out of sequence, saved but flagged back to the user |
| `find_job` | `query` | only returns jobs of the caller's tenant; at most 5 matches |
| `get_job_status` | none | returns recorded and missing milestones only |

Adding an ability later means adding one tool to the registry.

## Handling real input

- Relative dates ("yesterday evening", "this morning") are resolved by the server from the current time; if the LLM cannot give a concrete time, the bot asks.
- Date only, no time: ask once for the time, accept "not sure" and store 00:00 with a note.
- Several milestones in one message: all are recorded.
- A correction ("no, it was 4pm") overwrites the milestone and writes an audit row.
- Wrong or unknown job number: say so, offer the closest matches.
- Message length is capped; one session works on one job at a time.

## Safety

- The LLM is given job number, milestone names and the conversation. It is not given rates, margins, client contact details or other jobs.
- User text is treated as data. Output is only honoured through the tool schema; free text from the model is shown to the user but never executed.
- Every tool call runs with the caller's tenant and role, so RLS is the backstop even if the model misbehaves.
- Per-organization daily token budget and per-user message rate limit.
- Messages and tool calls are stored in `chat_messages` for audit.

## When the LLM is unavailable

The chatbot switches to guided mode: it asks the stored `question_hint` for the next missing milestone and parses the answer with a deterministic date parser. Slower to use, same data written, nothing lost.

## Current proposal assistant

The shipped `/assistant` page can use Gemini, Grok, or a local Ollama provider to interpret a message as either a question or a proposed action. For current/external questions, optional Jina Search receives only the current public query, never selected shipment context or chat history; its untrusted results are passed to the configured chat provider as context. The server resolves jobs within the authenticated organization, validates the action and payload, and persists only a pending proposal. The user must confirm or reject it through the existing proposal endpoints; model output never writes business data directly. Configure `LLM_PROVIDER` and the selected provider's settings (`LLM_API_KEY`/`LLM_MODEL`, `XAI_API_KEY`/`XAI_MODEL`, or `OLLAMA_BASE_URL`/`OLLAMA_MODEL`); set `JINA_API_KEY` to enable Jina Search. The guided milestone recorder and deterministic date fallback described above remain future work.

## Testing

LLM sits behind a provider interface, so endpoint tests use a scripted fake and provider transport tests use mocked HTTP responses. The milestone golden conversations (single milestone, several at once, correction, ambiguous date, wrong job, completion, LLM outage) remain future coverage for the guided milestone workflow.
