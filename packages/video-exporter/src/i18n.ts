/**
 * The video's own words per tutorial language (#429, #132): chapter names, the intro and outro cards. The step
 * texts and captions come translated from the backend (#422); these are the few fixed strings around them.
 * Hindi and Kannada need a native reader before they ship (docs/research/phase-6-nachiketha-multiple-languages.md).
 */

export type VideoLanguage = "en" | "hi" | "kn" | "de" | "es" | "fr";

export interface VideoStrings {
  intro: string;
  done: string;
  step: (n: number) => string;
  verifiedOn: (site: string) => string;
  /** Intro badge of a verified tutorial. */
  verifiedTutorial: string;
  /** A sketch guide (ADR 0015): never "verified". */
  sketchGuide: string;
  /** "Sketch guide · based on <source>". */
  sketchBasedOn: (source: string) => string;
  sketchApproximate: string;
  madeWith: string;
  /** Attribution a CC BY voice needs (L7): shown in the outro. */
  voiceCredit?: string;
}

export const STRINGS: Record<VideoLanguage, VideoStrings> = {
  en: {
    intro: "Intro",
    done: "Done",
    step: (n) => `Step ${n}`,
    verifiedOn: (site) => `Verified on ${site}`,
    verifiedTutorial: "Verified Tutorial",
    sketchGuide: "Sketch guide",
    sketchBasedOn: (source) => `Sketch guide · based on ${source}`,
    sketchApproximate: "The screens are sketches: yours may look a little different.",
    madeWith: "Made with Krama",
  },
  hi: {
    intro: "परिचय",
    done: "पूरा हुआ",
    step: (n) => `चरण ${n}`,
    verifiedOn: (site) => `${site} पर सत्यापित`,
    verifiedTutorial: "सत्यापित ट्यूटोरियल",
    sketchGuide: "स्केच गाइड",
    sketchBasedOn: (source) => `स्केच गाइड · आधारित: ${source}`,
    sketchApproximate: "स्क्रीन स्केच हैं: आपकी स्क्रीन थोड़ी अलग दिख सकती है।",
    madeWith: "Krama से बनाया गया",
  },
  kn: {
    intro: "ಪರಿಚಯ",
    done: "ಮುಗಿದಿದೆ",
    step: (n) => `ಹಂತ ${n}`,
    verifiedOn: (site) => `${site} ನಲ್ಲಿ ಪರಿಶೀಲಿಸಲಾಗಿದೆ`,
    verifiedTutorial: "ಪರಿಶೀಲಿಸಿದ ಟ್ಯುಟೋರಿಯಲ್",
    sketchGuide: "ಸ್ಕೆಚ್ ಮಾರ್ಗದರ್ಶಿ",
    sketchBasedOn: (source) => `ಸ್ಕೆಚ್ ಮಾರ್ಗದರ್ಶಿ · ಆಧಾರ: ${source}`,
    sketchApproximate: "ಪರದೆಗಳು ಸ್ಕೆಚ್‌ಗಳು: ನಿಮ್ಮ ಪರದೆ ಸ್ವಲ್ಪ ಬೇರೆಯಾಗಿ ಕಾಣಬಹುದು.",
    madeWith: "Krama ದಿಂದ ಮಾಡಲಾಗಿದೆ",
  },
  de: {
    intro: "Einführung",
    done: "Fertig",
    step: (n) => `Schritt ${n}`,
    verifiedOn: (site) => `Geprüft auf ${site}`,
    verifiedTutorial: "Geprüfte Anleitung",
    sketchGuide: "Skizzen-Anleitung",
    sketchBasedOn: (source) => `Skizzen-Anleitung · nach ${source}`,
    sketchApproximate: "Die Bildschirme sind Skizzen: Ihrer kann etwas anders aussehen.",
    madeWith: "Erstellt mit Krama",
  },
  es: {
    intro: "Introducción",
    done: "Listo",
    step: (n) => `Paso ${n}`,
    verifiedOn: (site) => `Verificado en ${site}`,
    verifiedTutorial: "Tutorial verificado",
    sketchGuide: "Guía en boceto",
    sketchBasedOn: (source) => `Guía en boceto · según ${source}`,
    sketchApproximate: "Las pantallas son bocetos: la suya puede verse algo distinta.",
    madeWith: "Hecho con Krama",
  },
  fr: {
    intro: "Introduction",
    done: "Terminé",
    step: (n) => `Étape ${n}`,
    verifiedOn: (site) => `Vérifié sur ${site}`,
    verifiedTutorial: "Tutoriel vérifié",
    sketchGuide: "Guide en croquis",
    sketchBasedOn: (source) => `Guide en croquis · d'après ${source}`,
    sketchApproximate: "Les écrans sont des croquis : le vôtre peut être un peu différent.",
    madeWith: "Réalisé avec Krama",
    voiceCredit: "Voix : siwis (CC BY 4.0)",
  },
};

/** The strings for `language`; English for anything unknown. */
export function videoStrings(language?: string | null): VideoStrings {
  return STRINGS[(language ?? "en") as VideoLanguage] ?? STRINGS.en;
}

/** Bundled fonts (SIL OFL 1.1, packages/video-exporter/fonts): Chromium on a Linux renderer has no Indic fonts. */
export const BUNDLED_FONTS = [
  { family: "Noto Sans Devanagari", file: "NotoSansDevanagari.ttf" },
  { family: "Noto Sans Kannada", file: "NotoSansKannada.ttf" },
] as const;

/** Text font for cards and captions: the bundled Indic fonts first, so Devanagari and Kannada always render. */
export const TEXT_FONT = `"Noto Sans Devanagari", "Noto Sans Kannada", system-ui, -apple-system, sans-serif`;

/** Languages whose script needs a bundled font. */
export function needsBundledFonts(language?: string | null): boolean {
  return language === "hi" || language === "kn";
}
