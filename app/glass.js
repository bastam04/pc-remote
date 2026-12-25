// The Liquid Glass theme. Browsers can blur what is behind a button, but iPhones can't bend it,
// so this draws the background itself, and draws it again inside every button like through a lens.
// Nothing moves, so it only draws when the layout changes.
"use strict";
window.Glass = (() => {
  const PARTS = ".pad, #top, .k, #modesw, #tbox, #cliptext, #tabs";
  let canvas = null, seen = "", waiting = 0, watcher = null, resizer = null, wall = null;

  // ---------- the background ----------
  // Large shapes with a bright rim, in page widths. Everything is a formula, so there is no picture to load.
  const SHAPES = [[-.42, .62, .98], [1.24, .98, .62], [.30, 2.62, .86]];
  const LIGHTS = [[.78, .30, .55, 26, 40, 190], [.62, 1.62, .60, 58, 72, 240], [1.05, 1.95, .5, 8, 120, 150], [.1, 1.5, .4, 60, 30, 170]];
  function paintWall(w, h, scale) {
    const c = document.createElement("canvas"), W = c.width = Math.round(w * scale), H = c.height = Math.round(h * scale);
    const g = c.getContext("2d"), img = g.createImageData(W, H), p = img.data, soft = 1.2 / W;
    for (let y = 0, i = 0; y < H; y++) for (let x = 0; x < W; x++, i += 4) {
      const X = x / W, Y = y / W;
      let r = 5, gr = 8, b = 66;
      for (const [cx, cy, s, lr, lg, lb] of LIGHTS) {
        const a = Math.exp(-((X - cx) ** 2 + (Y - cy) ** 2) / (s * s * .5));
        r += (lr - r) * a * .8; gr += (lg - gr) * a * .8; b += (lb - b) * a * .8;
      }
      for (const [cx, cy, size] of SHAPES) {
        const d = size - Math.hypot(X - cx, Y - cy);
        if (d < -soft) continue;
        const cover = Math.min(1, (d + soft) / (2 * soft)), rim = Math.exp(-Math.max(0, d) / .12);
        const sr = 34 + 196 * rim, sg = 46 + 138 * rim, sb = 226 + 29 * rim;
        r += (sr - r) * cover; gr += (sg - gr) * cover; b += (sb - b) * cover;
      }
      p[i] = r; p[i + 1] = gr; p[i + 2] = b; p[i + 3] = 255;
    }
    g.putImageData(img, 0, 0);
    return c;
  }
  // Halving the picture again and again, and then growing it back, is a smooth blur that works on every phone
  function blurred(source, w, h) {
    const step = (from, cw, ch) => {
      const c = document.createElement("canvas"), g = c.getContext("2d", { willReadFrequently: true });
      c.width = Math.max(1, Math.round(cw)); c.height = Math.max(1, Math.round(ch));
      g.imageSmoothingQuality = "high";
      g.drawImage(from, 0, 0, c.width, c.height);
      return c;
    };
    let c = source;
    while (c.width > w / 12) c = step(c, c.width / 2, c.height / 2);
    while (c.width < w / 6) c = step(c, c.width * 2, c.height * 2);
    c = step(c, Math.ceil(w / 3), Math.ceil(h / 3));
    return { w: c.width, h: c.height, data: even(c.getContext("2d").getImageData(0, 0, c.width, c.height).data, c.width, c.height) };
  }

  // Growing a tiny picture leaves small steps. Averaging each point with its neighbors, across and then down, removes them.
  function even(data, w, h) {
    const pass = (from, step, count, line, lines) => {
      const to = new Uint8ClampedArray(from.length), R = 5;
      for (let l = 0; l < lines; l++) for (let k = 0; k < 3; k++) {
        const at = (n) => from[l * line + Math.max(0, Math.min(count - 1, n)) * step + k];
        let sum = 0;
        for (let n = -R; n <= R; n++) sum += at(n);
        for (let n = 0; n < count; n++) { to[l * line + n * step + k] = sum / (2 * R + 1); sum += at(n + R + 1) - at(n - R); }
      }
      return to;
    };
    return pass(pass(data, 4, w, w * 4, h), w * 4, h, 4, w);
  }

  // ---------- one piece of glass ----------
  function lens(box, soft) {
    const w = Math.ceil(box.w), h = Math.ceil(box.h), hw = w / 2, hh = h / 2, r = Math.min(box.r, hw, hh);
    const c = document.createElement("canvas");
    c.width = w; c.height = h;
    const g = c.getContext("2d"), img = g.createImageData(w, h), p = img.data, s = soft.data;
    const band = Math.min(38, Math.min(hw, hh) * .95); // how far from the edge the glass is curved
    for (let y = 0, i = 0; y < h; y++) for (let x = 0; x < w; x++, i += 4) {
      const px = x + .5 - hw, py = y + .5 - hh, qx = Math.abs(px) - (hw - r), qy = Math.abs(py) - (hh - r);
      let nx = 0, ny = 0, inside;
      if (qx > 0 && qy > 0) {
        const l = Math.hypot(qx, qy) || 1;
        inside = r - l; nx = qx / l; ny = qy / l;
      } else if (qx > qy) { inside = r - qx; nx = 1; } else { inside = r - qy; ny = 1; }
      const t = Math.max(0, 1 - Math.max(0, inside) / band), bend = t * t * band * 1.7;
      // Look past the edge, further out the closer we are to it. The middle is slightly magnified.
      const fx = Math.max(0, Math.min(soft.w - 1.01, (box.x + hw + px * .9 + Math.sign(px) * nx * bend) / 3));
      const fy = Math.max(0, Math.min(soft.h - 1.01, (box.y + hh + py * .9 + Math.sign(py) * ny * bend) / 3));
      const ix = fx | 0, iy = fy | 0, u = fx - ix, v = fy - iy, a = (iy * soft.w + ix) * 4, b = a + soft.w * 4;
      const at = (k) => (s[a + k] * (1 - u) + s[a + 4 + k] * u) * (1 - v) + (s[b + k] * (1 - u) + s[b + 4 + k] * u) * v;
      let R = at(0), G = at(1), B = at(2);
      const lift = 10 + 26 * (1 - y / h) * t + 20 * t * t; // light from above, and a glow at the edge
      R += lift; G += lift; B += lift;
      // White words must stay readable, so bright spots turn into a deeper violet and not into gray
      const over = Math.max(0, (.3 * R + .59 * G + .11 * B) / 255 - .36), keep = 1 / (1 + over * 1.75);
      p[i] = R * keep; p[i + 1] = G * keep * Math.sqrt(keep); p[i + 2] = Math.min(255, B); p[i + 3] = 255;
    }
    g.putImageData(img, 0, 0);
    return c;
  }
  const outline = (g, b) => {
    const r = Math.min(b.r, b.w / 2, b.h / 2);
    g.beginPath();
    g.moveTo(b.x + r, b.y);
    g.arcTo(b.x + b.w, b.y, b.x + b.w, b.y + b.h, r);
    g.arcTo(b.x + b.w, b.y + b.h, b.x, b.y + b.h, r);
    g.arcTo(b.x, b.y + b.h, b.x, b.y, r);
    g.arcTo(b.x, b.y, b.x + b.w, b.y, r);
    g.closePath();
  };
  function piece(g, b, soft) {
    g.save();
    g.shadowColor = "rgba(0,0,30,.4)"; g.shadowBlur = 16 * g.getTransform().a; g.shadowOffsetY = 5 * g.getTransform().a;
    outline(g, b); g.fillStyle = "#10146a"; g.fill();
    g.restore();
    g.save();
    outline(g, b); g.clip();
    g.imageSmoothingQuality = "high";
    g.drawImage(lens(b, soft), b.x, b.y, b.w, b.h);
    g.restore();
  }

  // ---------- drawing the page ----------
  function boxes() {
    const from = canvas.getBoundingClientRect(), list = [];
    for (const e of document.querySelectorAll(PARTS)) {
      if (e.closest("dialog") || e.parentElement.id === "modesw" || !e.offsetParent) continue;
      const b = e.getBoundingClientRect();
      if (b.width > 4) list.push({ x: b.x - from.x, y: b.y - from.y, w: b.width, h: b.height, r: parseFloat(getComputedStyle(e).borderTopLeftRadius) || 0 });
    }
    return list;
  }
  function draw() {
    waiting = 0;
    if (!canvas) return;
    const w = canvas.clientWidth, h = canvas.clientHeight, list = boxes();
    const now = w + "x" + h + list.map((b) => [b.x, b.y, b.w, b.h].map(Math.round)).join(";");
    if (!w || !h || now === seen) return; // for example only a color changed
    seen = now;
    const d = Math.min(2, window.devicePixelRatio || 1);
    // The keyboard makes the page shorter. Keep the first, tallest picture, so the background stays where it is.
    if (!wall || wall.w !== w || wall.h < h) {
      const pic = paintWall(w, h, d);
      wall = { w, h, pic, soft: blurred(pic, w, h) };
    }
    canvas.width = w * d; canvas.height = h * d;
    const g = canvas.getContext("2d");
    g.scale(d, d);
    g.drawImage(wall.pic, 0, 0, wall.w, wall.h);
    for (const b of list) piece(g, b, wall.soft);
  }
  const later = () => { if (!waiting) waiting = requestAnimationFrame(draw); };

  function stop() {
    if (watcher) { watcher.disconnect(); resizer.disconnect(); }
    if (canvas) canvas.getContext("2d").clearRect(0, 0, canvas.width, canvas.height);
    cancelAnimationFrame(waiting);
    canvas = watcher = resizer = null;
    waiting = 0;
    seen = "";
  }
  function start(target) {
    stop();
    canvas = target;
    watcher = new MutationObserver(later);
    watcher.observe(document.body, { attributes: true, subtree: true, attributeFilter: ["class", "style", "hidden", "data-tab"] });
    resizer = new ResizeObserver(later);
    resizer.observe(canvas);
    document.querySelectorAll(".pad").forEach((e) => resizer.observe(e));
    draw();
  }
  // A small preview for the theme menu, with the same three buttons as the other cards
  function still(target) {
    const w = target.clientWidth, h = target.clientHeight, d = Math.min(2, window.devicePixelRatio || 1);
    if (!w || !h) return;
    target.width = w * d; target.height = h * d;
    const g = target.getContext("2d"), pic = paintWall(w, h * 1.6, d);
    g.scale(d, d);
    g.translate(0, -h * .3);
    g.drawImage(pic, 0, 0, w, h * 1.6);
    const soft = blurred(pic, w, h * 1.6), key = (w - 26) / 3, y = h * .3;
    piece(g, { x: 9, y: y + 9, w: w - 18, h: h - 39, r: 9 }, soft);
    for (let i = 0; i < 3; i++) piece(g, { x: 9 + i * (key + 4), y: y + h - 24, w: key, h: 15, r: 6 }, soft);
  }
  return { start, stop, still };
})();
