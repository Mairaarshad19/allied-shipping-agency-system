import { useState, type FormEvent } from "react";
import { api, type ChatProposal } from "./api";

type ChatTurn = {
  id: string;
  role: "user" | "assistant";
  text: string;
  jobNumber?: string;
  proposal?: ChatProposal;
  proposalStatus?: "confirmed" | "rejected";
};

export default function ChatPage() {
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [sessionId, setSessionId] = useState<string>();
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [proposalBusy, setProposalBusy] = useState<string>();
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = message.trim();
    if (!text || busy) return;

    setError("");
    setMessage("");
    setTurns((current) => [...current, { id: crypto.randomUUID(), role: "user", text }]);
    setBusy(true);
    try {
      const response = await api.chatMessage(text, sessionId);
      if (response.session_id) setSessionId(response.session_id);
      setTurns((current) => [...current, {
        id: crypto.randomUUID(),
        role: "assistant",
        text: response.reply,
        jobNumber: response.job?.job_number,
        proposal: response.proposal ?? undefined,
      }]);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The assistant could not respond.");
    } finally {
      setBusy(false);
    }
  }

  async function decide(proposalId: string, action: "confirm" | "reject") {
    setError("");
    setProposalBusy(proposalId);
    try {
      if (action === "confirm") await api.confirmChatProposal(proposalId);
      else await api.rejectChatProposal(proposalId);
      setTurns((current) => current.map((turn) => turn.proposal?.id === proposalId
        ? { ...turn, proposalStatus: action === "confirm" ? "confirmed" : "rejected" }
        : turn));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update this proposal.");
    } finally {
      setProposalBusy(undefined);
    }
  }

  function startNewChat() {
    setTurns([]);
    setSessionId(undefined);
    setMessage("");
    setError("");
  }

  return (
    <>
      <div className="page-title-row">
        <div>
          <p className="eyebrow">OPERATIONS</p>
          <h1>Shipping assistant</h1>
          <p className="intro-copy">Ask about a job or describe an update in plain language.</p>
        </div>
        <button className="button button-secondary" type="button" onClick={startNewChat}>New conversation</button>
      </div>
      <section className="panel chat-panel" aria-label="Shipping assistant conversation">
        <div className="chat-safety-note">
          Suggestions are not saved until you review and confirm them. Include a job number, booking ID, container number, or client name.
        </div>
        <div className="chat-transcript" aria-live="polite">
          {turns.length === 0 && (
            <div className="chat-welcome">
              <span className="brand-mark" aria-hidden="true">A</span>
              <strong>How can I help with a shipment?</strong>
              <span>For example: “For job ASA-IMP-2026-001, the container reached port yesterday at 2pm.”</span>
            </div>
          )}
          {turns.map((turn) => (
            <article key={turn.id} className={`chat-turn chat-turn-${turn.role}`}>
              <div className="chat-bubble">
                {turn.jobNumber && <span className="chat-job-label">{turn.jobNumber}</span>}
                <p>{turn.text}</p>
                {turn.proposal && (
                  <div className="chat-proposal">
                    <span>Proposed change</span>
                    <strong>{turn.proposal.summary}</strong>
                    {turn.proposalStatus ? (
                      <span className="chat-proposal-status" role="status">
                        {turn.proposalStatus === "confirmed" ? "Saved" : "Rejected"}
                      </span>
                    ) : (
                      <div className="chat-proposal-actions">
                        <button
                          className="button button-primary"
                          type="button"
                          disabled={proposalBusy === turn.proposal.id}
                          onClick={() => void decide(turn.proposal!.id, "confirm")}
                        >
                          {proposalBusy === turn.proposal.id ? "Saving…" : "Confirm & save"}
                        </button>
                        <button
                          className="button button-secondary"
                          type="button"
                          disabled={proposalBusy === turn.proposal.id}
                          onClick={() => void decide(turn.proposal!.id, "reject")}
                        >
                          Reject
                        </button>
                      </div>
                    )}
                  </div>
                )}
              </div>
            </article>
          ))}
          {busy && <div className="chat-thinking" role="status"><span className="spinner" />Thinking…</div>}
        </div>
        {error && <p className="form-error chat-error" role="alert">{error}</p>}
        <form className="chat-composer" onSubmit={(event) => void submit(event)}>
          <label className="sr-only" htmlFor="assistant-message">Message the shipping assistant</label>
          <textarea
            id="assistant-message"
            rows={2}
            maxLength={2000}
            placeholder="Write a message…"
            value={message}
            onChange={(event) => setMessage(event.target.value)}
            disabled={busy}
          />
          <button className="button button-primary" type="submit" disabled={busy || !message.trim()}>
            {busy ? "Sending…" : "Send"}
          </button>
        </form>
      </section>
    </>
  );
}
