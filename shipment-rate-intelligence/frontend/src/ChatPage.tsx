import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, api, type ChatProposal } from "./api";
import { BrandMark, Icon } from "./Icon";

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
  const transcript = useRef<HTMLDivElement>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { transcript.current?.scrollTo({ top: transcript.current.scrollHeight, behavior: "smooth" }); }, [turns, busy]);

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
      setError(reason instanceof ApiError && reason.status === 503
        ? reason.message === "Chat is not set up."
          ? "Chat is not configured yet. Ask the system owner to set the Grok or Gemini API key and model in the backend settings."
          : reason.message
        : reason instanceof Error ? reason.message : "The assistant could not respond.");
      // Keep the unsent message in the composer so the user can retry after a temporary outage.
      setMessage(text);
    } finally {
      setBusy(false);
    }
  }

  async function decide(proposalId: string, action: "confirm" | "reject") {
    setError("");
    composer.current?.focus();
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
      <div className="page-title-row assistant-page-title">
        <div className="assistant-heading">
          <span className="assistant-heading-icon"><Icon name="sparkles" size={21} /></span>
          <div><p className="eyebrow">OPERATIONS</p>
            <h1>Shipping assistant</h1>
            <p className="intro-copy">Ask about the system, check a shipment, or prepare an update in English or Roman Urdu.</p></div>
        </div>
        <button className="button button-secondary new-chat-button" type="button" onClick={startNewChat}><Icon name="plus" size={17} />New conversation</button>
      </div>
      <section className="panel chat-panel" aria-label="Shipping assistant conversation">
        <div className="chat-safety-note">
          <Icon name="file" size={17} /><span>Nothing changes in a shipment until you review and confirm a proposal. Include a job number, booking ID, container number, or client name.</span>
        </div>
        <div className="chat-transcript" ref={transcript} role="log" aria-label="Conversation" aria-live="polite" aria-relevant="additions text">
          {turns.length === 0 && (
            <div className="chat-welcome">
              <BrandMark size={54} />
              <strong>How can I help?</strong>
              <span>Ask how a feature works, get help with a shipment, or describe an update. I’ll explain unclear details and ask before saving changes.</span>
              <div className="chat-examples"><span>Try asking</span>
                <button type="button" onClick={() => setMessage("What does the New job status mean?")}>What does the New job status mean?</button>
                <button type="button" onClick={() => setMessage("How do I record a shipment event?")}>How do I record a shipment event?</button>
                <button type="button" onClick={() => setMessage("ASA-2026-0001 reached port on 2026-11-14 at 14:30.")}>Prepare a shipment event for review</button>
              </div>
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
          {busy && <div className="chat-thinking" role="status"><span className="spinner" />Checking the job and preparing a safe reply…</div>}
        </div>
        {error && <div className="chat-error" role="alert">
          <span className="chat-error-icon"><Icon name="sparkles" size={17} /></span>
          <div><strong>Assistant unavailable</strong><p>{error}</p></div>
        </div>}
        <form className="chat-composer" onSubmit={(event) => void submit(event)}>
          <label className="sr-only" htmlFor="assistant-message">Message the shipping assistant</label>
          <textarea
            ref={composer}
            id="assistant-message"
            rows={2}
            maxLength={2000}
            placeholder="Ask about the system or describe a shipment update…"
            value={message}
            onChange={(event) => setMessage(event.target.value)}
            onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); event.currentTarget.form?.requestSubmit(); } }}
            disabled={busy}
          />
          <button className="button button-primary send-button" type="submit" disabled={busy || !message.trim()}>
            {busy ? "Sending…" : <>Send <Icon name="send" size={16} /></>}
          </button>
        </form>
        <p className="composer-hint">Enter to send · Shift + Enter for a new line</p>
      </section>
    </>
  );
}
