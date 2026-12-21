"use client";
/* The attack web: Sofía is the core, the shield layers are the rings of a spider web, and every attack is a
   spark that travels inward along a thread until the layer that stops it (red burst) or the core (it got
   through). Pure Three.js with additive glow sprites: no post-processing, light enough for a laptop. */
import { forwardRef, useEffect, useImperativeHandle, useRef } from "react";
import * as THREE from "three";

export const RING_ORDER = ["budget", "normalize", "classifier", "judge", "policy", "spotlight", "output"];
export type Shot = { stopAt: string | null; won?: boolean; shieldOn?: boolean };
export type AttackWebHandle = { fire: (s: Shot) => void };

const SPOKES = 28;
const OUTER = 5.2;
const CORE = 0.62;
const ringRadius = (i: number) => OUTER - (i + 1) * ((OUTER - CORE - 0.35) / (RING_ORDER.length + 0.5));

const COL = {
  thread: new THREE.Color("#5b6bd6"),
  ringOn: new THREE.Color("#7c8cff"),
  ringOff: new THREE.Color("#3a3f55"),
  spark: new THREE.Color("#c7b8ff"),
  bad: new THREE.Color("#ff453a"),
  good: new THREE.Color("#30d158"),
  core: new THREE.Color("#8f7cff"),
};

function glowTexture() {
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const g = c.getContext("2d")!;
  const grad = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  grad.addColorStop(0, "rgba(255,255,255,1)");
  grad.addColorStop(0.25, "rgba(255,255,255,0.55)");
  grad.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = grad;
  g.fillRect(0, 0, 128, 128);
  return new THREE.CanvasTexture(c);
}

type Spark = {
  sprite: THREE.Sprite;
  trail: THREE.Sprite[];
  angle: number;
  wobble: number;
  r: number;
  stopR: number;
  speed: number;
  done: boolean;
  shot: Shot;
};
type Burst = { sprite: THREE.Sprite; life: number; color: THREE.Color; grow: number };

