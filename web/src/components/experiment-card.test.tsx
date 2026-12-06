import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { ExperimentCard } from "./experiment-card";

afterEach(cleanup);

describe("experiment index card", () => {
  it("has a keyboard-reachable descriptive link to the scoped detail", () => {
    render(<ExperimentCard index={0} workspaceId="22222222-2222-4222-8222-222222222222"
      record={{ id: "11111111-1111-4111-8111-111111111111", workspace_id: "22222222-2222-4222-8222-222222222222", experiment_key: "signup-message-test", created_at: "2026-12-06T00:00:00Z" }} />);
    const link = screen.getByRole("link", { name: "signup-message-test" });
    expect(link.getAttribute("href")).toBe("/workspaces/22222222-2222-4222-8222-222222222222/experiments/11111111-1111-4111-8111-111111111111");
  });
});
