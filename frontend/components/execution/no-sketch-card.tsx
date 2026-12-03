"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { ExternalLink, PencilOff } from "lucide-react";

/** Why no sketch was drawn (backend `NoSketch.reason`). Anything else reads as `other`. */
const WHYS = new Set([
  "search_failed",
  "no_official_page",
  "page_unreadable",
  "llm_quota",
  "draft_failed",
  "draft_unusable",
]);

export interface NoSketchSource {
  url: string;
  title: string;
}

/** `run.error.details` of a guide run that failed with `reason: "no_sketch"`; the rest of the details is ignored. */
export function noSketchOf(details: Record<string, unknown> | null | undefined) {
  if (!details || details.reason !== "no_sketch") return null;
  const sources = Array.isArray(details.sources) ? details.sources : [];
  return {
    why: typeof details.why === "string" && WHYS.has(details.why) ? details.why : "other",
    answer: typeof details.answer === "string" ? details.answer : "",
    // The source comes from a web search: only an https link is shown as one.
    sources: sources.filter(
      (s): s is NoSketchSource =>
        typeof s === "object" &&
        s !== null &&
        typeof (s as NoSketchSource).url === "string" &&
        (s as NoSketchSource).url.startsWith("https://"),
    ),
  };
}

/**
 * A guide run that drew no sketch (ADR 0015): say why, and give the steps as text with their source, so the
 * user still has an answer. The text came from a web page via the LLM: shown as plain text, never as markup.
 */
export function NoSketchCard({ details }: { details: NonNullable<ReturnType<typeof noSketchOf>> }) {
  const t = useTranslations("execution");
  return (
    <section
      data-testid="no-sketch-card"
      className="kr-plan kr-tone-card flex flex-col gap-3 rounded-2xl px-5 py-4 text-sm text-ink-200"
    >
      <h3 className="kr-display flex items-center gap-2 text-lg font-bold text-white">
        <PencilOff aria-hidden="true" className="size-5 text-plan" />
        {t("noSketch.title")}
      </h3>
      <p data-testid="no-sketch-why" className="text-ink-300">
        {t(`noSketch.why.${details.why}`)}
      </p>
      {details.answer && (
        <div>
          <h4 className="mb-1 text-xs font-bold uppercase tracking-wide text-ink-400">{t("noSketch.answer")}</h4>
          <p data-testid="no-sketch-answer" className="whitespace-pre-line leading-relaxed">
            {details.answer}
          </p>
        </div>
      )}
      {details.sources.length > 0 && (
        <ul data-testid="no-sketch-sources" className="flex flex-col gap-1 text-xs">
          {details.sources.map((s) => (
            <li key={s.url}>
              {t("noSketch.source")}{" "}
              <a href={s.url} target="_blank" rel="noopener noreferrer nofollow" className="text-plan underline">
                {s.title || s.url}
                <ExternalLink aria-hidden="true" className="ml-1 inline size-3" />
              </a>
            </li>
          ))}
        </ul>
      )}
      <div>
        <Link href="/" data-testid="no-sketch-new-task" className="kr-btn kr-btn-primary px-3.5 py-1.5 text-xs">
          {t("view.newTask")}
        </Link>
      </div>
    </section>
  );
}
