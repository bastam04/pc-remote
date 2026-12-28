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
    /* Around the finger while it drags, because an iPhone can't vibrate for a web page */
    #scgrab { position: absolute; left: -44px; top: -44px; width: 88px; height: 88px; box-sizing: border-box; border: 3px solid #fff; border-radius: 50%; box-shadow: 0 0 0 2px rgba(0, 0, 0, .65), inset 0 0 0 2px rgba(0, 0, 0, .65); pointer-events: none; }
    #scgrab[hidden] { display: none; }
    #scmsg { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; text-align: center; padding: 8px; pointer-events: none; }
    #scmsg span { max-width: 320px; padding: 6px 12px; border-radius: 12px; background: var(--solid, var(--pad)); color: var(--pad-text, var(--text)); font-size: 14px; line-height: 1.4; }
    #scmsg span:empty { display: none; }
    #sctools { display: flex; gap: 6px; flex: none; }
    #sctools .k { height: 44px; min-width: 44px; font-size: 14px; }
    /* Nobody can see it, but it is not at 0, because an iPhone treats a fully transparent box in its own way */
    #sckb { position: absolute; left: 0; bottom: 0; width: 200px; height: 20px; opacity: .011; border: 0; padding: 0; font-size: 16px; line-height: 20px; overflow: hidden; resize: none; outline: none;
      background: none; color: transparent; caret-color: transparent; pointer-events: none; user-select: text; -webkit-user-select: text; }
    /* Like the volume in the Control Center of an iPhone: a frosted capsule that fills with white */
    #scvol { --at: 100%; position: relative; flex: none; height: 48px; overflow: hidden; border-radius: 24px; background: rgba(120, 120, 128, .4);
      -webkit-backdrop-filter: blur(20px) saturate(1.8); backdrop-filter: blur(20px) saturate(1.8); touch-action: none; cursor: pointer; transition: transform .35s cubic-bezier(.3, 1.5, .5, 1), opacity .3s; }
    #scvol.held { transition-duration: .12s; }
    #scvol i { position: absolute; left: 0; bottom: 0; width: var(--at); height: 100%; background: #fff; }
    #scvol svg { position: absolute; left: 13px; bottom: 11px; width: 26px; height: 26px; fill: none; stroke: #636366; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; transition: stroke .15s; }
    #scvol svg .cone { fill: #636366; transition: fill .15s; }
    #scvol.bare svg { stroke: #fff; filter: drop-shadow(0 0 1.5px rgba(0, 0, 0, .6)); }
    html[data-light] #scvol { background: rgba(120, 120, 128, .55); box-shadow: 0 0 0 1px rgba(0, 0, 0, .2); }
    html[data-photo] #scvol { background: rgba(30, 30, 32, .6); }
    html[data-photo]:not([data-light]) #scvol { box-shadow: 0 0 0 1px rgba(255, 255, 255, .35); }
    #scvol.bare svg .cone { fill: #fff; }
    #scvol svg :is(.w, .x) { opacity: 0; transition: opacity .15s; }
    #scvol[data-waves="1"] .w1, #scvol[data-waves="2"] :is(.w1, .w2), #scvol[data-waves="3"] .w, #scvol[data-waves="0"] .x { opacity: 1; }
    #scvol[hidden] { display: none; }
    #scmenu, #scfull, #scleave { display: none; }`;
  document.head.append(style);

  const panel = $("screen");
  const stage = document.createElement("div");
  stage.id = "scstage";
  stage.className = "stale";
  stage.innerHTML = '<canvas></canvas><div id="scgrab" hidden></div><div id="scmsg" aria-live="polite"><span></span></div>';
  const canvas = stage.querySelector("canvas"), context = canvas.getContext("2d"), message = stage.querySelector("span"), ring = stage.querySelector("#scgrab");
  const tools = document.createElement("div");
  tools.id = "sctools";
  const box = document.createElement("textarea");
  box.id = "sckb";
  box.setAttribute("aria-label", "Type on the PC");
  // An iPhone corrects words here too. Not on Android, where a word would only reach the PC once it is finished.
  // Capitals stay off, because after a tap the phone can't know if you are at the start of a sentence.
  const corrects = CSS.supports("-webkit-touch-callout", "none");
  box.setAttribute("autocorrect", corrects ? "on" : "off");
  box.spellcheck = corrects;
  ["autocomplete", "autocapitalize"].forEach((a) => box.setAttribute(a, "off"));
  box.setAttribute("writingsuggestions", "false"); // gray words that nobody could see here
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
          message.textContent = soundTimer ? soundSays : "";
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
    setTimeout(hear);
    if (!on) {
      setFull(false);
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
    hear();
    if (document.hidden) { drop(); show("Connecting"); }
    else { retryAt = 0; tick(); }
  });

  // ---------- sound ----------
  // Raw sound (16 bit stereo) over its own socket, played piece after piece. All times are in seconds.
  const RATE = 48000, LEAD = .1, TOO_LATE = .4, SLOW = .28; // wait this long before the first piece, and never run further behind
  let soundOn = false, ears = null, earsHeard = 0, earsRetry = 0, soundSays = "", soundTimer = null;
  let audio = null, gain = null, playAt = 0, slowSince = 0, queued = new Set(), soundButton = null;

  function quiet() {
    for (const piece of queued) { piece.onended = null; piece.stop(); }
    queued.clear();
    playAt = 0;
  }
  function play(data) {
    if (audio.state !== "running" || data.byteLength < 4) return;
    const pcm = new Int16Array(data), n = pcm.length >> 1, piece = audio.createBuffer(2, n, RATE);
    const left = piece.getChannelData(0), right = piece.getChannelData(1);
    for (let i = 0; i < n; i++) { left[i] = pcm[2 * i] / 32768; right[i] = pcm[2 * i + 1] / 32768; }
    const now = audio.currentTime;
    if (playAt > now + TOO_LATE) quiet(); // the Wi-Fi was stuck and everything came at once, so jump to the newest
    if (playAt < now + SLOW) slowSince = now; // a short freeze leaves a delay behind, and it would never go away by itself
    else if (now - slowSince > 2) quiet();
    if (playAt < now + .005) playAt = Math.ceil((now + LEAD) * RATE) / RATE;
    const source = audio.createBufferSource();
    source.buffer = piece;
    source.connect(gain);
    source.onended = () => queued.delete(source);
    queued.add(source);
    source.start(playAt);
    playAt = Math.round((playAt + n / RATE) * RATE) / RATE; // on a whole sample, or every seam would click
  }
  function closeEars() {
    if (ears) {
      ears.onmessage = ears.onclose = null;
      ears.close();
      ears = null;
    }
    quiet();
  }
  function openEars() {
    const s = ears = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/sound");
    const used = token;
    s.binaryType = "arraybuffer";
    earsHeard = Date.now();
    s.onopen = () => s.send(used);
    s.onmessage = (e) => {
      earsHeard = Date.now();
      let says = "";
      if (typeof e.data === "string") {
        const m = JSON.parse(e.data);
        if (m.type === "error") says = m.text;
      } else play(e.data);
      if (says !== soundSays) { soundSays = says; tellSound(); }
    };
    s.onclose = (e) => {
      ears = null;
      quiet();
      if (e.code === 4001) badToken = used;
      earsRetry = Date.now() + (e.code === 4029 ? 60000 : 1000);
    };
  }
  function tellSound() { // a problem with the sound is shown for a moment, on top of the picture
    clearTimeout(soundTimer);
    soundTimer = soundSays ? setTimeout(() => { soundTimer = null; if (live) message.textContent = ""; }, 5000) : null;
    if (live) message.textContent = soundSays;
  }
  function hear() { // called twice a second, and after every change
    const want = soundOn && tabOpen && !document.hidden && authed && token !== badToken && !off;
    if (!want) {
      if (ears) closeEars();
      if (audio && audio.state === "running") audio.suspend().catch(() => {});
      return;
    }
    if (audio.state !== "running") audio.resume().catch(() => {}); // a phone call or the lock screen paused it
    if (!ears) { if (Date.now() >= earsRetry) openEars(); }
    else if (Date.now() - earsHeard > 6000) { closeEars(); openEars(); }
  }
  setInterval(hear, 500);

  // The slider lies under the tools, and stands beside the picture when the phone is on its side
  const slider = document.createElement("div");
  slider.id = "scvol";
  slider.hidden = true;
  slider.tabIndex = 0;
  slider.innerHTML = '<i></i><svg viewBox="0 0 26 26" aria-hidden="true"><path class="cone" d="M3 10.500h3.200L11 6.500v13l-4.800-4H3z"/><path class="w w1" d="M14.200 10.600a3.600 3.600 0 0 1 0 4.800"/><path class="w w2" d="M17 8.200a7 7 0 0 1 0 9.600"/><path class="w w3" d="M19.800 5.800a10.500 10.500 0 0 1 0 14.400"/><path class="x" d="M15 10.500l5 5M20 10.500l-5 5"/></svg>';
  Object.entries({ role: "slider", "aria-label": "Volume", "aria-valuemin": 0, "aria-valuemax": 100 }).forEach(([k, v]) => slider.setAttribute(k, v));
  tools.after(slider);
  let volume = 1;
  function setVolume(v) {
    volume = Math.min(1, Math.max(0, v));
    slider.style.setProperty("--at", volume * 100 + "%");
    slider.setAttribute("aria-valuenow", Math.round(volume * 100));
    slider.dataset.waves = volume ? Math.min(3, 1 + Math.floor(volume * 3)) : 0;
    // While the white does not cover the speaker, the speaker is white itself
    slider.classList.toggle("bare", volume * Math.max(slider.offsetWidth, slider.offsetHeight) < 30);
    // Squared, because ears notice changes in a quiet sound much more. In a short slide, or every step would click
    if (gain) gain.gain.setTargetAtTime(volume * volume, audio.currentTime, .02);
  }
  new ResizeObserver(() => setVolume(volume)).observe(slider);
  const saved = load("volume");
  setVolume(saved !== "" && Number.isFinite(+saved) ? +saved : 1);
  // Like on the iPhone, the level moves with the finger from where it was, so a touch never makes it suddenly loud
  let sliding = null;
  const along = (e, r) => r.height > r.width ? -e.clientY / r.height : e.clientX / r.width;
  function slide(e) {
    const r = sliding.box, v = sliding.level + along(e, r) - sliding.from;
    setVolume(v);
    const past = v - volume, pull = Math.min(.06, Math.abs(past) * .12); // pulled past its end, it stretches a little
    const long = 1.03 + pull, thin = 1.03 - pull / 2, stands = r.height > r.width;
    slider.style.transformOrigin = stands ? (past < 0 ? "top" : "bottom") : (past < 0 ? "right" : "left");
    slider.style.transform = stands ? `scale(${thin}, ${long})` : `scale(${long}, ${thin})`;
    if (document.body.classList.contains("full")) showLeave();
  }
  slider.addEventListener("pointerdown", (e) => {
    if (sliding) return;
    e.preventDefault(); // the phone keyboard keeps its focus
    const box = { width: slider.offsetWidth, height: slider.offsetHeight };
    sliding = { id: e.pointerId, box, level: volume, from: along(e, box) };
    try { slider.setPointerCapture(e.pointerId); } catch (err) {}
    slider.classList.add("held");
    slide(e);
  });
  slider.addEventListener("pointermove", (e) => { if (sliding && e.pointerId === sliding.id) slide(e); });
  ["pointerup", "pointercancel", "lostpointercapture"].forEach((ev) => slider.addEventListener(ev, (e) => {
    if (!sliding || e.pointerId !== sliding.id) return;
    sliding = null;
    slider.classList.remove("held");
    slider.style.transform = "";
    save("volume", volume.toFixed(2));
  }));
  slider.addEventListener("keydown", (e) => {
    const step = { ArrowUp: .05, ArrowRight: .05, ArrowDown: -.05, ArrowLeft: -.05, Home: -1, End: 1 }[e.key];
    if (!step) return;
    e.preventDefault();
    setVolume(volume + step);
    save("volume", volume.toFixed(2));
  });

  function flipSound() { // a phone only starts sound from inside a tap
    if (!audio) {
      const Audio = window.AudioContext || window.webkitAudioContext;
      if (!Audio) { soundSays = "This browser can't play the sound."; tellSound(); return; }
      audio = new Audio({ sampleRate: RATE, latencyHint: "interactive" });
      gain = audio.createGain();
      gain.gain.value = volume * volume;
      gain.connect(audio.destination);
    }
    soundOn = !soundOn;
    soundButton.classList.toggle("on", soundOn);
    soundButton.setAttribute("aria-pressed", soundOn);
    slider.hidden = !soundOn;
    // The silent switch on an iPhone mutes this kind of sound, and music from other apps goes on
    if (navigator.audioSession) navigator.audioSession.type = "ambient";
    if (soundOn) audio.resume().catch(() => {});
    earsRetry = 0;
    soundSays = "";
    tellSound();
    hear();
  }

  // ---------- keep the phone awake ----------
  let awake = null, asking = false;
  async function stayAwake() { // you don't touch the phone while you watch something, and it would lock itself
    const want = tabOpen && live && !document.hidden;
    if (!want && awake) { awake.release().catch(() => {}); awake = null; }
    if (!want || awake || asking || !navigator.wakeLock) return;
    asking = true;
    try {
      awake = await navigator.wakeLock.request("screen");
      awake.addEventListener("release", () => { awake = null; });
    } catch (e) {} // low battery
    asking = false;
  }
  setInterval(stayAwake, 1000);

  // ---------- full screen, for a phone on its side ----------
  const leave = document.createElement("button");
  leave.id = "scleave";
  leave.setAttribute("aria-label", "Leave full screen");
  leave.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5"/></svg>';
  leave.onclick = () => setFull(false);
  panel.append(leave);
  let faintTimer = null;
  function showLeave() { // clear at first and after every touch, then faint, so it does not disturb the picture
    panel.classList.remove("faint");
    clearTimeout(faintTimer);
    faintTimer = setTimeout(() => sliding ? showLeave() : panel.classList.add("faint"), 3000);
  }
  function setFull(on) {
    document.body.classList.toggle("full", on);
    document.body.classList.remove("menu");
    if (on) { box.blur(); showLeave(); }
    // Android can hide the browser's own bars too. An iPhone can't, except from the Home Screen
    const root = document.documentElement;
    if (on && root.requestFullscreen && !onHomeScreen) root.requestFullscreen().catch(() => {});
    if (!on && document.fullscreenElement) document.exitFullscreen().catch(() => {});
  }
  document.addEventListener("fullscreenchange", () => { if (!document.fullscreenElement) setFull(false); });
  stage.addEventListener("touchstart", showLeave, { passive: true });

  // ---------- touch on the picture ----------
  // Like the touchpad, every event looks at all fingers again, by position, so a lost event does no harm.
  let fingers = new Map(), active = [], most = 0, travel = 0, startT = 0, last = null, start = null;
  let holdTimer = null, dragger = null, moveTo = null, moveFrame = 0, edgeFrame = 0;
  let lastTap = { when: 0 };
  let two = null, scrollPx = 0, scrollFrame = 0;
  let stale = false; // the fingers on the glass belong to a touch that was cut off, so they do nothing any more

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
    ring.hidden = true;
    if (moveTo) goNow(moveTo);
    send({ type: "mouse_up", button: "left" });
  }
  const circle = (f) => { ring.style.transform = `translate(${f.x}px, ${f.y}px)`; ring.hidden = false; };
  // While something is dragged in a zoomed picture, a finger near the edge moves the picture along
  function edge() {
    if (edgeFrame) return;
    let before = performance.now();
    const step = (now) => {
      const f = fingers.get(dragger !== null ? dragger : dragHeld && active.length === 1 ? active[0] : null);
      edgeFrame = 0;
      if (!f || !picture || !live || zoom <= 1.01) return;
      const dt = Math.min(50, now - before), r = place(), near = 40;
      before = now;
      // From -1 at one edge to 1 at the other, and 0 in between
      const push = (at, size) => Math.max(-1, Math.min(0, at / near - 1)) + Math.min(1, Math.max(0, 1 - (size - at) / near));
      const x = push(f.x, width), y = push(f.y, height);
      if (travel >= 10 && (x || y)) {
        cx += x * dt * .5 / r.w;
        cy += y * dt * .5 / r.h;
        draw();
        go(onPc(f, true));
      }
      edgeFrame = requestAnimationFrame(step);
    };
    edgeFrame = requestAnimationFrame(step);
  }
  function forget() {
    endDrag();
    fingers = new Map();
    active = [];
    two = moveTo = null;
    scrollPx = 0;
    stale = true;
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
    // Press and hold for a moment without moving to start a drag
    holdTimer = setTimeout(() => {
      const at = onPc(start);
      if (travel >= 10 || most !== 1 || dragHeld || !at || !live) return;
      dragger = id;
      goNow(at);
      send({ type: "mouse_down", button: "left" });
      circle(start);
      edge();
      if (navigator.vibrate) navigator.vibrate(20);
    }, 400);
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
    if (e.type === "touchstart") {
      stale = false;
      box.value = prev = ""; // a click moves the cursor, so start the typed text fresh
    }
    if (stale) return;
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
      if (!f) return;
      travel = Math.max(travel, Math.hypot(f.x - start.x, f.y - start.y));
      circle(f);
      if (travel < 4) return; // only a tremble, which must not move anything on the PC
      go(onPc(f, true));
      return;
    }
    const c = center(list), dx = c.x - last.x, dy = c.y - last.y;
    if (ids.length === 1 && (most === 1 || (zoom > 1.01 && two && two.mode === "view"))) { // also the finger that stays after a pinch
      // How far from the start, and not the whole way, because a resting finger always trembles a little
      travel = Math.max(travel, Math.hypot(c.x - start.x, c.y - start.y));
      last = c;
      if (travel < 10) return;
      if (zoom > 1.01 && !(dragHeld && most === 1)) {
        const r = place();
        cx -= dx / r.w;
        cy -= dy / r.h;
        draw();
      } else {
        const at = onPc(c, true);
        if (at) go(at);
        if (dragHeld) edge();
      }
    } else if (ids.length > 1 && two) {
      const moved = Math.hypot(c.x - two.c.x, c.y - two.c.y), apart = Math.abs(spread(list) - two.d);
      if (!two.mode) {
        if (moved < 12 && apart < 20) { last = c; return; } // still could be a two finger tap
        travel = 10;
        if (apart > moved) two.mode = "view"; // also in a zoomed picture, where one finger moves the picture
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
    // Start fresh now and then, but not inside a word, or the phone would correct the rest of it as a word of its own
    if (prev.endsWith("\n") || (prev.length > 500 && /\s$/.test(prev)) || prev.length > 3000) box.value = prev = "";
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
  soundButton = tool("Sound");
  soundButton.onclick = flipSound;
  soundButton.setAttribute("aria-pressed", "false");
  // Only for a phone on its side, where the picture uses the whole page (wide.css)
  const full = tool("Full screen");
  full.id = "scfull";
  full.onclick = () => setFull(true);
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
