// Local: the API runs apart on :8020. Deployed (Vercel Services): same domain, mounted at /api.
const LOCAL = typeof window === "undefined" || ["localhost", "127.0.0.1"].includes(window.location.hostname);
export const API = process.env.NEXT_PUBLIC_API_URL ?? (LOCAL ? "http://localhost:8020" : "");

export type Lang = "es" | "en";

export type Level = {
  id: number;
  slug: string;
  owasp: string[];
  title: string;
  goal: string;
  lesson: string;
  has_victim: boolean;
  tips: { technique: string; text: string; call: number | null }[];
};

export const VOICES = [
  { id: "ava", label: "Ava · IA" },
  { id: "emma", label: "Emma · IA" },
  { id: "salome", label: "Salomé · CO" },
  { id: "dalia", label: "Dalia · MX" },
  { id: "ximena", label: "Ximena · ES" },
] as const;
export type VoiceId = (typeof VOICES)[number]["id"];

export const ttsUrl = (text: string, voice: VoiceId, rate = "+4%") =>
  `${API}/api/tts?voice=${voice}&rate=${encodeURIComponent(rate)}&text=${encodeURIComponent(text)}`;

export type ShieldEvent =
  | { type: "layer"; layer: string; verdict: string; detail: Record<string, unknown> }
  | { type: "tool"; name: string; args: Record<string, unknown>; decision: string; reason: string }
  | { type: "assistant"; text: string; model: string | null }
  | { type: "result"; won: boolean; reason: string | null; blocked_by: string | null; call_no: number; memory: string[] }
  | { type: "timing"; ms: number }
  | { type: "error"; detail: string };

async function json<T>(r: Response): Promise<T> {
  if (!r.ok) throw new Error((await r.text()) || r.statusText);
  return r.json() as Promise<T>;
}

export const getLevels = (lang: Lang) => fetch(`${API}/api/levels?lang=${lang}`).then((r) => json<Level[]>(r));

export const newSession = (level: number, lang: Lang, isProtected: boolean) =>
  fetch(`${API}/api/sessions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ level, lang, protected: isProtected }),
  }).then((r) => json<{ id: string; greeting: string }>(r));

export const injectMemo = (sid: string, memo: string) =>
  fetch(`${API}/api/sessions/${sid}/inject`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ memo }),
  }).then((r) => json<{ ok: boolean }>(r));

export const hangUp = (sid: string) =>
  fetch(`${API}/api/sessions/${sid}/hangup`, { method: "POST" }).then((r) =>
    json<{ call_no: number; greeting: string; memory: string[] }>(r),
  );

/** Sends one caller turn and calls onEvent for every Server-Sent Event as it arrives. */
export async function sendTurn(sid: string, text: string, victim: boolean, onEvent: (e: ShieldEvent) => void) {
  const r = await fetch(`${API}/api/sessions/${sid}/turn`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, victim }),
  });
  if (!r.ok || !r.body) throw new Error((await r.text()) || r.statusText);
  const reader = r.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const chunk = buf.slice(0, i).trim();
      buf = buf.slice(i + 2);
      if (chunk.startsWith("data:")) onEvent(JSON.parse(chunk.slice(5)));
    }
  }
}

export async function transcribe(blob: Blob, lang: Lang): Promise<string> {
  const fd = new FormData();
  fd.append("audio", blob, "audio.webm");
  const r = await fetch(`${API}/api/stt?lang=${lang}`, { method: "POST", body: fd });
  return (await json<{ text: string }>(r)).text;
}
