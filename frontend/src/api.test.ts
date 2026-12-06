import { describe, expect, it } from "vitest";
import { ApiError, BUSY_MESSAGE, complianceFailureText, errorFromResponse } from "./api";

describe("errorFromResponse", () => {
  it("429는 사용량 안내와 Retry-After를 담는다", async () => {
    const response = new Response(JSON.stringify({ detail: BUSY_MESSAGE }), {
      status: 429,
      headers: { "Retry-After": "12", "Content-Type": "application/json" },
    });
    const error = await errorFromResponse(response);
    expect(error).toBeInstanceOf(ApiError);
    expect(error.busy).toBe(true);
    expect(error.retryAfter).toBe(12);
    expect(error.message).toBe(BUSY_MESSAGE);
  });

  it("본문이 JSON이 아닌 429도 같은 안내를 쓴다", async () => {
    const error = await errorFromResponse(new Response("Too Many Requests", { status: 429 }));
    expect(error.message).toBe(BUSY_MESSAGE);
    expect(error.retryAfter).toBeNull();
  });

  it("다른 오류는 서버 detail을 그대로 쓴다", async () => {
    const error = await errorFromResponse(new Response(JSON.stringify({ detail: "RAG 처리 중 오류" }), { status: 502 }));
    expect(error.busy).toBe(false);
    expect(error.message).toBe("RAG 처리 중 오류");
  });
});

describe("complianceFailureText", () => {
  it("사용량 한도로 실패한 점검은 안내 문구로 보여 준다", () => {
    expect(complianceFailureText("rate_limited")).toBe(BUSY_MESSAGE);
    expect(complianceFailureText("ValueError")).toContain("ValueError");
  });
});
