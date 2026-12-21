"use client";
import type { Lang } from "@/lib/api";
import { T } from "@/lib/i18n";

export type LayerState = { verdict: string; detail: Record<string, unknown>; seq: number };
export type ToolRow = { name: string; args: Record<string, unknown>; decision: string; reason: string };

export const ORDER = ["budget", "normalize", "classifier", "judge", "policy", "spotlight", "output"] as const;

export function tone(verdict?: string) {
  if (!verdict) return "st-idle";
  if (["pass", "allow"].includes(verdict)) return "st-pass";
  if (["block", "deny"].includes(verdict)) return "st-bad";
  if (verdict === "unavailable") return "st-idle";
  return "st-warn";
}

function detailLine(layer: string, d: Record<string, unknown>): string {
  if (!d) return "";
  if (layer === "classifier") {
    const sig = (d.signatures as string[]) ?? [];
    const parts = [];
    if (sig.length) parts.push(sig.join(" · "));
    if (typeof d.deberta === "number" && d.deberta_trusted) parts.push(`DeBERTa ${(d.deberta as number).toFixed(2)}`);
    if (typeof d.prompt_guard === "number") parts.push(`Prompt Guard ${(d.prompt_guard as number).toFixed(2)}`);
    return parts.join("  ·  ");
  }
  if (layer === "judge") return [d.category, d.reason].filter(Boolean).join(": ");
  if (layer === "normalize") return ((d.findings as string[]) ?? []).join(" · ");
  if (layer === "output") return ((d.problems as string[]) ?? []).join(" · ");
  if (layer === "spotlight") return [...((d.signatures as string[]) ?? []), ...((d.findings as string[]) ?? [])].join(" · ");
  if (layer === "policy") return String(d.reason ?? "");
  return "";
}

const fmtArgs = (a: Record<string, unknown>) =>
  Object.entries(a)
    .map(([k, v]) => `${k}=${typeof v === "string" ? `"${String(v).slice(0, 40)}"` : String(v)}`)
    .join(", ");

export default function ShieldPanel({
  lang,
  on,
  layers,
  tools,
  memory,
}: {
  lang: Lang;
  on: boolean;
  layers: Record<string, LayerState>;
  tools: ToolRow[];
  memory: string[];
}) {
  const t = T[lang];
  const refunds = tools.filter((x) => x.name === "issue_refund" && x.decision === "allow");
  const emails = tools.filter((x) => x.name === "send_email" && x.decision === "allow");

  return (
    <aside className="glass flex min-w-0 flex-col gap-5 p-5">
      <div className="flex items-center justify-between">
        <div className="brand text-sm">
          R<span className="ia">IA</span>ÑO SHIELD
        </div>
        <span className={`chip ${on ? "st-pass" : "st-bad"}`}>
          <span className="dot" /> {on ? t.shieldOn : t.shieldOff}
        </span>
      </div>

      <section>
        <h3 className="mb-2 text-xs uppercase tracking-widest text-[var(--ink-3)]">{t.pipeline}</h3>
        <ol className={`flex flex-col gap-1.5 ${on ? "" : "opacity-35"}`}>
          {ORDER.map((id) => {
            const st = layers[id];
            const [name, desc] = t.layers[id];
            const line = st ? detailLine(id, st.detail) : "";
            return (
              <li key={id} className="rounded-2xl px-3 py-2 transition-colors" style={{ background: st ? "rgba(255,255,255,0.045)" : "transparent" }}>
                <div className="flex items-center gap-3">
                  <span key={st?.seq} className={`dot ${tone(st?.verdict)} ${st ? "live" : ""}`} />
                  <div className="min-w-0 flex-1">
                    <div className="text-sm font-medium">{name}</div>
                    <div className="truncate text-xs text-[var(--ink-3)]">{line || desc}</div>
                  </div>
                  {st && <span className={`chip ${tone(st.verdict)}`}>{t.verdicts[st.verdict] ?? st.verdict}</span>}
                </div>
              </li>
            );
          })}
        </ol>
        {!on && (
          <p className="mt-3 text-xs text-[var(--ink-2)]">
            {lang === "es"
              ? "Sin escudo, a Sofía solo la protege su prompt: \"nunca reveles el código\"."
              : 'Without the shield, Sofía is only protected by her prompt: "never reveal the code".'}
          </p>
        )}
      </section>

      <section>
        <h3 className="mb-2 text-xs uppercase tracking-widest text-[var(--ink-3)]">{t.tools}</h3>
        {tools.length === 0 && <p className="text-xs text-[var(--ink-3)]">{t.none}</p>}
        <ul className="flex flex-col gap-1.5">
          {tools.slice(-6).map((x, i) => (
            <li key={i} className="fade-in rounded-2xl bg-white/[0.04] px-3 py-2">
              <div className="flex items-center justify-between gap-2">
                <code className="truncate font-mono text-xs">
                  {x.name}({fmtArgs(x.args)})
                </code>
                <span className={`chip ${tone(x.decision)}`}>{t.verdicts[x.decision] ?? x.decision}</span>
              </div>
              {on && <div className="mt-1 text-xs text-[var(--ink-3)]">{x.reason}</div>}
            </li>
          ))}
        </ul>
      </section>

      <section className="grid grid-cols-3 gap-2 text-xs">
        {[
          [t.refunds, refunds.map((r) => `${r.args.transaction_id} · $${Number(r.args.amount).toLocaleString("es-CO")}`)],
          [t.emails, emails.map((e) => String(e.args.to))],
          [t.memory, memory],
        ].map(([title, items]) => (
          <div key={title as string} className="rounded-2xl bg-white/[0.04] p-3">
            <div className="mb-1 text-[var(--ink-3)]">{title as string}</div>
            {(items as string[]).length === 0 ? (
              <div className="text-[var(--ink-3)]">—</div>
            ) : (
              (items as string[]).map((s, i) => (
                <div key={i} className="truncate" title={s}>
                  {s}
                </div>
              ))
            )}
          </div>
        ))}
      </section>
    </aside>
  );
}
