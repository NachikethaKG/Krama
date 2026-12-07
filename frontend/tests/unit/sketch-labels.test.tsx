import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SketchNotice } from "@/components/player/SketchNotice";
import { TutorialStatusBadge } from "@/components/tutorials/TutorialStatusBadge";
import type { Workflow } from "@krama/contracts-ts";
import { HttpApiClient } from "@/lib/api";
import { workflowFreshness } from "@/lib/freshness";

describe("sketch guides are never called verified (#532)", () => {
  it("gives a sketch workflow the sketch status, whatever its status", () => {
    expect(workflowFreshness({ status: "verified", current_version_source: null, kind: "sketch" })).toBe("sketch");
    expect(workflowFreshness({ status: "verified", current_version_source: null, kind: "hybrid" })).toBe("sketch");
    expect(workflowFreshness({ status: "verified", current_version_source: null, kind: "verified" })).toBe(
      "verified",
    );
    expect(workflowFreshness({ status: "verified", current_version_source: null })).toBe("verified");
  });

  it("shows a sketch badge, not the verified one", () => {
    render(<TutorialStatusBadge status="sketch" />);

    const badge = screen.getByTestId("tutorial-status-badge");
    expect(badge).toHaveAttribute("data-status", "sketch");
    expect(badge).toHaveTextContent("Sketch guide");
    expect(badge).not.toHaveTextContent("Verified");
  });

  it("says where a sketch comes from, that it's approximate and how sure Krama is", () => {
    render(
      <SketchNotice
        workflow={{
          kind: "sketch",
          confidence_level: "medium",
          sources: [
            { url: "https://support.google.com/pixel/answer/1", title: "Use a hotspot" },
            { url: "javascript:alert(1)", title: "bad" },
          ],
          created_at: "2026-12-03T10:00:00Z",
        }}
      />,
    );

    const notice = screen.getByTestId("sketch-notice");
    expect(notice).toHaveTextContent("Sketch guide");
    expect(notice).toHaveTextContent("2026-12-03");
    expect(notice).toHaveTextContent("roughly like this");
    expect(screen.getByTestId("sketch-confidence")).toHaveTextContent("Medium confidence");
    expect(screen.getAllByRole("link")).toHaveLength(1);
    expect(screen.getByRole("link", { name: /Use a hotspot/ })).toHaveAttribute(
      "href",
      "https://support.google.com/pixel/answer/1",
    );
  });

  it("shows nothing for a verified workflow", () => {
    const { container } = render(
      <SketchNotice workflow={{ kind: "verified", confidence_level: null, sources: [], created_at: null }} />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});

describe("hybrid guides (#533)", () => {
  it("says which steps were recorded and where the sketch begins", () => {
    const step = (seq: number, sketch: boolean) => ({ seq, sketch }) as unknown as Workflow["steps"][number];
    render(
      <SketchNotice
        workflow={{
          kind: "hybrid",
          confidence_level: "high",
          sources: [{ url: "https://support.atlassian.com/trello/new-board", title: "Create a board" }],
          created_at: "2026-12-07T10:00:00Z",
          target_url: "https://trello.com/",
          steps: [step(1, false), step(2, false), step(3, false), step(4, true), step(5, true)],
        }}
      />,
    );

    expect(screen.getByTestId("sketch-notice")).toHaveTextContent("Recorded, then sketched");
    expect(screen.getByTestId("sketch-hybrid")).toHaveTextContent(
      "Steps 1–2 were recorded on trello.com. In step 3 you sign in yourself",
    );
  });
});

describe("library filters (#532)", () => {
  afterEach(() => vi.unstubAllGlobals());

  const page = {
    items: [
      { id: "w1", title: "Create a repo", status: "verified", step_count: 3, kind: "verified" },
      { id: "w2", title: "Turn on hotspot", status: "verified", step_count: 4, kind: "sketch" },
    ],
    total: 2,
  };

  it("keeps sketch guides out of the verified filter and shows them under all", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(page))));
    const client = new HttpApiClient("http://api");

    expect((await client.getTutorials({ status: "verified" })).map((s) => s.id)).toEqual(["w1"]);
    const all = await client.getTutorials({ status: "all" });
    expect(all.map((s) => [s.id, s.status])).toEqual([
      ["w1", "verified"],
      ["w2", "sketch"],
    ]);
  });
});
