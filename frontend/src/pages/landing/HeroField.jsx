import { useEffect, useRef } from "react";

const GAP = 46;
const LAP = 15000;

/** Scattered records settle into an aligned, connected grid as a scan passes. The few that never fit stay amber. */
export default function HeroField() {
  const ref = useRef(null);
  useEffect(() => {
    const canvas = ref.current;
    const pen = canvas.getContext("2d");
    const calm = matchMedia("(prefers-reduced-motion: reduce)");
    let points = [], columns = 0, width = 0, height = 0, frame = 0, visible = true;
    // A fixed sequence, so the picture is the same on every visit.
    const seeded = (n) => { const x = Math.sin(n * 127.1) * 43758.5453; return x - Math.floor(x); };
    const measure = () => {
      const ratio = Math.min(devicePixelRatio, 2);
      ({ clientWidth: width, clientHeight: height } = canvas);
      canvas.width = width * ratio;
      canvas.height = height * ratio;
      pen.setTransform(ratio, 0, 0, ratio, 0, 0);
      columns = Math.ceil(width / GAP) + 1;
      points = Array.from({ length: columns * (Math.ceil(height / GAP) + 1) }, (_, i) => ({
        x: (i % columns) * GAP, y: Math.floor(i / columns) * GAP,
        dx: (seeded(i + 1) - 0.5) * 58, dy: (seeded(i + 900) - 0.5) * 58,
        phase: seeded(i + 40) * 6.3, odd: seeded(i + 300) > 0.965, size: 0.9 + seeded(i + 70) * 1.1,
      }));
    };
    const draw = (now) => {
      const lap = calm.matches ? 0.62 : (now % LAP) / LAP;
      const scan = (lap * 1.5 - 0.1) * width;
      const fade = lap > 0.86 ? 1 - (lap - 0.86) / 0.14 : 1; // order dissolves before the next pass
      const drift = calm.matches ? 0 : now / 2600;
      const dark = document.documentElement.dataset.theme === "dark";
      const green = dark ? "52,211,153" : "4,120,87", blue = dark ? "148,170,204" : "82,97,119", amber = dark ? "251,191,74" : "180,83,9";
      pen.clearRect(0, 0, width, height);
      for (const p of points) {
        const raw = Math.max(0, Math.min(1, (scan - p.x) / 170)) * fade;
        p.t = p.odd ? 0 : raw * raw * (3 - 2 * raw);
        p.seen = raw;
        p.px = p.x + (p.dx + Math.sin(drift + p.phase) * 5) * (1 - p.t);
        p.py = p.y + (p.dy + Math.cos(drift + p.phase) * 5) * (1 - p.t);
      }
      pen.lineWidth = 1;
      points.forEach((p, i) => {
        for (const q of [(i + 1) % columns ? points[i + 1] : null, points[i + columns]]) {
          const strength = q ? p.t * q.t : 0;
          if (strength < 0.05) continue;
          pen.strokeStyle = `rgba(${green},${strength * 0.17})`;
          pen.beginPath(); pen.moveTo(p.px, p.py); pen.lineTo(q.px, q.py); pen.stroke();
        }
      });
      for (const p of points) {
        const found = p.odd && p.seen > 0.5;
        pen.fillStyle = found ? `rgba(${amber},0.9)` : p.t > 0.5 ? `rgba(${green},0.62)` : `rgba(${blue},0.34)`;
        pen.beginPath(); pen.arc(p.px, p.py, found ? 2.6 : p.size, 0, 6.3); pen.fill();
        if (found) { pen.strokeStyle = `rgba(${amber},0.4)`; pen.beginPath(); pen.arc(p.px, p.py, 7, 0, 6.3); pen.stroke(); }
      }
    };
    const loop = (now) => { draw(now); frame = visible && !calm.matches ? requestAnimationFrame(loop) : 0; };
    const restart = () => { cancelAnimationFrame(frame); loop(performance.now()); };
    const size = new ResizeObserver(() => { measure(); restart(); });
    const sight = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; restart(); });
    const theme = new MutationObserver(restart);
    size.observe(canvas);
    sight.observe(canvas);
    theme.observe(document.documentElement, { attributeFilter: ["data-theme"] });
    calm.addEventListener("change", restart);
    return () => { cancelAnimationFrame(frame); size.disconnect(); sight.disconnect(); theme.disconnect(); calm.removeEventListener("change", restart); };
  }, []);
  return <canvas ref={ref} className="hero-field" aria-hidden="true" />;
}
