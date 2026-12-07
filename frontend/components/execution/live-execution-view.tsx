"use client";

import Link from "next/link";
import { useState } from "react";
import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import type { PauseReason } from "@krama/contracts-ts";

import { VerificationFailureCard } from "@/components/diagnostics";
import { ExecutionHeader } from "@/components/execution/execution-header";
import { FailureBanner } from "@/components/execution/failure-banner";
import { NoSketchCard, noSketchOf } from "@/components/execution/no-sketch-card";
import { PauseBanner } from "@/components/execution/pause-banner";
import { ReplanStatusIndicator } from "@/components/execution/ReplanStatusIndicator";
import { StepProgressItem } from "@/components/execution/step-progress-item";
import { TakeoverViewer } from "@/components/execution/takeover-viewer";
import { RiskBadge } from "@/components/risk-badge";
import { AutomationRestrictedScreen, PolicyConfirmationModal } from "@/components/safety";
import { type ProposedPlanState, useRunExecutionStream } from "@/hooks/useRunExecutionStream";
import { type ApiClient, errorMessage, getApiClient } from "@/lib/api";

/** Pauses the safety policy raises before an action: confirmed in the modal. Every other pause uses the banner. */
const MODAL_REASONS: ReadonlySet<PauseReason> = new Set(["destructive_action", "sensitive_data", "prompt_injection"]);

export interface LiveExecutionViewProps {
  /** The RUN id (POST /plans/{id}/approve returns the Run). */
  runId: string;
  speed?: number;
  client?: ApiClient;
  className?: string;
}

function ProposedSteps({ proposal }: { proposal: ProposedPlanState | null }) {
  const t = useTranslations("execution");
  if (!proposal || proposal.loading) {
    return (
      <p data-testid="proposed-steps-loading" className="text-xs text-ink-300">
        {t("view.proposedLoading")}
      </p>
    );
  }
  if (proposal.error) {
    return (
      <p data-testid="proposed-steps-error" role="alert" className="text-xs font-semibold text-danger">
        {proposal.error} {t("view.proposedError")}
      </p>
    );
  }
  return (
    <div data-testid="proposed-steps" className="rounded-2xl border border-approve/40 bg-ink-950/60 p-3">
      <h4 className="mb-2 text-xs font-bold uppercase tracking-[0.18em] text-approve">
        {t("view.proposedTitle", { count: proposal.steps.length })}
      </h4>
      <ol className="flex flex-col gap-2">
        {proposal.steps.map((s) => (
          <li
            key={s.seq}
            data-testid="proposed-step-item"
            data-step-seq={s.seq}
            className="flex items-start justify-between gap-3 text-xs text-ink-300"
          >
            <span className="flex items-start gap-2">
              <span className="rounded-md bg-approve/20 px-1.5 py-0.5 font-mono text-[10px] font-bold text-approve">
                {s.seq}
              </span>
              <span>{s.instruction_text}</span>
            </span>
            <RiskBadge level={s.risk} size="sm" />
          </li>
        ))}
      </ol>
    </div>
  );
}

