// The Screen tab: the PC screen on the phone. Uses the helpers in index.html ($, send, sendEdit, click).
(() => {
  const style = document.createElement("style");
  style.textContent = `
    body[data-tab=screen] #mousearea { order: 1; }
    body[data-tab=screen] #tabs { order: 2; }
    #screen { min-width: 0; min-height: 0; }
    #scstage { position: relative; flex: 1 1 auto; min-height: 0; overflow: hidden; background: var(--solid, var(--pad)); border-radius: var(--radius); touch-action: none; }
    #scstage canvas { position: absolute; left: 0; top: 0; width: 100%; height: 100%; pointer-events: none; }
    #scstage.stale canvas { opacity: .3; }
    #scmsg { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; text-align: center; padding: 8px; pointer-events: none; }
    #scmsg span { max-width: 320px; padding: 6px 12px; border-radius: 12px; background: var(--solid, var(--pad)); color: var(--pad-text, var(--text)); font-size: 14px; line-height: 1.4; }
    #scmsg span:empty { display: none; }
    #sctools { display: flex; gap: 6px; flex: none; }
    #sctools .k { height: 44px; min-width: 44px; font-size: 14px; }
    #sckb { position: absolute; left: 0; bottom: 0; width: 1px; height: 1px; opacity: 0; border: 0; padding: 0; font-size: 16px; pointer-events: none; user-select: text; -webkit-user-select: text; }
    #scmenu { display: none; }`;
  document.head.append(style);

  const panel = $("screen");
  const stage = document.createElement("div");
  stage.id = "scstage";
  stage.className = "stale";
  stage.innerHTML = '<canvas></canvas><div id="scmsg" aria-live="polite"><span></span></div>';
  const canvas = stage.querySelector("canvas"), context = canvas.getContext("2d"), message = stage.querySelector("span");
  const tools = document.createElement("div");
  tools.id = "sctools";
  const box = document.createElement("textarea");
  box.id = "sckb";
  box.setAttribute("aria-label", "Type on the PC");
  ["autocomplete", "autocorrect", "autocapitalize"].forEach((a) => box.setAttribute(a, "off"));
  box.spellcheck = false;
  panel.append(stage, tools, box);

  let tabOpen = false, sock = null, live = false, off = false, heard = 0, retryAt = 0, badToken = null;
  let picture = null, monitor = 0, wanted = null, count = 1, decoding = Promise.resolve();
  let zoom = 1, cx = .5, cy = .5; // the point of the picture in the middle of the view, 0 to 1
  let tapped = { x: .5, y: .5 }, before = null; // the last click, and the zoom from before the phone keyboard opened
  let width = 0, height = 0;      // of the view, in CSS pixels

  // ---------- drawing ----------
  // Where the whole picture is inside the view. Keeps the edges from being dragged past the view's edges.
  function place() {
    const k = Math.min(width / picture.width, height / picture.height) * zoom;
    const w = picture.width * k, h = picture.height * k;
    const x = w <= width ? (width - w) / 2 : Math.min(0, Math.max(width - w, width / 2 - cx * w));
    const y = h <= height ? (height - h) / 2 : Math.min(0, Math.max(height - h, height / 2 - cy * h));
    cx = (width / 2 - x) / w;
    cy = (height / 2 - y) / h;
    return { x, y, w, h };
  }
  function draw() {
    const dpr = window.devicePixelRatio || 1;
    const w = Math.round(width * dpr), h = Math.round(height * dpr);
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    context.clearRect(0, 0, w, h);
    if (!picture || !width || !height) return;
    const r = place();
    context.imageSmoothingQuality = "high";
    context.drawImage(picture, r.x * dpr, r.y * dpr, r.w * dpr, r.h * dpr);
  }
  // The picture's natural shape, unless the box around it decides the height. With the tools beside it, the box does.
  function shape() {
    if (!panel.clientWidth) return;
    let tall = "";
    if (getComputedStyle(panel).flexDirection !== "row") {
      const ratio = picture ? picture.height / picture.width : 9 / 16;
      tall = Math.round(Math.min(panel.clientWidth * ratio, document.body.clientHeight * .48)) + "px";
    }
    if (stage.style.height !== tall) stage.style.height = tall;
  }
  function measure() {
    shape();
    if (width === stage.clientWidth && height === stage.clientHeight) return;
    width = stage.clientWidth;
    height = stage.clientHeight;
    fill();
    draw();
  }
  // The phone keyboard leaves a low strip when the phone lies on its side. Fill it with the part that was tapped last.
  function fill() {
    const fills = picture && before && height ? width * picture.height / picture.width / height : 1;
    if (before) ({ zoom, cx, cy } = before);
    if (fills > 1.3) { zoom = Math.min(5, Math.max(before.zoom, fills)); cx = tapped.x; cy = tapped.y; }
  }
  const watcher = new ResizeObserver(measure);
  [panel, stage, document.body].forEach((el) => watcher.observe(el));

  function show(words) { // a dimmed picture is never taken for a live one
    live = false;
    stage.classList.add("stale");
    message.textContent = words;
    forget();
  }
  function forgetPicture() {
    if (picture) picture.close();
    picture = null;
    draw();
  }

  // ---------- connection ----------
  function drop() {
    if (sock) {
      sock.onmessage = sock.onclose = null;
      sock.close();
      sock = null;
    }
    off = false;
  }
  function open() {
    const s = sock = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/screen");
    const used = token;
    s.binaryType = "arraybuffer";
    heard = Date.now();
    s.onopen = () => {
      s.send(used);
      if (wanted !== null) s.send(JSON.stringify({ type: "monitor", index: wanted }));
    };
    s.onmessage = (e) => {
      heard = Date.now();
      decoding = decoding.then(async () => { // one after another, so "off" can't be overtaken by an older picture
        if (typeof e.data === "string") { if (sock === s) onText(JSON.parse(e.data)); return; }
        const from = new Uint8Array(e.data, 0, 1)[0];
        let next = null;
        try { next = await createImageBitmap(new Blob([e.data.slice(1)], { type: "image/jpeg" })); } catch (err) {}
        if (sock !== s) { if (next) next.close(); return; }
        // Right after switching monitors, a picture of the old one can still be on its way
        if (next && wanted !== null && from !== wanted) next.close();
        else if (next) {
          const first = !picture;
          if (picture) picture.close();
          picture = next;
          if (first) fill();
          monitor = from;
          off = false;
          live = true;
          stage.classList.remove("stale");
          message.textContent = "";
          measure();
          draw();
        }
        s.send('{"type":"ack"}');
      });
    };
    s.onclose = (e) => {
      sock = null;
      if (e.code === 4001) badToken = used; // trying again would only get this phone locked out
      retryAt = Date.now() + (e.code === 4029 ? 60000 : 1000);
      show(e.code === 4029 ? "Too many tries, wait 5 minutes" : "Connecting");
    };
  }
  function onText(m) {
    if (m.type === "off") {
      if (!off) {
        off = true;
        show("Screen viewing is off. On your PC, open PC Remote and turn on Show my screen on my phone.");
        forgetPicture();
      }
    } else if (m.type === "error") show(m.text);
    else if (m.type === "monitors") {
      count = m.count;
      if (wanted === null || wanted >= count) wanted = m.current;
      refreshTools();
    } else if (m.type === "alive" && !live && picture && !off && (wanted === null || wanted === monitor)) {
      live = true; // nothing changed on the PC, so the last picture is still right
      stage.classList.remove("stale");
      message.textContent = "";
    }
  }
  function tick() {
    if (!tabOpen || document.hidden || !authed || token === badToken) {
      if (sock) drop();
      if (!token && picture) forgetPicture(); // removed on the PC, so nothing of the PC may stay on this phone
      if (tabOpen && live) show("Connecting");
      if (tabOpen && !picture && !off) message.textContent = "Connecting";
      return;
    }
    if (!sock) { if (Date.now() >= retryAt) open(); return; }
    if (Date.now() - heard > 4000 && live) show("Connecting");
    if (Date.now() - heard > 8000) { drop(); open(); }
  }
  setInterval(tick, 500);

  window.screenTab = (on) => {
    if (on === tabOpen) return;
    tabOpen = on;
    if (!on) {
      drop();
      show("");
      box.blur();
      return;
    }
    retryAt = 0;
    document.body.classList.remove("menu");
    show("Connecting");
    measure();
    tick();
  };
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) { drop(); show("Connecting"); }
    else { retryAt = 0; tick(); }
  });

  // ---------- touch on the picture ----------
  // Like the touchpad, every event looks at all fingers again, by position, so a lost event does no harm.
  let fingers = new Map(), active = [], most = 0, travel = 0, startT = 0, last = null, start = null;
  let holdTimer = null, dragger = null, moveTo = null, moveFrame = 0;
  let lastTap = { when: 0 };
  let two = null, scrollPx = 0, scrollFrame = 0;

  // A point of the view as a point of the PC monitor. null when it is beside the picture.
  function onPc(p, clamp) {
    if (!picture) return null;
    const r = place(), x = (p.x - r.x) / r.w, y = (p.y - r.y) / r.h;
    if (!clamp && (x < 0 || x > 1 || y < 0 || y > 1)) return null;
    return { x: Math.min(1, Math.max(0, x)), y: Math.min(1, Math.max(0, y)) };
  }
  const goNow = (at) => { moveTo = null; send({ type: "mouse_to", x: at.x, y: at.y, monitor }); };
  const go = (at) => { // while sliding, once per screen frame is enough
    moveTo = at;
    if (!moveFrame) moveFrame = requestAnimationFrame(() => { moveFrame = 0; if (moveTo) goNow(moveTo); });
  };
  function endDrag() {
    clearTimeout(holdTimer);
    if (dragger === null) return;
    dragger = null;
    if (moveTo) goNow(moveTo);
    send({ type: "mouse_up", button: "left" });
  }
  function forget() {
    endDrag();
    fingers = new Map();
    active = [];
    two = moveTo = null;
    scrollPx = 0;
  }
  const look = (e) => {
    const now = performance.now(), seen = new Map(), at = canvas.getBoundingClientRect();
    for (const t of e.touches) {
      if (!stage.contains(t.target)) continue;
      const old = fingers.get(t.identifier), x = t.clientX - at.left, y = t.clientY - at.top;
      const moved = !old || Math.abs(x - old.x) + Math.abs(y - old.y) > .5;
      seen.set(t.identifier, { x, y, at: moved ? now : old.at });
    }
    fingers = seen;
    // A finger that rests while another one moves may be one the phone never saw lift
    const newest = Math.max(...[...seen.values()].map((f) => f.at));
    return [...seen].filter(([id, f]) => id === dragger || newest - f.at < (seen.size > 2 ? 1500 : 4000));
  };
  const center = (list) => ({
    x: list.reduce((s, [, f]) => s + f.x, 0) / list.length,
    y: list.reduce((s, [, f]) => s + f.y, 0) / list.length,
  });
  const spread = (list) => Math.hypot(list[0][1].x - list[1][1].x, list[0][1].y - list[1][1].y);
  // Remember which point of the picture is between the two fingers, so it stays between them
  function grip(list) {
    const c = center(list), r = place();
    return { d: spread(list) || 1, c, zoom, u: (c.x - r.x) / r.w, v: (c.y - r.y) / r.h, mode: null };
  }
  function pinch(list) {
    const c = center(list);
    zoom = Math.min(5, Math.max(1, two.zoom * spread(list) / two.d));
    const r = place();
    cx = (width / 2 - (c.x - two.u * r.w)) / r.w;
    cy = (height / 2 - (c.y - two.v * r.h)) / r.h;
    draw();
  }
  function scroll(dy) {
    scrollPx += dy;
    if (!scrollFrame) scrollFrame = requestAnimationFrame(() => {
      scrollFrame = 0;
      const steps = Math.trunc(scrollPx / 24 * 120) / 120;
      if (!steps) return;
      scrollPx -= steps * 24;
      send({ type: "mouse_scroll", dy: steps });
    });
  }
  function begin(list) {
    endDrag();
    most = travel = scrollPx = 0;
    two = null;
    startT = Date.now();
    start = list[0][1];
    const id = list[0][0];
    // Press and hold for half a second without moving to start a drag
    holdTimer = setTimeout(() => {
      const at = onPc(start);
      if (travel >= 10 || most !== 1 || dragHeld || !at || !live) return;
      dragger = id;
      goNow(at);
      send({ type: "mouse_down", button: "left" });
      if (navigator.vibrate) navigator.vibrate(20);
    }, 500);
  }
  function finish() {
    clearTimeout(holdTimer);
    if (dragger !== null) { endDrag(); return; }
    if (moveTo) goNow(moveTo);
    if (travel >= 10 || Date.now() - startT >= 350 || most > 2) return;
    let at = onPc(start);
    if (!at) return;
    // The second tap of a double click lands on the same spot, because Windows wants both within a few pixels
    const now = Date.now();
    if (most === 1 && now - lastTap.when < 450 && Math.hypot(start.x - lastTap.x, start.y - lastTap.y) < 24) at = lastTap.at;
    lastTap = { x: start.x, y: start.y, when: most === 1 ? now : 0, at };
    tapped = at;
    goNow(at);
    if (most === 2) send({ type: "mouse_click", button: "right" });
    else click("left");
  }
  const onTouch = (e) => {
    e.preventDefault(); // also keeps the phone keyboard open
    if (!live) return;
    if (e.type === "touchstart") box.value = prev = ""; // a click moves the cursor, so start the typed text fresh
    const list = look(e), ids = list.map(([id]) => id);
    if (ids.length !== active.length || ids.some((id) => !active.includes(id))) {
      // Fingers came or went. Start from where they are now, so nothing jumps.
      const goesOn = ids.some((id) => active.includes(id));
      active = ids;
      if (dragger !== null && ids.length && !ids.includes(dragger)) endDrag();
      if (!ids.length) { finish(); return; }
      if (!goesOn) begin(list);
      most = Math.max(most, ids.length);
      last = center(list);
      if (ids.length > 1 && dragger === null) {
        clearTimeout(holdTimer);
        moveTo = null;
        two = grip(list);
        if (travel < 10) start = last; // a two finger tap clicks between the fingers
      }
      return;
    }
    if (!ids.length) return;
    if (dragger !== null) {
      const f = fingers.get(dragger);
      if (f) go(onPc(f, true));
      return;
    }
    const c = center(list), dx = c.x - last.x, dy = c.y - last.y;
    if (ids.length === 1 && (most === 1 || (zoom > 1.01 && two && two.mode === "view"))) { // also the finger that stays after a pinch
      travel += Math.abs(dx) + Math.abs(dy);
      last = c;
      if (travel < 10) return;
      if (zoom > 1.01) {
        const r = place();
        cx -= dx / r.w;
        cy -= dy / r.h;
        draw();
      } else {
        const at = onPc(c, true);
        if (at) go(at);
      }
    } else if (ids.length > 1 && two) {
      const moved = Math.hypot(c.x - two.c.x, c.y - two.c.y), apart = Math.abs(spread(list) - two.d);
      if (!two.mode) {
        if (moved < 12 && apart < 20) { last = c; return; } // still could be a two finger tap
        travel = 10;
        if (zoom > 1.01 || apart > moved) two.mode = "view";
        else {
          two.mode = "scroll";
          const at = onPc(two.c);
          if (at) goNow(at); // scroll the window under the fingers
        }
      }
      if (two.mode === "view") pinch(list);
      else scroll(dy);
      last = c;
    }
  };
  ["touchstart", "touchmove", "touchend"].forEach((ev) => stage.addEventListener(ev, onTouch, { passive: false }));
  stage.addEventListener("touchcancel", forget);

  // ---------- tools ----------
  let prev = "", composing = false;
  function apply() { // send only what changed, like the live text box on the Keyboard tab
    const a = Array.from(prev), b = Array.from(box.value);
    let p = 0;
    while (p < Math.min(a.length, b.length) && a[p] === b[p]) p++;
    const back = a.length - p, add = b.slice(p).join("");
    if (anyHeld()) { // Ctrl, Alt or Win is on, so this is a shortcut and not text
      if (!add && back) send({ type: "tap", key: "backspace" });
      Array.from(add).forEach((c) => send({ type: "tap", key: c.toLowerCase() }));
      box.value = prev = "";
      return;
    }
    if (back || add) sendEdit(back, add);
    prev = box.value;
    if (prev.endsWith("\n") || prev.length > 500) box.value = prev = "";
  }
  box.addEventListener("compositionstart", () => { composing = true; });
  box.addEventListener("compositionend", () => { composing = false; apply(); });
  box.addEventListener("input", () => { if (!composing) apply(); });
  box.addEventListener("keydown", (e) => {
    if (e.key === "Backspace" && !box.value) sendTyping({ type: "tap", key: "backspace" });
  });

  const tool = (label, action) => {
    const b = document.createElement("button");
    b.className = "k";
    b.textContent = label;
    b.addEventListener("pointerdown", (e) => { e.preventDefault(); if (action) action(); });
    tools.append(b);
    return b;
  };
  const keyboard = tool("Keyboard");
  keyboard.onclick = () => { // an iPhone only opens its keyboard from inside a tap
    if (document.activeElement === box) { box.blur(); return; }
    box.value = prev = "";
    box.focus({ preventScroll: true });
  };
  box.addEventListener("focus", () => { before = { zoom, cx, cy }; document.body.classList.add("typing"); keyboard.classList.add("on"); });
  box.addEventListener("blur", () => {
    document.body.classList.remove("typing");
    document.body.style.height = document.body.style.top = "";
    keyboard.classList.remove("on");
    if (before) ({ zoom, cx, cy } = before);
    before = null;
    draw();
  });
  tool("Fit", () => { zoom = 1; cx = cy = .5; draw(); });
  const other = tool("", () => {
    wanted = (monitor + 1) % count;
    zoom = 1; cx = cy = .5;
    if (sock && sock.readyState === 1) sock.send(JSON.stringify({ type: "monitor", index: wanted }));
    show("Switching");
  });
  // Only for a phone on its side, where the picture uses the whole page (wide.css)
  tool("Menu", () => document.body.classList.toggle("menu")).id = "scmenu";
  // The hidden text box keeps the focus, or Keyboard would open the phone keyboard again instead of closing it
  tools.addEventListener("mousedown", (e) => e.preventDefault());
  function refreshTools() {
    other.hidden = count < 2;
    other.textContent = "Monitor " + (wanted === null ? 1 : wanted + 1);
  }
  refreshTools();

  screenTab(document.body.dataset.tab === "screen");
})();
