import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ExperimentDetail } from "./experiment-detail";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const workspace = "22222222-2222-4222-8222-222222222222";
const experiment = "11111111-1111-4111-8111-111111111111";
const record = { id: experiment, workspace_id: workspace, experiment_key: "seeded-study", created_at: "2026-12-06T00:00:00Z" };
const revision = (number: number) => ({ id: `aaaaaaaa-aaaa-4aaa-8aaa-${String(number).padStart(12, "0")}`,
  workspace_id: workspace, experiment_id: experiment, number, state: "draft",
  configuration: {}, configuration_hash: "a".repeat(64), created_at: "2026-12-06T00:00:00Z" });

describe("revision history", () => {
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
