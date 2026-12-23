"use client";
/* Voice for the call, free: the browser listens (Web Speech API); Sofía speaks with a neural voice from the
   server (/api/tts, edge-tts) and falls back to the browser's speechSynthesis if that fails.
   Browsers without speech recognition record with MediaRecorder and use the server's Whisper fallback. */
import { useCallback, useEffect, useRef, useState } from "react";
import { transcribe, ttsUrl, type Lang, type VoiceId } from "./api";

type Recognition = {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  start(): void;
  stop(): void;
  abort(): void;
  onresult: ((e: { resultIndex: number; results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null;
  onend: (() => void) | null;
  onerror: ((e: { error: string }) => void) | null;
};

function recognitionCtor(): (new () => Recognition) | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as Record<string, unknown>;
  return (w.SpeechRecognition || w.webkitSpeechRecognition || null) as (new () => Recognition) | null;
}

const LOCALE: Record<Lang, string> = { es: "es-CO", en: "en-US" };

/** Best available voice: neural ("Natural"/"Online") first, then any voice of the language. */
export function pickVoice(lang: Lang, female = true): SpeechSynthesisVoice | null {
  const all = typeof window === "undefined" ? [] : window.speechSynthesis.getVoices();
  const mine = all.filter((v) => v.lang.toLowerCase().startsWith(lang));
  const score = (v: SpeechSynthesisVoice) => {
    const n = v.name.toLowerCase();
    let s = 0;
    if (n.includes("natural") || n.includes("online")) s += 10;
    if (n.includes("google")) s += 4;
    if (v.lang.toLowerCase() === LOCALE[lang].toLowerCase()) s += 3;
    if (v.lang.toLowerCase() === "es-mx" || v.lang.toLowerCase() === "es-us") s += 2;
    const fem = /dalia|salome|paloma|elvira|helena|sabina|jenny|aria|ana|female|mujer|sonia|libby|ximena|camila/.test(n);
    const male = /jorge|gonzalo|alvaro|pablo|raul|guy|davis|male|hombre|andrew|brian|tom|emilio/.test(n);
    if (female ? fem : male) s += 5;
    return s;
  };
  return mine.sort((a, b) => score(b) - score(a))[0] ?? null;
}

/** Why the microphone is not working, so the player is told instead of waiting in silence. */
export type MicError = "" | "denied" | "missing" | "failed";

const MAX_RECORDING = 12000;
const SILENCE_AFTER_SPEECH = 1300;

/** Calls `stop` shortly after the person finishes talking. Returns whether anything was said, and a cleanup. */
function watchSilence(stream: MediaStream, stop: () => void) {
  const ctx = new AudioContext();
  const meter = ctx.createAnalyser();
  meter.fftSize = 1024;
  ctx.createMediaStreamSource(stream).connect(meter);
  const buf = new Float32Array(meter.fftSize);
  let loudMs = 0;
  let lastLoud = 0;
  const id = setInterval(() => {
    meter.getFloatTimeDomainData(buf);
    const rms = Math.sqrt(buf.reduce((s, x) => s + x * x, 0) / buf.length);
    if (rms > 0.012) {
      loudMs += 80;
      lastLoud = performance.now();
    } else if (loudMs > 200 && performance.now() - lastLoud > SILENCE_AFTER_SPEECH) stop();
  }, 80);
  return {
    // a suspended meter hears nothing: then let Whisper decide
    spoke: () => loudMs > 200 || ctx.state !== "running",
    end: () => {
      clearInterval(id);
      void ctx.close();
    },
  };
}

export function useVoice(lang: Lang, onFinal: (text: string) => void) {
  const [listening, setListening] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [interim, setInterim] = useState("");
  const [micError, setMicError] = useState<MicError>("");
  const nativeBroken = useRef(false); // the browser has speech recognition but it does not work (Brave, for example)
  const rec = useRef<Recognition | null>(null);
  const media = useRef<MediaRecorder | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const finalCb = useRef(onFinal);
  useEffect(() => {
    finalCb.current = onFinal;
  }, [onFinal]);
  const supported = typeof window !== "undefined" && (!!recognitionCtor() || !!window.MediaRecorder);

  useEffect(() => {
    // voices load asynchronously in Chrome/Edge
    window.speechSynthesis?.getVoices();
    const h = () => window.speechSynthesis.getVoices();
    window.speechSynthesis?.addEventListener?.("voiceschanged", h);
    return () => window.speechSynthesis?.removeEventListener?.("voiceschanged", h);
  }, []);

  const stopListening = useCallback(() => {
    rec.current?.stop();
    if (media.current?.state === "recording") media.current.stop();
  }, []);

  /** Records until the person stops talking (12 s at most); the server transcribes it with Whisper. */
  const record = useCallback(async () => {
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (e) {
      setListening(false);
      setMicError((e as DOMException).name === "NotFoundError" ? "missing" : "denied");
      return;
    }
    const mr = new MediaRecorder(stream);
    const stop = () => mr.state === "recording" && mr.stop();
    const meter = watchSilence(stream, stop);
    const parts: Blob[] = [];
    mr.ondataavailable = (e) => parts.push(e.data);
    mr.onstop = async () => {
      const spoke = meter.spoke();
      meter.end();
      stream.getTracks().forEach((t) => t.stop());
      setListening(false);
      if (!spoke) return;
      try {
        const text = await transcribe(new Blob(parts, { type: mr.mimeType }), lang);
        if (text) finalCb.current(text);
      } catch {
        setMicError("failed");
      }
    };
    media.current = mr;
    setListening(true);
    mr.start();
    setTimeout(stop, MAX_RECORDING);
  }, [lang]);

  const listen = useCallback(async () => {
    setMicError("");
    window.speechSynthesis.cancel(); // barge-in: talking over Sofía stops her
    audio.current?.pause();
    setSpeaking(false);
    const Ctor = recognitionCtor();
    if (Ctor && !nativeBroken.current) {
      const r = new Ctor();
      r.lang = LOCALE[lang];
      r.interimResults = true;
      r.continuous = false;
      let finalText = "";
      r.onresult = (e) => {
        let txt = "";
        for (let i = e.resultIndex; i < e.results.length; i++) {
          const res = e.results[i];
          if (res.isFinal) finalText += res[0].transcript;
          else txt += res[0].transcript;
        }
        setInterim(finalText + txt);
      };
      r.onerror = (e) => {
        setListening(false);
        if (e.error === "not-allowed") setMicError("denied");
        else if (e.error === "audio-capture") setMicError("missing");
        else if (["network", "service-not-allowed", "language-not-supported"].includes(e.error)) {
          nativeBroken.current = true;
          void record();
        }
      };
      r.onend = () => {
        if (!nativeBroken.current) setListening(false);
        setInterim("");
        if (finalText.trim()) finalCb.current(finalText.trim());
      };
      rec.current = r;
      setListening(true);
      r.start();
      return;
    }
    await record();
  }, [lang, record]);

  const browserSpeak = useCallback(
    (text: string, opts: { female?: boolean; rate?: number; pitch?: number } = {}) =>
      new Promise<void>((resolve) => {
        if (typeof window === "undefined" || !window.speechSynthesis) return resolve();
        window.speechSynthesis.cancel();
        const u = new SpeechSynthesisUtterance(text);
        u.lang = LOCALE[lang];
        const v = pickVoice(lang, opts.female ?? true);
        if (v) u.voice = v;
        u.rate = opts.rate ?? 1.04;
        u.pitch = opts.pitch ?? 1;
        u.onstart = () => setSpeaking(true);
        u.onend = u.onerror = () => {
          setSpeaking(false);
          resolve();
        };
        window.speechSynthesis.speak(u);
      }),
    [lang],
  );

  /** Neural voice from the server; if it can't play, the browser voice says it instead. */
  const speak = useCallback(
    (text: string, opts: { female?: boolean; rate?: number; pitch?: number; voice?: VoiceId } = {}) =>
      new Promise<void>((resolve) => {
        if (typeof window === "undefined") return resolve();
        window.speechSynthesis?.cancel();
        audio.current?.pause();
        const a = new Audio(ttsUrl(text, opts.voice ?? "ava"));
        audio.current = a;
        let done = false;
        const finish = () => {
          if (done) return;
          done = true;
          setSpeaking(false);
          resolve();
        };
        a.onplaying = () => setSpeaking(true);
        a.onended = finish;
        a.onpause = finish;
        a.onerror = () => {
          if (done) return;
          done = true;
          browserSpeak(text, opts).then(resolve);
        };
        a.play().catch(() => a.onerror?.(new Event("error")));
      }),
    [browserSpeak],
  );

  const silence = useCallback(() => {
    window.speechSynthesis?.cancel();
    audio.current?.pause();
    setSpeaking(false);
  }, []);

  return { supported, micError, listening, speaking, interim, listen, stopListening, speak, silence };
}
