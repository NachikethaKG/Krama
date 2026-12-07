"use client";

import { useTranslations } from "next-intl";
import { ExternalLink, PencilRuler } from "lucide-react";
import type { Workflow } from "@krama/contracts-ts";

/**
 * Above a sketch guide's player (ADR 0015 §7): say it's a sketch, where the steps come from, how sure Krama is and
 * that the screens are approximate. Never "Verified". Nothing for a verified workflow.
 */
export function SketchNotice({
  workflow,
}: {
  workflow: Pick<Workflow, "kind" | "confidence_level" | "sources" | "created_at"> &
    Partial<Pick<Workflow, "steps" | "target_url">>;
}) {
  const t = useTranslations("player");
  if (!workflow.kind || workflow.kind === "verified") return null;
  // A hybrid (#533): recorded on the real site up to its sign-in, the hand-over step, then drawn screens.
  const firstSketch = workflow.kind === "hybrid" ? (workflow.steps ?? []).find((s) => s.sketch)?.seq : undefined;
  const handOver = firstSketch !== undefined && firstSketch > 1 ? firstSketch - 1 : null;
  const site = workflow.target_url ? hostOf(workflow.target_url) : null;
  // Sources come from a web search: only an https link is shown as one.
  const sources = (workflow.sources ?? []).filter((s) => s.url.startsWith("https://"));
  const date = workflow.created_at ? workflow.created_at.slice(0, 10) : null;
  return (
    <aside
      data-testid="sketch-notice"
      data-confidence={workflow.confidence_level ?? undefined}
      className="mx-auto mb-3 flex max-w-7xl flex-col gap-1.5 rounded-2xl border border-dashed border-violet-400/50 bg-violet-500/10 px-4 py-3 text-sm text-ink-200"
    >
      <p className="flex flex-wrap items-center gap-x-2 gap-y-1 font-semibold text-white">
        <PencilRuler aria-hidden="true" className="size-4 text-violet-300" />
        <span>{handOver !== null ? t("sketch.hybridLabel") : t("sketch.label")}</span>
        {sources.map((s) => (
          <span key={s.url} className="font-normal text-ink-300">
            · {t("sketch.basedOn")}{" "}
            <a href={s.url} target="_blank" rel="noopener noreferrer nofollow" className="text-violet-300 underline">
              {s.title || new URL(s.url).hostname}
              <ExternalLink aria-hidden="true" className="ml-1 inline size-3" />
            </a>
          </span>
        ))}
        {date && <span className="font-normal text-ink-400">· {date}</span>}
      </p>
      {handOver !== null && (
        <p data-testid="sketch-hybrid" className="text-xs text-ink-200">
          {handOver > 1
            ? t("sketch.hybrid", { last: handOver - 1, step: handOver, site: site ?? t("sketch.theSite") })
            : t("sketch.hybridFromStart", { step: handOver, site: site ?? t("sketch.theSite") })}
        </p>
      )}
      <p className="text-xs text-ink-300">{t("sketch.approximate")}</p>
      {workflow.confidence_level && (
        <p data-testid="sketch-confidence" className="text-xs text-ink-400">
          {t(`sketch.confidence.${workflow.confidence_level}`)}
        </p>
      )}
    </aside>
  );
}

function hostOf(url: string): string | null {
  try {
    return new URL(url).hostname;
  } catch {
    return null;
  }
}
