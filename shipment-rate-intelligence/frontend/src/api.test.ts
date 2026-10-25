import { afterEach, describe, expect, it, vi } from "vitest";
import { request } from "./api";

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

  it("reports a connection failure as an ApiError", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Network unavailable")));

    await expect(request("/jobs")).rejects.toMatchObject({
      name: "ApiError",
      message: "Could not connect. Check that the service is running and try again.",
      status: 0,
    });
  });
});
