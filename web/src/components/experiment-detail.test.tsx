import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ExperimentDetail } from "./experiment-detail";
import { referenceRun } from "@/lib/report-fixture";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const workspace = "22222222-2222-4222-8222-222222222222";
const experiment = "11111111-1111-4111-8111-111111111111";
const record = { id: experiment, workspace_id: workspace, experiment_key: "seeded-study", created_at: "2026-12-06T00:00:00Z" };
const revision = (number: number) => ({ id: `aaaaaaaa-aaaa-4aaa-8aaa-${String(number).padStart(12, "0")}`,
  workspace_id: workspace, experiment_id: experiment, number, state: "draft",
  configuration: {}, configuration_hash: "a".repeat(64), created_at: "2026-12-06T00:00:00Z" });

describe("revision history", () => {
  it("removes previously selected evidence when a refresh loses authorization", async () => {
    let revoked = false;
    vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => {
      if (init?.method === "POST") { revoked = true; return new Response(JSON.stringify({ success: true, data: { ...revision(1), state: "closed" }, error: null })); }
      if (revoked) return new Response(JSON.stringify({ success: false, data: null, error: { code: "unauthorized", message: "Expired" } }), { status: 401 });
      const data = input.endsWith("/membership") ? { success: true, data: { workspace_id: workspace, role: "owner" }, error: null }
        : input.endsWith(referenceRun.id) ? { success: true, data: referenceRun, error: null }
        : input.endsWith("/analyses") ? { success: true, data: [referenceRun], error: null, pagination: { next_cursor: null } }
        : input.endsWith("/revisions") ? { success: true, data: [{ ...revision(1), state: "active" }], error: null, pagination: { next_cursor: null } }
        : { success: true, data: record, error: null };
      return new Response(JSON.stringify(data));
    }));
    render(<ExperimentDetail workspaceId={workspace} experimentId={experiment} />);
    fireEvent.click(await screen.findByRole("button", { name: "View reports for revision 1" }));
    fireEvent.click(await screen.findByRole("button", { name: "View run 1" }));
    expect(await screen.findByText("Inconclusive")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Close revision" }));
    expect((await screen.findByRole("alert")).textContent).toContain("session has ended");
    expect(screen.queryByText("Inconclusive")).toBeNull();
  });
  it("creates a draft and activates it only through explicit owner actions", async () => {
    let created = false;
    let activated = false;
    vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => {
      const item = { ...revision(1), state: activated ? "active" : "draft" };
      if (init?.method === "POST") {
        if (input.endsWith("/activate")) activated = true;
        else {
          expect(JSON.parse(init.body as string).allocation).toEqual({ control: .5, treatment: .5 });
          created = true;
        }
        return new Response(JSON.stringify({ success: true, data: item, error: null }));
      }
      return new Response(JSON.stringify(input.endsWith("/membership")
        ? { success: true, data: { workspace_id: workspace, role: "owner" }, error: null }
        : input.endsWith("/revisions") ? { success: true, data: created ? [item] : [], error: null, pagination: { next_cursor: null } }
        : { success: true, data: record, error: null }));
    }));
    render(<ExperimentDetail workspaceId={workspace} experimentId={experiment} />);
    fireEvent.click(await screen.findByRole("button", { name: "Review settings" }));
    fireEvent.click(await screen.findByRole("button", { name: "Create draft" }));
    fireEvent.click(await screen.findByRole("button", { name: /Activate revision/ }));
    expect(await screen.findByRole("heading", { name: "active" })).toBeTruthy();
    expect(activated).toBe(true);
  });

  it("announces a missing session and does not retain write controls", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ success: false, data: null,
      error: { code: "unauthorized", message: "Sign in" } }), { status: 401 })));
    render(<ExperimentDetail workspaceId={workspace} experimentId={experiment} />);
    expect((await screen.findByRole("alert")).textContent).toContain("session has ended");
    expect(screen.queryByRole("button", { name: /Create draft/ })).toBeNull();
  });
  it("can reach a draft after the first 20 revisions", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: string) => new Response(JSON.stringify(
      input.endsWith("/membership") ? { success: true, data: { workspace_id: workspace, role: "owner" }, error: null }
      : input.endsWith("/revisions?cursor=20") ? { success: true, data: [revision(21)], error: null, pagination: { next_cursor: null } }
      : input.endsWith("/revisions") ? { success: true, data: Array.from({ length: 20 }, (_, i) => revision(i + 1)), error: null, pagination: { next_cursor: 20 } }
      : { success: true, data: record, error: null }), { status: 200 })));
    render(<ExperimentDetail workspaceId={workspace} experimentId={experiment} />);
    const more = await screen.findByRole("button", { name: "Load more revisions" });
    fireEvent.click(more);
    expect(await screen.findByText("REVISION 21")).toBeTruthy();
  });
});
