import { afterEach, describe, expect, it, vi } from "vitest";
import { api, request } from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("API client errors", () => {
  it("surfaces the server detail and HTTP status", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: "A party with this name already exists." }), {
        status: 409,
        headers: { "Content-Type": "application/json" },
      }),
    ));

    await expect(request("/parties")).rejects.toMatchObject({
      name: "ApiError",
      message: "A party with this name already exists.",
      status: 409,
    });
  });

  describe("chat API", () => {
    it("sends a message using the active chat session", async () => {
      vi.stubGlobal("fetch", vi.fn().mockResolvedValue(
        new Response(JSON.stringify({
          status: "question",
          reply: "Which job is this about?",
          session_id: "session-1",
          job: null,
          proposal: null,
        }), { status: 200, headers: { "Content-Type": "application/json" } }),
      ));

      await api.chatMessage("A container reached port.", "session-1");

      expect(fetch).toHaveBeenCalledWith("/api/chat/message", expect.objectContaining({
        method: "POST",
        credentials: "include",
        body: JSON.stringify({ text: "A container reached port.", session_id: "session-1" }),
      }));
    });

    it("confirms and rejects proposals through the authenticated endpoints", async () => {
      const fetchMock = vi.fn()
        .mockResolvedValueOnce(new Response(JSON.stringify({ id: "proposal-1", status: "confirmed", result: {} }), {
          status: 200, headers: { "Content-Type": "application/json" },
        }))
        .mockResolvedValueOnce(new Response(JSON.stringify({ id: "proposal-2", status: "rejected" }), {
          status: 200, headers: { "Content-Type": "application/json" },
        }));
      vi.stubGlobal("fetch", fetchMock);

      await api.confirmChatProposal("proposal-1");
      await api.rejectChatProposal("proposal-2");

      expect(fetchMock).toHaveBeenNthCalledWith(1, "/api/chat/proposals/proposal-1/confirm", expect.objectContaining({
        method: "POST",
        credentials: "include",
      }));
      expect(fetchMock).toHaveBeenNthCalledWith(2, "/api/chat/proposals/proposal-2/reject", expect.objectContaining({
        method: "POST",
        credentials: "include",
        body: JSON.stringify({ reason: "Rejected from the chat assistant." }),
      }));
    });
  });

  it("reports a connection failure as an ApiError", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Network unavailable")));

    await expect(request("/jobs")).rejects.toMatchObject({
      name: "ApiError",
      message: "Could not connect. Check that the service is running and try again.",
      status: 0,
    });
  });
});
