import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const push = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
  usePathname: () => "/",
  useSearchParams: () => new URLSearchParams(),
}));

import { GuideForm } from "@/components/guide-form";
import { TaskInput } from "@/components/task-input";
import { ApiRequestError, MockApiClient } from "@/lib/api";

function fill() {
  fireEvent.change(screen.getByTestId("guide-task"), { target: { value: " Turn on the mobile hotspot " } });
  fireEvent.change(screen.getByTestId("guide-brand"), { target: { value: "Google" } });
  fireEvent.change(screen.getByTestId("guide-model"), { target: { value: "Pixel 8" } });
}

describe("GuideForm (#532)", () => {
  it("asks for a sketch guide and opens the live run", async () => {
    push.mockClear();
    const client = new MockApiClient();
    const createGuide = vi.spyOn(client, "createGuide");
    render(<GuideForm client={client} />);

    expect(screen.getByTestId("guide-submit")).toBeDisabled();
    fill();
    fireEvent.click(screen.getByTestId("guide-kind-phone"));
    fireEvent.click(screen.getByTestId("guide-submit"));

    await waitFor(() => expect(push).toHaveBeenCalledWith("/runs/run-guide-mock/live"));
    expect(createGuide).toHaveBeenCalledWith({
      device_kind: "phone",
      brand: "Google",
      model: "Pixel 8",
      version: null,
      task: "Turn on the mobile hotspot",
    });
  });

  it("shows why the server refused the guide", async () => {
    push.mockClear();
    const client = new MockApiClient();
    client.createGuide = vi.fn(async () => {
      throw new ApiRequestError("Krama doesn't make guides for banking", 422, {
        code: "validation_error",
        message: "Krama doesn't make guides for banking",
        details: { reason: "sensitive_site" },
      });
    });
    render(<GuideForm client={client} />);

    fill();
    fireEvent.click(screen.getByTestId("guide-submit"));

    expect(await screen.findByTestId("guide-error-banner")).toHaveTextContent("banking");
    expect(push).not.toHaveBeenCalled();
    expect(screen.getByTestId("guide-submit")).not.toBeDisabled();
  });
});

describe("TaskInput device mode (#532)", () => {
  it("offers 'A device or app' when the server has sketch guides", async () => {
    render(<TaskInput client={new MockApiClient()} />);

    fireEvent.click(await screen.findByTestId("task-mode-device"));

    expect(screen.getByTestId("guide-form")).toBeInTheDocument();
    expect(screen.queryByTestId("task-prompt-input")).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId("task-mode-website"));
    expect(screen.getByTestId("task-prompt-input")).toBeInTheDocument();
  });

  it("hides it when sketch guides are off", async () => {
    const client = new MockApiClient();
    const health = vi.spyOn(client, "health").mockResolvedValue({ status: "ok", version: "test", guides: false });
    render(<TaskInput client={client} />);

    await waitFor(() => expect(health).toHaveBeenCalled());
    expect(screen.queryByTestId("task-mode")).not.toBeInTheDocument();
  });
});
