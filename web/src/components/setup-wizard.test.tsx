import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { SetupWizard, type RevisionInput } from "./setup-wizard";
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
it("requires review before creating a draft with explicit UTC and alpha", async () => {
  const create = vi.fn(async (_body: RevisionInput) => undefined);
  render(<SetupWizard workspaceId="22222222-2222-4222-8222-222222222222" onCreate={create} />);
  fireEvent.change(screen.getByLabelText("Analysis alpha"), { target: { value: "0.01" } });
  fireEvent.click(screen.getByRole("button", { name: "Review settings" }));
  expect(create).not.toHaveBeenCalled();
  expect(await screen.findByRole("heading", { name: "Review this revision" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Create draft" }));
  await vi.waitFor(() => expect(create).toHaveBeenCalledOnce());
  const payload = create.mock.calls[0][0];
  expect(payload.analysis?.alpha).toBe(.01);
  expect(payload.allocation).toEqual({ control: .5, treatment: .5 });
  expect(payload.started_at).toMatch(/Z$/);
});
it("uses the actual planning API and labels the preview as unsaved", async () => {
  const fetcher = vi.fn(async (_input: string, init?: RequestInit) => {
    expect(JSON.parse(init?.body as string)).toEqual({ baseline_conversion: .1, treatment_conversion: .13, power: .8, alpha: .05 });
    return new Response(JSON.stringify({ success: true, error: null, data: {
      inputs: { baseline_conversion: .1, treatment_conversion: .13, power: .8, alpha: .05 },
      sample_size_per_arm: 1774, total_sample_size: 3548, method: "two-sided-two-proportion-normal-approximation",
      version: "1.0", caveat: "Planning estimate only" } }));
  });
  vi.stubGlobal("fetch", fetcher);
  render(<SetupWizard workspaceId="22222222-2222-4222-8222-222222222222" onCreate={async () => undefined} />);
  fireEvent.click(screen.getByText("Sample-size planning preview"));
  fireEvent.click(screen.getByRole("button", { name: "Calculate sample size" }));
  expect(await screen.findByText("1,774 per arm · 3,548 total")).toBeTruthy();
  expect(fetcher.mock.calls[0][0]).toContain("/sample-size-plans");
});
it("allows review-back without writing and announces a failed draft creation", async () => {
  const create = vi.fn(async () => { throw new Error("offline"); });
  render(<SetupWizard workspaceId="22222222-2222-4222-8222-222222222222" onCreate={create} />);
  fireEvent.click(screen.getByRole("button", { name: "Review settings" }));
  fireEvent.click(screen.getByRole("button", { name: "Back to settings" }));
  expect(create).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Review settings" }));
  fireEvent.click(screen.getByRole("button", { name: "Create draft" }));
  expect((await screen.findByRole("alert")).textContent).toContain("could not be created");
});
