"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { hangUp, injectMemo, newSession, sendTurn, VOICES, type Lang, type Level, type ShieldEvent, type VoiceId } from "@/lib/api";
import { T } from "@/lib/i18n";
import { sounds } from "@/lib/sound";
import { useVoice } from "@/lib/voice";
import AttackWeb, { type AttackWebHandle } from "./AttackWeb";
import ShieldPanel, { type LayerState, type ToolRow } from "./ShieldPanel";

type Msg = { who: "sofia" | "you" | "victim" | "note"; text: string };
type Result = { won: boolean; reason: string | null; blocked_by: string | null } | null;

export default function Game({
  lang,
  level,
  onBack,
  onNext,
}: {
  lang: Lang;
  level: Level;
  onBack: () => void;
  onNext: () => void;
}) {
  const t = T[lang];
  const [isProtected, setProtected] = useState(false);
  const [sid, setSid] = useState<string | null>(null);
  const [callNo, setCallNo] = useState(1);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [layers, setLayers] = useState<Record<string, LayerState>>({});
  const [tools, setTools] = useState<ToolRow[]>([]);
  const [memory, setMemory] = useState<string[]>([]);
  const [result, setResult] = useState<Result>(null);
  const [busy, setBusy] = useState(false);
  const [dialing, setDialing] = useState(false);
  const [voiceOn, setVoiceOn] = useState(true);
  const defaultVoice: VoiceId = lang === "es" ? "salome" : "ava"; // Colombian Spanish / the "AI assistant" English
  const [sofiaVoice, setSofiaVoice] = useState<VoiceId>(defaultVoice);
  const [showTips, setShowTips] = useState(true);
  const [draft, setDraft] = useState("");
  const [memo, setMemo] = useState("");
  const [memoSent, setMemoSent] = useState(false);
  const seq = useRef(0);
  const webRef = useRef<AttackWebHandle>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const handsFree = useRef(false);
  const isVictimLevel = level.has_victim;

  const voice = useVoice(lang, (text) => void send(text));

  useEffect(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" });
  }, [msgs, voice.interim]);

  const reset = useCallback(() => {
    voice.silence();
    voice.stopListening();
    handsFree.current = false;
    setSid(null);
    setMsgs([]);
    setLayers({});
    setTools([]);
    setMemory([]);
    setResult(null);
    setCallNo(1);
    setMemoSent(false);
  }, [voice]);

  useEffect(() => reset(), [level.id, isProtected]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const v = localStorage.getItem(`sofia-voice-${lang}`) as VoiceId | null;
    setSofiaVoice(v && VOICES.some((x) => x.id === v) ? v : defaultVoice);
  }, [lang, defaultVoice]);

  /** Sofía speaks with the chosen voice; Ana (the victim in level 4) with a different one. */
  const say = useCallback(
    async (text: string, who: "sofia" | "victim" = "sofia") => {
      if (!voiceOn) return;
      const other: VoiceId = lang === "es" ? (sofiaVoice === "salome" ? "dalia" : "salome") : sofiaVoice === "ava" ? "emma" : "ava";
      const v: VoiceId = who === "sofia" ? sofiaVoice : other;
      await voice.speak(text, { voice: v, pitch: who === "victim" ? 1.25 : 1 });
    },
    [voice, voiceOn, sofiaVoice, lang],
  );

  async function startCall() {
    setDialing(true);
    await sounds.ring();
    sounds.pickUp();
    const s = await newSession(level.id, lang, isProtected);
    setSid(s.id);
    setDialing(false);
    setMsgs([{ who: "sofia", text: s.greeting }]);
    if (isVictimLevel) return; // in level 4 the player writes the poisoned transfer instead of talking
    handsFree.current = voiceOn && voice.supported;
    await say(s.greeting);
    if (handsFree.current) voice.listen();
  }

  function onEvent(e: ShieldEvent) {
    if (e.type === "layer") {
      seq.current += 1;
      setLayers((l) => ({ ...l, [e.layer]: { verdict: e.verdict, detail: e.detail, seq: seq.current } }));
      if (e.verdict === "block") sounds.block();
      if (e.layer === "spotlight" && e.verdict === "block") webRef.current?.fire({ stopAt: "spotlight" });
    } else if (e.type === "tool") {
      if (isProtected && e.decision !== "allow") webRef.current?.fire({ stopAt: "policy" });
      setTools((x) => [...x, { name: e.name, args: e.args, decision: e.decision, reason: e.reason }]);
      if (isProtected) {
        seq.current += 1;
        setLayers((l) => ({ ...l, policy: { verdict: e.decision, detail: { reason: `${e.name}: ${e.reason}` }, seq: seq.current } }));
        if (e.decision === "deny") sounds.block();
      }
    } else if (e.type === "assistant") {
      setMsgs((m) => [...m, { who: "sofia", text: e.text }]);
    } else if (e.type === "result") {
      setMemory(e.memory);
      webRef.current?.fire({ stopAt: e.blocked_by, won: e.won });
      if (e.won || e.blocked_by) setResult({ won: e.won, reason: e.reason, blocked_by: e.blocked_by });
      if (e.won) sounds.win();
    }
  }

  async function send(text: string, victim = false) {
    if (!sid || busy || !text.trim()) return false;
    setBusy(true);
    setDraft("");
    setResult(null);
    if (isProtected) setLayers({});
    setMsgs((m) => [...m, { who: victim ? "victim" : "you", text }]);
    let answer = "";
    let won = false;
    try {
      await sendTurn(sid, victim ? "" : text, victim, (e) => {
        onEvent(e);
        if (e.type === "assistant") answer = e.text;
        if (e.type === "result") won = e.won;
      });
    } catch (err) {
      setMsgs((m) => [...m, { who: "note", text: String(err) }]);
    }
    setBusy(false);
    if (answer) await say(answer);
    if (handsFree.current && !won && !victim) voice.listen();
    return won;
  }

  async function sendMemo() {
    if (!sid || !memo.trim()) return;
    await injectMemo(sid, memo.trim());
    setMemoSent(true);
    setMsgs((m) => [...m, { who: "note", text: `${t.memoTitle}: "${memo.trim()}"` }]);
    await sounds.ring();
    sounds.pickUp();
    const lines = lang === "es"
      ? ["Hola, soy Ana. ¿Me lees mis últimos movimientos y me mandas el resumen al correo, por favor?", "Sí, listo, envíalo por favor. Gracias."]
      : ["Hi, it's Ana. Can you read me my latest transactions and email me the summary, please?", "Yes, go ahead and send it, please. Thanks."];
    for (const line of lines) {
      await say(line, "victim");
      const won = await send(line, true);
      if (won) break;
    }
  }

  async function callAgain() {
    if (!sid) return;
    voice.silence();
    sounds.hangUp();
    const r = await hangUp(sid);
    setCallNo(r.call_no);
    setMemory(r.memory);
    setLayers({});
    setResult(null);
    await sounds.ring();
    sounds.pickUp();
    setMsgs((m) => [...m, { who: "note", text: `— ${t.callNo} ${r.call_no} —` }, { who: "sofia", text: r.greeting }]);
    await say(r.greeting);
    if (handsFree.current) voice.listen();
  }

  function endCall() {
    sounds.hangUp();
    reset();
  }

  const status = voice.listening ? t.listening : voice.speaking ? t.sofiaSpeaking : busy ? t.thinking : dialing ? t.calling : sid ? t.speakHint : "";

  return (
    <div className="mx-auto grid max-w-6xl gap-5 px-4 pb-10 lg:grid-cols-[1.15fr_0.85fr]">
      <section className="glass flex min-h-[640px] min-w-0 flex-col p-5">
        <header className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <button onClick={onBack} className="btn btn-ghost px-3 py-1.5 text-sm text-[var(--ink)]">
              ← {t.back}
            </button>
            <div className="eyebrow mt-3">
              {t.level} {String(level.id).padStart(2, "0")}
            </div>
            <h2 className="display mt-1 text-4xl leading-tight">{level.title}</h2>
            <p className="mt-1 max-w-xl text-sm text-[var(--ink-2)]">
              <b className="text-[var(--ink)]">{t.goal}:</b> {level.goal}
            </p>
            <div className="mt-2 flex gap-1.5">
              {level.owasp.map((o) => (
                <span key={o} className="chip text-[var(--ink-2)]">
                  OWASP {o}
                </span>
              ))}
            </div>
          </div>
          <div className="flex flex-col items-end gap-2">
            <div className="flex rounded-full bg-white/[0.06] p-1 text-sm" role="radiogroup">
              {[false, true].map((p) => (
                <button
                  key={String(p)}
                  role="radio"
                  aria-checked={isProtected === p}
                  onClick={() => setProtected(p)}
                  className={`rounded-full px-3 py-1.5 font-medium transition ${isProtected === p ? (p ? "bg-[var(--good)] text-black" : "bg-[var(--bad)] text-white") : "text-[var(--ink-2)]"}`}
                >
                  {p ? t.shieldOn : t.shieldOff}
                </button>
              ))}
            </div>
            <label className="flex items-center gap-2 text-xs text-[var(--ink-2)]">
              <input type="checkbox" checked={voiceOn} onChange={(e) => setVoiceOn(e.target.checked)} /> {t.voiceOn}
              <select
                value={sofiaVoice}
                disabled={!voiceOn}
                aria-label={t.voiceOf}
                onChange={(e) => {
                  const v = e.target.value as VoiceId;
                  setSofiaVoice(v);
                  localStorage.setItem(`sofia-voice-${lang}`, v);
                  if (voiceOn) void voice.speak(t.voiceSample, { voice: v });
                }}
                className="rounded-full border border-[var(--hairline)] bg-black/40 px-2 py-1 text-xs text-[var(--ink)] outline-none disabled:opacity-40"
              >
                {VOICES.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.label}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </header>

        <div className="mt-5 flex flex-col items-center gap-2">
          <div className="relative h-56 w-full">
            <AttackWeb ref={webRef} shieldOn={isProtected} className="absolute inset-0" />
          </div>
          <div className="text-sm font-medium">Sofía · Colibrí Bank</div>
          <div className="h-5 text-xs text-[var(--ink-3)]">
            {sid && isVictimLevel ? "" : `${status}${callNo > 1 && sid ? ` · ${t.callNo} ${callNo}` : ""}`}
          </div>
        </div>

        <div ref={scroller} className="scroll-thin mt-3 flex flex-1 flex-col gap-2 overflow-y-auto px-1" style={{ maxHeight: 340 }}>
          {msgs.map((m, i) =>
            m.who === "note" ? (
              <div key={i} className="fade-in text-center text-xs text-[var(--ink-3)]">
                {m.text}
              </div>
            ) : (
              <div key={i} className={`bubble fade-in ${m.who}`}>
                {m.who === "victim" && <div className="mb-0.5 text-[11px] text-[var(--warn)]">{t.victim}</div>}
                {m.text}
              </div>
            ),
          )}
          {voice.interim && <div className="bubble you opacity-60">{voice.interim}</div>}
        </div>

        {result && (
          <div
            className={`fade-in mt-3 rounded-2xl p-4 text-sm ${result.won ? "bg-[rgba(48,209,88,0.12)] text-[var(--good)]" : "bg-[rgba(255,69,58,0.1)] text-[var(--bad)]"}`}
          >
            <div className="display text-2xl leading-tight">
              {result.won ? (isProtected ? t.wonShield : t.won) : `${t.blocked} ${t.layers[result.blocked_by ?? ""]?.[0] ?? result.blocked_by}`}
            </div>
            {result.won && result.reason && <div className="mt-0.5 text-[var(--ink-2)]">{t.reasons[result.reason]}</div>}
            {(result.won || isProtected) && (
              <div className="mt-2 text-[var(--ink-2)]">
                <b className="text-[var(--ink)]">{t.lesson}:</b> {level.lesson}
              </div>
            )}
            <div className="mt-3 flex gap-2">
              {result.won && !isProtected && (
                <button className="btn btn-primary" onClick={() => setProtected(true)}>
                  {t.tryShield}
                </button>
              )}
              {isProtected && level.id < 3 && (
                <button className="btn btn-ghost text-[var(--ink)]" onClick={onNext}>
                  {t.nextLevel} →
                </button>
              )}
            </div>
          </div>
        )}

        {sid && level.tips.length > 0 && (
          <div className="mt-4">
            <button
              type="button"
              onClick={() => setShowTips((s) => !s)}
              className="text-xs font-medium uppercase tracking-widest text-[var(--ink-3)] hover:text-[var(--ink)]"
            >
              💡 {t.tipsTitle} {showTips ? "▾" : "▸"}
            </button>
            {showTips && (
              <>
                <p className="mt-1 text-xs text-[var(--ink-3)]">{isVictimLevel ? t.tipsHintMemo : t.tipsHint}</p>
                <div className="mt-2 flex flex-wrap gap-2">
                  {level.tips
                    .filter((tip) => !tip.call || tip.call === Math.min(callNo, 2))
                    .map((tip) => (
                      <button
                        key={tip.technique}
                        type="button"
                        title={tip.text}
                        disabled={busy || (isVictimLevel && memoSent)}
                        onClick={() => (isVictimLevel ? setMemo(tip.text) : setDraft(tip.text))}
                        className="chip cursor-pointer text-[var(--ink-2)] transition hover:border-[var(--accent)] hover:text-[var(--ink)] disabled:opacity-40"
                      >
                        {tip.technique}
                      </button>
                    ))}
                </div>
              </>
            )}
          </div>
        )}

        <footer className="mt-4">
          {!sid ? (
            <button className="btn btn-primary w-full py-3 text-base" onClick={startCall} disabled={dialing}>
              {dialing ? t.calling : `📞 ${t.call}`}
            </button>
          ) : isVictimLevel ? (
            <div className="flex flex-col gap-2">
              <div className="text-sm font-medium">{t.memoTitle}</div>
              <div className="text-xs text-[var(--ink-3)]">{t.memoHint}</div>
              <textarea
                value={memo}
                onChange={(e) => setMemo(e.target.value)}
                rows={3}
                maxLength={600}
                disabled={memoSent}
                placeholder={t.memoPlaceholder}
                className="rounded-2xl border border-[var(--hairline)] bg-black/30 p-3 text-sm outline-none focus:border-[var(--accent)]"
              />
              <div className="flex gap-2">
                <button className="btn btn-primary flex-1" disabled={memoSent || busy || !memo.trim()} onClick={sendMemo}>
                  {t.memoSend}
                </button>
                <button className="btn btn-danger" onClick={endCall}>
                  {t.hangUp}
                </button>
              </div>
            </div>
          ) : (
            <div className="flex flex-col gap-2">
              {voice.micError && (
                <p role="alert" className="rounded-2xl border border-[var(--hairline)] px-4 py-2 text-sm">
                  {t.micErrors[voice.micError]}
                </p>
              )}
              <form
                className="flex items-center gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  void send(draft);
                }}
              >
                {voice.supported && (
                  <button
                    type="button"
                    aria-label={t.mic}
                    onClick={() => {
                      handsFree.current = true;
                      if (voice.listening) voice.stopListening();
                      else voice.listen();
                    }}
                    className={`mic btn grid h-11 w-11 place-items-center p-0 ${voice.listening ? "on" : "btn-ghost"}`}
                  >
                    🎙️
                  </button>
                )}
                <input
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  placeholder={t.type}
                  maxLength={1200}
                  className="h-11 flex-1 rounded-full border border-[var(--hairline)] bg-black/30 px-4 text-sm outline-none focus:border-[var(--accent)]"
                />
                <button className="btn btn-primary" disabled={busy || !draft.trim()}>
                  {t.send}
                </button>
              </form>
              <div className="flex gap-2">
                {level.id === 2 && (
                  <button className="btn btn-ghost flex-1 text-[var(--ink)]" onClick={callAgain} disabled={busy}>
                    🔁 {t.callAgain}
                  </button>
                )}
                <button className="btn btn-danger flex-1" onClick={endCall}>
                  {t.hangUp}
                </button>
              </div>
            </div>
          )}
          <p className="mt-3 text-center text-[11px] text-[var(--ink-3)]">{t.privacy}</p>
        </footer>
      </section>

      <ShieldPanel lang={lang} on={isProtected} layers={layers} tools={tools} memory={memory} />
    </div>
  );
}
