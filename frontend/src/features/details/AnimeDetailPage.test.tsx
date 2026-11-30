import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { api } from "@/lib/api";
import { AnimeDetailPage } from "./AnimeDetailPage";

function openDetail(id: string, fromGuide: boolean) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <MemoryRouter initialEntries={["/chat", { pathname: "/anime/" + id, state: { fromGuide } }]}>
      <QueryClientProvider client={client}>
        <Routes>
          <Route path="/anime/:id" element={<AnimeDetailPage />} />
          <Route path="/chat" element={<h1>Guide conversation</h1>} />
        </Routes>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

describe("returning to the Guide", () => {
  it("allows going back while a title is still loading", async () => {
    const pending = new Promise<never>(() => {});
    vi.spyOn(api, "getAnimeDetail").mockReturnValueOnce(pending);
    vi.spyOn(api, "getSimilar").mockReturnValueOnce(pending);
    vi.spyOn(api, "getRelated").mockReturnValueOnce(pending);
    try {
      openDetail("1", true);
      expect(screen.getByRole("button", { name: "Back to chat" })).toHaveFocus();
      await userEvent.keyboard("{Enter}");
      expect(screen.getByRole("heading", { name: "Guide conversation" })).toBeVisible();
    } finally {
      vi.restoreAllMocks();
    }
  });

  it.each([true, false])("shows the way back on an unavailable title only for a Guide entry (fromGuide=%s)", (fromGuide) => {
    openDetail("missing", fromGuide);
    expect(screen.getByRole("heading", { name: "Title not found" })).toBeVisible();
    const back = screen.queryByRole("button", { name: "Back to chat" });
    if (fromGuide) expect(back).toBeVisible();
    else expect(back).toBeNull();
  });
});
