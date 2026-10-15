import { it, expect, vi, afterEach } from "vitest";
import { request, api, ApiError } from "@/lib/api";
afterEach(() => vi.unstubAllGlobals());
it("rejects malformed JSON contracts", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({ ok: true, json: async () => null }),
  );
  await expect(request("/datasets")).rejects.toThrow();
});
it("submits no model, path or authorization controls", async () => {
  const f = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({ job_id: "synthetic" }),
  });
  vi.stubGlobal("fetch", f);
  await api.submit("synthetic");
  expect(f.mock.calls[0][0]).toContain("/extractions?execution=new_attempt");
  expect(JSON.parse(f.mock.calls[0][1].body)).toEqual({
    sample_id: "synthetic",
  });
});
it("keeps server failure categories safe", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: false,
      status: 409,
      json: async () => ({ error: "SOURCE_CHANGED" }),
    }),
  );
  await expect(request("/sample")).rejects.toBeInstanceOf(ApiError);
});
it.each(["cancel", "resume"] as const)(
  "uses the supported %s endpoint",
  async (action) => {
    const f = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ status: "QUEUED" }),
    });
    vi.stubGlobal("fetch", f);
    await api.action("job-synthetic", action);
    expect(f.mock.calls[0][0]).toContain(
      "/extractions/job-synthetic/" + action,
    );
    expect(f.mock.calls[0][1].method).toBe("POST");
  },
);
it("deduplicates overlapping history reads but never caches completed responses indefinitely", async () => {
  let finish!: (v: unknown) => void;
  const f = vi
    .fn()
    .mockReturnValueOnce(
      new Promise((resolve) => {
        finish = resolve;
      }),
    )
    .mockResolvedValue({ ok: true, json: async () => ({ jobs: [] }) });
  vi.stubGlobal("fetch", f);
  const a = api.jobs();
  const b = api.jobs();
  expect(f).toHaveBeenCalledTimes(1);
  finish({ ok: true, json: async () => ({ jobs: [] }) });
  await Promise.all([a, b]);
  await api.jobs();
  expect(f).toHaveBeenCalledTimes(2);
});
