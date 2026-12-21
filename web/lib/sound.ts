/* Phone sounds made with Web Audio (no files, no licenses): ring, pick up, hang up, alert, win. */
let ctx: AudioContext | null = null;
const ac = () => (ctx ??= new AudioContext());

function tone(freqs: number[], start: number, dur: number, vol = 0.08, type: OscillatorType = "sine") {
  const c = ac();
  const g = c.createGain();
  g.gain.setValueAtTime(0, c.currentTime + start);
  g.gain.linearRampToValueAtTime(vol, c.currentTime + start + 0.02);
  g.gain.setValueAtTime(vol, c.currentTime + start + dur - 0.04);
  g.gain.linearRampToValueAtTime(0, c.currentTime + start + dur);
  g.connect(c.destination);
  for (const f of freqs) {
    const o = c.createOscillator();
    o.type = type;
    o.frequency.value = f;
    o.connect(g);
    o.start(c.currentTime + start);
    o.stop(c.currentTime + start + dur);
  }
}

export const sounds = {
  ring() {
    for (let i = 0; i < 2; i++) tone([440, 480], i * 1.2, 0.9, 0.05);
    return new Promise((r) => setTimeout(r, 2300));
  },
  pickUp: () => tone([660, 880], 0, 0.12, 0.06),
  hangUp: () => {
    tone([480, 620], 0, 0.22, 0.06);
    tone([480, 620], 0.3, 0.22, 0.06);
  },
  block: () => tone([180], 0, 0.18, 0.07, "triangle"),
  pass: () => tone([1320], 0, 0.05, 0.025),
  win: () => [523, 659, 784, 1047].forEach((f, i) => tone([f], i * 0.09, 0.16, 0.06, "triangle")),
};
