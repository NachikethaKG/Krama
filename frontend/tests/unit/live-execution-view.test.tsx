import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { LiveExecutionView } from "@/components/execution/live-execution-view";
import type { RunEvent } from "@krama/contracts-ts";
import { ApiRequestError, MockApiClient } from "@/lib/api";

const FAST = 1000;
const T = { timeout: 4000 };

function view(runId: string, client = new MockApiClient()) {
  render(<LiveExecutionView runId={runId} client={client} speed={FAST} />);
  return client;
}

describe("LiveExecutionView", () => {
  it("streams a run to completion and links to its verified workflow", async () => {
    view("default");
    await waitFor(() => expect(screen.getByTestId("execution-header")).toBeInTheDocument());
    expect(screen.getByTestId("elapsed-timer")).toBeInTheDocument();
    expect(screen.getByTestId("execution-step-list")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(/Create a repository in local Gitea/i)).toBeInTheDocument());

    await waitFor(() => expect(screen.getByTestId("completion-banner")).toBeInTheDocument(), T);
    expect(screen.getByTestId("view-workflow-link")).toHaveAttribute("href", "/runs/default");
    // The verified run's tutorial is one click away.
    await waitFor(() =>
      expect(screen.getByTestId("watch-tutorial-link").getAttribute("href")).toMatch(/^\/tutorials\/[0-9a-f-]{36}$/),
    );
  });

  it("a destructive pause shows ONE control: the modal, not the banner", async () => {
    view("paused");
    await waitFor(() => expect(screen.getByTestId("policy-confirmation-modal")).toBeInTheDocument(), T);
    expect(screen.queryByTestId("pause-banner")).not.toBeInTheDocument();
  });

  it("Escape does not deny a paused step", async () => {
    view("paused");
    await waitFor(() => expect(screen.getByTestId("policy-confirmation-modal")).toBeInTheDocument(), T);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.getByTestId("policy-confirmation-modal")).toBeInTheDocument();
    expect(screen.queryByTestId("cancelled-banner")).not.toBeInTheDocument();
  });

  it("deny in the modal cancels the run", async () => {
    view("paused");
    await waitFor(() => expect(screen.getByTestId("modal-deny-btn")).toBeInTheDocument(), T);
    fireEvent.click(screen.getByTestId("modal-deny-btn"));
    await waitFor(() => expect(screen.getByTestId("cancelled-banner")).toBeInTheDocument(), T);
    expect(screen.getByTestId("back-to-plan-btn")).toHaveAttribute("href", "/workflows/paused/approval");
    expect(screen.queryByTestId("retry-run-btn")).not.toBeInTheDocument();
  });

  it("recovery_exhausted uses the pause banner; the replan indicator has no buttons of its own", async () => {
    view("replan");
    await waitFor(() => expect(screen.getByTestId("pause-banner")).toBeInTheDocument(), T);
    expect(screen.queryByTestId("policy-confirmation-modal")).not.toBeInTheDocument();
    expect(screen.getByTestId("resume-run-btn")).toHaveTextContent(/once more/i);
    expect(screen.getByTestId("replan-badge-exhausted")).toBeInTheDocument();
    expect(screen.queryByTestId("replan-takeover-btn")).not.toBeInTheDocument();
    expect(screen.queryByTestId("replan-abort-btn")).not.toBeInTheDocument();
  });

  it("replan_review shows the proposed steps with Allow / Deny", async () => {
    view("replan-review");
    await waitFor(() => expect(screen.getByTestId("proposed-steps")).toBeInTheDocument(), T);
    expect(screen.getByTestId("pause-banner")).toHaveAttribute("data-pause-reason", "replan_review");
    expect(screen.getAllByTestId("proposed-step-item")[0]).toHaveTextContent("Open the New Repository page directly.");
    expect(screen.queryByTestId("replan-badge-exhausted")).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId("resume-run-btn"));
    await waitFor(() => expect(screen.getByTestId("completion-banner")).toBeInTheDocument(), T);
  });

  it("a policy stop (run.failed, policy_stop) shows the takeover screen without Resume", async () => {
    view("blocked");
    await waitFor(() => expect(screen.getByTestId("automation-restricted-screen")).toBeInTheDocument(), T);
    expect(screen.getByTestId("barrier-type-badge")).toHaveTextContent(/CAPTCHA/i);
    expect(screen.queryByTestId("takeover-resume-btn")).not.toBeInTheDocument();
    expect(screen.queryByTestId("failure-banner")).not.toBeInTheDocument();
    expect(screen.queryByTestId("pause-banner")).not.toBeInTheDocument();
  });

  it("a failed run shows the failure banner and the before/after screenshots, without Retry", async () => {
    view("failed");
    await waitFor(() => expect(screen.getByTestId("failure-banner")).toBeInTheDocument(), T);
    expect(screen.getByTestId("failure-code-badge")).toHaveTextContent("validation_error");
    expect(screen.getByTestId("failed-step-details")).toBeInTheDocument();
    expect(screen.queryByTestId("retry-run-btn")).not.toBeInTheDocument();
    expect(screen.getByTestId("diagnostic-step-seq")).toHaveTextContent("Step #2");
    expect(screen.getByTestId("previous-screenshot-img")).toHaveAttribute("src", "/screenshots/step-1.png");
    expect(screen.getByTestId("observed-screenshot-img")).toHaveAttribute("src", "/mock-observed.png");
  });

  it("cancel goes through the API and ends with the cancelled banner", async () => {
    view("paused");
    await waitFor(() => expect(screen.getByTestId("cancel-run-btn")).toBeInTheDocument(), T);
    fireEvent.click(screen.getByTestId("cancel-run-btn"));
    await waitFor(() => expect(screen.getByTestId("cancelled-banner")).toBeInTheDocument(), T);
  });

  it("shows API errors in a banner even after the run loaded", async () => {
    const client = new MockApiClient();
    client.confirmRun = async () => {
      throw new ApiRequestError("Run is running, not paused at step 2", 409, {
        code: "run_not_active",
        message: "Run is running, not paused at step 2",
      });
    };
    view("paused", client);
    await waitFor(() => expect(screen.getByTestId("modal-allow-btn")).toBeInTheDocument(), T);
    fireEvent.click(screen.getByTestId("modal-allow-btn"));
    await waitFor(() => expect(screen.getByTestId("execution-error-banner")).toHaveTextContent(/no longer waiting/i));
    expect(screen.getByTestId("policy-confirmation-modal")).toBeInTheDocument();
  });

  it("shows the not-found view for an unknown run id", async () => {
    view("invalid-non-existent-run");
    await waitFor(() => expect(screen.getByTestId("live-execution-error")).toBeInTheDocument());
    expect(screen.getByText("Run Not Found")).toBeInTheDocument();
  });
});

