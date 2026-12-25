// Moving theme effects, drawn on one canvas behind the buttons.
// Positions are kept as fractions of the page, so turning the phone needs no special care.
window.Effects = (() => {
const TAU = Math.PI * 2, { sin, cos, min, max, abs, exp, floor } = Math;

// Previews use a fixed seed, so a card looks the same each time the menu opens.
let seed = 1;
function rnd() {
  seed = (seed + 0x6D2B79F5) | 0;
  let n = Math.imul(seed ^ (seed >>> 15), 1 | seed);
  n = (n + Math.imul(n ^ (n >>> 7), 61 | n)) ^ n;
  return ((n ^ (n >>> 14)) >>> 0) / 4294967296;
}
const between = (a, b) => a + rnd() * (b - a);
const many = (n, make) => Array.from({ length: n }, (_, i) => make(i));

// ---------- drawing helpers ----------
// The stage is what an effect draws on: g context, w and h page size, u size of shapes, d pixel scale.
function newCanvas(w, h) {
  const c = document.createElement("canvas");
  c.width = max(1, Math.ceil(w));
  c.height = max(1, Math.ceil(h));
  return c;
}
// Draws a shape once into its own picture. Inside paint(), the shape spans -1 to 1.
function sprite(st, radius, paint) {
  const r = radius * st.u, c = newCanvas(r * 2 * st.d, r * 2 * st.d), g = c.getContext("2d");
  g.scale(c.width / 2, c.height / 2);
  g.translate(1, 1);
  g.lineCap = g.lineJoin = "round";
  paint(g);
  c.r = r;
  return c;
}
// A soft spot. The color is laid over a white fade, so any CSS color works without parsing it.
function glow(st, radius, color, stops = [0, 1, 0.35, 0.4, 1, 0]) {
  return sprite(st, radius, (g) => {
    const fade = g.createRadialGradient(0, 0, 0, 0, 0, 1);
    for (let i = 0; i < stops.length; i += 2) fade.addColorStop(stops[i], "rgba(255,255,255," + stops[i + 1] + ")");
    g.fillStyle = fade;
    g.fillRect(-1, -1, 2, 2);
    g.globalCompositeOperation = "source-in";
    g.fillStyle = color;
    g.fillRect(-1, -1, 2, 2);
  });
}
function put(st, pic, x, y, alpha = 1, size = 1, turn = 0, squash = 1) {
  if (alpha <= 0.01) return;
  const { g, d } = st, a = cos(turn) * d * size, b = sin(turn) * d * size, r = pic.r;
  g.globalAlpha = min(1, alpha);
  g.setTransform(a * squash, b * squash, -b, a, x * d, y * d);
  g.drawImage(pic, -r, -r, r * 2, r * 2);
}
// Back to plain page coordinates after put()
function plain(st, alpha) {
  st.g.setTransform(st.d, 0, 0, st.d, 0, 0);
  st.g.globalAlpha = alpha;
}
// A tiny canvas stretched over the page. The stretching does the blurring for free.
function softLayer(st, w, h) {
  const c = newCanvas(w, h), g = c.getContext("2d");
  return { g, w, h, show() {
    plain(st, 1);
    st.g.drawImage(c, 0, 0, st.w, st.h);
  } };
}

// ---------- shapes ----------
function fillPath(g, color, path) {
  g.beginPath();
  path(g);
  g.closePath();
  g.fillStyle = color;
  g.fill();
}
function line(g, color, width, ...pts) {
  g.strokeStyle = color;
  g.lineWidth = width;
  g.beginPath();
  for (let i = 0; i < pts.length; i += 2) g.lineTo(pts[i], pts[i + 1]);
  g.stroke();
}
const VEIN = "rgba(0,0,0,.22)", SHINE = "rgba(255,255,255,.35)";
const MAPLE = [0,-.95, .15,-.62, .33,-.7, .27,-.3, .52,-.52, .6,-.38, .9,-.38, .8,-.2, .94,-.06, .5,.22, .56,.38, .06,.32];
const leaf = (color) => (g) => {
  fillPath(g, color, () => {
    g.moveTo(0, -.95);
    g.bezierCurveTo(.6, -.5, .6, .3, 0, .6);
    g.bezierCurveTo(-.6, .3, -.6, -.5, 0, -.95);
  });
  line(g, color, .07, 0, .5, .08, .93);
  line(g, VEIN, .05, 0, -.7, 0, .55);
  for (const y of [-.3, 0, .3]) line(g, VEIN, .035, -.27, y - .2, 0, y, .27, y - .2);
};
const maple = (color) => (g) => {
  fillPath(g, color, () => {
    for (let i = 0; i < MAPLE.length; i += 2) g.lineTo(MAPLE[i], MAPLE[i + 1]);
    for (let i = MAPLE.length - 2; i >= 0; i -= 2) g.lineTo(-MAPLE[i], MAPLE[i + 1]);
  });
  line(g, color, .07, 0, .2, .05, .92);
  line(g, VEIN, .04, 0, -.7, 0, .3);
  line(g, VEIN, .04, -.6, -.2, 0, .25, .6, -.2);
};
const petal = (color) => (g) => {
  fillPath(g, color, () => {
    g.moveTo(0, .85);
    g.bezierCurveTo(.8, .3, .7, -.6, .28, -.9);
    g.lineTo(0, -.62);
    g.lineTo(-.28, -.9);
    g.bezierCurveTo(-.7, -.6, -.8, .3, 0, .85);
  });
  line(g, SHINE, .08, 0, .5, 0, -.2);
};
function heartPath(g) {
  g.moveTo(0, .85);
  g.bezierCurveTo(-1.25, -.05, -.8, -.95, -.38, -.85);
  g.quadraticCurveTo(-.08, -.8, 0, -.45);
  g.quadraticCurveTo(.08, -.8, .38, -.85);
  g.bezierCurveTo(.8, -.95, 1.25, -.05, 0, .85);
}
const heart = (color) => (g) => {
  fillPath(g, color, heartPath);
  line(g, SHINE, .12, -.58, -.38, -.5, -.55);
};
const clover = (color, count) => (g) => {
  g.strokeStyle = color;
  g.lineWidth = .09;
  g.beginPath();
  g.moveTo(0, 0);
  g.quadraticCurveTo(.05, .5, .28, .92);
  g.stroke();
  for (let i = 0; i < count; i++) {
    g.save();
    g.rotate(i / count * TAU + (count === 4 ? TAU / 8 : 0));
    g.translate(0, -.42);
    g.scale(.44, .5);
    fillPath(g, color, heartPath);
    line(g, SHINE, .07, 0, .5, 0, -.2);
    g.restore();
  }
};
const flake = (color) => (g) => {
  for (let i = 0; i < 6; i++) {
    g.rotate(TAU / 6);
    line(g, color, .1, 0, 0, 0, -.9);
    line(g, color, .08, -.24, -.8, 0, -.54, .24, -.8);
  }
};
const lantern = (color, light) => (g) => {
  g.scale(.55, .55); // room for the glow around the paper
  const halo = g.createRadialGradient(0, 0, .3, 0, 0, 1.8);
  halo.addColorStop(0, "rgba(255,170,70,.5)");
  halo.addColorStop(1, "rgba(255,150,50,0)");
  g.fillStyle = halo;
  g.fillRect(-2, -2, 4, 4);
  const paper = () => g.ellipse(0, 0, .86, .7, 0, 0, TAU);
  fillPath(g, color, paper);
  const inner = g.createRadialGradient(0, .12, 0, 0, .1, .8);
  inner.addColorStop(0, "rgba(255,225,140,.95)");
  inner.addColorStop(1, "rgba(255,190,90,0)");
  fillPath(g, inner, paper);
  g.strokeStyle = "rgba(90,10,0,.28)";
  g.lineWidth = .035;
  for (const rx of [.02, .34, .64]) { g.beginPath(); g.ellipse(0, 0, rx, .7, 0, 0, TAU); g.stroke(); }
  g.fillStyle = light;
  g.fillRect(-.34, -.8, .68, .14);
  g.fillRect(-.34, .66, .68, .14);
  line(g, light, .05, 0, -.8, 0, -1.1);
  for (const x of [-.14, 0, .14]) line(g, light, .05, x, .8, x * 1.3, 1.35);
};
const egg = (base, a, b, kind) => (g) => {
  g.beginPath();
  g.moveTo(0, -.95);
  g.bezierCurveTo(.46, -.95, .74, -.15, .74, .26);
  g.bezierCurveTo(.74, .7, .4, .95, 0, .95);
  g.bezierCurveTo(-.4, .95, -.74, .7, -.74, .26);
  g.bezierCurveTo(-.74, -.15, -.46, -.95, 0, -.95);
  g.clip();
  g.fillStyle = base;
  g.fillRect(-1, -1, 2, 2);
  const zigzag = (y) => many(9, (i) => [-.8 + i * .2, y + (i % 2 ? .09 : -.09)]).flat();
  const dots = (y, color) => { for (let i = -2; i < 3; i++) fillPath(g, color, () => g.arc(i * .3, y, .075, 0, TAU)); };
  if (kind === 0) { line(g, a, .2, -1, .1, 1, .1); dots(.1, b); line(g, b, .08, ...zigzag(-.3)); line(g, b, .08, ...zigzag(.5)); }
  if (kind === 1) { line(g, a, .13, ...zigzag(-.12)); line(g, b, .13, ...zigzag(.14)); dots(-.5, a); dots(.56, a); }
  if (kind === 2) for (let i = 0; i < 5; i++) line(g, i % 2 ? b : a, .13, -1, -.5 + i * .3, 1, -.7 + i * .3);
  const shade = g.createRadialGradient(-.25, -.35, .1, 0, 0, 1.1);
  shade.addColorStop(0, "rgba(255,255,255,.45)");
  shade.addColorStop(.45, "rgba(255,255,255,0)");
  shade.addColorStop(1, "rgba(50,20,70,.35)");
  g.fillStyle = shade;
  g.fillRect(-1, -1, 2, 2);
};
const pumpkin = (color, light) => (g) => {
  line(g, "#4d6b2f", .16, 0, -.5, .06, -.82);
  for (const x of [.52, -.52, .28, -.28, 0]) {
    fillPath(g, color, () => g.ellipse(x, .1, .42, .62, 0, 0, TAU));
    g.strokeStyle = "rgba(90,30,0,.4)";
    g.lineWidth = .035;
    g.stroke();
  }
  for (const s of [-1, 1]) fillPath(g, light, () => { g.moveTo(s * .2, -.02); g.lineTo(s * .52, -.02); g.lineTo(s * .38, -.28); });
  fillPath(g, light, () => {
    for (const [x, y] of [[-.58, .2], [-.3, .3], [-.2, .2], [-.08, .33], [.1, .33], [.2, .22], [.32, .3], [.58, .2], [.34, .52], [.12, .58], [.04, .46], [-.08, .46], [-.16, .58], [-.36, .52]]) g.lineTo(x, y);
  });
};
// Bats flap, so this one is drawn live. k runs from -1 (wings down) to 1 (wings up).
function bat(g, k) {
  g.beginPath();
  for (const s of [1, -1]) {
    g.moveTo(0, -.12);
    g.lineTo(s * .1, -.3);
    g.lineTo(s * .13, -.08);
    g.quadraticCurveTo(s * .5, -.12 - k * .5, s, -k * .42);
    g.quadraticCurveTo(s * .78, .04 - k * .22, s * .68, .2 - k * .16);
    g.quadraticCurveTo(s * .5, .04 - k * .08, s * .38, .26 - k * .05);
    g.quadraticCurveTo(s * .22, .12, 0, .42);
  }
  g.fill();
}

// ---------- the particle engine: things that fall, rise and sway ----------
function drift(st, pics, o) {
  const count = st.count(o.count);
  const list = many(count, (i) => {
    const near = between(st.posed ? 0.75 : o.far || 0.55, 1); // near things are bigger, faster and clearer
    // Golden ratio steps spread the start positions evenly without looking like a grid
    return { x: (i * 0.618 + rnd() * 0.15) % 1, y: (i + rnd()) / count, near, pic: pics[i % pics.length],
      v: near * between(o.speed * 0.75, o.speed * 1.25), a: rnd() * TAU, b: rnd() * TAU, f: between(0.7, 1.3) };
  });
  return (t, dt) => {
    for (const p of list) {
      const edge = p.pic.r / st.h;
      p.y += p.v * st.u * dt / st.h;
      if (p.y > 1 + edge) { p.y = -edge; p.x = rnd(); }
      if (p.y < -edge) { p.y = 1 + edge; p.x = rnd(); }
      const swing = sin(t * 0.7 * p.f + p.a);
      const turn = o.spin ? p.b + t * o.spin * p.f * (p.a > 3 ? 1 : -1) : swing * (o.tilt || 0);
      const squash = o.tumble ? 1 - o.tumble * (0.5 + 0.5 * sin(t * 1.3 * p.f + p.b)) : 1;
      const alpha = p.near * (o.alpha || 0.9) * (o.pulse ? 1 - o.pulse * (0.5 + 0.5 * sin(t * 1.6 * p.f + p.b)) : 1);
      put(st, p.pic, p.x * st.w + swing * o.sway * st.u, p.y * st.h, alpha, p.near, turn, squash);
    }
  };
}
function snowfall(st) {
  const c = st.color(0);
  return drift(st, [glow(st, 4, c), glow(st, 5, c), sprite(st, 6, flake(c)), glow(st, 3, c), glow(st, 6, c)],
    { count: 60, speed: 34, sway: 14, spin: 0.3, far: 0.4 });
}

// ---------- effects ----------
// Each entry has its default colors and make(), which returns { draw(t, dt), touch(x, y) }.
// st.posed means only one frame will be drawn, so it has to look good right away.
const EFFECTS = {
  aurora: { soft: true, colors: ["#3dffa2", "#8a5cff", "#22d3c5"], make(st) {
    const layer = softLayer(st, 64, 96), { g, w, h } = layer;
    const bands = many(3, (i) => {
      const strip = newCanvas(1, 64), s = strip.getContext("2d"), fade = s.createLinearGradient(0, 0, 0, 64);
      [[0, 0], [.45, .22], [.8, .75], [.88, .8], [1, 0]].forEach(([at, a]) => fade.addColorStop(at, "rgba(255,255,255," + a + ")"));
      s.fillStyle = fade;
      s.fillRect(0, 0, 1, 64);
      s.globalCompositeOperation = "source-in";
      s.fillStyle = st.color(i);
      s.fillRect(0, 0, 1, 64);
      return { strip, y: .36 + i * .2, a: i * 2.1 + 1 };
    });
    g.globalCompositeOperation = "lighter";
    return { draw(t) {
      g.clearRect(0, 0, w, h);
      for (const b of bands) for (let x = 0; x < w; x++) {
        const q = x / w, wave = sin(q * 4 + t * .16 + b.a) * .09 + sin(q * 9 - t * .11 + b.a * 2) * .035;
        const ray = .72 + .16 * sin(q * 31 + t * .4 + b.a) + .12 * sin(q * 57 - t * .3);
        const tall = h * (.36 + .08 * sin(q * 6 - t * .2 + b.a));
        g.globalAlpha = ray * (.5 + .3 * sin(q * 3.2 - t * .13 + b.a * 3));
        g.drawImage(b.strip, x, h * (b.y + wave) - tall, 1, tall);
      }
      layer.show();
    } };
  } },
  ripples: { colors: ["#7fe3ea"], make(st) {
    const LIFE = 2.6, rings = many(12, () => ({ x: 0, y: 0, age: LIFE, big: 1 }));
    let next = 0, wait = 2, lastX = -99, lastY = -99, since = 0;
    const add = (x, y, big, age = 0) => { Object.assign(rings[next], { x, y, big, age }); next = (next + 1) % rings.length; };
    if (st.posed) { add(.3, .3, 1.3, 1.1); add(.72, .62, 1.1, .6); add(.25, .85, .8, 1.5); }
    return {
      // A moving finger leaves a ring now and then, not one for every event
      touch(x, y) {
        if (since < .3 && abs(x - lastX) + abs(y - lastY) < 46) return;
        add(x / st.w, y / st.h, 1);
        lastX = x; lastY = y; since = 0;
      },
      draw(t, dt) {
        since += dt;
        if ((wait -= dt) < 0) { wait = between(5, 9); add(between(.1, .9), between(.1, .9), 1.3); }
        const g = st.g;
        g.strokeStyle = st.color(0);
        for (const r of rings) {
          if (r.age >= LIFE) continue;
          for (let i = 0; i < 3; i++) {
            const q = (r.age - i * .28) / (LIFE - .56);
            if (q <= 0 || q >= 1) continue;
            plain(st, (1 - q) * (1 - q) * min(1, q * 8) * .75);
            g.lineWidth = (3 - 2 * q) * max(.6, st.u);
            g.beginPath();
            g.arc(r.x * st.w, r.y * st.h, (6 + 95 * r.big * (1 - (1 - q) * (1 - q))) * st.u, 0, TAU);
            g.stroke();
          }
          r.age += dt;
        }
      },
    };
  } },
  leaves: { colors: ["#c8501e", "#e0a030", "#9c3a1c", "#d9772b"], make: (st) => ({
    draw: drift(st, many(8, (i) => sprite(st, 17, (i % 3 === 1 ? leaf : maple)(st.color(i)))),
      { count: 16, speed: 34, sway: 34, spin: .5, tumble: .7 }) }) },
  forest: { colors: ["#5f9e4a", "#3f7d3a", "#8bb35a"], make: (st) => ({
    draw: drift(st, many(3, (i) => sprite(st, 17, leaf(st.color(i)))),
      { count: 10, speed: 20, sway: 44, spin: .35, tumble: .65, alpha: .8 }) }) },
  petals: { colors: ["#ffb7cf", "#ff9dbd", "#ffd3e0"], make: (st) => ({
    draw: drift(st, many(3, (i) => sprite(st, 10, petal(st.color(i)))),
      { count: 26, speed: 30, sway: 32, spin: .6, tumble: .75 }) }) },
  hearts: { colors: ["#ff6b8f", "#e0416c", "#ffa9bd"], make: (st) => ({
    draw: drift(st, many(3, (i) => sprite(st, 13, heart(st.color(i)))),
      { count: 16, speed: -24, sway: 18, tilt: .3, alpha: .8, far: .45 }) }) },
  clovers: { colors: ["#3fae5a", "#2a8a48", "#6cc470"], make: (st) => ({
    draw: drift(st, many(5, (i) => sprite(st, 17, clover(st.color(i), i % 5 === 2 ? 4 : 3))),
      { count: 16, speed: 24, sway: 24, spin: .35, tumble: .35, alpha: .85 }) }) },
  lanterns: { colors: ["#e0352b", "#f0b840"], make: (st) => ({
    draw: drift(st, [sprite(st, 50, lantern(st.color(0), st.color(1)))],
      { count: 9, speed: -15, sway: 14, tilt: .08, pulse: .22, alpha: 1, far: .4 }) }) },
  flakes: { colors: ["#ffffff"], make: (st) => ({ draw: snowfall(st) }) },
  snow: { colors: ["#ffffff", "#ff4b3e", "#ffc845", "#4fce6a", "#4aa8ff"], make(st) {
    const fall = snowfall(st), kinds = max(1, st.colors.length - 1);
    const shine = many(kinds, (i) => glow(st, 22, st.color(i + 1)));
    const bulbs = many(kinds, (i) => sprite(st, 7, (g) => {
      g.fillStyle = "#3c4a40";
      g.fillRect(-.28, -1, .56, .5);
      fillPath(g, st.color(i + 1), () => g.ellipse(0, .15, .46, .72, 0, 0, TAU));
      line(g, "rgba(255,255,255,.7)", .14, -.14, -.12, -.16, .12);
    }));
    // On the page the string hangs from the top of the touchpad, so it never covers the words above it
    const pad = st.h > 300 && document.querySelector(".pad"), from = pad ? pad.getBoundingClientRect().top + 1 : 0;
    return { draw(t, dt) {
      fall(t, dt);
      const { g, w, u } = st, swags = max(2, Math.round(w / (130 * u))), sw = w / swags, top = from || 5 * u;
      plain(st, .9);
      g.strokeStyle = "#3c4a40";
      g.lineWidth = 1.6 * u;
      g.beginPath();
      g.moveTo(0, top);
      for (let i = 0; i < swags; i++) g.quadraticCurveTo((i + .5) * sw, top + 36 * u, (i + 1) * sw, top);
      g.stroke();
      for (let i = 0; i < swags * 4; i++) {
        const q = (i % 4 + .5) / 4, x = (floor(i / 4) + q) * sw, y = top + 72 * u * q * (1 - q) + 6 * u;
        const lit = .5 + .5 * cos(t * 1.3 - i * TAU / 4); // one slow wave along the string
        put(st, shine[i % kinds], x, y + u, .15 + .75 * lit * lit);
        put(st, bulbs[i % kinds], x, y, .6 + .4 * lit);
      }
    } };
  } },
  rain: { colors: ["#b9cedb", "#dcebf2"], make(st) {
    const drops = many(st.count(42), (i) => ({ x: rnd(), y: rnd(), v: between(520, 760), len: between(12, 24), end: between(.55, 1.02), hit: st.posed && i % 3 ? rnd() * .4 : 9 }));
    const bead = sprite(st, 9, (g) => {
      const body = g.createRadialGradient(0, -.3, .1, 0, 0, .95);
      body.addColorStop(0, "rgba(255,255,255,.12)");
      body.addColorStop(.7, "rgba(255,255,255,.4)");
      body.addColorStop(1, "rgba(255,255,255,.85)");
      fillPath(g, body, () => { g.moveTo(0, -.95); g.bezierCurveTo(.5, -.6, .7, -.1, .7, .25); g.arc(0, .25, .7, 0, Math.PI); g.bezierCurveTo(-.7, -.1, -.5, -.6, 0, -.95); });
      g.globalCompositeOperation = "source-in";
      g.fillStyle = st.color(1);
      g.fillRect(-1, -1, 2, 2);
      g.globalCompositeOperation = "source-over";
      fillPath(g, "rgba(255,255,255,.85)", () => g.ellipse(-.25, -.05, .11, .2, .4, 0, TAU));
    });
    const trail = newCanvas(1, 32), tg = trail.getContext("2d"), dry = tg.createLinearGradient(0, 0, 0, 32);
    dry.addColorStop(0, "rgba(255,255,255,0)");
    dry.addColorStop(1, "rgba(255,255,255,.9)");
    tg.fillStyle = dry;
    tg.fillRect(0, 0, 1, 32);
    const fresh = (b, posed) => Object.assign(b, { x: rnd(), y: between(.02, .8), size: between(.35, 1), age: posed ? 1 : 0, wait: between(4, 30), slid: 0, v: 0 });
    const beads = many(st.count(20), (i) => { const b = fresh({}, true); if (i % 6 === 0) b.slid = 50; return b; });
    return { draw(t, dt) {
      const { g, w, h, u } = st;
      plain(st, .4);
      g.strokeStyle = st.color(0);
      g.lineCap = "round";
      g.lineWidth = 1.2 * max(.7, u);
      g.beginPath(); // every streak in one path, so one stroke call draws them all
      for (const p of drops) {
        p.y += p.v * u * dt / h;
        p.hit += dt;
        if (p.y > p.end) { p.hitX = p.x; p.hitY = p.end; p.hit = 0; p.x = rnd(); p.y = -rnd() * .3; p.end = between(.55, 1.02); }
        g.moveTo(p.x * w, p.y * h);
        g.lineTo(p.x * w + 1.5 * u, p.y * h - p.len * u);
      }
      g.stroke();
      g.lineWidth = max(.7, u);
      for (const p of drops) {
        if (p.hit > .45 || p.hitX === undefined) continue;
        const q = p.hit / .45, x = p.hitX * w, y = p.hitY * h;
        g.globalAlpha = (1 - q) * .55;
        g.beginPath();
        g.ellipse(x, y, (2 + 9 * q) * u, (.8 + 3 * q) * u, 0, 0, TAU);
        for (const s of [-1, 1]) { g.moveTo(x + s * 4 * q * u, y - 9 * q * (1.4 - q) * u); g.lineTo(x + s * 6 * q * u, y - 13 * q * (1.4 - q) * u); }
        g.stroke();
      }
      for (const b of beads) {
        b.age += dt;
        if (b.age > b.wait) { // stop and go, like drops that catch on the glass
          b.v = max(0, 46 + 60 * sin(b.age * 2.1 + b.x * 9)) * b.size;
          b.y += b.v * u * dt / h;
          b.slid = min(60, b.slid + b.v * dt * 1.4);
          if (b.y > 1.03) fresh(b);
        }
        const x = b.x * w, y = b.y * h, r = 9 * u * b.size;
        if (b.slid > 4) {
          plain(st, .3);
          g.drawImage(trail, x - r * .35, y - r * .5 - b.slid * u, r * .7, b.slid * u);
          b.slid -= 16 * dt; // the wet trail dries from the top
        }
        put(st, bead, x, y, min(1, b.age * 1.5) * .8, b.size);
      }
    } };
  } },
  stars: { colors: ["#ffffff", "#bcd0ff", "#d9b8ff"], make(st) {
    const dots = many(3, (i) => glow(st, 5, st.color(i), [0, 1, .22, .9, .4, .2, 1, 0]));
    const cross = sprite(st, 11, (g) => {
      g.drawImage(glow(st, 5, st.color(0)), -.5, -.5, 1, 1);
      fillPath(g, st.color(0), () => { for (let i = 0; i < 8; i++) { const r = i % 2 ? .09 : .95; g.lineTo(sin(i * TAU / 8) * r, cos(i * TAU / 8) * r); } });
    });
    const list = many(st.count(80), (i) => ({ x: (i * .618 + rnd() * .2) % 1, y: rnd(), pic: i % 13 ? dots[i % 3] : cross, size: i % 13 ? between(.3, .95) : between(.6, 1), f: between(.35, 1.1), a: rnd() * TAU }));
    const streak = sprite(st, 60, (g) => {
      const fade = g.createLinearGradient(-1, 0, 1, 0);
      fade.addColorStop(0, "rgba(255,255,255,0)");
      fade.addColorStop(1, "rgba(255,255,255,1)");
      fillPath(g, fade, () => { g.moveTo(-1, 0); g.lineTo(.97, -.018); g.arc(.97, 0, .018, -1.5, 1.5); });
    });
    const shot = { x: .62, y: .24, age: st.posed ? .5 : 9, wait: between(5, 12), turn: .5 };
    return { draw(t, dt) {
      for (const s of list) {
        const q = .5 + .5 * sin(t * s.f + s.a);
        put(st, s.pic, s.x * st.w, s.y * st.h, .3 + .7 * q, s.size);
      }
      if ((shot.wait -= dt) < 0) Object.assign(shot, { x: between(.1, .7), y: between(.05, .4), age: 0, wait: between(12, 26), turn: between(.3, .8) });
      if (shot.age < 1.1) {
        const far = (shot.age - .5) * 260 * st.u;
        put(st, streak, shot.x * st.w + cos(shot.turn) * far, shot.y * st.h + sin(shot.turn) * far, sin(shot.age / 1.1 * Math.PI) * .9, 1, shot.turn);
        shot.age += dt;
      }
    } };
  } },
  fireworks: { colors: ["#ffd36b", "#ffb52e", "#fff0c2"], make(st) {
    const RISE = 1.5, LIFE = 3.6, N = 44, kinds = max(1, st.colors.length);
    const heads = many(kinds, (i) => glow(st, 5, st.color(i))), halo = glow(st, 60, st.color(0));
    const speeds = many(N, (i) => (i % 3 ? 1 : .55) * between(.86, 1.05));
    const aim = (b) => Object.assign(b, { x: between(.15, .85), y: between(.1, .5), big: between(75, 125), kind: floor(rnd() * kinds) });
    const shows = many(3, (i) => aim({ age: -i * 2.3 }));
    if (st.posed) [[.3, .32, 105, 1.1], [.76, .52, 85, .7], [.62, .16, 60, 1.6]].forEach(([x, y, big, age], i) => Object.assign(shows[i], { x, y, big, age: RISE + age }));
    return { draw(t, dt) {
      const { g, w, h, u } = st;
      g.lineCap = "round";
      for (const b of shows) {
        b.age += dt;
        if (b.age > RISE + LIFE) { aim(b); b.age = -between(.5, 2.5); }
        if (b.age < 0) continue;
        const x = b.x * w, y = b.y * h, s = b.age - RISE;
        if (s < 0) { // the rocket slows down as it nears the top
          const q = -s / RISE, at = y + (h - y) * q * q;
          put(st, heads[b.kind], x, at, .8 * min(1, q * 5));
          put(st, heads[b.kind], x, at + 12 * u * q, .35, .7);
          continue;
        }
        const fade = min(1, s * 4) * (1 - s / LIFE); // eases in, so the burst never flashes
        const out = (1 - exp(-1.7 * s)) * b.big * u, past = max(0, s - .3), back = (1 - exp(-1.7 * past)) * b.big * u;
        const drop = 9 * s * s * u, dropBack = 9 * past * past * u;
        put(st, halo, x, y, fade * .22, 1.6);
        plain(st, fade * .55);
        g.strokeStyle = st.color(b.kind);
        g.lineWidth = 1.4 * max(.7, u);
        g.beginPath();
        for (let i = 0; i < N; i++) {
          const a = i / N * TAU * 3, cx = cos(a) * speeds[i], cy = sin(a) * speeds[i];
          g.moveTo(x + cx * back, y + cy * back + dropBack);
          g.lineTo(x + cx * out, y + cy * out + drop);
        }
        g.stroke();
        for (let i = 0; i < N; i++) {
          const a = i / N * TAU * 3;
          put(st, heads[(b.kind + i % 2) % kinds], x + cos(a) * speeds[i] * out, y + sin(a) * speeds[i] * out + drop, fade * 1.2);
        }
      }
    } };
  } },
  sparklers: { colors: ["#ff4d5a", "#ffffff", "#5b9dff"], make(st) {
    const kinds = st.colors.length, heads = many(kinds, (i) => glow(st, 4, st.color(i))), core = glow(st, 26, st.color(1), [0, 1, .15, .7, .4, .18, 1, 0]);
    const pool = many(150, () => ({ x: 0, y: 0, vx: 0, vy: 0, age: 1, life: 1, kind: 0 }));
    const tips = [{ x: .2, y: .3, lean: -.35, owed: 0 }, { x: .8, y: .62, lean: .3, owed: 0 }];
    let next = 0;
    const spark = (x, y, speed) => {
      const p = pool[next], a = rnd() * TAU, v = between(.35, 1) * speed * st.u;
      next = (next + 1) % pool.length;
      p.x = x; p.y = y; p.vx = cos(a) * v; p.vy = sin(a) * v; p.age = 0; p.life = between(.5, 1); p.kind = floor(rnd() * kinds);
    };
    const draw = (t, dt) => {
      const { g, w, h, u } = st;
      g.lineCap = "round";
      for (const s of tips) {
        const lean = s.lean + sin(t * .6 + s.x * 9) * .1, x = s.x * w + sin(t * .5 + s.x * 5) * 10 * u, y = s.y * h;
        plain(st, .75);
        g.strokeStyle = "#9a9aa4";
        g.lineWidth = 2 * u;
        g.beginPath();
        g.moveTo(x, y);
        g.lineTo(x + sin(lean) * 110 * u, y + cos(lean) * 110 * u);
        g.stroke();
        put(st, core, x, y, .85 + .1 * sin(t * 2 + s.x));
        for (s.owed += dt * 46; s.owed > 1; s.owed--) spark(x, y, 105);
      }
      const slow = exp(-1.8 * dt);
      for (const p of pool) {
        if (p.age >= p.life) continue;
        p.age += dt;
        p.vx *= slow;
        p.vy = p.vy * slow + 60 * u * dt;
        p.x += p.vx * dt;
        p.y += p.vy * dt;
        const fade = max(0, 1 - p.age / p.life);
        plain(st, fade * .8);
        g.strokeStyle = st.color(p.kind);
        g.lineWidth = 1.3 * max(.7, u);
        g.beginPath();
        g.moveTo(p.x - p.vx * .1, p.y - p.vy * .1);
        g.lineTo(p.x, p.y);
        g.stroke();
        put(st, heads[p.kind], p.x, p.y, fade);
      }
    };
    if (st.posed) for (let i = 0; i < 40; i++) draw(0, .033);
    return { draw, touch(x, y) { for (let i = 0; i < 3; i++) spark(x, y, 120); } };
  } },
  eggs: { colors: ["#f7b8cf", "#a9d8f5", "#fbe39a", "#b9e6b8", "#cdb8f0"], make(st) {
    const list = many(6, (i) => ({
      pic: sprite(st, 27, egg(st.color(i), st.color(i + 2), i % 2 ? "#ffffff" : st.color(i + 3), i % 3)),
      x: [.1, .27, .44, .62, .77, .92][i], y: [16, 6, 20, 8, 22, 6][i], size: [.95, 1.1, .85, 1.05, .8, 1][i], a: i * 1.9, lean: [-.16, .08, .2, -.1, .12, -.14][i] }));
    const grass = sprite(st, 34, (g) => {
      for (let i = 0; i < 13; i++) {
        const x = -.8 + i * .133, tip = x + sin(i * 2.7) * .16, tall = .3 + .22 * abs(sin(i * 1.7));
        fillPath(g, i % 2 ? "#7fbf6a" : "#9bd183", () => { g.moveTo(x - .06, 1); g.quadraticCurveTo(x, 1 - tall * .5, tip, 1 - tall); g.quadraticCurveTo(x + .06, 1 - tall * .4, x + .06, 1); });
      }
    });
    return { draw(t) {
      const { w, h, u } = st;
      for (const p of list) {
        // Rocks for a while, rests for a while
        const turn = p.lean + sin(t * 2 + p.a) * .13 * max(0, sin(t * .35 + p.a)), r = 26 * u * p.size, foot = h - p.y * u;
        put(st, grass, p.x * w, h - 32 * u, .9);
        put(st, p.pic, p.x * w + sin(turn) * r + turn * r * .5, foot - cos(turn) * r, 1, p.size, turn);
      }
      for (let x = 0; x < w + 30 * u; x += 52 * u) put(st, grass, x, h - 24 * u, 1);
    } };
  } },
  bats: { colors: ["#7a55b5", "#f07a1a", "#ffd257"], make(st) {
    const list = many(max(4, st.count(7)), (i) => ({ x: (i * .618 + .15) % 1, y: .08 + (i * .37 % 1) * .62, size: between(13, 25), way: i % 3 ? 1 : -1, v: between(28, 50), f: between(7, 9), a: rnd() * TAU }));
    const lamp = sprite(st, 44, pumpkin(st.color(1), st.color(2))), halo = glow(st, 120, st.color(1), [0, .6, .4, .25, 1, 0]);
    return { draw(t, dt) {
      const { g, w, h, u, d } = st, px = w - (h > 200 && w > h ? 170 : 52) * u, py = h - 44 * u;
      put(st, halo, px, py, .75 + .15 * sin(t * 1.4) + .08 * sin(t * 2.3));
      put(st, lamp, px, py);
      g.fillStyle = st.color(0);
      g.globalAlpha = .9;
      for (const b of list) {
        b.x += b.way * b.v * u * dt / w;
        if (b.x > 1.2 || b.x < -.2) { b.x = b.x > 1 ? -.19 : 1.19; b.y = between(.06, .7); }
        const k = sin(t * b.f + b.a), s = b.size * u * d, y = b.y * h + sin(t * .9 + b.a) * 16 * u - k * 3 * u;
        g.setTransform(s, 0, b.way * .12 * s, s, b.x * w * d, y * d);
        bat(g, k);
      }
    } };
  } },
  smoke: { soft: true, colors: ["#6d3f7d", "#c9973f", "#4a3a78"], make(st) {
    const layer = softLayer(st, 78, 120), { g, w, h } = layer, flat = { u: 1, d: 1 };
    const puffs = many(9, (i) => ({ pic: glow(flat, 40, st.color(i), [0, .55, .5, .22, 1, 0]), x: (i * .618 + .1) % 1, y: (i + .5) / 9, a: rnd() * TAU, dim: i % 3 === 1 ? .55 : 1 }));
    const disc = many(2, (i) => glow(st, 26, i ? "#ffb066" : st.color(1), [0, .5, .8, .6, .92, .75, 1, 0]));
    const lights = many(max(4, st.count(8)), (i) => ({ x: (i * .618 + .22) % 1, y: .06 + (i * .37 % 1) * .8, size: between(.4, 1), pic: disc[i % 2], a: rnd() * TAU }));
    return { draw(t) {
      g.clearRect(0, 0, w, h);
      for (const p of puffs) {
        const r = 40 * (1 + .18 * sin(t * .17 + p.a)), x = p.x * w + sin(t * .09 + p.a) * 20, y = p.y * h + cos(t * .07 + p.a) * 14;
        g.globalAlpha = p.dim * (.75 + .2 * sin(t * .2 + p.a * 2));
        g.drawImage(p.pic, x - r * 1.5, y - r * .7, r * 3, r * 1.4); // wide and low, like haze under a lamp
      }
      layer.show();
      for (const l of lights) put(st, l.pic, l.x * st.w + sin(t * .12 + l.a) * 14 * st.u, l.y * st.h + cos(t * .1 + l.a) * 10 * st.u, .3 + .12 * sin(t * .5 + l.a), l.size);
    } };
  } },
};

// ---------- running ----------
const calm = window.matchMedia("(prefers-reduced-motion: reduce)");
let current = null, observer = null, frame = 0, last = 0;

function makeStage(canvas, name, colors, posed) {
  const kind = EFFECTS[name], list = colors && colors.length ? colors : kind.colors;
  return { canvas, kind, posed, g: canvas.getContext("2d"), colors: list, scene: null, t: posed ? 3 : 0, w: 0, h: 0, d: 1, u: 1, left: 0, top: 0,
    color: (i) => list[i % list.length],
    count(n) { return max(3, Math.round(n * min(1.6, max(.45, this.w * this.h / (this.u * this.u * 330000))))); } };
}
// Matches the canvas to its place on the page. Returns false when there is nothing to draw on or nothing new.
function fit(st) {
  const c = st.canvas, laid = c.clientWidth > 0 && c.clientHeight > 0;
  if (!laid && !st.posed) return false;
  const w = laid ? c.clientWidth : c.width, h = laid ? c.clientHeight : c.height, d = laid ? min(st.kind.soft ? 1 : 2, window.devicePixelRatio || 1) : 1; // blurry effects do not need sharp pixels
  if (!w || !h || (st.scene && w === st.w && h === st.h && d === st.d)) return false;
  const area = w * h, before = st.w * st.h, u = min(1.3, max(.42, Math.sqrt(area / 330000)));
  // Turning the phone or a moving address bar keeps the scene. Only a very different size starts it again.
  const again = !st.scene || d !== st.d || area > before * 1.7 || area < before / 1.7;
  c.width = Math.round(w * d);
  c.height = Math.round(h * d);
  const box = c.getBoundingClientRect();
  Object.assign(st, { w, h, d, left: box.left, top: box.top });
  if (again) { st.u = u; st.scene = st.kind.make(st); }
  return true;
}
function paint(st, dt) {
  st.t += dt;
  st.g.setTransform(1, 0, 0, 1, 0, 0);
  st.g.globalAlpha = 1;
  st.g.clearRect(0, 0, st.canvas.width, st.canvas.height);
  st.scene.draw(st.t, dt);
}
const resting = () => document.hidden || (document.body && document.body.classList.contains("typing"));
function tick(now) {
  frame = requestAnimationFrame(tick);
  if (!current.scene || resting()) { last = 0; return; }
  if (now - last < 31) return; // about 30 frames a second, whatever the screen can do
  const dt = last ? min(.05, (now - last) / 1000) : 0; // time spent resting does not count
  last = now;
  paint(current, dt);
}
function refresh() { if (current && fit(current)) paint(current, 0); }
function stop() {
  cancelAnimationFrame(frame);
  if (observer) observer.disconnect();
  if (current) {
    current.g.setTransform(1, 0, 0, 1, 0, 0);
    current.g.clearRect(0, 0, current.canvas.width, current.canvas.height);
  }
  current = observer = null;
  last = 0;
}
function start(canvas, name, colors) {
  stop();
  if (!canvas || !Object.hasOwn(EFFECTS, name)) return;
  seed = calm.matches ? 7 : (Math.random() * 1e9) | 0;
  current = makeStage(canvas, name, colors, calm.matches);
  refresh();
  observer = new ResizeObserver(refresh); // also reports the first size, if the canvas had none yet
  observer.observe(canvas);
  if (!calm.matches) frame = requestAnimationFrame(tick);
}
function still(canvas, name, colors) {
  if (!canvas) return;
  if (current && current.canvas === canvas) stop();
  if (!Object.hasOwn(EFFECTS, name)) { canvas.getContext("2d").clearRect(0, 0, canvas.width, canvas.height); return; }
  const keep = seed;
  seed = 7;
  const st = makeStage(canvas, name, colors, true);
  if (fit(st)) paint(st, 0);
  seed = keep;
}
function touch(x, y) {
  if (current && !current.posed && current.scene && current.scene.touch && !resting()) current.scene.touch(x - current.left, y - current.top);
}
calm.onchange = () => { if (current) start(current.canvas, Object.keys(EFFECTS).find((n) => EFFECTS[n] === current.kind), current.colors); };

return { names: Object.keys(EFFECTS), start, stop, touch, still };
})();
