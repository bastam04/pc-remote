// Themes: the list, which holidays show now, the menu, and the theme people make themselves.
// The special button styles are in theme-details.css and the moving pictures in effects.js.
"use strict";
const Themes = (() => {
  const get = (key) => { try { return localStorage.getItem("pcr_" + key) || ""; } catch (e) { return ""; } };
  const set = (key, value) => { try { localStorage.setItem("pcr_" + key, value); return true; } catch (e) { return false; } };

  // ---------- colors ----------
  const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  const hex = (c) => "#" + c.map((v) => Math.round(v).toString(16).padStart(2, "0")).join("");
  const mix = (a, b, part) => { const x = rgb(a), y = rgb(b); return hex(x.map((v, i) => v + (y[i] - v) * part)); };
  const clear = (color, alpha) => color.slice(0, 7) + Math.round(alpha * 255).toString(16).padStart(2, "0");
  const bright = (color) => rgb(color).map((v) => (v /= 255) <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4)
    .reduce((s, v, i) => s + v * [.2126, .7152, .0722][i], 0);
  const contrast = (a, b) => { const [x, y] = [bright(a), bright(b)].sort((p, q) => q - p); return (x + .05) / (y + .05); };

  // ---------- the list ----------
  // bg, touchpad, button, pressed button, text, quiet text, accent, text on accent, and what is special.
  // out and outAccent are for words outside the buttons, when the page is much darker or lighter than they are.
  // fx is a moving effect, and see is how much of it shows through the touchpad.
  const LIST = {};
  const add = (group, id, name, bg, pad, key, down, text, muted, accent, on, more = {}) => {
    const light = bright(bg) > .35;
    LIST[id] = { id, name, group, bg, pad, key, down, text, muted, accent, on, sheet: pad, field: pad, line: "transparent",
      edge: mix(pad, text, .22), good: light ? "#1a7f37" : "#33cc66", bad: light ? "#b3261e" : "#ff9999",
      danger: light ? "#f9d9d5" : "#4a2323", onDanger: light ? "#7d1a13" : "#ffffff", ...more };
  };
  const simple = add.bind(null, "Simple"), styled = add.bind(null, "Stylized"), nature = add.bind(null, "Nature"), holiday = add.bind(null, "Holiday");

  simple("midnight", "Midnight", "#000000", "#1c1c1e", "#2c2c2e", "#4a4a52", "#eeeeee", "#98989f", "#0072e5", "#ffffff",
    { outAccent: "#0a84ff", sheetAccent: "#0a84ff" });
  simple("daylight", "Daylight", "#f2f2f7", "#ffffff", "#ffffff", "#d9d9e0", "#1c1c1e", "#6b6b73", "#0067d6", "#ffffff");
  simple("graphite", "Graphite", "#1b1d1f", "#2a2d30", "#3a3e42", "#565b60", "#eceeef", "#a4a9ae", "#c9ced2", "#17191b");
  simple("paper", "Paper", "#f4ecd8", "#fbf6e9", "#eadfc4", "#d3c5a2", "#2b2620", "#6e6350", "#2b2620", "#fbf6e9");
  simple("contrast", "High Contrast", "#000000", "#000000", "#000000", "#4d4d00", "#ffffff", "#ffffff", "#ffee00", "#000000", { line: "#ffffff" });

  styled("glass", "Liquid Glass", "#0a0e52", "#2a2f9e", "#3a3fb0", "#5a60d8", "#ffffff", "#d6d8ff", "#8fb4ff", "#0a0e52", { fx: "glass" });
  styled("synthwave", "Synthwave", "#170b2e", "#2a1250", "#3d1a6e", "#5e2aa0", "#ffe9ff", "#c9a4ea", "#ff3ea5", "#1c0030",
    { peek: "linear-gradient(#170b2e,#5a1a7a 60%,#ff3ea5)" });
  styled("cyberpunk", "Cyberpunk", "#0a0a0c", "#17171b", "#26262c", "#4a4a20", "#f6f6e8", "#a9a9b2", "#fcee0a", "#0a0a0c");
  styled("terminal", "Terminal", "#000600", "#031203", "#062206", "#0d4a0d", "#4dff6a", "#2fb548", "#4dff6a", "#001a00");
  styled("vaporwave", "Vaporwave", "#ffc8dd", "#ffe3ef", "#fff0f7", "#f7b6d6", "#3b2a5c", "#6f5a8e", "#0b7f86", "#ffffff",
    { outAccent: "#08666c", sheetAccent: "#08666c", peek: "linear-gradient(#a78bfa,#ff9ecf 55%,#ffd6a5)" });
  styled("pixel", "Pixel", "#10163a", "#1b2454", "#2b3777", "#c22f3a", "#ffffff", "#aab4e6", "#d4202c", "#ffffff",
    { outAccent: "#ff7b80", sheetAccent: "#ff7b80" });
  styled("retro", "Retro Desktop", "#007d7d", "#c3c3c3", "#c3c3c3", "#a9a9a9", "#000000", "#3f3f3f", "#000080", "#ffffff",
    { out: "#e6fffb", outAccent: "#ffff80", bad: "#ffc9c4", good: "#7dff9a" });
  styled("jazz", "Jazz Club", "#0c1230", "#1a1c42", "#2b2450", "#4a3566", "#f7ecd2", "#b9a98a", "#e0b354", "#1a1430",
    { fx: "smoke", see: .74 });
  styled("blueprint", "Blueprint", "#0b3a75", "#0e4488", "#12509e", "#2f74c8", "#ffffff", "#b9d4f5", "#ffffff", "#0b3a75");
  styled("mechanical", "Mechanical", "#33312e", "#d9d3c5", "#efe9da", "#d6cfbd", "#2f2d2a", "#5d5850", "#c94f0c", "#ffffff",
    { out: "#cfc8b8", outAccent: "#ff9d5c", sheetAccent: "#9c3a06", danger: "#f0c4b4", onDanger: "#6b1d0b" });

  nature("aurora", "Aurora", "#050b1f", "#101a35", "#1b2849", "#33457a", "#eafff6", "#9fb8cf", "#4be3a4", "#04231a", { fx: "aurora", see: .5 });
  nature("ocean", "Deep Ocean", "#031a2e", "#07304c", "#0d4263", "#1a6a8f", "#e6f9ff", "#93bccd", "#2ed3c6", "#022a2c", { fx: "ripples", see: .62 });
  nature("forest", "Forest", "#14210f", "#22331a", "#324725", "#4f6b3a", "#f0f4e4", "#aebc98", "#a9c95c", "#17240c", { fx: "forest", see: .7, fxc: ["#8fce6a", "#6db04e", "#c3dc7c"] });
  nature("desert", "Desert Dusk", "#4a2338", "#6b3243", "#86434a", "#9c524c", "#fff0dc", "#dcb7a4", "#f2b56b", "#3d1a22");
  nature("sakura", "Sakura", "#ffe9f0", "#fff7fa", "#ffffff", "#f9cfdd", "#4a2a38", "#86586b", "#c2386f", "#ffffff", { fx: "petals", see: .62, fxc: ["#f78fb0", "#f06a94", "#ffb3c9"] });
  nature("rain", "Rainy Seattle", "#28343b", "#34434b", "#425660", "#566e7a", "#edf3f4", "#a9bcc3", "#7fc4a0", "#10241c", { fx: "rain", see: .5 });
  nature("galaxy", "Galaxy", "#05030f", "#140f2b", "#231a45", "#3f2f78", "#f1ecff", "#a99fcc", "#9d7bff", "#12072e", { fx: "stars", see: .55 });

  holiday("newyear", "New Year", "#08070a", "#19161a", "#2a2420", "#4d4128", "#fff6df", "#bfb08c", "#e8c15a", "#1d1503", { fx: "fireworks", see: .55 });
  holiday("lunar", "Lunar New Year", "#5a0a10", "#74121a", "#8e1b22", "#b3352f", "#fff1d0", "#ecc093", "#f4c550", "#4a0609", { fx: "lanterns", see: .6 });
  holiday("valentine", "Valentine's Day", "#ffe3e8", "#fff3f5", "#ffffff", "#f7bccb", "#4d1a2a", "#8a5060", "#c81e4e", "#ffffff", { fx: "hearts", see: .6 });
  holiday("patrick", "St. Patrick's Day", "#073d22", "#0c5230", "#13663d", "#247a4d", "#f3fbe9", "#abd0b4", "#edc34d", "#0a3018", { fx: "clovers", see: .6 });
  holiday("easter", "Easter", "#e6f3ff", "#ffffff", "#fff6d9", "#ffdcec", "#3c3556", "#6d658a", "#7b4fc4", "#ffffff", { fx: "eggs", see: .6 });
  holiday("july", "Fourth of July", "#0a1536", "#142249", "#1f3163", "#8c1f2f", "#ffffff", "#aebbe0", "#d3263a", "#ffffff", { outAccent: "#ff6b7a", sheetAccent: "#ff6b7a", fx: "sparklers", see: .55 });
  holiday("halloween", "Halloween", "#0c0612", "#1d1029", "#2f1a42", "#553077", "#ffeedd", "#b8a0c8", "#ff8a1f", "#210c00", { fx: "bats", see: .55 });
  holiday("thanksgiving", "Thanksgiving", "#33190d", "#4a2614", "#61351b", "#8c4f24", "#fff1dc", "#d3ae88", "#e6a52e", "#2c1503", { fx: "leaves", see: .6 });
  holiday("christmas", "Christmas", "#0b2a1c", "#123a28", "#1b4d36", "#8f2424", "#fff6e6", "#a9c8b4", "#c9352c", "#ffffff", { outAccent: "#ff7b70", sheetAccent: "#ff7b70", fx: "snow", see: .55 });

  // ---------- holidays only show in their month ----------
  const LUNAR = { 2026: 2, 2027: 2, 2028: 1, 2029: 2, 2030: 2, 2031: 1, 2032: 2, 2033: 1, 2034: 2, 2035: 2, 2036: 1, 2037: 2, 2038: 2, 2039: 1, 2040: 2 };
  const easterMonth = (y) => { // the usual church calendar formula
    const a = y % 19, b = Math.floor(y / 100), c = y % 100, h = (19 * a + b - (b >> 2) - Math.floor((b - Math.floor((b + 8) / 25) + 1) / 3) + 15) % 30;
    const l = (32 + 2 * (b % 4) + 2 * (c >> 2) - h - c % 4) % 7;
    return Math.floor((h + l - 7 * Math.floor((a + 11 * h + 22 * l) / 451) + 114) / 31);
  };
  const MONTH = { newyear: () => 1, lunar: (y) => LUNAR[y] || 2, valentine: () => 2, patrick: () => 3, easter: easterMonth, july: () => 7,
    halloween: () => 10, thanksgiving: () => 11, christmas: () => 12 };
  const available = (id, day = new Date()) => !MONTH[id] || MONTH[id](day.getFullYear()) === day.getMonth() + 1;

  // ---------- the theme people make ----------
  // Every color is used exactly as chosen, and changing one never changes another. There is one exception:
  // words that could not be read turn black or white, separately on every part of the page.
  const FRESH = { bg: "#101418", pad: "#1a2026", key: "#2a3138", text: "#f2f4f5", accent: "#4da3ff", fx: "", dim: 35, see: 50, round: true };
  let mine = { ...FRESH }, photo = get("photo");
  try { // take over only what makes sense, because saved settings can be old or damaged
    const old = JSON.parse(get("mine")) || {}, color = (c) => typeof c === "string" && /^#[0-9a-f]{6}$/i.test(c);
    for (const k of ["bg", "pad", "key", "text", "accent"]) if (color(old[k])) mine[k] = old[k];
    for (const k of ["dim", "see"]) if (Number.isFinite(old[k])) mine[k] = Math.max(0, Math.min(85, old[k]));
    if (typeof old.fx === "string") mine.fx = old.fx;
    if (typeof old.round === "boolean") mine.round = old.round;
    if (color(old.bg) && !color(old.pad)) mine.pad = mix(mine.bg, mine.text, .08); // saved before the touchpad had its own color
  } catch (e) {}
  if (!photo.startsWith("data:image/")) photo = "";
  const buildMine = () => {
    const light = bright(mine.bg) > .35, picture = photo || mine.fx;
    // White snow, rain and stars can't be seen on a light background, so they get a darker color there
    const soft = light ? "#8a8f98" : "#ffffff";
    const pale = !light ? [] : { snow: [soft, "#ff4b3e", "#ffc845", "#4fce6a", "#4aa8ff"], flakes: [soft], rain: [soft, soft], stars: [soft] }[mine.fx] || [];
    const plain = (on) => contrast("#ffffff", on) >= contrast("#111111", on) ? "#ffffff" : "#111111";
    const read = (want, on, least = 3.2) => contrast(want, on) >= least ? want : plain(on);
    const down = mix(mine.key, bright(mine.key) > .4 ? "#000000" : "#ffffff", .2);
    const out = read(mine.text, mine.bg), padText = read(mine.text, mine.pad), on = plain(mine.accent);
    // Parts in nearly the same color as what is behind them get a thin edge
    const lost = !!photo || contrast(mine.key, mine.bg) < 1.25 || contrast(mine.pad, mine.bg) < 1.12 || contrast(mine.accent, mine.bg) < 1.25;
    add("Yours", "mine", "Your theme", mine.bg, mine.pad, mine.key, down, mine.text, contrast(mix(padText, mine.pad, .2), mine.pad) >= 4 ? mix(padText, mine.pad, .2) : padText, mine.accent, on, {
      fx: mine.fx, fxc: pale, see: picture ? 1 - mine.see / 100 : 1, keySee: 1, keyText: read(mine.text, mine.key), downText: read(mine.text, down), padText,
      out, outAccent: [mine.bg, mix(mine.bg, out, .1)].every((c) => contrast(mine.accent, c) >= 3.2) ? mine.accent : out, solid: mine.pad, slider: contrast(mine.accent, mine.bg) >= 1.6 ? mine.accent : out, danger: "#b3261e", onDanger: "#ffffff", bad: read(light ? "#b3261e" : "#ff9999", mine.bg),
      dotRing: out, mark: read(mine.accent, mine.pad), segRing: `inset 0 0 0 2px ${padText}`,
      line: lost ? clear(out, photo ? .6 : .45) : "transparent", border: lost ? "1px" : "", tabOn: clear(out, .1), edge: clear(padText, .45),
      ring: contrast(mine.accent, mine.key) < 1.6 ? `inset 0 0 0 2.5px ${on}` : "", // a held key must look different from the others
      plate: picture ? clear(mine.pad, .97) : "",
      back: photo ? `linear-gradient(${clear(mine.bg, mine.dim / 100)},${clear(mine.bg, mine.dim / 100)}),url("${photo}")` : "",
      halo: !!photo, radius: mine.round ? "" : "3px", padRadius: mine.round ? "" : "4px" });
  };

  // ---------- using a theme ----------
  const rule = (t) => {
    const moving = t.halo || (t.fx && t.fx !== "glass");
    const see = t.see || 1, keySee = t.keySee || (t.see ? .88 : 1);
    const v = { bg: t.bg, back: t.back, pad: clear(t.pad, see), key: clear(t.key, keySee), down: t.down, text: t.text, muted: t.muted, accent: t.accent,
      "on-accent": t.on, line: t.line, field: clear(t.field, t.solid ? 1 : Math.max(see, .85)), "field-line": t.edge, sheet: t.sheet, danger: t.danger,
      "on-danger": t.onDanger, good: t.good, bad: t.bad, radius: t.radius, "pad-radius": t.padRadius, out: t.out, "out-accent": t.outAccent, "sheet-accent": t.sheetAccent,
      "key-text": t.keyText, "down-text": t.downText, "pad-text": t.padText, "tab-on": t.tabOn, "held-ring": t.ring, plate: t.plate, "dot-ring": t.dotRing, mark: t.mark, "seg-ring": t.segRing, solid: t.solid, slider: t.slider, border: t.border,
      // Moving pictures pass behind the small words, so those get a soft edge and the tabs a tinted bar
      halo: moving && `0 0 3px ${t.bg}, 0 0 5px ${t.bg}, 0 0 8px ${t.bg}`, bar: moving && clear(t.bg, t.halo ? .94 : .78), "icon-halo": moving && `drop-shadow(0 0 3px ${t.bg})` };
    return `html[data-theme=${t.id}] { ` + Object.entries(v).filter(([, x]) => x).map(([k, x]) => `--${k}: ${x};`).join(" ") + " }";
  };
  const sheet = document.createElement("style");
  // Before theme-details.css, so the details can change a color where a style needs it
  document.head.insertBefore(sheet, document.querySelector('link[rel="stylesheet"]'));
  const writeRules = () => { buildMine(); sheet.textContent = Object.values(LIST).map(rule).join("\n"); };
  writeRules();

  let now = "";
  const use = (id) => {
    if (!LIST[id] || !available(id)) id = LIST[get("theme_base")] ? get("theme_base") : "midnight"; // a holiday is over
    const t = LIST[id];
    now = id;
    document.documentElement.dataset.theme = id;
    const root = document.documentElement, light = bright(t.bg) > .35;
    root.style.colorScheme = light ? "light" : "dark";
    root.toggleAttribute("data-light", light);
    root.toggleAttribute("data-photo", id === "mine" && !!photo);
    // Safari only colors the bars around the page again when this tag is new
    const meta = document.createElement("meta");
    meta.name = "theme-color"; meta.content = t.bg;
    document.querySelector('meta[name="theme-color"]').replaceWith(meta);
    set("theme", id);
    if (!MONTH[id]) set("theme_base", id);
    const canvas = document.getElementById("fx");
    if (!canvas) return;
    if (window.Glass) Glass.stop();
    if (window.Effects) Effects.start(canvas, t.fx || "", t.fxc || []);
    if (t.fx === "glass" && window.Glass) Glass.start(canvas);
  };
  use(get("theme") || "midnight");

  // ---------- the menu ----------
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; };
  let box = null;

  const card = (t) => {
    const b = el("button", "look" + (t.id === now ? " chosen" : "")), art = el("span", "art"), pad = el("i", "p"), keys = el("i", "ks");
    b.dataset.id = t.id;
    b.setAttribute("aria-pressed", t.id === now);
    art.style.background = t.back || t.peek || t.bg;
    art.style.backgroundSize = "cover";
    const draw = el("canvas");
    if (t.fx) { art.append(draw); requestAnimationFrame(() => t.fx === "glass" ? Glass.still(draw) : Effects.still(draw, t.fx, t.fxc || [])); }
    pad.style.background = clear(t.pad, t.see || .92);
    [t.key, t.key, t.accent].forEach((c) => { const k = el("i"); k.style.background = c; if (t.line !== "transparent") k.style.outline = "1px solid " + t.line; keys.append(k); });
    if (t.fx !== "glass") art.append(pad, keys); // the glass preview draws its own
    b.append(art, el("span", "nm", t.name));
    b.onclick = () => {
      if (t.id === "mine") { use("mine"); editor(); return; }
      use(t.id);
      box.querySelectorAll(".look").forEach((x) => { x.classList.toggle("chosen", x.dataset.id === now); x.setAttribute("aria-pressed", x.dataset.id === now); });
    };
    return b;
  };
  const head = (title, left, onLeft) => {
    const h = el("div", "lhead"), done = el("button", "ldone", "Done");
    if (left) { const b = el("button", "ldone lleft", left); b.onclick = onLeft; h.append(b); }
    h.append(el("h2", "", title), done);
    done.onclick = () => box.close();
    return h;
  };
  const showChosen = () => { // in the middle of the list, also while the sheet is still sliding up
    const list = box.querySelector(".lbody"), c = box.querySelector(".look.chosen");
    if (list && c) list.scrollTop += c.getBoundingClientRect().top - list.getBoundingClientRect().top - (list.clientHeight - c.offsetHeight) / 2;
  };
  const menu = () => {
    buildMine();
    const body = el("div", "lbody"), all = Object.values(LIST);
    const part = (title, list) => { if (!list.length) return; const g = el("div", "lgrid"); g.append(...list.map(card)); body.append(el("h3", "", title), g); };
    part("This month", all.filter((t) => MONTH[t.id] && available(t.id)));
    ["Simple", "Stylized", "Nature"].forEach((g) => part(g, all.filter((t) => t.group === g)));
    part("Make your own", [LIST.mine]);
    box.replaceChildren(head("Themes"), body);
  };

  // Photos are made smaller first, because a phone picture is too big to keep in the browser
  const shrink = async (file) => {
    const img = new Image(), url = URL.createObjectURL(file);
    try {
      img.src = url;
      await img.decode();
      for (const [side, quality] of [[1600, .82], [1200, .75], [800, .7]]) {
        const s = Math.min(1, side / Math.max(img.naturalWidth, img.naturalHeight)), c = el("canvas");
        c.width = Math.round(img.naturalWidth * s); c.height = Math.round(img.naturalHeight * s);
        const g = c.getContext("2d");
        g.fillStyle = mine.bg; // see-through pictures would turn black
        g.fillRect(0, 0, c.width, c.height);
        g.drawImage(img, 0, 0, c.width, c.height);
        const data = c.toDataURL("image/jpeg", quality);
        if (set("photo", data)) return data;
      }
    } finally { URL.revokeObjectURL(url); }
    throw new Error("no room");
  };
  const EFFECTS = [["", "None"], ["stars", "Stars"], ["snow", "Snow and lights"], ["flakes", "Snow"], ["rain", "Rain"], ["petals", "Petals"], ["leaves", "Leaves"], ["hearts", "Hearts"],
    ["aurora", "Aurora"], ["ripples", "Ripples"], ["fireworks", "Fireworks"], ["lanterns", "Lanterns"], ["smoke", "Smoke"]];
  const editor = () => {
    const body = el("div", "lbody"), warn = el("p", "lwarn");
    const update = () => {
      set("mine", JSON.stringify(mine));
      through.hidden = !photo && !mine.fx; // there is nothing behind it to see
      writeRules();
      use("mine");
      const hard = [["buttons", mine.key], ["touchpad", mine.pad], ["background", mine.bg]].filter(([, c]) => contrast(mine.text, c) < 3.2).map(([n]) => n);
      const list = hard.length > 1 ? hard.slice(0, -1).join(", ") + " and " + hard.at(-1) : hard[0];
      warn.textContent = hard.length ? `Your text color can't be read on the ${list}, so the words there are black or white.` : "";
    };
    const row = (label, ...what) => { const r = el("div", "lrow"); r.append(el("span", "", label), ...what); body.append(r); what.forEach((w) => w.setAttribute("aria-label", label)); return r; };
    [["Background", "bg"], ["Touchpad", "pad"], ["Buttons", "key"], ["Text", "text"], ["Highlight", "accent"]].forEach(([label, key]) => {
      const i = el("input"); i.type = "color"; i.value = mine[key];
      const dye = el("span", "dye"); // our own round swatch, with the phone's color picker invisibly on top
      dye.style.background = mine[key];
      dye.append(i);
      i.oninput = () => { mine[key] = dye.style.background = i.value; update(); };
      row(label, dye);
      i.setAttribute("aria-label", label);
    });
    // The real file button lies invisibly on top of ours, so a tap always reaches it
    const file = el("input", "lfile"), pick = el("span", "lbtn"), words = el("span", "", photo ? "Change" : "Choose");
    file.type = "file"; file.accept = "image/*";
    pick.append(words, file);
    const drop = el("button", "lbtn", "Remove"); drop.hidden = !photo;
    const dim = el("input"); dim.type = "range"; dim.min = 0; dim.max = 85; dim.value = mine.dim;
    dim.oninput = () => { mine.dim = +dim.value; update(); };
    const see = el("input"); see.type = "range"; see.min = 0; see.max = 80; // a touchpad nobody can see is no use see.value = mine.see;
    see.oninput = () => { mine.see = +see.value; update(); };
    file.onchange = async () => {
      if (!file.files[0]) return;
      words.textContent = "Loading";
      try {
        photo = await shrink(file.files[0]);
        warn.textContent = "";
        if (file.isConnected) update();
        else { writeRules(); if (now === "mine") use("mine"); } // the person already went on to something else
      } catch (e) { warn.textContent = e.message === "no room" ? "This phone has no room left to keep a photo." : "That picture could not be used. Try another one."; }
      words.textContent = photo ? "Change" : "Choose";
      drop.hidden = fade.hidden = !photo;
      file.value = "";
    };
    row("Photo", drop, pick); file.setAttribute("aria-label", "Choose a photo");
    drop.onclick = (e) => { e.preventDefault(); photo = ""; set("photo", ""); drop.hidden = fade.hidden = true; words.textContent = "Choose"; update(); };
    const fade = row("Fade the photo", dim); fade.hidden = !photo;
    const through = row("See through the touchpad", see);
    const fx = el("select"); EFFECTS.forEach(([v, n]) => fx.append(new Option(n, v))); fx.value = mine.fx;
    fx.onchange = () => { mine.fx = fx.value; update(); };
    row("Movement", fx);
    const round = el("select"); round.append(new Option("Round", "1"), new Option("Square", "")); round.value = mine.round ? "1" : "";
    round.onchange = () => { mine.round = !!round.value; update(); };
    row("Corners", round);
    const reset = el("button", "lbtn lwide", "Start over");
    let sure = false;
    reset.onclick = () => {
      if (!sure) { sure = true; reset.textContent = "Tap again to clear your theme"; return; }
      mine = { ...FRESH }; photo = ""; set("photo", ""); update(); editor();
    };
    body.append(warn, reset);
    box.replaceChildren(head("Your theme", "Themes", menu), body);
    box.querySelectorAll("input[type=range]").forEach((i) => {
      const color = () => i.style.setProperty("--fill", (i.value - i.min) / (i.max - i.min) * 100 + "%");
      color();
      // A finger that scrolls the page can start on a slider. Put the slider back when that happens.
      let before = 0, x = 0, y = 0, scrolls = null;
      const back = () => { if (+i.value !== before) { i.value = before; i.oninput(); color(); } };
      i.addEventListener("touchstart", (e) => { before = i.dataset.was === undefined ? +i.value : +i.dataset.was; x = e.touches[0].clientX; y = e.touches[0].clientY; scrolls = null; }, { passive: true });
      i.addEventListener("touchmove", (e) => {
        const dx = Math.abs(e.touches[0].clientX - x), dy = Math.abs(e.touches[0].clientY - y);
        if (scrolls === null && dx + dy > 6) scrolls = dy > dx;
        if (scrolls) back();
      }, { passive: true });
      i.addEventListener("touchend", () => { if (scrolls) back(); i.dataset.was = i.value; });
      i.addEventListener("touchcancel", () => { back(); setTimeout(back, 0); });
      i.dataset.was = i.value; // the value before the finger landed, because landing already moves the knob
    });
    update();
  };

  document.addEventListener("DOMContentLoaded", () => {
    box = document.getElementById("looks");
    document.getElementById("look").onclick = () => { menu(); box.showModal(); showChosen(); };
    box.onclick = (e) => { if (e.target === box) box.close(); }; // a tap above the sheet closes it
    use(now);
    document.getElementById("mousearea").addEventListener("touchmove", (e) => { for (const t of e.changedTouches) if (window.Effects) Effects.touch(t.clientX, t.clientY); }, { passive: true });
    document.getElementById("mousearea").addEventListener("touchstart", (e) => { for (const t of e.changedTouches) if (window.Effects) Effects.touch(t.clientX, t.clientY); }, { passive: true });
    // Phones keep pages open for weeks, so look at the date again when the page comes back
    const newDay = () => {
      if (document.hidden) return;
      if (!available(now)) use(now);
      if (month !== new Date().getMonth()) { month = new Date().getMonth(); if (box.open && box.querySelector(".look")) menu(); }
    };
    let month = new Date().getMonth();
    document.addEventListener("visibilitychange", newDay);
    setInterval(newDay, 60000);
  });

  // For tests: use these settings as if a person had chosen them
  const test = (settings, picture) => { mine = { ...FRESH, ...settings }; photo = picture; writeRules(); use("mine"); };

  return { LIST, use, available, contrast, test, get now() { return now; } };
})();
