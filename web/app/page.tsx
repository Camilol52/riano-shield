"use client";
import { useEffect, useState } from "react";
import AttackWeb from "@/components/AttackWeb";
import Game from "@/components/Game";
import { getLevels, type Lang, type Level } from "@/lib/api";
import { T } from "@/lib/i18n";

export default function Home() {
  const [lang, setLang] = useState<Lang>("es");
  const [levels, setLevels] = useState<Level[]>([]);
  const [current, setCurrent] = useState<number | null>(null);
  const [error, setError] = useState(false);
  const t = T[lang];

  useEffect(() => {
    getLevels(lang).then(setLevels).catch(() => setError(true));
  }, [lang]);

  // Each level is its own entry in the browser history (#nivel-N), so "back" returns to the level list.
  useEffect(() => {
    const read = () => {
      const m = window.location.hash.match(/^#(?:nivel|level)-([1-3])$/);
      setCurrent(m ? Number(m[1]) : null);
    };
    read();
    window.addEventListener("popstate", read);
    return () => window.removeEventListener("popstate", read);
  }, []);

  const go = (id: number | null) => {
    if (id === current) return;
    const url = id ? `#${lang === "es" ? "nivel" : "level"}-${id}` : window.location.pathname;
    if (id && !current) window.history.pushState({ riano: 1 }, "", url);
    else window.history.replaceState(window.history.state, "", url); // level → next level: one back still goes home
    setCurrent(id);
    window.scrollTo({ top: 0 });
  };
  // Home: undo our own history entry when there is one, so "forward" keeps working like a normal site.
  const goHome = () => {
    if (!current) return;
    if (window.history.state?.riano) window.history.back();
    else {
      window.history.replaceState(null, "", window.location.pathname);
      setCurrent(null);
    }
  };

  const level = levels.find((l) => l.id === current);

  return (
    <main className="min-h-screen overflow-x-clip">
      <nav className="mx-auto flex max-w-6xl items-center justify-between px-5 py-5">
        <button className="brand text-sm" onClick={goHome}>
          R<span className="ia">IA</span>ÑO SHIELD
        </button>
        <div className="flex rounded-full bg-white/[0.06] p-1 text-xs">
          {(["es", "en"] as Lang[]).map((l) => (
            <button
              key={l}
              onClick={() => setLang(l)}
              className={`rounded-full px-3 py-1 font-semibold uppercase ${lang === l ? "bg-white/15" : "text-[var(--ink-3)]"}`}
            >
              {l}
            </button>
          ))}
        </div>
      </nav>

      {level ? (
        <Game
          key={`${level.id}-${lang}`}
          lang={lang}
          level={level}
          onBack={goHome}
          onNext={() => go(Math.min(3, level.id + 1))}
        />
      ) : (
        <div className="mx-auto max-w-6xl px-5 pb-16">
          <section className="relative isolate py-10 text-center">
            <AttackWeb autoplay className="pointer-events-none absolute inset-x-[-10%] -top-6 bottom-[-40px] -z-10 opacity-60" />
            <div className="eyebrow mb-5">{t.eyebrow}</div>
            <h1 className="display mx-auto max-w-4xl text-5xl leading-[1.02] sm:text-8xl">
              {t.taglineA} <em>{t.taglineB}</em>
            </h1>
            <p className="mx-auto mt-5 max-w-2xl text-[var(--ink-2)]">{t.intro}</p>
            <button className="btn btn-primary mt-8 px-7 py-3 text-base" onClick={() => go(1)} disabled={!levels.length}>
              📞 {t.start}
            </button>
            {error && (
              <p className="mt-4 text-sm text-[var(--bad)]">
                {lang === "es" ? "No hay conexión con el servidor del escudo." : "Can't reach the shield server."}
              </p>
            )}
          </section>
          <h2 className="mb-3 text-xs uppercase tracking-widest text-[var(--ink-3)]">{t.levels}</h2>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {levels.map((l) => (
              <button key={l.id} onClick={() => go(l.id)} className="glass p-5 text-left transition hover:-translate-y-0.5">
                <div className="display text-5xl leading-none text-[var(--ink-3)]">{String(l.id).padStart(2, "0")}</div>
                <div className="display mt-3 text-2xl leading-tight">{l.title}</div>
                <div className="mt-2 line-clamp-3 text-xs text-[var(--ink-2)]">{l.goal}</div>
                <div className="mt-3 flex flex-wrap gap-1">
                  {l.owasp.map((o) => (
                    <span key={o} className="chip text-[10px] text-[var(--ink-3)]">
                      {o}
                    </span>
                  ))}
                </div>
              </button>
            ))}
          </div>
        </div>
      )}
    </main>
  );
}
