import { afterEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ReportHistory } from "./report-history";
import { referenceRun } from "@/lib/report-fixture";
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const props = { base: "/api/workspaces/w/experiments/e", revisionId: referenceRun.revision_id, canWrite: true };
const response = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status });
const page = (data = [referenceRun], cursor: number | null = null) => ({ success: true, data, error: null, pagination: { next_cursor: cursor } });
const envelope = (data = referenceRun) => ({ success: true, data, error: null });

it("loads a selected immutable report, pages history and creates a separately labelled run", async () => {
  const second = { ...referenceRun, id: "cccccccc-cccc-4ccc-8ccc-cccccccccccc", run_number: 2 };
  const fetcher = vi.fn(async (input: string, init?: RequestInit) => {
    if (init?.method === "POST") {
      expect(JSON.parse(init.body as string)).toEqual({ data_source: "SYNTHETIC" });
      return response(envelope(second));
    }
    return response(input.includes("?cursor=") ? page([second]) : input.endsWith(referenceRun.id) ? envelope() : page([referenceRun], 1));
  });
  vi.stubGlobal("fetch", fetcher);
  render(<ReportHistory {...props} />);
  fireEvent.click(await screen.findByRole("button", { name: "View run 1" }));
  expect(await screen.findByText("Inconclusive")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Load more reports" }));
  expect(await screen.findByRole("button", { name: "View run 2" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Compute new report" }));
  expect(await screen.findByRole("heading", { name: "EvidenceGuard / Run 2" })).toBeTruthy();
});

it("discards a late history response after switching revisions", async () => {
  let resolveOld!: (value: Response) => void;
  const old = new Promise<Response>((resolve) => { resolveOld = resolve; });
  vi.stubGlobal("fetch", vi.fn(async (input: string) => input.includes(props.revisionId) ? old : response(page([]))));
  const view = render(<ReportHistory {...props} />);
  view.rerender(<ReportHistory {...props} revisionId="dddddddd-dddd-4ddd-8ddd-dddddddddddd" />);
  expect(await screen.findByText(/No analysis runs yet/)).toBeTruthy();
  await act(async () => { resolveOld(response(page())); await old; });
  expect(screen.queryByRole("button", { name: "View run 1" })).toBeNull();
});

it("clears a selected report while another selection is pending and ignores an older selection", async () => {
  const second = { ...referenceRun, id: "cccccccc-cccc-4ccc-8ccc-cccccccccccc", run_number: 2 };
  let resolveOld!: (value: Response) => void;
  const old = new Promise<Response>((resolve) => { resolveOld = resolve; });
  vi.stubGlobal("fetch", vi.fn(async (input: string) => input.endsWith(referenceRun.id) ? old : input.endsWith(second.id) ? response(envelope(second)) : response(page([referenceRun, second]))));
  render(<ReportHistory {...props} />);
  fireEvent.click(await screen.findByRole("button", { name: "View run 1" }));
  fireEvent.click(screen.getByRole("button", { name: "View run 2" }));
  expect(await screen.findByRole("heading", { name: "EvidenceGuard / Run 2" })).toBeTruthy();
  await act(async () => { resolveOld(response(envelope())); await old; });
  expect(screen.queryByRole("heading", { name: "EvidenceGuard / Run 1" })).toBeNull();
});

it("fails closed on malformed report data and keeps members read-only", async () => {
  vi.stubGlobal("fetch", vi.fn(async (input: string) => response(input.endsWith(referenceRun.id)
    ? envelope({ ...referenceRun, report_hash: "bad" }) : page())));
  render(<ReportHistory {...props} canWrite={false} />);
  fireEvent.click(await screen.findByRole("button", { name: "View run 1" }));
  expect((await screen.findByRole("alert")).textContent).toContain("supported report schema");
  expect(screen.queryByRole("button", { name: "Compute new report" })).toBeNull();
  expect(screen.queryByText("Inconclusive")).toBeNull();
});

it("announces authorization failures without rendering stale evidence", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => response({ success: false, data: null,
    error: { code: "unauthorized", message: "Expired" } }, 401)));
  render(<ReportHistory {...props} />);
  expect((await screen.findByRole("alert")).textContent).toContain("session has ended");
});
it("does not let a late generated run overwrite a newer manual selection", async () => {
  let resolveGenerated!: (value: Response) => void;
  const generated = new Promise<Response>((resolve) => { resolveGenerated = resolve; });
  vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => init?.method === "POST" ? generated
    : response(input.endsWith(referenceRun.id) ? envelope() : page())));
  render(<ReportHistory {...props} />);
  await screen.findByRole("button", { name: "View run 1" });
  fireEvent.click(screen.getByRole("button", { name: "Compute new report" }));
  fireEvent.click(screen.getByRole("button", { name: "View run 1" }));
  expect(await screen.findByRole("heading", { name: "EvidenceGuard / Run 1" })).toBeTruthy();
  await act(async () => { resolveGenerated(response(envelope({ ...referenceRun, run_number: 2 }))); await generated; });
  expect(screen.queryByRole("heading", { name: "EvidenceGuard / Run 2" })).toBeNull();
});
it("ignores pagination from an older history snapshot after generating a run", async () => {
  let resolvePage!: (value: Response) => void;
  const oldPage = new Promise<Response>((resolve) => { resolvePage = resolve; });
  vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => init?.method === "POST"
    ? response(envelope({ ...referenceRun, run_number: 21 })) : input.includes("?cursor=") ? oldPage : response(page([referenceRun], 20))));
  render(<ReportHistory {...props} />);
  fireEvent.click(await screen.findByRole("button", { name: "Load more reports" }));
  fireEvent.click(screen.getByRole("button", { name: "Compute new report" }));
  expect(await screen.findByRole("heading", { name: "EvidenceGuard / Run 21" })).toBeTruthy();
  await act(async () => { resolvePage(response(page([]))); await oldPage; });
  expect(screen.getByRole("button", { name: "Load more reports" })).toBeTruthy();
});
it("waits for initial history before enabling report generation", async () => {
  let resolveInitial!: (value: Response) => void;
  const initial = new Promise<Response>((resolve) => { resolveInitial = resolve; });
  const fetcher = vi.fn(async () => initial);
  vi.stubGlobal("fetch", fetcher);
  render(<ReportHistory {...props} />);
  const compute = screen.getByRole("button", { name: "Compute new report" }) as HTMLButtonElement;
  expect(compute.disabled).toBe(true);
  fireEvent.click(compute);
  expect(fetcher).toHaveBeenCalledOnce();
  await act(async () => { resolveInitial(response(page())); await initial; });
  expect((screen.getByRole("button", { name: "Compute new report" }) as HTMLButtonElement).disabled).toBe(false);
  expect(screen.getByRole("button", { name: "View run 1" })).toBeTruthy();
});
