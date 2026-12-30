import { useEffect, useRef } from "react";

const LAP = 11000; // one pass of the scan
const REACH = 150; // how far the pointer is felt
const LEVELS = 5; // links are drawn in groups of equal strength, which is far cheaper than one by one
const NOWHERE = -9999;

// A fixed sequence, so the picture is the same on every visit.
const seeded = (n) => { const x = Math.sin(n * 127.1) * 43758.5453; return x - Math.floor(x); };

/**
 * The moving background. Scattered records settle into a connected grid as a scan passes, pulses of data run
 * along the links, and the few records that never fit stay amber. It follows the pointer and ripples on a press.
 * `quiet` is the version behind the workspace, where the data itself has to stay easy to read.
 */
export default function Backdrop({ quiet = false }) {
  const ref = useRef(null);
  useEffect(() => {
    const canvas = ref.current;
    const pen = canvas.getContext("2d");
    const root = document.documentElement;
    let calm = root.dataset.motion === "off";
    const gap = quiet ? 84 : 48;
    const pause = quiet ? 32 : 15; // milliseconds between frames
    const pointer = { x: NOWHERE, y: NOWHERE };
    let points = [], pulses = [], ripples = [], columns = 0, rows = 0, width = 0, height = 0, frame = 0, last = 0;
    const measure = () => {
      const ratio = Math.min(devicePixelRatio, 2);
      ({ clientWidth: width, clientHeight: height } = canvas);
      canvas.width = width * ratio;
      canvas.height = height * ratio;
      pen.setTransform(ratio, 0, 0, ratio, 0, 0);
      columns = Math.ceil(width / gap) + 1;
      rows = Math.ceil(height / gap) + 1;
      points = Array.from({ length: columns * rows }, (_, i) => ({
        x: (i % columns) * gap, y: Math.floor(i / columns) * gap,
        dx: (seeded(i + 1) - 0.5) * 62, dy: (seeded(i + 900) - 0.5) * 62,
        phase: seeded(i + 40) * 6.3, odd: !quiet && seeded(i + 300) > 0.965, size: 1 + seeded(i + 70) * 1.2,
      }));
      pulses = Array.from({ length: Math.round(columns * rows / (quiet ? 22 : 28)) }, (_, i) => ({
        row: Math.floor(seeded(i + 500) * rows), column: Math.floor(seeded(i + 610) * columns), down: seeded(i + 720) > 0.6,
        speed: 1.6 + seeded(i + 830) * 2.2, start: seeded(i + 940) * 60,
      }));
    };
    const draw = (now) => {
      const lap = calm ? 0.62 : (now % LAP) / LAP;
      const scan = (lap * 1.5 - 0.1) * width;
      const fade = lap > 0.88 ? 1 - (lap - 0.88) / 0.12 : 1; // order dissolves before the next pass
      const drift = calm ? 0 : now / 1500;
      const dark = root.dataset.theme === "dark";
      const green = dark ? "52,211,153" : "4,120,87", blue = dark ? "148,170,204" : "82,97,119", amber = dark ? "251,191,74" : "180,83,9", cyan = dark ? "34,211,238" : "14,116,144";
      pen.clearRect(0, 0, width, height);
      ripples = ripples.filter((r) => now - r.at < 1500);
      for (const p of points) {
        const raw = Math.max(0, Math.min(1, (scan - p.x) / 190)) * fade;
        p.t = p.odd ? 0 : raw * raw * (3 - 2 * raw);
        p.seen = raw;
        p.px = p.x + (p.dx + Math.sin(drift + p.phase) * 9) * (1 - p.t) + Math.sin(drift * 0.7 + p.y / 90) * 2.5;
        p.py = p.y + (p.dy + Math.cos(drift + p.phase) * 9) * (1 - p.t) + Math.sin(drift * 0.8 + p.x / 110) * 4;
        p.lit = 0;
        const x = pointer.x - p.px, y = pointer.y - p.py, away = Math.hypot(x, y);
        if (away < REACH) {
          p.lit = 1 - away / REACH;
          p.px += x * p.lit * 0.22;
          p.py += y * p.lit * 0.22;
        }
        for (const r of ripples) {
          const age = (now - r.at) / 1500, rx = p.px - r.x, ry = p.py - r.y, far = Math.hypot(rx, ry) || 1;
          const push = Math.max(0, 1 - Math.abs(far - age * 420) / 60) * (1 - age);
          p.px += (rx / far) * push * 20;
          p.py += (ry / far) * push * 20;
          p.lit = Math.max(p.lit, push);
        }
      }
      const links = Array.from({ length: LEVELS }, () => new Path2D());
      points.forEach((p, i) => {
        for (const q of [(i + 1) % columns ? points[i + 1] : null, points[i + columns]]) {
          const strength = q ? Math.max(p.t * q.t * 0.55, Math.min(p.lit, q.lit) * 1.3) : 0;
          if (strength < 0.06) continue;
          const path = links[Math.min(LEVELS - 1, Math.floor(strength * LEVELS))];
          path.moveTo(p.px, p.py);
          path.lineTo(q.px, q.py);
        }
      });
      pen.lineWidth = 1;
      links.forEach((path, i) => { pen.strokeStyle = `rgba(${green},${((i + 1) / LEVELS) * 0.36})`; pen.stroke(path); });
      if (!calm) {
        for (const pulse of pulses) {
          const length = pulse.down ? rows : columns, at = (pulse.start + (now / 1000) * pulse.speed) % (length + 3), step = Math.floor(at);
          const point = (n) => (n < 0 || n >= length ? null : points[pulse.down ? n * columns + pulse.column : pulse.row * columns + n]);
          const a = point(step), b = point(step + 1);
          if (!a || !b || a.t * b.t < 0.4) continue; // data runs only where the grid is in order
          const x = a.px + (b.px - a.px) * (at - step), y = a.py + (b.py - a.py) * (at - step);
          const tail = pen.createLinearGradient(a.px, a.py, x, y);
          tail.addColorStop(0, `rgba(${cyan},0)`);
          tail.addColorStop(1, `rgba(${cyan},0.85)`);
          pen.strokeStyle = tail;
          pen.lineWidth = 1.8;
          pen.beginPath(); pen.moveTo(a.px, a.py); pen.lineTo(x, y); pen.stroke();
          pen.fillStyle = `rgba(${cyan},0.95)`;
          pen.beginPath(); pen.arc(x, y, 2.2, 0, 6.3); pen.fill();
        }
      }
      pen.lineWidth = 1;
      for (const p of points) {
        const found = p.odd && p.seen > 0.5;
        pen.fillStyle = found ? `rgba(${amber},0.95)` : p.t > 0.5 || p.lit > 0.25 ? `rgba(${green},${0.62 + p.lit * 0.38})` : `rgba(${blue},0.42)`;
        pen.beginPath(); pen.arc(p.px, p.py, (found ? 2.8 : p.size) + p.lit * 1.6, 0, 6.3); pen.fill();
        if (found) {
          const beat = calm ? 0.3 : (now / 1800 + p.phase) % 1;
          pen.strokeStyle = `rgba(${amber},${0.55 * (1 - beat)})`;
          pen.beginPath(); pen.arc(p.px, p.py, 4 + beat * 12, 0, 6.3); pen.stroke();
        }
      }
    };
    const loop = (now) => {
      if (now - last >= pause || calm) { last = now; draw(now); }
      frame = calm ? 0 : requestAnimationFrame(loop);
    };
    const restart = () => { cancelAnimationFrame(frame); last = 0; loop(performance.now()); };
    const move = (e) => { if (calm) return; pointer.x = e.clientX; pointer.y = e.clientY; };
    const leave = () => { pointer.x = pointer.y = NOWHERE; };
    const press = (e) => { if (!calm) { move(e); ripples = [...ripples.slice(-2), { x: e.clientX, y: e.clientY, at: performance.now() }]; } };
    const release = (e) => { if (e.pointerType !== "mouse") leave(); };
    // Past the first screen the background steps back, because text sits directly on it.
    const recede = () => { canvas.style.opacity = quiet ? "" : 1 - Math.min(1, scrollY / (height || 1)) * 0.6; };
    const size = new ResizeObserver(() => { measure(); recede(); restart(); });
    const settings = new MutationObserver(() => { calm = root.dataset.motion === "off"; leave(); restart(); });
    size.observe(canvas);
    settings.observe(root, { attributeFilter: ["data-theme", "data-motion"] });
    const listeners = [["scroll", recede], ["pointerup", release], ["pointercancel", leave], ["pointermove", move], ["pointerdown", press]];
    listeners.forEach(([name, handler]) => window.addEventListener(name, handler, { passive: true }));
    root.addEventListener("pointerleave", leave);
    return () => {
      cancelAnimationFrame(frame);
      size.disconnect();
      settings.disconnect();
      listeners.forEach(([name, handler]) => window.removeEventListener(name, handler));
      root.removeEventListener("pointerleave", leave);
    };
  }, [quiet]);
  return <div className={`backdrop ${quiet ? "quiet" : ""}`} aria-hidden="true"><i /><i /><i /><canvas ref={ref} /></div>;
}
