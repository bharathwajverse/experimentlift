import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { WorkspaceEntry } from "./workspace-entry";
const push = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
afterEach(() => { cleanup(); push.mockReset(); });
it("rejects invalid workspace IDs then navigates to a valid workspace", () => {
  render(<WorkspaceEntry />);
  fireEvent.change(screen.getByLabelText("Workspace ID"), { target: { value: "../foreign" } });
  fireEvent.click(screen.getByRole("button", { name: /Open workspace/ }));
  expect(screen.getByRole("alert").textContent).toContain("valid workspace ID");
  expect(push).not.toHaveBeenCalled();
  const id = "22222222-2222-4222-8222-222222222222";
  fireEvent.change(screen.getByLabelText("Workspace ID"), { target: { value: id } });
  fireEvent.click(screen.getByRole("button", { name: /Open workspace/ }));
  expect(push).toHaveBeenCalledWith(`/workspaces/${id}/experiments`);
  expect(screen.queryByRole("alert")).toBeNull();
});