describe("a sign-in run (#451)", () => {
  it("says to sign in here and offers no allow or deny", async () => {
    const client = new MockApiClient();
    const getRun = client.getRun.bind(client);
    vi.spyOn(client, "getRun").mockImplementation(async (id) => ({ ...(await getRun(id)), kind: "sign_in" }));
    view("replan", client);

    await waitFor(() => expect(screen.getByTestId("pause-banner")).toBeInTheDocument(), T);
    expect(screen.getByTestId("pause-banner")).toHaveTextContent(/Sign in here, in Krama's browser/);
    expect(screen.queryByTestId("resume-run-btn")).not.toBeInTheDocument();
    expect(screen.queryByTestId("deny-run-btn")).not.toBeInTheDocument();
    expect(screen.getByTestId("run-controls-bar")).toHaveTextContent("Waiting for you to sign in");
  });

  it("offers to continue a sign-in wall as a sketch and shows where the sketch begins (#533)", async () => {
    const client = new MockApiClient();
    const run = await client.getRun("default");
    const base = { run_id: run.id, ts: "2026-12-07T10:00:00Z" };
    let seq = 0;
    const ev = (e: Record<string, unknown>) => ({ ...base, seq: ++seq, ...e }) as unknown as RunEvent;
    let sketched: (() => void) | null = null;
    const asked = new Promise<void>((resolve) => (sketched = resolve));
    vi.spyOn(client, "getRun").mockResolvedValue({ ...run, status: "running", kind: "task" });
    const sketchRun = vi.spyOn(client, "sketchRun").mockImplementation(async () => {
      sketched?.();
      return { ...run, status: "running" };
    });
    vi.spyOn(client, "streamRunEvents").mockImplementation(async function* () {
      yield ev({ type: "run.started", plan_id: run.plan_id, total_steps: 3 });
      yield ev({ type: "step.started", step_seq: 1, instruction_text: "Click Log in." });
      yield ev({ type: "step.verified", step_seq: 1, method: ["url"], confidence: 0.9 });
      yield ev({ type: "step.started", step_seq: 2, instruction_text: "Type your email." });
      yield ev({
        type: "run.paused", step_seq: 2, reason: "auth_wall", message: "Sign-in form",
        takeover_available: true, sketch_available: true,
      });
      await asked;
      yield ev({ type: "run.resumed", step_seq: 2, decision: "allow" });
      yield ev({
        type: "run.sketching", step_seq: 2, total_steps: 4,
        source: { url: "https://support.example.com/new-board", title: "Create a board" },
      });
      yield ev({ type: "step.started", step_seq: 2, instruction_text: "Sign in to example.com yourself." });
      yield ev({ type: "step.verified", step_seq: 2, method: ["url"], confidence: 0.7, performed_by: "human" });
      for (const n of [3, 4]) {
        yield ev({ type: "step.started", step_seq: n, instruction_text: `Sketch step ${n}.` });
        yield ev({ type: "step.verified", step_seq: n, method: ["url"], confidence: 0.9 });
      }
      yield ev({ type: "run.completed", workflow_id: "00000000-0000-4000-8000-000000000001", verified_steps: 4, failed_actions: 0 });
    });
    view("default", client);

    await waitFor(() => expect(screen.getByTestId("continue-as-sketch-btn")).toBeInTheDocument(), T);
    // "Sign in" (take over) stays first.
    const offer = screen.getByTestId("pause-banner");
    const order = [screen.getByTestId("take-over-btn"), screen.getByTestId("continue-as-sketch-btn")];
    expect(order[0].compareDocumentPosition(order[1]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(offer).toHaveTextContent("Continue without signing in (sketch guide)");
    fireEvent.click(screen.getByTestId("continue-as-sketch-btn"));

    await waitFor(() => expect(screen.getByTestId("completion-banner")).toBeInTheDocument(), T);
    expect(sketchRun).toHaveBeenCalledWith("default", 2);
    expect(screen.getByTestId("completion-banner")).toHaveTextContent("Sketch guide ready");
    expect(screen.getByTestId("completion-banner")).toHaveTextContent("up to the sign-in (step 2)");
    expect(screen.getByTestId("sketch-from")).toHaveTextContent("After step 2");
    expect(screen.getByRole("link", { name: "Create a board" })).toHaveAttribute(
      "href",
      "https://support.example.com/new-board",
    );
  });
});
