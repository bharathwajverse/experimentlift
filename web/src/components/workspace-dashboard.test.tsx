import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { WorkspaceDashboard } from "./workspace-dashboard";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("workspace dashboard states", () => {
  it("announces an empty experiment list", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: string) => new Response(JSON.stringify(
      input.endsWith("/membership") ? { success: true, data: { workspace_id: "22222222-2222-4222-8222-222222222222", role: "owner" }, error: null }
        : { success: true, data: [], error: null, pagination: { next_cursor: null } }), { status: 200 })));
    render(<WorkspaceDashboard workspaceId="22222222-2222-4222-8222-222222222222" />);
    expect(await screen.findByText("No experiments yet.")).toBeTruthy();
    expect(screen.getByRole("textbox", { name: "Experiment key" })).toBeTruthy();
  });
  it("announces a denied workspace without rendering stale records", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ success: false, data: null, error: { code: "not_found", message: "Resource not found" } }), { status: 404 })));
    render(<WorkspaceDashboard workspaceId="22222222-2222-4222-8222-222222222222" />);
    expect(await screen.findByRole("alert")).toHaveProperty("textContent", "This workspace is unavailable to your account. ");
    expect(screen.queryByText("No experiments yet.")).toBeNull();
  });
  it("renders read-only controls for a backend-confirmed member", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: string) => new Response(JSON.stringify(
      input.endsWith("/membership") ? { success: true, data: { workspace_id: "22222222-2222-4222-8222-222222222222", role: "member" }, error: null }
        : { success: true, data: [], error: null, pagination: { next_cursor: null } }), { status: 200 })));
    render(<WorkspaceDashboard workspaceId="22222222-2222-4222-8222-222222222222" />);
    expect(await screen.findByText("No experiments yet.")).toBeTruthy();
    expect(screen.queryByRole("textbox", { name: "Experiment key" })).toBeNull();
    expect(screen.getByText(/Read-only workspace/)).toBeTruthy();
  });
});
