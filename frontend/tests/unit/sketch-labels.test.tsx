import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { SketchNotice } from "@/components/player/SketchNotice";
import { TutorialStatusBadge } from "@/components/tutorials/TutorialStatusBadge";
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