export function LiveExecutionView({ runId, speed, client, className = "" }: LiveExecutionViewProps) {
  const t = useTranslations("execution");
  const {
    runStatus,
    run,
    plan,
    task,
    steps,
    pauseDetails,
    proposedPlan,
    policyStop,
    takeover,
    sketch,
    runError,
    replanState,
    elapsedSeconds,
    progressPercent,
    verifiedCount,
    totalSteps,
    workflowId,
    isLoading,
    loadError,
    streamState,
    isCancelling,
    isConfirming,
    error,
    dismissError,
    cancel,
    resume,
    deny,
    reconnect,
  } = useRunExecutionStream({ runId, client, speed });
  // One client for the page's life: a new one each render (the elapsed timer re-renders every second) made the
  // takeover viewer reconnect its screen every second until the takeover ended (#431 gate).
  const [api] = useState<ApiClient>(() => client ?? getApiClient());
  // A sign-in run (#451): its pause, takeover and result speak about signing in, and lead back to the task.
  const signIn = run?.kind === "sign_in";
  // A sketch-guide run (ADR 0015): never called verified; when no sketch was drawn, the text answer instead.
  const guide = run?.kind === "guide";
  // A guide run, or a task run whose owner continued a sign-in wall as a sketch (#533), may draw no sketch.
  const noSketch = noSketchOf(runError?.details as Record<string, unknown> | undefined);
  const back = useSearchParams()?.get("back") ?? null;
  const backTo = back && back.startsWith("/") && !back.startsWith("//") ? back : null;
  const [watching, setWatching] = useState(false);
  const [takeoverError, setTakeoverError] = useState<string | null>(null);
  // "Continue without signing in" (#533): asked for, until run.sketching says the sketch is drawn.
  const [sketchAsked, setSketchAsked] = useState(false);
  const [sketchError, setSketchError] = useState<string | null>(null);
  const continueAsSketch = async (stepSeq: number) => {
    setSketchError(null);
    setSketchAsked(true);
    try {
      await api.sketchRun(runId, stepSeq);
    } catch (err) {
      setSketchAsked(false);
      setSketchError(errorMessage(err, t("view.sketchFailed")));
    }
  };
  const startTakeover = async () => {
    setTakeoverError(null);
    try {
      await api.startTakeover(runId);
      setWatching(true);
    } catch (err) {
      setTakeoverError(errorMessage(err, t("view.takeoverUnavailable")));
    }
  };

  if (isLoading) {
    return (
      <main
        data-testid="live-execution-loading"
        className="mx-auto flex w-full max-w-4xl flex-1 flex-col items-center justify-center gap-3 px-4 py-20 text-center"
      >
        <div className="size-12 animate-spin rounded-full border-4 border-white/10 border-t-run shadow-[0_0_30px_-4px_var(--run)]" />
        <p className="font-mono text-sm text-run">{t("view.loading")}</p>
      </main>
    );
  }

  if (loadError) {
    return (
      <main
        data-testid="live-execution-error"
        className="mx-auto flex w-full max-w-4xl flex-1 flex-col items-center justify-center gap-4 px-4 py-20 text-center"
      >
        <h1 className="kr-display text-4xl font-extrabold text-white">{t("view.notFound")}</h1>
        <p className="max-w-md text-sm text-ink-300">{loadError}</p>
        <Link href="/" className="kr-btn kr-btn-primary px-5 py-2 text-sm">
          {t("view.startNewTask")}
        </Link>
      </main>
    );
  }

  const planId = run?.plan_id ?? plan?.id;
  const failedStep = steps.find((s) => s.status === "failed");
  const pausedStep = pauseDetails ? steps.find((s) => s.seq === pauseDetails.stepSeq) : undefined;
  const useModal = runStatus === "paused" && pauseDetails !== null && MODAL_REASONS.has(pauseDetails.reason);
  const useBanner = runStatus === "paused" && pauseDetails !== null && !useModal;
  const isLive = runStatus === "running" || runStatus === "paused" || runStatus === "queued";

  return (
    <main
      data-testid="live-execution-view"
      data-run-id={runId}
      className={`mx-auto flex w-full max-w-4xl flex-1 flex-col gap-6 px-4 py-8 sm:py-12 ${className}`}
    >
      <ExecutionHeader
        title={plan?.expected_result ? t("view.goal", { goal: plan.expected_result }) : t("header.defaultTitle")}
        prompt={task?.prompt}
        targetUrl={task?.target_url}
        targetApp={task?.interpretation?.app}
        runStatus={runStatus}
        elapsedSeconds={elapsedSeconds}
        progressPercent={progressPercent}
        verifiedCount={verifiedCount}
        totalSteps={totalSteps}
      />

      {/* Errors from the stream or from cancel/confirm are always visible, even after the run loaded. */}
      {error && (
        <div
          role="alert"
          data-testid="execution-error-banner"
          className="kr-danger kr-tone-card flex flex-col gap-3 rounded-2xl p-4 text-sm text-white sm:flex-row sm:items-center sm:justify-between"
        >
          <span data-testid="execution-error-message">{error}</span>
          <div className="flex shrink-0 items-center gap-2">
            {streamState === "lost" && isLive && (
              <button
                type="button"
                data-testid="reconnect-stream-btn"
                onClick={reconnect}
                className="kr-btn kr-btn-tone px-3 py-1.5 text-xs"
              >
                {t("view.reconnect")}
              </button>
            )}
            <button
              type="button"
              data-testid="dismiss-error-btn"
              onClick={dismissError}
              className="text-xs text-ink-300 underline hover:text-white"
            >
              {t("view.dismiss")}
            </button>
          </div>
        </div>
      )}

      {streamState === "reconnecting" && (
        <div
          role="status"
          data-testid="stream-reconnecting"
          className="kr-plan kr-tone-card rounded-2xl p-3 text-xs text-ink-300"
        >
          {t("view.reconnecting")}
        </div>
      )}

      {isLive && (
        <div
          data-testid="run-controls-bar"
          className="kr-glass flex items-center justify-between rounded-2xl p-4"
        >
          <div className="flex items-center gap-2.5">
            <span
              className={`kr-dot kr-dot-live ${runStatus === "paused" ? "kr-plan" : "kr-run"}`}
            />
            <span className="text-xs font-semibold text-ink-300 sm:text-sm">
              {runStatus === "paused"
                ? signIn
                  ? t("view.waitingSignIn")
                  : t("view.waitingConfirm")
                : runStatus === "queued"
                  ? t("view.waitingStart")
                  : t("view.executing")}
            </span>
          </div>

          <button
            type="button"
            data-testid="cancel-run-btn"
            disabled={isCancelling || isConfirming}
            onClick={cancel}
            className="kr-btn kr-btn-ghost kr-danger px-3.5 py-1.5 text-xs text-danger"
          >
            {isCancelling ? t("view.cancelling") : t("view.cancel")}
          </button>
        </div>
      )}

      {/* Recovery status: information only. Decisions go through the single pause control below. */}
      {replanState.status !== "idle" && isLive && (
        <ReplanStatusIndicator status={replanState.status} attempt={replanState.attempt} reason={replanState.reason} />
      )}

      {/* Policy STOP (CAPTCHA / bot wall / login wall): the run already failed; the user takes over manually. */}
      {policyStop && (
        <AutomationRestrictedScreen
          barrierType={policyStop.policyReason}
          message={policyStop.message}
          targetUrl={task?.target_url}
          stepSeq={policyStop.stepSeq}
          runHref={`/runs/${runId}`}
        />
      )}

      {/* ONE confirmation control per pause: the modal for policy pauses, the banner for everything else. */}
      {useModal && pauseDetails && (
        <PolicyConfirmationModal
          isOpen={true}
          stepSeq={pauseDetails.stepSeq}
          stepInstruction={pausedStep?.instructionText || pauseDetails.message || t("view.pausedStepFallback")}
          actionType={pausedStep?.actionType}
          targetRole={pausedStep?.targetRole}
          targetName={pausedStep?.targetName}
          risk={pausedStep?.risk || "high"}
          reason={pauseDetails.reason}
          rationale={pauseDetails.message}
          onAllow={resume}
          onDeny={deny}
          isConfirming={isConfirming}
        />
      )}

      {useBanner && pauseDetails && (
        <PauseBanner
          reason={pauseDetails.reason}
          stepSeq={pauseDetails.stepSeq}
          message={
            signIn
              ? `${pauseDetails.message?.startsWith("Krama can't") ? `${t("view.signInNotYet")} ` : ""}${t("view.signInHere")}`
              : pauseDetails.message
          }
          onResume={resume}
          onDeny={deny}
          isConfirming={isConfirming}
          hideAnswers={signIn}
          allowDisabled={pauseDetails.reason === "replan_review" && !proposedPlan?.plan}
        >
          {pauseDetails.reason === "replan_review" ? <ProposedSteps proposal={proposedPlan} /> : null}
          {pauseDetails.takeoverAvailable && !watching && !takeover.active ? (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                data-testid="take-over-btn"
                onClick={startTakeover}
                className="kr-btn kr-btn-tone px-3.5 py-1.5 text-xs"
              >
                {t("view.takeOver")}
              </button>
              <span className="text-xs text-ink-300">{t("view.takeOverHint")}</span>
              {takeoverError ? (
                <span role="alert" data-testid="take-over-error" className="text-xs font-semibold text-danger">
                  {takeoverError}
                </span>
              ) : null}
            </div>
          ) : null}
          {pauseDetails.sketchAvailable && !watching && !takeover.active ? (
            <div className="mt-2 flex flex-wrap items-center gap-2" data-testid="sketch-offer">
              <button
                type="button"
                data-testid="continue-as-sketch-btn"
                disabled={sketchAsked || isConfirming}
                onClick={() => void continueAsSketch(pauseDetails.stepSeq)}
                className="kr-btn kr-btn-ghost px-3.5 py-1.5 text-xs"
              >
                {t("view.continueAsSketch")}
              </button>
              <span className="text-xs text-ink-300">{t("view.continueAsSketchHint")}</span>
              {sketchError ? (
                <span role="alert" data-testid="sketch-error" className="text-xs font-semibold text-danger">
                  {sketchError}
                </span>
              ) : null}
            </div>
          ) : null}
        </PauseBanner>
      )}

      {watching && pauseDetails && runStatus === "paused" && (
        <TakeoverViewer
          runId={runId}
          stepSeq={pauseDetails.stepSeq}
          client={api}
          onEnded={() => setWatching(false)}
          signIn={signIn}
        />
      )}

      {sketchAsked && !sketch && runStatus === "running" && (
        <p role="status" data-testid="sketch-drawing" className="kr-glass rounded-2xl px-4 py-3 text-sm text-ink-300">
          {t("view.sketchDrawing")}
        </p>
      )}

      {sketch && (
        <p data-testid="sketch-from" className="text-xs text-ink-400">
          {t("view.sketchFrom", { step: sketch.stepSeq })}{" "}
          {sketch.source.url.startsWith("https://") ? (
            <a href={sketch.source.url} target="_blank" rel="noopener noreferrer nofollow" className="underline">
              {sketch.source.title || sketch.source.url}
            </a>
          ) : null}
        </p>
      )}

      {runStatus === "failed" && noSketch && <NoSketchCard details={noSketch} />}

      {runStatus === "failed" && !policyStop && !noSketch && (
        <FailureBanner
          error={runError}
          failedStep={failedStep}
          planId={planId}
          doIt={
            run?.kind === "do_it"
              ? {
                  done: steps.filter((s) => s.status === "verified").length,
                  total: steps.length,
                  planFreshHref: `/?prompt=${encodeURIComponent(plan?.expected_result ?? "")}`,
                }
              : undefined
          }
        />
      )}

      {failedStep && (
        <VerificationFailureCard
          stepSeq={failedStep.seq}
          instructionText={failedStep.instructionText}
          failureReason={failedStep.error}
          expected={failedStep.expectedState}
          observed={failedStep.observedSummary || { url: failedStep.observedUrl || "", title: failedStep.observedTitle || "" }}
          previousScreenshotUrl={failedStep.previousScreenshotUrl}
          observedScreenshotUrl={failedStep.screenshotUrl}
        />
      )}

      {runStatus === "cancelled" && (
        <div
          role="status"
          data-testid="cancelled-banner"
          className="kr-glass flex flex-col gap-4 rounded-2xl p-4 sm:flex-row sm:items-center sm:justify-between"
        >
          <div>
            <h3 className="kr-display text-lg font-bold text-white">{t("view.cancelledTitle")}</h3>
            <p className="text-xs text-ink-400">
              {t("view.cancelledBody")}
            </p>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            {planId && (
              <a
                href={`/workflows/${planId}/approval`}
                data-testid="back-to-plan-btn"
                className="kr-btn kr-btn-ghost kr-approve px-3 py-1.5 text-xs"
              >
                {t("failureBanner.backToPlan")}
              </a>
            )}
            <Link
              href="/"
              data-testid="new-task-link"
              className="kr-btn kr-btn-primary px-3.5 py-1.5 text-xs"
            >
              {t("view.newTask")}
            </Link>
          </div>
        </div>
      )}

      {runStatus === "completed" && signIn && (
        <div
          role="status"
          data-testid="sign-in-done-banner"
          className="kr-spectrum-border kr-verify flex flex-col gap-3 rounded-3xl bg-ink-900/85 p-5 text-sm font-semibold text-white sm:flex-row sm:items-center sm:justify-between"
        >
          <div>
            <div className="kr-display kr-gradient-text text-2xl font-extrabold">{t("view.signedIn")}</div>
            <div className="text-xs font-normal text-ink-300">{t("view.signedInSummary")}</div>
          </div>
          {backTo ? (
            <a href={backTo} data-testid="back-to-tutorial-link" className="kr-btn kr-btn-primary px-4 py-2 text-xs">
              {t("view.backToTutorial")} →
            </a>
          ) : null}
        </div>
      )}

      {runStatus === "completed" && !signIn && (
        <div
          role="status"
          data-testid="completion-banner"
          className="kr-spectrum-border kr-verify flex flex-col gap-3 rounded-3xl bg-ink-900/85 p-5 text-sm font-semibold text-white sm:flex-row sm:items-center sm:justify-between"
        >
          <div>
            <div className="kr-display kr-gradient-text text-2xl font-extrabold">
              {guide || sketch ? t("view.sketchReady") : t("view.tutorialReady")}
            </div>
            <div className="text-xs font-normal text-ink-300">
              {sketch
                ? t("view.hybridSummary", { count: totalSteps, step: sketch.stepSeq })
                : guide
                  ? t("view.sketchSummary", { count: totalSteps })
                  : t("view.completedSummary", { count: totalSteps })}
            </div>
          </div>
          <div className="flex shrink-0 flex-wrap gap-2">
            {/* The point of a verified run: the tutorial built from it (#83 newcomer test). */}
            {workflowId && (
              <a
                href={`/tutorials/${workflowId}`}
                data-testid="watch-tutorial-link"
                className="kr-btn kr-btn-primary px-4 py-2 text-xs"
              >
                &#9654; {t("view.startTutorial")}
              </a>
            )}
            <a
              href={`/runs/${runId}`}
              data-testid="view-workflow-link"
              className="kr-btn kr-btn-tone kr-verify px-4 py-2 text-xs"
            >
              {t("view.seeChecks")} →
            </a>
          </div>
        </div>
      )}

      <section aria-label={t("view.stepsAria")} className="flex flex-col gap-3">
        <div className="flex items-center justify-between px-1">
          <h2 className="kr-display text-xl font-bold text-white">{t("view.stepsTitle", { count: steps.length })}</h2>
          <span className="kr-chip kr-verify">
            {t("view.verifiedChip", { verified: verifiedCount, total: totalSteps })}
          </span>
        </div>

        <div className="relative">
          {/* the level map: a spectrum rail every step node hangs on */}
          <div
            aria-hidden="true"
            className="absolute bottom-4 left-[1.85rem] top-4 w-[3px] rounded-full opacity-60"
            style={{ background: "linear-gradient(var(--run), var(--approve), var(--verify), var(--learn))" }}
          />
          <ol data-testid="execution-step-list" className="relative flex flex-col gap-3">
          {steps.map((step) => (
            <StepProgressItem
              key={step.seq}
              seq={step.seq}
              instructionText={step.instructionText}
              actionType={step.actionType}
              targetRole={step.targetRole}
              targetName={step.targetName}
              risk={step.risk}
              status={step.status}
              methods={step.methods}
              confidence={step.confidence}
              error={step.error}
              observedUrl={step.observedUrl}
              observedTitle={step.observedTitle}
              thought={step.thought}
            />
          ))}
          </ol>
        </div>
      </section>
    </main>
  );
}
