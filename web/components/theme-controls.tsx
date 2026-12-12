"use client";

import { Globe2, Moon, Sun } from "lucide-react";
import { Lang } from "../lib/i18n";

export function ThemeControls({
  lang,
  light,
  onLang,
  onLight,
}: {
  lang: Lang;
  light: boolean;
  onLang: () => void;
  onLight: () => void;
}) {
  return (
    <div className="top-controls">
      <button aria-label="Idioma / Language" onClick={onLang}>
        <Globe2 size={16} />
        {lang.toUpperCase()}
      </button>
      <button aria-label="Tema / Theme" onClick={onLight}>
        {light ? <Moon size={18} /> : <Sun size={18} />}
      </button>
    </div>
  );
}
