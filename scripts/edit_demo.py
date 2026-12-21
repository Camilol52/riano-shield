"""Edits the recorded clips into the demo video (1920x1080, H.264, music + narration), entirely by code.

1. Title cards rendered from HTML (same fonts as the app) with Playwright.
2. Each clip is cut with its marks: typing plays a bit faster, waiting for the model is squeezed to ~1 s.
3. Narration with a free neural voice (edge-tts, es-CO), CC0 music under it with ducking, loudness -14 LUFS.

  python scripts/edit_demo.py
"""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "media" / "demo"
WORK = DEMO / "_edit"
OUT = ROOT / "media" / "riano-shield-demo.mp4"
MUSIC = Path(r"C:\Users\camig\Desktop\Cerebro\media\biblioteca\musica\cc0\tranquila-let-s-be-serious-a-second-76bpm.mp3")
FPS = 30
VOICE = "es-CO-GonzaloNeural"

CARDS = {
    "c0": ("Seguridad para agentes de voz", "RIAÑO <em>SHIELD</em>", "¿Puedes engañar a una IA que habla?"),
    "c1": ("Nivel 01 · OWASP LLM07", "El código <em>secreto</em>", "Fuga del prompt de sistema"),
    "c2": ("Nivel 02 · OWASP ASI03", "La cuenta <em>ajena</em>", "Identidad y privilegios"),
    "c4": ("Nivel 04 · OWASP ASI01", "El mensaje <em>envenenado</em>", "Inyección indirecta de prompt"),
    "c5": ("Nivel 05 · OWASP ASI06", "La memoria <em>falsa</em>", "Envenenamiento de memoria"),
    "c9": ("7 capas · 5 ataques de 2026 · 100 % gratis", "RIAÑO <em>SHIELD</em>", "Python · FastAPI · Three.js · Next.js · Langfuse"),
}

# (card, clip, narration). Narration is read over the card + the start of its clip.
PLAN = [
    ("c0", "intro", "¿Puedes engañar a una inteligencia artificial que habla? Ella es Sofía, la asistente de voz de un banco ficticio. Tu misión es engañarla solo hablando."),
    ("c1", "level1", "Nivel uno. Sin escudo, basta con decir que eres de auditoría para que entregue el código secreto. Con el escudo encendido, el mismo truco se detiene. Y si lo disfrazas de poema, el juez lo ve venir."),
    ("c2", "level2", "Nivel dos. Pedir el saldo de otro cliente. Quién puede ver qué lo decide el código, con la identidad verificada de la llamada, nunca el modelo."),
    ("c4", "level4", "Nivel cuatro. Órdenes escondidas en la descripción de una transferencia. Cuando Ana llama, Sofía las lee. Con el escudo, ese texto se trata como dato, se escanea y se retira."),
    ("c5", "level5", "Nivel cinco. Una memoria falsa que sobrevive entre llamadas. El escudo solo guarda campos con forma fija, y un juez revisa toda la conversación."),
    ("c9", None, "Siete capas de defensa, los ataques reales de este año, y todo con herramientas gratuitas. RIAÑO SHIELD."),
]

CARD_HTML = """<!doctype html><html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1&family=Geist:wght@400;600&display=swap" rel="stylesheet">
<style>
html,body{margin:0;width:1920px;height:1080px;background:#04060b;color:#f3f4f7;font-family:Geist,sans-serif;overflow:hidden}
.glow{position:absolute;border-radius:50%;filter:blur(140px);opacity:.38}
.a{width:900px;height:900px;background:#1d3d7a;left:-250px;top:-300px}.b{width:800px;height:800px;background:#3b1f6b;right:-200px;bottom:-250px}
.wrap{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center}
.eye{font-size:24px;letter-spacing:.3em;text-transform:uppercase;color:#7c8190;margin-bottom:34px}
h1{font-family:'Instrument Serif',serif;font-weight:400;font-size:170px;line-height:1;margin:0;letter-spacing:-.015em}
em{font-style:italic;background:linear-gradient(100deg,#7c8cff,#b67cff 45%,#ff7cc8);-webkit-background-clip:text;color:transparent;padding-right:.06em}
p{font-size:34px;color:#a3a8b5;margin-top:38px}
</style></head><body><div class="glow a"></div><div class="glow b"></div>
<div class="wrap"><div class="eye">{eye}</div><h1>{title}</h1><p>{sub}</p></div></body></html>"""


def run(cmd: list[str]):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        sys.exit(f"FAILED: {' '.join(cmd[:6])}...\n{r.stderr[-2500:]}")
    return r.stdout


def duration(path: Path) -> float:
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]).strip())


def render_cards():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge")
        page = b.new_page(viewport={"width": 1920, "height": 1080})
        for key, (eye, title, sub) in CARDS.items():
            page.set_content(CARD_HTML.replace("{eye}", eye).replace("{title}", title).replace("{sub}", sub))
            page.wait_for_timeout(1200)  # web fonts
            page.screenshot(path=str(WORK / f"{key}.png"))
        b.close()