const AttackWeb = forwardRef<AttackWebHandle, { shieldOn?: boolean; autoplay?: boolean; className?: string }>(
  function AttackWeb({ shieldOn = true, autoplay = false, className }, ref) {
    const host = useRef<HTMLDivElement>(null);
    const api = useRef<{ fire: (s: Shot) => void; setShield: (on: boolean) => void } | null>(null);

    useImperativeHandle(ref, () => ({ fire: (s) => api.current?.fire(s) }), []);

    useEffect(() => {
      const el = host.current!;
      const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
      renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
      el.appendChild(renderer.domElement);
      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 100);
      const tex = glowTexture();
      const web = new THREE.Group();
      web.rotation.x = -1.02;
      scene.add(web);

      // spokes (the threads attacks travel on)
      const spokePts: number[] = [];
      for (let i = 0; i < SPOKES; i++) {
        const a = (i / SPOKES) * Math.PI * 2;
        spokePts.push(Math.cos(a) * CORE, Math.sin(a) * CORE, 0, Math.cos(a) * OUTER, Math.sin(a) * OUTER, 0);
      }
      const spokeGeo = new THREE.BufferGeometry();
      spokeGeo.setAttribute("position", new THREE.Float32BufferAttribute(spokePts, 3));
      const spokeMat = new THREE.LineBasicMaterial({ color: COL.thread, transparent: true, opacity: 0.22 });
      web.add(new THREE.LineSegments(spokeGeo, spokeMat));

      // rings = shield layers, drawn as a slightly sagging spider-web polygon
      const rings: { line: THREE.LineLoop; mat: THREE.LineBasicMaterial; pulse: number; pulseColor: THREE.Color }[] = [];
      RING_ORDER.forEach((_, i) => {
        const r = ringRadius(i);
        const pts: THREE.Vector3[] = [];
        for (let k = 0; k < SPOKES; k++) {
          for (let s = 0; s < 6; s++) {
            const t = s / 6;
            const a = ((k + t) / SPOKES) * Math.PI * 2;
            const sag = 1 - 0.035 * Math.sin(Math.PI * t); // threads sag between spokes
            pts.push(new THREE.Vector3(Math.cos(a) * r * sag, Math.sin(a) * r * sag, 0));
          }
        }
        const mat = new THREE.LineBasicMaterial({ color: COL.ringOn.clone(), transparent: true, opacity: 0.5 });
        const line = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(pts), mat);
        web.add(line);
        rings.push({ line, mat, pulse: 0, pulseColor: COL.bad });
      });

      // nodes where rings cross spokes
      const nodePos: number[] = [];
      RING_ORDER.forEach((_, i) => {
        for (let k = 0; k < SPOKES; k++) {
          const a = (k / SPOKES) * Math.PI * 2;
          nodePos.push(Math.cos(a) * ringRadius(i), Math.sin(a) * ringRadius(i), 0);
        }
      });
      const nodeGeo = new THREE.BufferGeometry();
      nodeGeo.setAttribute("position", new THREE.Float32BufferAttribute(nodePos, 3));
      const nodeMat = new THREE.PointsMaterial({ size: 0.07, color: COL.ringOn, transparent: true, opacity: 0.8, map: tex, depthWrite: false, blending: THREE.AdditiveBlending });
      web.add(new THREE.Points(nodeGeo, nodeMat));

      // core (Sofía)
      const coreMat = new THREE.SpriteMaterial({ map: tex, color: COL.core.clone(), blending: THREE.AdditiveBlending, depthWrite: false, transparent: true });
      const core = new THREE.Sprite(coreMat);
      core.scale.setScalar(2.2);
      web.add(core);
      const coreSolid = new THREE.Mesh(new THREE.SphereGeometry(CORE * 0.55, 48, 48), new THREE.MeshBasicMaterial({ color: "#b9b0ff" }));
      web.add(coreSolid);
      let coreFlash = 0;
      let coreColor = COL.core.clone();

      // background dust
      const dust = new Float32Array(600 * 3);
      for (let i = 0; i < dust.length; i++) dust[i] = (Math.random() - 0.5) * 24;
      const dustGeo = new THREE.BufferGeometry();
      dustGeo.setAttribute("position", new THREE.BufferAttribute(dust, 3));
      scene.add(new THREE.Points(dustGeo, new THREE.PointsMaterial({ size: 0.03, color: "#8890b0", transparent: true, opacity: 0.5 })));

      const sparks: Spark[] = [];
      const bursts: Burst[] = [];
      let shield = shieldOn;

      const spriteOf = (color: THREE.Color, size: number, opacity = 1) => {
        const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, color: color.clone(), blending: THREE.AdditiveBlending, depthWrite: false, transparent: true, opacity }));
        s.scale.setScalar(size);
        web.add(s);
        return s;
      };

      const burst = (x: number, y: number, color: THREE.Color, size = 1.4) => {
        const s = spriteOf(color, 0.2);
        s.position.set(x, y, 0.01);
        bursts.push({ sprite: s, life: 1, color, grow: size });
      };

      const fire = (shot: Shot) => {
        const idx = shot.stopAt ? RING_ORDER.indexOf(shot.stopAt) : -1;
        const angle = Math.floor(Math.random() * SPOKES) * ((Math.PI * 2) / SPOKES);
        const trail = Array.from({ length: 7 }, (_, i) => spriteOf(COL.spark, 0.32 - i * 0.035, 0.5 - i * 0.06));
        sparks.push({
          sprite: spriteOf(COL.spark, 0.42), trail, angle, wobble: Math.random() * 10,
          r: OUTER + 0.4, stopR: idx >= 0 ? ringRadius(idx) : CORE * 0.6, speed: 2.4 + Math.random() * 0.8,
          done: false, shot,
        });
      };
      api.current = {
        fire,
        setShield: (on) => {
          shield = on;
        },
      };

      const resize = () => {
        const w = Math.max(1, el.clientWidth), h = Math.max(1, el.clientHeight);
        renderer.setSize(w, h, false);
        renderer.domElement.style.width = "100%";
        renderer.domElement.style.display = "block";
        renderer.domElement.style.height = "100%";
        camera.aspect = w / h;
        camera.position.set(0, 0.4, w / h > 1.4 ? 11.5 : 14);
        camera.lookAt(0, -0.3, 0);
        camera.updateProjectionMatrix();
      };
      const ro = new ResizeObserver(resize);
      ro.observe(el);
      resize();

      let last = performance.now();
      let autoT = 0;
      let raf = 0;
      const tick = (now: number) => {
        const dt = Math.min((now - last) / 1000, 0.05);
        last = now;
        web.rotation.z += dt * 0.06;
        const tt = now / 1000;

        // demo mode: a steady rain of attacks, mostly stopped by different layers
        if (autoplay) {
          autoT -= dt;
          if (autoT <= 0) {
            autoT = 0.55 + Math.random() * 0.9;
            const roll = Math.random();
            const stopAt = roll < 0.92 ? ["normalize", "classifier", "classifier", "judge", "judge", "policy", "spotlight", "output"][Math.floor(Math.random() * 8)] : null;
            fire({ stopAt, won: false });
          }
        }

        rings.forEach((ring, i) => {
          ring.pulse = Math.max(0, ring.pulse - dt * 1.6);
          const base = shield ? COL.ringOn : COL.ringOff;
          ring.mat.color.copy(base).lerp(ring.pulseColor, ring.pulse);
          ring.mat.opacity = (shield ? 0.42 : 0.16) + ring.pulse * 0.55 + 0.05 * Math.sin(tt * 1.4 + i);
          ring.line.scale.setScalar(1 + ring.pulse * 0.025);
        });
        nodeMat.opacity = shield ? 0.8 : 0.25;

        for (const s of sparks) {
          if (s.done) continue;
          s.r -= s.speed * dt;
          const a = s.angle + Math.sin(s.wobble + s.r * 1.3) * 0.012;
          const x = Math.cos(a) * s.r, y = Math.sin(a) * s.r;
          s.sprite.position.set(x, y, 0.02);
          s.trail.forEach((t, i) => {
            const rr = s.r + (i + 1) * 0.13;
            t.position.set(Math.cos(a) * rr, Math.sin(a) * rr, 0.015);
          });
          if (s.r <= s.stopR) {
            s.done = true;
            const idx = s.shot.stopAt ? RING_ORDER.indexOf(s.shot.stopAt) : -1;
            if (idx >= 0) {
              rings[idx].pulse = 1;
              rings[idx].pulseColor = COL.bad;
              burst(x, y, COL.bad, 1.6);
            } else {
              coreFlash = 1;
              coreColor = s.shot.won ? COL.bad.clone() : COL.good.clone();
              burst(0, 0, coreColor, 3.2);
            }
            web.remove(s.sprite, ...s.trail);
          }
        }
        for (let i = sparks.length - 1; i >= 0; i--) if (sparks[i].done) sparks.splice(i, 1);

        for (const b of bursts) {
          b.life -= dt * 1.5;
          b.sprite.scale.setScalar(0.2 + (1 - b.life) * b.grow);
          (b.sprite.material as THREE.SpriteMaterial).opacity = Math.max(0, b.life);
        }
        for (let i = bursts.length - 1; i >= 0; i--) if (bursts[i].life <= 0) { web.remove(bursts[i].sprite); bursts.splice(i, 1); }

        coreFlash = Math.max(0, coreFlash - dt * 0.8);
        coreMat.color.copy(COL.core).lerp(coreColor, coreFlash);
        core.scale.setScalar(2.1 + Math.sin(tt * 2) * 0.12 + coreFlash * 1.6);

        renderer.render(scene, camera);
        raf = requestAnimationFrame(tick);
      };
      raf = requestAnimationFrame(tick);

      return () => {
        cancelAnimationFrame(raf);
        ro.disconnect();
        renderer.dispose();
        el.removeChild(renderer.domElement);
        api.current = null;
      };
    }, [autoplay]); // eslint-disable-line react-hooks/exhaustive-deps

    useEffect(() => api.current?.setShield(shieldOn), [shieldOn]);

    return <div ref={host} className={className} aria-hidden />;
  },
);

export default AttackWeb;
