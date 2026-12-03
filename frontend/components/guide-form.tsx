"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import type { DeviceKind, GuideRequest } from "@krama/contracts-ts";
import { AlertTriangle, Loader2, PencilRuler } from "lucide-react";

import { type ApiClient, errorMessage } from "@/lib/api";

const KINDS: DeviceKind[] = ["tv", "phone", "computer", "website"];

/**
 * "A device or app" (ADR 0015, #532): Krama finds the maker's own help page and draws a sketch guide from it.
 * The run is a `guide` run; its live page shows the progress and, when no sketch could be drawn, the answer.
 */
export function GuideForm({ client, disabled = false }: { client: ApiClient; disabled?: boolean }) {
  const t = useTranslations("approval");
  const router = useRouter();
  const [kind, setKind] = useState<DeviceKind>("phone");
  const [brand, setBrand] = useState("");
  const [model, setModel] = useState("");
  const [version, setVersion] = useState("");
  const [task, setTask] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ready = brand.trim() !== "" && task.trim() !== "" && !busy && !disabled;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ready) return;
    const request: GuideRequest = {
      device_kind: kind,
      brand: brand.trim(),
      model: model.trim() || null,
      version: version.trim() || null,
      task: task.trim(),
    };
    setBusy(true);
    setError(null);
    try {
      const run = await client.createGuide(request);
      router.push(`/runs/${encodeURIComponent(run.id)}/live`);
    } catch (err) {
      setError(errorMessage(err, t("guideForm.failed")));
      setBusy(false);
    }
  };

  const field = (id: string, label: string, value: string, set: (v: string) => void, placeholder: string) => (
    <label htmlFor={id} className="flex flex-col gap-1.5 text-sm text-ink-300">
      {label}
      <input
        id={id}
        data-testid={id}
        value={value}
        onChange={(e) => set(e.target.value)}
        placeholder={placeholder}
        disabled={busy || disabled}
        className="kr-input w-full px-4 py-2.5 text-sm"
      />
    </label>
  );

  return (
    <form onSubmit={submit} data-testid="guide-form" className="flex flex-col gap-4">
      <label
        htmlFor="guide-task"
        className="kr-display flex items-center gap-2 text-2xl font-extrabold text-white sm:text-3xl"
      >
        {t("guideForm.label")}
      </label>
      <textarea
        id="guide-task"
        data-testid="guide-task"
        rows={2}
        value={task}
        onChange={(e) => setTask(e.target.value)}
        placeholder={t("guideForm.taskPlaceholder")}
        disabled={busy || disabled}
        required
        className="kr-input w-full resize-none !rounded-2xl px-5 py-4 text-lg leading-relaxed"
      />
      <div role="radiogroup" aria-label={t("guideForm.kindLabel")} className="flex flex-wrap items-center gap-2">
        <span className="text-sm text-ink-300">{t("guideForm.kindLabel")}</span>
        {KINDS.map((k) => (
          <button
            key={k}
            type="button"
            role="radio"
            aria-checked={kind === k}
            data-testid={`guide-kind-${k}`}
            onClick={() => setKind(k)}
            disabled={busy || disabled}
            className={`rounded-full border px-3.5 py-1 text-xs font-bold transition-all ${
              kind === k
                ? "border-approve bg-approve text-oncolor"
                : "border-white/15 text-ink-300 hover:border-approve hover:text-white"
            }`}
          >
            {t(`guideForm.kinds.${k}`)}
          </button>
        ))}
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        {field("guide-brand", t("guideForm.brand"), brand, setBrand, t("guideForm.brandPlaceholder"))}
        {field("guide-model", t("guideForm.model"), model, setModel, t("guideForm.modelPlaceholder"))}
        {field("guide-version", t("guideForm.version"), version, setVersion, t("guideForm.versionPlaceholder"))}
      </div>
      <p data-testid="guide-form-note" className="text-xs text-ink-400">
        {t("guideForm.note")}
      </p>
      {error && (
        <div
          role="alert"
          data-testid="guide-error-banner"
          className="kr-danger kr-tone-card flex items-start gap-2 rounded-2xl px-4 py-3 text-sm text-danger"
        >
          <AlertTriangle aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          {error}
        </div>
      )}
      <div className="flex justify-end">
        <button
          type="submit"
          data-testid="guide-submit"
          disabled={!ready}
          className="kr-btn kr-btn-primary px-6 py-3 text-sm"
        >
          {busy ? (
            <Loader2 aria-hidden="true" className="size-4 animate-spin" />
          ) : (
            <PencilRuler aria-hidden="true" className="size-4" />
          )}
          <span>{busy ? t("guideForm.starting") : t("guideForm.submit")}</span>
        </button>
      </div>
    </form>
  );
}