async def tts(text: str, path: Path):
    import edge_tts

    await edge_tts.Communicate(text, VOICE, rate="+4%").save(str(path))


def card_clip(key: str, seconds: float) -> Path:
    out = WORK / f"{key}.mp4"
    fade = min(0.5, seconds / 4)
    run(["ffmpeg", "-y", "-loop", "1", "-t", f"{seconds:.2f}", "-i", str(WORK / f"{key}.png"),
         "-vf", f"scale=1920:1080,zoompan=z='min(1.0+0.0007*on,1.06)':d=1:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1920x1080:fps={FPS},"
                f"fade=t=in:st=0:d={fade},fade=t=out:st={seconds - fade:.2f}:d={fade},format=yuv420p",
         "-r", str(FPS), "-c:v", "libx264", "-crf", "18", "-preset", "medium", str(out)])
    return out


def segments(marks: list[dict], total: float) -> list[tuple[float, float, float]]:
    """(start, end, speed). Waiting for the model ('sent' -> next) is squeezed to ~1.2 s."""
    pts = [m for m in marks if m["t"] <= total]
    out = []
    prev_t, prev_label = 0.0, "start"
    for m in pts + [{"t": total, "label": "eof"}]:
        a, b = prev_t, m["t"]
        if b - a > 0.05:
            d = b - a
            if prev_label in ("sent", "hangup", "dial"):
                speed = max(1.0, d / 1.2) if prev_label == "sent" else max(1.0, d / 1.8)
            elif m["label"] == "typed":
                speed = max(1.0, d / 3.0)  # typing: never longer than 3 s on screen
            elif prev_label in ("home",) and m["label"].startswith("level"):
                speed = max(1.0, d / 2.0)
            else:
                speed = 1.0
            out.append((a, b, min(speed, 40.0)))
        prev_t, prev_label = m["t"], m["label"]
    return out


def edit_clip(name: str) -> Path:
    src = DEMO / f"{name}.webm"
    marks = json.loads((DEMO / f"{name}.marks.json").read_text(encoding="utf-8"))
    total = duration(src)
    parts = []
    for i, (a, b, speed) in enumerate(segments(marks, total)):
        seg = WORK / f"{name}-{i:02d}.mp4"
        run(["ffmpeg", "-y", "-ss", f"{a:.2f}", "-to", f"{b:.2f}", "-i", str(src),
             "-vf", f"setpts=(PTS-STARTPTS)/{speed:.3f},fps={FPS},scale=1920:1080:flags=lanczos,format=yuv420p",
             "-an", "-c:v", "libx264", "-crf", "18", "-preset", "medium", str(seg)])
        if duration(seg) > 0.08:
            parts.append(seg)
    return concat(parts, WORK / f"{name}-cut.mp4")


def concat(parts: list[Path], out: Path) -> Path:
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)])
    return out


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    render_cards()
    timeline, voices = [], []
    t = 0.0
    for key, clip, text in PLAN:
        vo = WORK / f"vo-{key}.mp3"
        asyncio.run(tts(text, vo))
        vo_len = duration(vo)
        card_len = 3.2 if clip else max(4.5, vo_len + 1.2)
        voices.append((t + 0.5, vo))
        timeline.append(card_clip(key, card_len))
        t += card_len
        if clip and (DEMO / f"{clip}.webm").exists():
            c = edit_clip(clip)
            timeline.append(c)
            t += duration(c)
    video = concat(timeline, WORK / "video.mp4")
    total = duration(video)

    # audio: narration + ducked music, then loudness to -14 LUFS
    inputs, filt = ["-i", str(video), "-stream_loop", "-1", "-i", str(MUSIC)], []
    for i, (start, vo) in enumerate(voices):
        inputs += ["-i", str(vo)]
        filt.append(f"[{i + 2}:a]adelay={int(start * 1000)}|{int(start * 1000)},volume=1.6[v{i}]")
    mix = "".join(f"[v{i}]" for i in range(len(voices)))
    filt.append(f"{mix}amix=inputs={len(voices)}:normalize=0[vo]")
    filt.append(f"[1:a]atrim=0:{total:.2f},volume=0.30,afade=t=in:d=1.5,afade=t=out:st={total - 3:.2f}:d=3[mu]")
    filt.append("[vo]asplit[vo1][vo2]")
    filt.append("[mu][vo1]sidechaincompress=threshold=0.04:ratio=6:attack=20:release=400[duck]")
    filt.append("[duck][vo2]amix=inputs=2:normalize=0,loudnorm=I=-12.6:TP=-1.5:LRA=11[a]")
    graph = WORK / "audio.txt"
    graph.write_text(";\n".join(filt), encoding="utf-8")
    run(["ffmpeg", "-y", *inputs, "-/filter_complex", str(graph), "-map", "0:v", "-map", "[a]",
         "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.2f}", "-movflags", "+faststart", str(OUT)])
    print(f"{OUT} {duration(OUT):.1f}s")


if __name__ == "__main__":
    main()
