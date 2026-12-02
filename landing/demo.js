(() => {
  "use strict";

  const PEAKS = 160;
  const TAKES = {
    furious: { name: "pissed off", src: "assets/furious.m4a" },
    amused: { name: "amused", src: "assets/amused.m4a" }
  };

  const $ = (id) => document.getElementById(id);
  const player = $("player");
  const playBtn = $("play");
  const scope = player.querySelector(".scope");
  const wave = $("wave");
  const barsEl = $("bars");
  const band = $("band");
  const tag = $("tag");
  const head = $("head");
  const seek = $("seek");
  const tCur = $("t-cur");
  const tDur = $("t-dur");
  const status = $("status");
  const cueName = $("cue-name");
  const cueTime = $("cue-time");
  const cueDetail = $("cue-detail");
  const radios = Array.from(document.querySelectorAll('input[name="take"]'));
  const excerpt = $("sheesh-audio");

  let active = "furious";
  let state = "idle";
  let data = null;          // takes.json, once loaded
  let raf = 0;
  let dragging = false;
  let lastPlayed = -1;
  let lastLive = null;
  let bars = [];
  let count = 0;            // visible bars; each covers an equal slice of time

  // Fewer, wider bars on narrow waves. Bucket i always spans [i/count, (i+1)/count] of the take.
  function barCount() {
    const w = wave.clientWidth || 600;
    return Math.max(40, Math.min(PEAKS, Math.floor(w / 4)));
  }

  function buildBars() {
    const n = barCount();
    if (n === count) return false;
    count = n;
    barsEl.style.setProperty("--n", n);
    barsEl.textContent = "";
    const frag = document.createDocumentFragment();
    bars = [];
    for (let i = 0; i < n; i++) {
      const b = document.createElement("span");
      b.className = "bar";
      frag.appendChild(b);
      bars.push(b);
    }
    barsEl.appendChild(frag);
    return true;
  }
  buildBars();
  wave.classList.add("empty");

  // Audio, one element per take. Metadata only; nothing plays before a gesture.
  for (const key of Object.keys(TAKES)) {
    const t = TAKES[key];
    const a = new Audio();
    a.preload = "metadata";
    a.src = t.src;
    t.audio = a;
    t.failed = false;
    a.addEventListener("play", () => excerpt.pause());
    a.addEventListener("loadedmetadata", () => { if (key === active) { syncDuration(); render(); } });
    a.addEventListener("playing", () => { if (key === active) setState("playing"); });
    a.addEventListener("waiting", () => { if (key === active && !a.paused) setState("loading"); });
    a.addEventListener("pause", () => {
      if (key === active && state !== "ended" && state !== "error" && !a.ended) setState("paused");
    });
    a.addEventListener("ended", () => { if (key === active) setState("ended"); });
    a.addEventListener("timeupdate", () => { if (key === active && state !== "playing") render(); });
    a.addEventListener("error", () => {
      t.failed = true;
      if (key === active) setState("error");
    });
  }

  const take = () => TAKES[active];
  const audio = () => take().audio;
  const takeData = () => (data && data[active]) || null;

  function timeBase() {
    const d = takeData();
    if (d && d.duration > 0) return d.duration;
    const ad = audio().duration;
    return Number.isFinite(ad) && ad > 0 ? ad : 0;
  }

  function fmt(s) {
    if (!Number.isFinite(s) || s < 0) s = 0;
    const m = Math.floor(s / 60);
    const r = s - m * 60;
    return m + ":" + (r < 10 ? "0" : "") + r.toFixed(1);
  }

  function announce(msg) { status.textContent = msg; }

  function setState(next) {
    state = next;
    player.dataset.state = next;
    const name = "the " + take().name + " performance";
    const labels = {
      idle: "Play " + name,
      paused: "Resume " + name,
      playing: "Pause " + name,
      loading: "Loading " + name,
      ended: "Replay " + name,
      error: "Audio unavailable for " + name
    };
    playBtn.setAttribute("aria-label", labels[next]);
    playBtn.setAttribute("aria-disabled", next === "error" ? "true" : "false");
    seek.disabled = next === "error";

    if (next === "playing") { announce("Playing " + name + "."); loop(); }
    else { cancelAnimationFrame(raf); raf = 0; }
    if (next === "paused") announce("Paused.");
    if (next === "ended") announce("Finished. Press play to hear it again.");
    if (next === "error") announce("This recording could not be loaded. Try the other performance or reload the page.");
    render();
  }

  function loop() {
    cancelAnimationFrame(raf);
    const step = () => { render(); if (state === "playing") raf = requestAnimationFrame(step); };
    raf = requestAnimationFrame(step);
  }

  // Centre the tag over the band, clamped inside the scope. Long cues wrap instead of overflowing.
  function placeTag() {
    tag.style.transform = "";
    if (!band.classList.contains("ready")) return;
    const s = scope.getBoundingClientRect();
    const b = band.getBoundingClientRect();
    const tw = tag.offsetWidth;
    const x = Math.max(0, Math.min(s.width - tw, b.left - s.left + b.width / 2 - tw / 2));
    tag.style.transform = "translateX(" + x + "px)";
  }

  function paintPeaks() {
    const d = takeData();
    if (!d) {
      band.classList.remove("ready");
      bars.forEach((b) => b.classList.remove("c"));
      return;
    }
    wave.classList.remove("empty");
    for (let i = 0; i < count; i++) {
      const from = Math.floor((i * PEAKS) / count);
      const to = Math.max(from + 1, Math.floor(((i + 1) * PEAKS) / count));
      let v = 0;
      for (let j = from; j < to; j++) v = Math.max(v, Number(d.peaks[j]) || 0);
      v = Math.max(0, Math.min(1, v));
      bars[i].style.setProperty("--h", Math.max(0.04, v).toFixed(3));
      const t0 = (i / count) * d.duration;
      const t1 = ((i + 1) / count) * d.duration;
      bars[i].classList.toggle("c", t1 > d.start && t0 < d.end);
    }
    band.style.left = (d.start / d.duration) * 100 + "%";
    band.style.width = ((d.end - d.start) / d.duration) * 100 + "%";
    band.classList.add("ready");
  }

  function layoutTake() {
    const d = takeData();
    paintPeaks();
    tag.textContent = d ? d.cue : "";
    cueName.textContent = d ? d.cue : (data === null ? "Loading measurements…" : "Measurements unavailable");
    cueDetail.textContent = d ? d.detail : "";
    cueTime.textContent = d ? d.start.toFixed(2) + "–" + d.end.toFixed(2) + " s" : "";
    lastPlayed = -1;
    lastLive = null;
    syncDuration();
    requestAnimationFrame(placeTag);
  }

  function syncDuration() {
    const base = timeBase();
    seek.max = base > 0 ? base.toFixed(3) : "1";
    tDur.textContent = fmt(base);
  }

  function render() {
    const a = audio();
    const base = timeBase();
    const cur = Math.min(a.currentTime || 0, base || Infinity);
    const frac = base > 0 ? Math.max(0, Math.min(1, cur / base)) : 0;

    head.style.left = frac * 100 + "%";
    tCur.textContent = fmt(cur);
    if (!dragging) seek.value = String(cur);
    seek.style.setProperty("--pct", frac * 100 + "%");
    seek.setAttribute("aria-valuetext", cur.toFixed(1) + " of " + base.toFixed(1) + " seconds");

    const played = state === "idle" ? 0 : Math.round(frac * count);
    if (played !== lastPlayed) {
      for (let i = 0; i < count; i++) bars[i].classList.toggle("p", i < played);
      lastPlayed = played;
    }

    const d = takeData();
    const live = !!d && (state === "playing" || state === "loading") && cur >= d.start && cur <= d.end;
    if (live !== lastLive) {
      player.classList.toggle("live", live);
      lastLive = live;
    }
  }

  function play() {
    const t = take();
    const a = t.audio;
    if (t.failed || a.error) { t.failed = true; setState("error"); return; }
    if (state === "ended" || a.ended) a.currentTime = 0;
    setState("loading");
    const p = a.play();
    if (p && typeof p.catch === "function") {
      p.catch((err) => {
        if (take() !== t) return;
        if (err && err.name === "AbortError") return;
        if (err && err.name === "NotAllowedError") {
          setState(a.currentTime > 0 ? "paused" : "idle");
          announce("Playback was blocked by the browser. Press play again.");
          return;
        }
        t.failed = true;
        setState("error");
      });
    }
  }

  playBtn.addEventListener("click", () => {
    if (state === "error") return;
    if (state === "playing" || state === "loading") { audio().pause(); return; }
    play();
  });

  // Picking a performance plays it from the start, so the comparison is one click.
  radios.forEach((r) => r.addEventListener("change", () => {
    if (!r.checked || r.value === active || !TAKES[r.value]) return;
    const prev = audio();
    active = r.value;
    player.dataset.take = active;
    prev.pause();
    try { prev.currentTime = 0; } catch (_) { /* metadata not loaded */ }
    layoutTake();
    const t = take();
    if (t.failed || t.audio.error) { t.failed = true; setState("error"); return; }
    try { t.audio.currentTime = 0; } catch (_) { /* metadata not loaded */ }
    state = "idle";
    play();
  }));

  // Seeking: slider for keyboard and assistive tech, waveform for pointer.
  function seekTo(sec) {
    const a = audio();
    const base = timeBase();
    if (base <= 0 || state === "error") return;
    const s = Math.max(0, Math.min(base, sec));
    try { a.currentTime = s; } catch (_) { return; }
    if (state === "ended" || state === "idle") setState(s > 0 ? "paused" : "idle");
    render();
  }

  seek.addEventListener("input", () => { dragging = true; seekTo(Number(seek.value)); });
  seek.addEventListener("change", () => { dragging = false; seekTo(Number(seek.value)); });

  function waveSeek(e) {
    const r = wave.getBoundingClientRect();
    seekTo(((e.clientX - r.left) / r.width) * timeBase());
  }
  wave.addEventListener("pointerdown", (e) => {
    if (state === "error" || timeBase() <= 0) return;
    wave.setPointerCapture(e.pointerId);
    dragging = true;
    waveSeek(e);
  });
  wave.addEventListener("pointermove", (e) => { if (dragging && wave.hasPointerCapture(e.pointerId)) waveSeek(e); });
  const endDrag = (e) => { if (wave.hasPointerCapture(e.pointerId)) wave.releasePointerCapture(e.pointerId); dragging = false; };
  wave.addEventListener("pointerup", endDrag);
  wave.addEventListener("pointercancel", endDrag);

  // Rebuild bars when the wave changes width enough to change the bar count.
  let resizeQueued = false;
  const onResize = () => {
    if (resizeQueued) return;
    resizeQueued = true;
    requestAnimationFrame(() => {
      resizeQueued = false;
      if (buildBars()) { paintPeaks(); lastPlayed = -1; render(); }
      placeTag();
    });
  };
  if ("ResizeObserver" in window) new ResizeObserver(onResize).observe(scope);
  else window.addEventListener("resize", onResize);

  // Waveform and cue observations from the detector
  function valid(d) {
    return d && [d.start, d.end, d.duration].every((n) => typeof n === "number" && Number.isFinite(n)) &&
      d.duration > 0 && d.end > d.start && Array.isArray(d.peaks) && d.peaks.length >= PEAKS &&
      typeof d.cue === "string" && typeof d.detail === "string";
  }

  fetch("assets/takes.json", { cache: "no-cache" })
    .then((r) => { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
    .then((json) => {
      if (!valid(json.furious) || !valid(json.amused)) throw new Error("Malformed takes.json");
      data = json;
      layoutTake();
      render();
    })
    .catch(() => {
      data = false;
      layoutTake();
      announce("Waveform data could not be loaded. Audio can still be played.");
    });

  if (document.fonts && document.fonts.ready) document.fonts.ready.then(placeTag);

  excerpt.addEventListener("play", () => {
    for (const performance of Object.values(TAKES)) performance.audio.pause();
  });
  const word = $("sheesh-word");
  function highlightWord() {
    // The six-second excerpt starts at 17.62 s in the source.
    word.classList.toggle("sounding", !excerpt.paused && excerpt.currentTime >= 3.50 && excerpt.currentTime < 4.22);
  }
  for (const event of ["timeupdate", "play", "pause", "ended"]) excerpt.addEventListener(event, highlightWord);

  const actions = $("reply-actions");
  const choices = actions.querySelectorAll("button");
  const result = $("reply-result");
  actions.hidden = false;
  for (const button of choices) {
    button.addEventListener("click", () => {
      for (const choice of choices) choice.setAttribute("aria-pressed", String(choice === button));
      result.open = true;
      $("result-title").focus();
    });
  }

  // How it works dialog. Native <dialog> closes on Escape; the fallback mirrors it.
  const dlg = $("how");
  const opener = $("how-open");
  const closeDlg = () => {
    if (typeof dlg.close === "function") dlg.close();
    else { dlg.removeAttribute("open"); opener.focus(); }
  };
  opener.addEventListener("click", () => {
    if (typeof dlg.showModal === "function") dlg.showModal();
    else dlg.setAttribute("open", "");
  });
  dlg.addEventListener("click", (e) => { if (e.target === dlg) closeDlg(); });
  dlg.addEventListener("keydown", (e) => { if (e.key === "Escape" && dlg.open) { e.preventDefault(); closeDlg(); } });
  dlg.addEventListener("close", () => opener.focus());

  layoutTake();
  setState(TAKES[active].failed ? "error" : "idle");
  announce("");
})();
