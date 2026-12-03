import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { NoSketchCard, noSketchOf } from "@/components/execution/no-sketch-card";

describe("noSketchOf (#532)", () => {
  it("reads a no_sketch failure and keeps only https sources", () => {
    const parsed = noSketchOf({
      reason: "no_sketch",
      why: "draft_unusable",
      answer: "1. Open Settings\n2. Tap Hotspot",
      sources: [
        { url: "https://support.google.com/pixel/answer/1", title: "Use a hotspot" },
        { url: "javascript:alert(1)", title: "bad" },
        { url: "http://example.com", title: "plain http" },
      ],
    });

    expect(parsed).toEqual({
      why: "draft_unusable",
      answer: "1. Open Settings\n2. Tap Hotspot",
      sources: [{ url: "https://support.google.com/pixel/answer/1", title: "Use a hotspot" }],
    });
  });

  it("ignores other failures and unknown reasons", () => {
    expect(noSketchOf({ reason: "guides_unavailable" })).toBeNull();
    expect(noSketchOf(undefined)).toBeNull();
    expect(noSketchOf({ reason: "no_sketch", why: "<b>x</b>" })?.why).toBe("other");
  });
});

describe("NoSketchCard (#532)", () => {
  it("shows why, the text answer and its source", () => {
    render(
      <NoSketchCard
        details={{
          why: "page_unreadable",
          answer: "<img src=x> Open Settings",
          sources: [{ url: "https://support.google.com/pixel/answer/1", title: "Use a hotspot" }],
        }}
      />,
    );

    expect(screen.getByTestId("no-sketch-why")).toHaveTextContent("couldn't be read");
    // Page text is shown as text, never as markup.
    expect(screen.getByTestId("no-sketch-answer")).toHaveTextContent("<img src=x> Open Settings");
    expect(screen.getByTestId("no-sketch-answer").querySelector("img")).toBeNull();
    const link = screen.getByRole("link", { name: /Use a hotspot/ });
    expect(link).toHaveAttribute("href", "https://support.google.com/pixel/answer/1");
    expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));
  });
});
