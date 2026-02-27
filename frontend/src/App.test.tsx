import { render, screen } from "@testing-library/react";
import { vi } from "vitest";

import App from "./App";

describe("App", () => {
  beforeEach(() => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue({
      ok: true,
      json: async () => []
    } as Response);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders title", () => {
    render(<App />);
    expect(screen.getByText("InsightFlow")).toBeTruthy();
  });
});
