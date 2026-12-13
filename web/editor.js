/* Aisha Studio — the Edit Studio, built like a VN timeline.
   Live preview, colour-coded cuts, music, captions, stickers and voice effects stay instant in the browser; Export
   encodes the same choices with ffmpeg. Gemini plans the cut when a key is connected, and a local plan otherwise. */
(() => {
  const KEY = "aisha_edit_v5";
  const LOOKS = [
    {k: "clean", label: "Clean"},
    {k: "hype", label: "Hype"},
    {k: "funny", label: "Funny"},
    {k: "cinematic", label: "Cinema"},
    {k: "neon", label: "Neon"},
    {k: "vhs", label: "VHS"},
    {k: "bw", label: "B&W"},
    {k: "warm", label: "Warm"},
  ];
  const VOICES = [
    {k: "normal", label: "Natural", note: "The sound as it was recorded."},
    {k: "chipmunk", label: "Chipmunk", note: "High and fast: chaos and tiny rages."},
    {k: "deep", label: "Deep", note: "Slow and heavy: trailer energy."},
    {k: "echo", label: "Echo", note: "A big room: a punchline landing."},
    {k: "robot", label: "Robot", note: "Metallic wobble: a bit you did not expect."},
    {k: "radio", label: "Radio", note: "Small speaker: sounds like a broadcast."},
  ];
  const SOURCES = [
    {src: "/brand/demo-ink.mp4", label: "Ink"},
    {src: "/brand/demo-iris.mp4", label: "Iris"},
    {src: "/brand/demo-gold.mp4", label: "Gold"},
    {src: "/brand/demo-hype.mp4", label: "Hype"},
  ];
  const MUSIC = [
    {k: "", label: "No music", note: "The clip's own sound only."},
    {k: "lofi", label: "Lo-fi", note: "Soft keys and slow tape."},
    {k: "hype", label: "Hype", note: "A pulse under the big moment."},
    {k: "soft", label: "Soft", note: "Warm and quiet under talking."},
  ];
  const QUALITIES = [
    {k: "1080", label: "1080p", note: "Full HD for the frame you pick"},
    {k: "720", label: "720p", note: "Smaller file, same frame shape"},
  ];
  const ASPECTS = [
    {k: "9:16", label: "9:16", note: "TikTok, Reels, Shorts"},
    {k: "4:5", label: "4:5", note: "Instagram feed"},
    {k: "1:1", label: "1:1", note: "Square"},
    {k: "16:9", label: "16:9", note: "Landscape"},
  ];
  const SPEEDS = [0.5, 0.75, 1, 1.25, 1.5, 2];
  const VN_AUDIT = [
    {tool: "trim", name: "Multi-track timeline & drafts", note: "Five tracks, saved on this device.", live: true},
    {tool: "trim", name: "Trim, split & speed", note: "0.5× to 2×, kept in the export.", live: true},
    {tool: "filter", name: "Filters & colour grade", note: "8 looks plus brightness, contrast, saturation and warmth.", live: true},
    {tool: "fx", name: "Fades & transitions", note: "Video and audio fade in and out.", live: true},
    {tool: "text", name: "Captions & stickers", note: "Title line and timed badges.", live: true},
    {tool: "fx", name: "Templates & presets", note: "Funny, Hype, Cinema and Clean starting points.", live: true},
    {tool: "text", name: "Auto captions from speech", note: "Speech-to-text captions in clip jobs; edit the line here.", live: true},
    {tool: "music", name: "Audio mixer", note: "Clip level, music level and fades.", live: true},
    {tool: "trim", name: "Frame shapes", note: "9:16, 4:5, 1:1 and 16:9.", live: true},
    {tool: "cutout", name: "Cutout & blurred background", note: "Whole picture in frame, softened behind.", live: true},
    {tool: "filter", name: "AI cut & colour zones", note: "Gemini reads the clip and marks the beats.", live: true},
    {tool: "quality", name: "HD export", note: "1080p or 720p H.264 with AAC.", live: true},
    {tool: "", name: "Undo & redo", note: "In the timeline header.", live: true},
    {tool: "", name: "Reverse & freeze frame", note: "Audited, next in the render queue.", live: false},
    {tool: "", name: "Keyframed text & PiP", note: "Audited, next in the render queue.", live: false},
    {tool: "", name: "Chroma key", note: "Audited, next in the render queue.", live: false},
    {tool: "", name: "4K / 60fps", note: "Audited; HD is the default today.", live: false},
  ];
  const PRESETS = [
    {k: "funny", label: "Funny", look: "funny", voice: "chipmunk", text: "WAIT FOR IT", sticker: "NO WAY"},
    {k: "hype", label: "Hype", look: "hype", voice: "echo", text: "LATE NIGHT", sticker: "CLUTCH"},
    {k: "cinema", label: "Cinema", look: "cinematic", voice: "deep", text: "THIS MOMENT", sticker: ""},
    {k: "clean", label: "Clean", look: "clean", voice: "normal", text: "", sticker: ""},
  ];
  const STICKERS = ["W", "NO WAY", "LATE NIGHT", "CLUTCH", "★"];
  const TOOLS = [
    {k: "filter", label: "Filter", icon: "filter"},
    {k: "trim", label: "Trim", icon: "trim"},
    {k: "fx", label: "FX", icon: "fx"},
    {k: "split", label: "Split", icon: "split", act: true},
    {k: "ai", label: "AI Edit", icon: "spark", act: true},
    {k: "cutout", label: "Cutout", icon: "crop"},
    {k: "music", label: "Music", icon: "music"},
    {k: "text", label: "Text", icon: "text"},
    {k: "quality", label: "Quality", icon: "quality"},
    {k: "vn", label: "VN Kit", icon: "layers"},
  ];

  const IX = {
    back: '<path d="M15 5 8 12l7 7"/>',
    play: '<path d="M8 5.5v13L18.5 12z" fill="currentColor" stroke="none"/>',
    pause: '<rect x="7" y="5" width="3.6" height="14" rx="1" fill="currentColor" stroke="none"/><rect x="13.4" y="5" width="3.6" height="14" rx="1" fill="currentColor" stroke="none"/>',
    skipB: '<path d="M18 6.5v11L9.5 12z" fill="currentColor" stroke="none"/><path d="M6 5.5v13"/>',
    skipF: '<path d="M6 6.5v11L14.5 12z" fill="currentColor" stroke="none"/><path d="M18 5.5v13"/>',
    sound: '<path d="M5 10v4h3l4 3V7L8 10z"/><path d="M16 9a4.5 4.5 0 0 1 0 6M18.6 6.6a8 8 0 0 1 0 10.8"/>',
    mute: '<path d="M5 10v4h3l4 3V7L8 10z"/><path d="M16 9.5l5 5M21 9.5l-5 5"/>',
    filter: '<path d="M4 6h16M7 12h10M10 18h4"/>',
    trim: '<path d="M3 7h18M3 17h18"/><path d="M7 7v10M17 7v10"/>',
    fx: '<path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1"/>',
    split: '<circle cx="6" cy="6" r="2.4"/><circle cx="6" cy="18" r="2.4"/><path d="M8.1 7.6 20 16M8.1 16.4 20 8"/>',
    spark: '<path d="M12 3c.9 4.6 3.4 7.1 8 8-4.6.9-7.1 3.4-8 8-.9-4.6-3.4-7.1-8-8 4.6-.9 7.1-3.4 8-8Z"/>',
    crop: '<path d="M7 3H5a2 2 0 0 0-2 2v2M17 3h2a2 2 0 0 1 2 2v2M7 21H5a2 2 0 0 1-2-2v-2M17 21h2a2 2 0 0 0 2-2v-2"/><rect x="8" y="8" width="8" height="8" rx="1"/>',
    music: '<path d="M9 18V6l10-2v12"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="16.5" cy="16" r="2.5"/>',
    text: '<path d="M4 6V4h16v2M12 4v16M9 20h6"/>',
    quality: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 15V9l3 3 3-3v6M17 9v6"/>',
    layers: '<path d="M12 3l9 5-9 5-9-5 9-5Z"/><path d="M3 13l9 5 9-5"/>',
    undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>',
    redo: '<path d="m15 14 5-5-5-5"/><path d="M20 9H10a6 6 0 0 0 0 12h3"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
  };
  const ix = (n, cls = "") => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"${cls ? ` class="${cls}"` : ""}>${IX[n] || ""}</svg>`;

  const lookOf = k => LOOKS.find(x => x.k === k) || LOOKS[0];
  const voiceOf = k => VOICES.find(x => x.k === k) || VOICES[0];
  const musicOf = k => MUSIC.find(x => x.k === k) || MUSIC[0];
  const clamp = (n, a, b) => Math.max(a, Math.min(b, n));
  const base = src => String(src || "").split("/").pop() || "clip";
  const fmtT = s => {
    s = Math.max(0, s || 0);
    const m = Math.floor(s / 60), r = s - m * 60;
    return m + ":" + (r < 10 ? "0" : "") + r.toFixed(1);
  };

  function cssLook(k, s) {
    s = s || 1;
    const f = n => Math.max(0, n).toFixed(2);
    const map = {
      clean: () => `contrast(${f(1 + 0.05 * s)}) saturate(${f(1 + 0.06 * s)})`,
      hype: () => `contrast(${f(1 + 0.16 * s)}) saturate(${f(1 + 0.35 * s)}) brightness(1.02)`,
      funny: () => `contrast(${f(1 + 0.12 * s)}) saturate(${f(1 + 0.65 * s)}) hue-rotate(${f(6 * s)}deg)`,
      cinematic: () => `contrast(${f(1 + 0.14 * s)}) saturate(${f(1 - 0.12 * s)}) hue-rotate(-8deg)`,
      neon: () => `contrast(${f(1 + 0.12 * s)}) saturate(${f(1 + 0.55 * s)}) hue-rotate(${f(18 * s)}deg)`,
      vhs: () => `contrast(${f(1 - 0.06 * s)}) saturate(${f(1 - 0.2 * s)}) sepia(${f(0.14 * s)})`,
      bw: () => `grayscale(1) contrast(${f(1 + 0.22 * s)})`,
      warm: () => `sepia(${f(0.18 * s)}) saturate(${f(1 + 0.14 * s)}) contrast(${f(1 + 0.06 * s)})`,
    };
    return (map[k] || map.clean)();
  }

  function cssGrade() {
    const b = 1 + (Number(st.brightness) || 0);
    const c = Number(st.contrast) || 1;
    const sat = isFinite(Number(st.saturation)) ? Number(st.saturation) : 1;
    const w = Number(st.warmth) || 0;
    let f = `brightness(${b.toFixed(2)}) contrast(${c.toFixed(2)}) saturate(${sat.toFixed(2)})`;
    if (Math.abs(w) > 0.001) f += ` sepia(${(Math.abs(w) * 0.22).toFixed(2)}) hue-rotate(${w > 0 ? -10 : 10}deg)`;
    return f;
  }
  function fullLook(k, strength) { return `${cssLook(k, strength)} ${cssGrade()}`; }

  function blank() {
    return {title: "Late night clutch", source: SOURCES[0].src, look: "clean", voice: "normal", strength: 1,
            text: "WAIT FOR IT", duration: 0, trimStart: 0, trimEnd: 0, zones: [], stickers: [], sel: -1,
            muted: true, music: "", quality: "1080", fit: "fill", tool: "filter", job: "", clip: "",
            speed: 1, aspect: "9:16", brightness: 0, contrast: 1, saturation: 1, warmth: 0,
            volume: 1, musicVol: 0.22, fadeIn: 0, fadeOut: 0};
  }
  function load() {
    try {
      const raw = JSON.parse(localStorage.getItem(KEY) || "null");
      if (raw && raw.source) {
        const out = Object.assign(blank(), raw);
        out.zones = Array.isArray(raw.zones) ? raw.zones.filter(z => z && isFinite(z.from) && isFinite(z.to) && z.to > z.from) : [];
        out.stickers = Array.isArray(raw.stickers) ? raw.stickers.filter(s => s && s.text && isFinite(s.from) && isFinite(s.to) && s.to > s.from).slice(0, 6) : [];
        out.trimStart = Math.max(0, Number(raw.trimStart) || 0);
        out.trimEnd = Math.max(0, Number(raw.trimEnd) || 0);
        out.music = ["lofi", "hype", "soft"].includes(raw.music) ? raw.music : "";
        out.quality = raw.quality === "720" ? "720" : "1080";
        out.fit = raw.fit === "blur" ? "blur" : "fill";
        out.tool = ["filter", "trim", "fx", "music", "text", "quality", "cutout", "vn"].includes(raw.tool) ? raw.tool : "filter";
        const num = (v, d) => isFinite(Number(v)) ? Number(v) : d;
        out.speed = SPEEDS.includes(num(raw.speed, 1)) ? num(raw.speed, 1) : 1;
        out.aspect = ASPECTS.some(a => a.k === raw.aspect) ? raw.aspect : "9:16";
        out.brightness = clamp(num(raw.brightness, 0), -0.4, 0.4);
        out.contrast = clamp(num(raw.contrast, 1), 0.6, 1.7);
        out.saturation = clamp(num(raw.saturation, 1), 0, 2);
        out.warmth = clamp(num(raw.warmth, 0), -1, 1);
        out.volume = clamp(num(raw.volume, 1), 0, 1);
        out.musicVol = clamp(num(raw.musicVol, 0.22), 0, 1);
        out.fadeIn = clamp(num(raw.fadeIn, 0), 0, 3);
        out.fadeOut = clamp(num(raw.fadeOut, 0), 0, 3);
        out.zones = out.zones.map(z => ({from: Number(z.from), to: Number(z.to), look: LOOKS.some(l => l.k === z.look) ? z.look : "clean", why: z.why || ""}));
        out.stickers = out.stickers.map(s => ({text: String(s.text).slice(0, 24), from: Number(s.from), to: Number(s.to)}));
        out.duration = 0; out.sel = -1; out.muted = true;
        return out;
      }
    } catch (e) {}
    return blank();
  }
  function save() { try { localStorage.setItem(KEY, JSON.stringify(st)); } catch (e) {} }

  const st = load();
  const el = {raf: 0, ac: null, ms: null, music: null, chain: [], drag: false, thumbs: [], thumbsFor: ""};
  const HIST = {past: [], future: [], at: 0};
  const histSnap = () => JSON.stringify(Object.assign({}, st, {duration: 0, sel: -1}));
  function histButtons() {
    if (!el.root) return;
    const u = el.root.querySelector("#edUndo"), r = el.root.querySelector("#edRedo");
    if (u) u.disabled = !HIST.past.length;
    if (r) r.disabled = !HIST.future.length;
  }
  function mark(force) {
    const now = Date.now();
    if (!force && now - HIST.at < 350) return;
    HIST.at = now;
    const snap = histSnap();
    if (HIST.past[HIST.past.length - 1] === snap) return;
    HIST.past.push(snap);
    if (HIST.past.length > 60) HIST.past.shift();
    HIST.future.length = 0;
    histButtons();
  }
  function applySnap(raw) {
    const next = JSON.parse(raw);
    const oldSrc = st.source;
    Object.assign(st, next);
    st.duration = el.vid?.duration || 0;
    st.sel = -1;
    if (el.vid && st.source !== oldSrc) {
      el.vid.src = st.source; el.bg.src = st.source;
      el.thumbs = []; el.thumbsFor = "";
      try { el.vid.load(); el.bg.load(); el.vid.play().catch(() => {}); } catch (e) {}
    }
    save(); sync(); renderPanel(); applyRate();
    if (st.music) syncMusic(true); else if (el.audio) el.audio.pause();
  }
  function undo() {
    if (!HIST.past.length) return;
    HIST.future.push(histSnap());
    applySnap(HIST.past.pop());
    histButtons();
  }
  function redo() {
    if (!HIST.future.length) return;
    HIST.past.push(histSnap());
    applySnap(HIST.future.pop());
    histButtons();
  }
  function sizeStage() {
    if (!el.stage || !el.stage.parentElement) return;
    const wrap = el.stage.parentElement;
    const parts = String(st.aspect || "9:16").split(":");
    const aw = Number(parts[0]) || 9, ah = Number(parts[1]) || 16;
    const maxH = Math.min(innerHeight * 0.5, innerWidth <= 760 ? 440 : 480);
    const availW = Math.max(140, wrap.clientWidth - 6);
    const w = Math.max(120, Math.min(availW, maxH * aw / ah));
    el.stage.style.width = w.toFixed(1) + "px";
    el.stage.style.height = (w * ah / aw).toFixed(1) + "px";
  }
  function applyRate() {
    if (!el.vid) return;
    const v = st.voice === "chipmunk" ? 1.28 : st.voice === "deep" ? 0.82 : 1;
    try {
      el.vid.playbackRate = clamp(v * (Number(st.speed) || 1), 0.25, 4);
      el.vid.preservesPitch = !(st.voice === "chipmunk" || st.voice === "deep");
    } catch (e) {}
  }

  /* ------------------------------------------------------------------ markup */
  function shell() {
    return `<div class="vne">
      <header class="vne-bar">
        <button class="vne-back" data-ed="back" aria-label="Back to All videos">${ix("back")}</button>
        <div class="vne-id">
          <input class="vne-name" id="edName" maxlength="80" value="${esc(st.title)}" aria-label="Clip name">
          <div class="vne-meta"><span class="vne-save"><i></i>Draft saved</span><span>·</span><span id="edRatio">9:16 · 1080p</span></div>
        </div>
        <div class="vne-baracts">
          <button class="vne-gem" data-ed="gemini" aria-label="Gemini edit"><img src="/brand/gemini-mark.svg" alt="">Gemini</button>
          <button class="vne-export" data-ed="export">${ic("down")}Export</button>
        </div>
      </header>
      <div class="vne-main">
        <section class="vne-preview" aria-label="Preview">
          <div class="vne-stagewrap">
            <div class="vne-stage" id="edStage">
              <video class="vne-bgvid" id="edVidBg" src="${esc(st.source)}" autoplay muted loop playsinline preload="auto"></video>
              <video id="edVid" src="${esc(st.source)}" autoplay muted loop playsinline preload="auto"></video>
              <div class="vne-vignette"></div>
              <div class="vne-fadeov" id="edFade"></div>
              <span class="vne-live"><i></i>Live preview</span>
              <span class="vne-ratio" id="edStageRatio">9:16</span>
              <div class="vne-caption" id="edOv">${esc(st.text)}</div>
              <div class="vne-stickers" id="edStickers"></div>
              <button class="vne-playbig" id="edBigPlay" aria-label="Play">${ix("play")}</button>
              <div class="vne-making" id="edMaking" hidden><span class="spin"></span><b>Making your clip…</b><small>ffmpeg is rendering the timeline.</small></div>
            </div>
          </div>
          <div class="vne-transport">
            <button class="vne-tbtn" data-ed="skipb" aria-label="Back 2 seconds">${ix("skipB")}</button>
            <button class="vne-tplay" id="edPlay" aria-label="Play or pause">${ix("pause")}</button>
            <button class="vne-tbtn" data-ed="skipf" aria-label="Forward 2 seconds">${ix("skipF")}</button>
            <span class="vne-time" id="edTime">0:00.0 / 0:00.0</span>
            <span class="vne-tspacer"></span>
            <button class="vne-tbtn vne-snd" id="edSnd" aria-label="Preview the voice and music">${ix("mute")}<span>Sound</span></button>
            <button class="vne-tbtn" data-ed="fit" id="edFitBtn" aria-label="Toggle cutout background">${ix("crop")}<span>Fill</span></button>
          </div>
        </section>
        <aside class="vne-panel" id="edPanel" aria-live="polite"></aside>
      </div>
      <section class="vne-timeline" aria-label="Timeline">
        <div class="vne-tlhead">
          <span class="vne-tltitle">${ix("layers")}Timeline</span>
          <span class="vne-tlhint" id="edHint"></span>
          <span class="vne-tlhist"><button class="vne-hist" data-ed="undo" id="edUndo" title="Undo (Ctrl+Z)" aria-label="Undo">${ix("undo")}</button>
            <button class="vne-hist" data-ed="redo" id="edRedo" title="Redo (Ctrl+Shift+Z)" aria-label="Redo">${ix("redo")}</button></span>
          <button class="vne-tlact" data-ed="auto">${ix("spark")}Auto cut</button>
        </div>
        <div class="vne-tl" id="edTL">
          <div class="vne-ruler" id="edRuler"></div>
          <div class="vne-track" data-track="music"><span class="vne-trk">${ix("music")}Music</span><div class="vne-lane" id="edTrkMusic"></div></div>
          <div class="vne-track" data-track="caption"><span class="vne-trk">${ix("text")}Captions</span><div class="vne-lane" id="edTrkText"></div></div>
          <div class="vne-track" data-track="sticker"><span class="vne-trk">${ix("plus")}Stickers</span><div class="vne-lane" id="edTrkSticker"></div></div>
          <div class="vne-track" data-track="video"><span class="vne-trk">${ic("film")}Video</span><div class="vne-lane" id="edTrkVideo"></div></div>
          <div class="vne-track" data-track="looks"><span class="vne-trk">${ix("fx")}Looks</span><div class="vne-lane" id="edTrkFx"></div></div>
          <div class="vne-ph" id="edPH"><i></i></div>
        </div>
        <div class="vne-tools" id="edTools">${TOOLS.map(t => `<button class="vne-tool" data-tool="${t.k}">${ix(t.icon)}<span>${t.label}</span></button>`).join("")}</div>
      </section>
    </div>`;
  }

  /* ------------------------------------------------------------------ timeline drawing */
  const durOf = () => st.duration || el.vid?.duration || 4.5;
  const pctOf = t => clamp((t / durOf()) * 100, 0, 100);

  function waveBars(seed, n) {
    let h = 2166136261;
    for (let i = 0; i < seed.length; i++) { h ^= seed.charCodeAt(i); h = Math.imul(h, 16777619); }
    const out = [];
    for (let i = 0; i < n; i++) {
      h ^= h << 13; h ^= h >>> 17; h ^= h << 5;
      const a = 0.18 + ((h >>> 0) % 1000) / 1000 * 0.82;
      out.push(a);
    }
    return out;
  }

  function drawTL() {
    if (!el.root) return;
    const d = durOf();
    const a = clamp(st.trimStart, 0, d), b = clamp(st.trimEnd || d, a + 0.2, d);
    const pa = pctOf(a), pb = pctOf(b);
    el.ruler.innerHTML = Array.from({length: 5}, (_, i) => {
      const t = (d * i) / 4;
      return `<span style="left:${i * 25}%">${fmtT(t)}</span>`;
    }).join("");

    /* music bed */
    const mu = musicOf(st.music);
    el.trkMusic.innerHTML = st.music
      ? `<button class="vne-block music" data-tool="music" style="left:${pa}%;width:${Math.max(4, pb - pa)}%" title="${esc(mu.label)}">
           <span class="vne-wave">${waveBars(st.source + st.music, 58).map(v => `<i style="height:${Math.round(v * 100)}%"></i>`).join("")}</span>
           <b>${esc(mu.label)}</b></button>`
      : `<button class="vne-block ghost" data-tool="music" style="left:${pa}%;width:${Math.max(6, pb - pa)}%">${ix("plus")}Add a music bed</button>`;

    /* captions */
    el.text.innerHTML = `<button class="vne-block text" data-tool="text" style="left:${pa}%;width:${Math.max(4, pb - pa)}%" title="${esc(st.text || "No caption")}">
      ${st.text ? esc(st.text) : "Add a caption"}</button>`;

    /* stickers */
    el.sticker.innerHTML = st.stickers.length ? st.stickers.map((s, i) => {
      const l = pctOf(s.from), r = pctOf(s.to);
      return `<button class="vne-block sticker" data-tool="text" title="${esc(s.text)}">${esc(s.text)}</button>`
        .replace("class=\"vne-block sticker\"", `class="vne-block sticker ${i === st.sel && st.tool === "text" ? "sel" : ""}" style="left:${l}%;width:${Math.max(3, r - l)}%"`);
    }).join("") : `<button class="vne-block ghost" data-tool="text" style="left:${pa}%;width:${Math.max(6, pb - pa)}%">${ix("plus")}Add a sticker</button>`;

    /* video thumbnails, trim dimming and handles */
    const n = 9;
    const tiles = Array.from({length: n}, (_, i) => {
      const u = el.thumbs[i];
      return u ? `<i style="background-image:url('${u}')"></i>` : `<i class="ph"></i>`;
    }).join("");
    el.video.innerHTML = `<div class="vne-thumbs">${tiles}</div>
      <span class="vne-dim" style="left:0;width:${pa}%"></span>
      <span class="vne-dim" style="left:${pb}%;right:0"></span>
      <span class="vne-trim" style="left:${pa}%;width:${Math.max(0.5, pb - pa)}%"></span>
      <span class="vne-handle l" data-handle="start" style="left:${pa}%" title="Drag to set the start"></span>
      <span class="vne-handle r" data-handle="end" style="left:${pb}%" title="Drag to set the end"></span>`;

    /* colour-coded cuts */
    const zs = st.zones.length ? st.zones : [{from: a, to: b, look: st.look, why: "the whole clip"}];
    el.fx.innerHTML = zs.map((z, i) => {
      const l = pctOf(z.from), r = pctOf(z.to);
      return `<button class="vne-block ${i === st.sel ? "sel" : ""}" data-zone="${i}" data-look="${esc(z.look)}"
        style="left:${l}%;width:${Math.max(2, r - l)}%" title="${esc(lookOf(z.look).label)}${z.why ? " — " + esc(z.why) : ""}">${esc(lookOf(z.look).label)}</button>`;
    }).join("");

    el.hint.textContent = st.sel >= 0 && st.zones[st.sel]
      ? `Editing the ${lookOf(st.zones[st.sel].look).label} section`
      : "Tap a coloured cut to restyle just that part";
    rootTools();
  }

  function rootTools() {
    el.root.querySelectorAll(".vne-tool").forEach(b => b.classList.toggle("on", b.dataset.tool === st.tool));
  }

  /* ------------------------------------------------------------------ side panel */
  function renderPanel() {
    if (!el.panel) return;
    const d = durOf();
    const a = clamp(st.trimStart, 0, d), b = clamp(st.trimEnd || d, a + 0.2, d);
    const tool = st.tool;
    let body = "";
    if (tool === "filter") {
      body = `<div class="vne-phead"><h3>Looks &amp; colour</h3><p>The same filter is drawn on the exported MP4.</p></div>
        <div class="vne-lookgrid">${LOOKS.map(l => `<button class="vne-look ${l.k === (st.sel >= 0 && st.zones[st.sel] ? st.zones[st.sel].look : st.look) ? "on" : ""}" data-look="${l.k}">
          <span class="vne-swatch" data-look="${l.k}"></span><span>${l.label}</span></button>`).join("")}</div>
        <label class="vne-slide"><span>Strength <b id="edSv">${Number(st.strength).toFixed(1)}</b></span>
          <input class="vne-range" id="edStrength" type="range" min="0.2" max="1.8" step="0.1" value="${st.strength}"></label>
        <div class="vne-sect"><h4>Colour grade</h4>
          <label class="vne-slide"><span>Brightness <b id="edBrightV">${Number(st.brightness).toFixed(2)}</b></span>
            <input class="vne-range" id="edBright" type="range" min="-0.4" max="0.4" step="0.05" value="${st.brightness}"></label>
          <label class="vne-slide"><span>Contrast <b id="edContrastV">${Number(st.contrast).toFixed(2)}</b></span>
            <input class="vne-range" id="edContrast" type="range" min="0.6" max="1.7" step="0.05" value="${st.contrast}"></label>
          <label class="vne-slide"><span>Saturation <b id="edSatV">${Number(st.saturation).toFixed(2)}</b></span>
            <input class="vne-range" id="edSat" type="range" min="0" max="2" step="0.05" value="${st.saturation}"></label>
          <label class="vne-slide"><span>Warmth <b id="edWarmV">${Number(st.warmth).toFixed(2)}</b></span>
            <input class="vne-range" id="edWarm" type="range" min="-1" max="1" step="0.05" value="${st.warmth}"></label>
          <button class="vne-mini wide" data-gradereset="1">Reset colour grade</button></div>
        <div class="vne-sect"><h4>Footage</h4>
          <div class="vne-srcrow">${SOURCES.map(s => `<button class="vne-src ${s.src === st.source ? "on" : ""}" data-src="${esc(s.src)}">${esc(s.label)}</button>`).join("")}</div>
          <p class="vne-note">Demo reels. Finished clips open here from <b>All videos → Open &amp; edit</b>.</p></div>`;
    } else if (tool === "trim") {
      body = `<div class="vne-phead"><h3>Trim the clip</h3><p>Only the bright part of the video track is kept.</p></div>
        <label class="vne-slide"><span>Start <b id="edTrimStartV">${fmtT(a)}</b></span>
          <input class="vne-range" id="edTrimStart" type="range" min="0" max="${Math.max(0.2, d - 0.2).toFixed(2)}" step="0.05" value="${a.toFixed(2)}"></label>
        <label class="vne-slide"><span>End <b id="edTrimEndV">${fmtT(b)}</b></span>
          <input class="vne-range" id="edTrimEnd" type="range" min="0.2" max="${d.toFixed(2)}" step="0.05" value="${b.toFixed(2)}"></label>
        <div class="vne-trimbtns"><button class="vne-mini" data-trimact="in">Set in at playhead</button>
          <button class="vne-mini" data-trimact="out">Set out at playhead</button>
          <button class="vne-mini" data-trimact="reset">Reset</button></div>
        <div class="vne-readout"><span>Clip length</span><b id="edTrimLen">${fmtT((b - a) / (st.speed || 1))}</b></div>
        <div class="vne-sect"><h4>Speed</h4>
          <div class="vne-srcrow">${SPEEDS.map(v => `<button class="vne-src ${Number(st.speed) === v ? "on" : ""}" data-speed="${v}">${v}×</button>`).join("")}</div>
          <p class="vne-note">The whole clip and its sound. The timeline shows source time; the export is ${fmtT((b - a) / (st.speed || 1))} long.</p></div>
        <div class="vne-sect"><h4>Frame shape</h4>
          <div class="vne-srcrow">${ASPECTS.map(a2 => `<button class="vne-src ${a2.k === st.aspect ? "on" : ""}" data-aspect="${a2.k}">${a2.label}</button>`).join("")}</div>
          <p class="vne-note">${esc((ASPECTS.find(a2 => a2.k === st.aspect) || ASPECTS[0]).note)}. Preview and export use the same frame.</p></div>`;
    } else if (tool === "fx") {
      body = `<div class="vne-phead"><h3>Voice &amp; feel</h3><p>Funny clips, big reactions, and a sound to match.</p></div>
        <div class="vne-presets">${PRESETS.map(p => `<button class="vne-preset" data-preset="${p.k}"><b>${p.label}</b></button>`).join("")}</div>
        <div class="vne-sect"><h4>Voice effect</h4>
          <div class="vne-voicegrid">${VOICES.map(v => `<button class="vne-voice ${v.k === st.voice ? "on" : ""}" data-voice="${v.k}"><b>${v.label}</b><small>${esc(v.note)}</small></button>`).join("")}</div></div>
        <div class="vne-sect"><h4>Fade in &amp; out</h4>
          <label class="vne-slide"><span>Fade in <b id="edFadeInV">${Number(st.fadeIn).toFixed(1)}s</b></span>
            <input class="vne-range" id="edFadeIn" type="range" min="0" max="3" step="0.1" value="${st.fadeIn}"></label>
          <label class="vne-slide"><span>Fade out <b id="edFadeOutV">${Number(st.fadeOut).toFixed(1)}s</b></span>
            <input class="vne-range" id="edFadeOut" type="range" min="0" max="3" step="0.1" value="${st.fadeOut}"></label>
          <p class="vne-note">Black on the picture, a matching fade on the sound.</p></div>
        <button class="vne-mini wide" id="edSnd2">${st.muted ? "Preview the sound" : "Mute the preview"}</button>`;
    } else if (tool === "music") {
      body = `<div class="vne-phead"><h3>Music</h3><p>A bed mixed under the clip, at the same level in the export.</p></div>
        <div class="vne-musiclist">${MUSIC.map(m => `<button class="vne-music ${m.k === st.music ? "on" : ""}" data-music="${m.k}">
          <span class="vne-musicic">${m.k ? ix("music") : ic("x")}</span><span><b>${m.label}</b><small>${esc(m.note)}</small></span>
          <span class="vne-radio">${m.k === st.music ? ic("check") : ""}</span></button>`).join("")}</div>
        <p class="vne-note">The music loops under the clip and fades out at the end of the export.</p>
        <div class="vne-sect"><h4>Audio mixer</h4>
          <label class="vne-slide"><span>Clip volume <b id="edVolV">${Math.round(st.volume * 100)}%</b></span>
            <input class="vne-range" id="edVol" type="range" min="0" max="1" step="0.02" value="${st.volume}"></label>
          <label class="vne-slide"><span>Music volume <b id="edMusicVolV">${Math.round(st.musicVol * 100)}%</b></span>
            <input class="vne-range" id="edMusicVol" type="range" min="0" max="1" step="0.02" value="${st.musicVol}"></label>
          <p class="vne-note">Levels are rendered into the MP4, not just the preview.</p></div>`;
    } else if (tool === "text") {
      body = `<div class="vne-phead"><h3>Captions &amp; stickers</h3><p>Gold text, drawn top-centre. Stickers sit lower, for a few seconds.</p></div>
        <label class="vne-field">Caption on the video<textarea id="edCaption" maxlength="60" rows="2" placeholder="WAIT FOR IT">${esc(st.text)}</textarea></label>
        <div class="vne-sect"><h4>Add a sticker</h4>
          <div class="vne-stickerrow">${STICKERS.map(s => `<button class="vne-stickerbtn" data-sticker="${esc(s)}">${esc(s)}</button>`).join("")}</div>
          <p class="vne-note">Added at the playhead, about 2.5 seconds long.</p></div>
        <div class="vne-sect"><h4>Stickers on this cut</h4>
          ${st.stickers.length ? st.stickers.map((s, i) => `<div class="vne-stickerlist"><b>${esc(s.text)}</b><small>${fmtT(s.from)} – ${fmtT(s.to)}</small>
            <button data-rmsticker="${i}" aria-label="Remove ${esc(s.text)}">${ic("trash")}</button></div>`).join("")
            : `<p class="vne-note">No stickers yet. Pick one above.</p>`}</div>`;
    } else if (tool === "quality") {
      body = `<div class="vne-phead"><h3>Video quality</h3><p>${esc(st.aspect)} frame, 30 frames a second, H.264 and AAC.</p></div>
        <div class="vne-quality">${QUALITIES.map(q => `<button class="vne-q ${q.k === st.quality ? "on" : ""}" data-quality="${q.k}">
          <b>${q.label}</b><small>${esc(q.note)}</small></button>`).join("")}</div>
        <div class="vne-readout"><span>Clip length</span><b>${fmtT((b - a) / (st.speed || 1))}</b></div>
        <div class="vne-readout"><span>Frame</span><b>${esc(st.aspect)} · ${st.quality}p</b></div>
        <div class="vne-readout"><span>Speed</span><b>${st.speed}×</b></div>
        <div class="vne-readout"><span>Cut sections</span><b>${st.zones.length || 1}</b></div>
        <p class="vne-note">Frame shape lives under <b>Trim</b>. A 30 second 1080p clip is usually 8–16 MB; the file lands in <b>data/edits</b>.</p>`;
    } else if (tool === "cutout") {
      body = `<div class="vne-phead"><h3>Cutout</h3><p>Fit the whole picture in frame, with a soft blurred background.</p></div>
        <div class="vne-quality">
          <button class="vne-q ${st.fit === "fill" ? "on" : ""}" data-fitopt="fill"><b>Fill frame</b><small>Cropped edge to edge. The default.</small></button>
          <button class="vne-q ${st.fit === "blur" ? "on" : ""}" data-fitopt="blur"><b>Blurred background</b><small>The whole video stays visible, softened behind.</small></button>
        </div>
        <p class="vne-note">Cutout is rendered in the export too, not only in the preview.</p>`;
    } else if (tool === "vn") {
      const live = VN_AUDIT.filter(v => v.live).length;
      body = `<div class="vne-phead"><h3>VN feature audit</h3><p>What VN does, and where it lives in Aisha Studio.</p></div>
        <div class="vne-vnstats"><b>${live}</b> live <span>·</span> <b>${VN_AUDIT.length - live}</b> next</div>
        <div class="vne-vnlist">${VN_AUDIT.map(v => `<button class="vne-vnrow ${v.live ? "" : "next"}" ${v.tool ? `data-vngo="${v.tool}"` : ""}>
          <span><b>${esc(v.name)}</b><small>${esc(v.note)}</small></span><em>${v.live ? "Live" : "Next"}</em></button>`).join("")}</div>
        <p class="vne-note">Audited against VN's editor: multi-track timeline, speed curves, transitions, filters, text and sticker keyframes, auto captions, audio mixing, PiP and masks, chroma key, beat sync, 4K/60 export. The core edit is live here; reverse, freeze, keyframes and chroma key are next.</p>`;
    }
    el.panel.innerHTML = body;
  }

  /* ------------------------------------------------------------------ state to screen */
  function renderStickers() {
    if (!el.stickers) return;
    el.stickers.innerHTML = st.stickers.map((s, i) =>
      `<span class="vne-sticker" data-sfrom="${s.from}" data-sto="${s.to}" style="bottom:${13 + i * 11}%">${esc(s.text)}</span>`).join("");
  }

  function sync() {
    if (!el.root) return;
    const zl = st.sel >= 0 && st.zones[st.sel] ? st.zones[st.sel].look : st.look;
    el.stage.classList.toggle("blur", st.fit === "blur");
    sizeStage();
    el.vid.style.filter = fullLook(zl, st.strength);
    el.bg.style.filter = st.fit === "blur" ? `${fullLook(zl, st.strength)} blur(26px) brightness(.5)` : fullLook(zl, st.strength);
    el.ov.textContent = st.text || "";
    el.name.value = st.title;
    el.ratio.textContent = `${st.aspect} · ${st.quality}p`;
    el.stageRatio.textContent = st.quality + "p";
    el.fitBtn.innerHTML = ix("crop") + `<span>${st.fit === "blur" ? "Blur bg" : "Fill"}</span>`;
    el.fitBtn.classList.toggle("on", st.fit === "blur");
    el.snd.innerHTML = ix(st.muted ? "mute" : "sound") + `<span>${st.muted ? "Sound" : "Sound on"}</span>`;
    el.snd.classList.toggle("on", !st.muted);
    try { el.vid.volume = clamp(st.volume, 0, 1); } catch (e) {}
    if (el.audio) el.audio.volume = clamp(st.musicVol, 0, 1);
    applyRate();
    histButtons();
    renderStickers();
    drawTL();
  }

  function zoneAt(t) {
    return st.zones.find(z => t >= z.from - 0.001 && t < z.to - 0.001) || st.zones[st.zones.length - 1];
  }

  function tick() {
    if (!el.root || !document.body.contains(el.root)) { cancelAnimationFrame(el.raf); return; }
    const v = el.vid, d = durOf();
    if (v.duration && Math.abs(v.duration - (st.duration || 0)) > 0.05) {
      st.duration = v.duration;
      if (!st.trimEnd || st.trimEnd > v.duration) st.trimEnd = v.duration;
      if (st.trimStart >= st.trimEnd) st.trimStart = 0;
      save(); drawTL();
    }
    if (!v.paused && v.currentTime >= (st.trimEnd || d) - 0.04) {
      v.currentTime = st.trimStart || 0;
      if (el.audio && !el.audio.paused) el.audio.currentTime = 0;
    }
    const t = Math.min(v.currentTime || 0, d);
    const rr = el.ruler.getBoundingClientRect(), tr = el.tl.getBoundingClientRect();
    el.ph.style.left = (rr.left - tr.left + (t / d) * rr.width) + "px";
    el.time.textContent = fmtT(t) + " / " + fmtT(st.trimEnd || d);
    const z = zoneAt(t);
    const flt = fullLook(z ? z.look : st.look, st.strength);
    el.vid.style.filter = flt;
    if (st.fit === "blur") el.bg.style.filter = `${flt} blur(26px) brightness(.5)`;
    const rel = Math.max(0, (v.currentTime || 0) - st.trimStart);
    const len = Math.max(0.1, (st.trimEnd || d) - st.trimStart);
    let gain = clamp(st.volume, 0, 1);
    if (st.fadeIn > 0) gain *= clamp(rel / st.fadeIn, 0, 1);
    if (st.fadeOut > 0) gain *= clamp((len - rel) / st.fadeOut, 0, 1);
    try { v.volume = gain; } catch (e) {}
    if (el.fade) {
      let black = 0;
      if (st.fadeIn > 0) black = Math.max(black, 1 - clamp(rel / st.fadeIn, 0, 1));
      if (st.fadeOut > 0) black = Math.max(black, 1 - clamp((len - rel) / st.fadeOut, 0, 1));
      el.fade.style.opacity = black.toFixed(3);
    }
    el.ov.textContent = st.text || "";
    el.stage.classList.toggle("playing", !v.paused);
    if (el.wasPaused !== v.paused) {
      el.wasPaused = v.paused;
      el.play.innerHTML = ix(v.paused ? "play" : "pause");
      el.big.innerHTML = ix(v.paused ? "play" : "pause");
    }
    el.stickers.querySelectorAll("[data-sfrom]").forEach(n => {
      const a = Number(n.dataset.sfrom), b = Number(n.dataset.sto);
      n.hidden = !(t >= a - 0.01 && t <= b + 0.01);
    });
    if (el.audio && !el.audio.paused && st.music) {
      const want = Math.max(0, (t - st.trimStart) % (el.audio.duration || 24));
      if (Math.abs((el.audio.currentTime || 0) - want) > 0.7) el.audio.currentTime = want;
    }
    if (st.fit === "blur" && Math.abs((el.bg.currentTime || 0) - t) > 0.18) el.bg.currentTime = t;
    el.raf = requestAnimationFrame(tick);
  }

  /* ------------------------------------------------------------------ sound */
  function ensureAudio() {
    if (el.ac) return true;
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return false;
    try {
      el.ac = new AC();
      el.ms = el.ac.createMediaElementSource(el.vid);
      return true;
    } catch (e) { return false; }
  }
  function wireVoice() {
    if (!el.ac || !el.ms) return;
    try { el.ms.disconnect(); } catch (e) {}
    el.chain.forEach(n => { try { n.disconnect(); } catch (e) {} });
    el.chain = [];
    let node = el.ms;
    if (st.voice === "echo") {
      const d = el.ac.createDelay(1), fb = el.ac.createGain(), mix = el.ac.createGain();
      d.delayTime.value = 0.28; fb.gain.value = 0.3; mix.gain.value = 0.85;
      node.connect(d); d.connect(fb); fb.connect(d); d.connect(mix); node.connect(mix);
      node = mix; el.chain.push(d, fb, mix);
    } else if (st.voice === "radio") {
      const hp = el.ac.createBiquadFilter(), bp = el.ac.createBiquadFilter();
      hp.type = "highpass"; hp.frequency.value = 420;
      bp.type = "bandpass"; bp.frequency.value = 1500; bp.Q.value = 0.8;
      node.connect(hp); hp.connect(bp); node = bp; el.chain.push(hp, bp);
    } else if (st.voice === "robot") {
      const g = el.ac.createGain(), lfo = el.ac.createOscillator(), lg = el.ac.createGain();
      g.gain.value = 0.82; lfo.frequency.value = 24; lg.gain.value = 0.18;
      lfo.connect(lg); lg.connect(g.gain); lfo.start();
      node.connect(g); node = g; el.chain.push(g, lg, lfo);
    }
    node.connect(el.ac.destination);
    applyRate();
  }
  function musicEl() {
    if (!el.audio) {
      el.audio = new Audio();
      el.audio.loop = true;
      el.audio.volume = clamp(st.musicVol, 0, 1);
      el.audio.preload = "auto";
    }
    return el.audio;
  }
  function syncMusic(force) {
    if (!st.music) {
      if (el.audio) el.audio.pause();
      return;
    }
    const m = musicEl();
    const want = "/brand/music-" + st.music + ".m4a";
    if ((m.dataset.k || "") !== st.music) {
      m.dataset.k = st.music; m.src = want; m.load();
      m.currentTime = 0;
    }
    if (force) m.currentTime = Math.max(0, (el.vid.currentTime - st.trimStart) % (m.duration || 24));
    if (!st.muted && !el.vid.paused) m.play().catch(() => {});
    else m.pause();
  }
  function setSound(on) {
    st.muted = !on;
    el.vid.muted = !on;
    if (on) {
      if (ensureAudio()) { try { el.ac.resume(); } catch (e) {} wireVoice(); }
      syncMusic(true);
    } else {
      if (el.audio) el.audio.pause();
    }
    el.snd.innerHTML = ix(on ? "sound" : "mute") + `<span>${on ? "Sound on" : "Sound"}</span>`;
    el.snd.classList.toggle("on", on);
    const b2 = el.panel.querySelector("#edSnd2");
    if (b2) b2.textContent = on ? "Mute the preview" : "Preview the sound";
  }

  /* ------------------------------------------------------------------ actions */
  function applyLook(k) {
    if (!LOOKS.some(l => l.k === k)) return;
    mark();
    if (st.sel >= 0 && st.zones[st.sel]) st.zones[st.sel].look = k;
    else {
      st.look = k;
      if (st.zones.length === 1) st.zones[0].look = k;
    }
    save(); sync(); renderPanel();
  }
  function applyVoice(k) {
    if (!VOICES.some(v => v.k === k)) return;
    mark();
    st.voice = k;
    save(); sync(); renderPanel();
    if (!st.muted) wireVoice();
    else applyRate();
  }
  function setMusic(k) {
    if (!MUSIC.some(m => m.k === k)) return;
    mark();
    st.music = k; save(); sync(); renderPanel(); syncMusic(true);
  }
  function setQuality(k) {
    mark();
    st.quality = k === "720" ? "720" : "1080";
    save(); sync(); renderPanel();
  }
  function setSpeed(v) {
    const n = Number(v);
    if (!SPEEDS.includes(n)) return;
    mark();
    st.speed = n;
    save(); sync(); renderPanel(); applyRate();
  }
  function setAspect(k) {
    if (!ASPECTS.some(a => a.k === k)) return;
    mark();
    st.aspect = k;
    save(); sync(); renderPanel();
  }
  function resetGrade() {
    mark(true);
    Object.assign(st, {brightness: 0, contrast: 1, saturation: 1, warmth: 0});
    save(); sync(); renderPanel();
  }
  function setFit(k) {
    mark();
    st.fit = k === "blur" ? "blur" : "fill";
    save(); sync(); renderPanel();
    if (st.fit === "blur") { el.bg.currentTime = el.vid.currentTime || 0; el.bg.play().catch(() => {}); }
  }
  function applyPreset(k) {
    const p = PRESETS.find(x => x.k === k); if (!p) return;
    mark();
    st.look = p.look; st.voice = p.voice; st.strength = p.k === "cinema" ? 1.2 : 1;
    if (p.text) st.text = p.text;
    if (p.sticker) {
      const a = clamp(el.vid.currentTime || st.trimStart, st.trimStart, Math.max(st.trimStart, st.trimEnd - 1));
      st.stickers = [{text: p.sticker, from: a, to: Math.min(st.trimEnd || durOf(), a + 2.5)}];
    }
    if (st.zones.length) st.zones.forEach(z => { z.look = p.look; });
    st.sel = -1;
    save(); sync(); renderPanel();
    if (!st.muted) wireVoice();
    toast(`${p.label} preset applied.`, "ok");
  }
  function addSticker(text) {
    if (st.stickers.length >= 4) return toast("Four stickers is the limit. Remove one first.", "bad");
    mark();
    const start = st.trimStart, end = st.trimEnd || durOf();
    const a = clamp(el.vid.currentTime || start, start, Math.max(start, end - 1));
    st.stickers.push({text: String(text).slice(0, 24), from: a, to: Math.min(end, a + 2.5)});
    save(); sync(); renderPanel();
  }
  function removeSticker(i) {
    mark();
    st.stickers.splice(i, 1);
    save(); sync(); renderPanel();
  }
  function scrubTo(ratio) {
    const d = durOf();
    const t = clamp(ratio, 0, 1) * d;
    el.vid.currentTime = t;
    if (el.audio) el.audio.currentTime = Math.max(0, (t - st.trimStart) % (el.audio.duration || 24));
  }
  function seekEvent(e) {
    const r = el.ruler.getBoundingClientRect();
    scrubTo((e.clientX - r.left) / r.width);
  }
  function splitAtPlayhead() {
    const t = el.vid.currentTime || 0;
    const start = st.trimStart, end = st.trimEnd || durOf();
    if (t <= start + 0.2 || t >= end - 0.2) return toast("Put the playhead a little inside the clip first.", "bad");
    if (!st.zones.length) st.zones = [{from: start, to: end, look: st.look, why: "the whole clip"}];
    let i = st.zones.findIndex(z => t > z.from + 0.12 && t < z.to - 0.12);
    if (i < 0) {
      const z = st.zones.find(z => t >= z.from && t <= z.to);
      if (!z) return toast("The playhead is not inside a cut section.", "bad");
      i = st.zones.indexOf(z);
    }
    const z = st.zones[i];
    mark();
    const next = ["hype", "funny", "cinematic", "neon", "warm", "clean"].find(k => k !== z.look) || "clean";
    st.zones.splice(i, 1, {from: z.from, to: t, look: z.look, why: z.why}, {from: t, to: z.to, look: next, why: "a new beat"});
    st.sel = i + 1;
    st.tool = "filter";
    save(); sync(); renderPanel();
  }

  async function autoEdit() {
    if (el.auto?.disabled) return;
    const b = el.auto;
    b.disabled = true;
    const was = b.innerHTML;
    b.innerHTML = `<span class="spin" style="width:13px;height:13px;border-width:2px"></span>Reading the cut…`;
    try {
      const start = st.trimStart, end = st.trimEnd || durOf();
      const d = await send("/api/editor/plan", {duration: Math.max(1, end - start), title: st.title});
      mark(true);
      st.look = d.look || "clean";
      st.voice = d.voice || "normal";
      if (d.text) st.text = String(d.text).slice(0, 60);
      st.strength = Number(d.strength) || 1;
      st.zones = (d.zones || []).filter(z => isFinite(z.from) && isFinite(z.to) && z.to > z.from)
        .map(z => ({from: clamp(Number(z.from) + start, start, end), to: clamp(Number(z.to) + start, start, end),
                    look: z.look, why: z.why || ""}))
        .filter(z => z.to - z.from > 0.1);
      if (!st.zones.length) st.zones = [{from: start, to: end, look: st.look, why: "the whole clip"}];
      st.sel = -1;
      save(); sync(); renderPanel();
      if (!st.muted) wireVoice();
      el.vid.currentTime = start;
      el.vid.play().catch(() => {});
      const engine = d.engine || "Local";
      toast(`${engine} plan applied. ${d.reason || ""}`.trim().slice(0, 200), "ok");
    } catch (e) {
      toast(e.message || "The plan didn't come back. Try again.", "bad");
    } finally {
      b.disabled = false; b.innerHTML = was;
    }
  }

  async function exportClip() {
    if (el.export.disabled) return;
    const start = st.trimStart, end = st.trimEnd || durOf();
    if (end - start < 0.2) return toast("Make the clip a little longer first.", "bad");
    el.export.disabled = true;
    el.making.hidden = false;
    try {
      const d = await send("/api/editor/render", {
        source: st.source, job: st.job || "", clip: st.clip || "", look: st.look, voice: st.voice,
        strength: st.strength, text: st.text, stickers: st.stickers, zones: st.zones,
        music: st.music, quality: st.quality, fit: st.fit, start, end, title: st.title,
        speed: st.speed, aspect: st.aspect, brightness: st.brightness, contrast: st.contrast,
        saturation: st.saturation, warmth: st.warmth, volume: st.volume,
        music_volume: st.musicVol, fade_in: st.fadeIn, fade_out: st.fadeOut,
      });
      openDone(d);
      toast(`Clip ready: ${d.seconds}s, ${d.size_mb} MB.`, "ok");
    } catch (e) {
      toast(e.message || "The export didn't finish.", "bad");
    } finally {
      el.export.disabled = false; el.making.hidden = true;
    }
  }

  function openDone(d) {
    const dlg = document.getElementById("edout");
    if (!dlg) return;
    dlg.querySelectorAll("video").forEach(v => { try { v.pause(); } catch (e) {} });
    const bits = [`${d.seconds}s`, `${d.aspect || st.aspect} ${d.quality || "1080p"}`,
      `${d.zones} colour cut${d.zones === 1 ? "" : "s"}`];
    if (d.speed && Number(d.speed) !== 1) bits.push(`${d.speed}× speed`);
    if (d.music) bits.push(d.music);
    if (d.stickers) bits.push(`${d.stickers} sticker${d.stickers === 1 ? "" : "s"}`);
    if (d.fade_in || d.fade_out) bits.push("faded");
    dlg.innerHTML = `<div class="ais">
      <div class="ais-head"><div class="ais-spark"><img src="/brand/gemini-mark.svg" alt=""></div>
        <div><h2>Your clip is ready</h2><p>${bits.join(" · ")} · ${esc(d.look)} look · ${esc(d.voice)} voice</p></div>
        <button class="ais-x" data-edout="close" aria-label="Close">${ic("x")}</button></div>
      <video src="${esc(d.url)}" controls autoplay playsinline style="width:100%;max-height:58vh;border-radius:12px;background:#000;display:block"></video>
      <div class="ais-row"><a class="btn primary" href="${esc(d.url)}" download="aisha-edit.mp4" style="text-decoration:none">${ic("down")}Download MP4</a>
        <button class="btn" data-edout="close">Keep editing</button></div>
      <div class="ais-foot">Saved on this device under <b>data/edits</b>. The same look, music, stickers and voice you saw in the preview.</div>
    </div>`;
    if (!dlg.open) dlg.showModal();
  }

  /* ------------------------------------------------------------------ thumbnails */
  async function buildThumbs() {
    const src = st.source;
    el.thumbs = []; el.thumbsFor = src; drawTL();
    const v = document.createElement("video");
    v.src = src; v.muted = true; v.playsInline = true; v.preload = "auto";
    await new Promise(res => {
      const to = setTimeout(res, 4500);
      v.onloadeddata = () => { clearTimeout(to); res(); };
      v.onerror = () => { clearTimeout(to); res(); };
    });
    if (el.thumbsFor !== src) return;
    const d = st.duration || v.duration;
    if (!d) return;
    const c = document.createElement("canvas");
    c.width = 108; c.height = 192;
    const g = c.getContext("2d");
    const out = [];
    for (let i = 0; i < 9; i++) {
      const t = d * (i + 0.5) / 9;
      await new Promise(res => {
        const to = setTimeout(res, 1600);
        v.onseeked = () => { clearTimeout(to); res(); };
        try { v.currentTime = t; } catch (e) { clearTimeout(to); res(); }
      });
      try { g.drawImage(v, 0, 0, c.width, c.height); out.push(c.toDataURL("image/jpeg", 0.62)); } catch (e) {}
      if (el.thumbsFor !== src) return;
    }
    el.thumbs = out;
    drawTL();
    try { v.removeAttribute("src"); v.load(); } catch (e) {}
  }

  /* ------------------------------------------------------------------ mounting */
  function mount() {
    const root = document.getElementById("edroot");
    if (!root) return;
    root.innerHTML = shell();
    el.root = root;
    const session = {};
    el.session = session;
    cancelAnimationFrame(el.raf);
    try { document.body.classList.add("editing"); } catch (e) {}
    try { if (el.ac) el.ac.close(); } catch (e) {}
    try { if (el.audio) el.audio.pause(); } catch (e) {}
    el.ac = null; el.ms = null; el.audio = null; el.chain = []; el.thumbs = []; el.thumbsFor = "";
    el.stage = root.querySelector("#edStage");
    el.vid = root.querySelector("#edVid");
    el.bg = root.querySelector("#edVidBg");
    el.ov = root.querySelector("#edOv");
    el.fade = root.querySelector("#edFade");
    el.stickers = root.querySelector("#edStickers");
    el.play = root.querySelector("#edPlay");
    el.big = root.querySelector("#edBigPlay");
    el.snd = root.querySelector("#edSnd");
    el.time = root.querySelector("#edTime");
    el.making = root.querySelector("#edMaking");
    el.tl = root.querySelector("#edTL");
    el.ruler = root.querySelector("#edRuler");
    el.ph = root.querySelector("#edPH");
    el.trkMusic = root.querySelector("#edTrkMusic");
    el.trkText = root.querySelector("#edTrkText");
    el.trkSticker = root.querySelector("#edTrkSticker");
    el.trkVideo = root.querySelector("#edTrkVideo");
    el.trkFx = root.querySelector("#edTrkFx");
    el.text = el.trkText; el.sticker = el.trkSticker;
    el.video = el.trkVideo; el.fx = el.trkFx;
    el.panel = root.querySelector("#edPanel");
    el.hint = root.querySelector("#edHint");
    el.name = root.querySelector("#edName");
    el.ratio = root.querySelector("#edRatio");
    el.stageRatio = root.querySelector("#edStageRatio");
    el.fitBtn = root.querySelector("#edFitBtn");
    el.auto = root.querySelector(".vne-tlact");
    el.export = root.querySelector(".vne-export");

    el.vid.muted = st.muted;
    el.bg.muted = true;
    const meta = () => {
      const d = el.vid.duration || 0;
      if (!d) return;
      st.duration = d;
      if (!st.trimEnd || st.trimEnd > d) st.trimEnd = d;
      st.trimStart = clamp(st.trimStart, 0, Math.max(0, st.trimEnd - 0.3));
      if (!st.zones.length) st.zones = [{from: st.trimStart, to: st.trimEnd, look: st.look, why: "the whole clip"}];
      st.zones = st.zones.map(z => ({from: clamp(z.from, 0, d), to: clamp(z.to, 0, d), look: z.look, why: z.why}))
        .filter(z => z.to > z.from);
      if (!st.zones.length) st.zones = [{from: st.trimStart, to: st.trimEnd, look: st.look, why: "the whole clip"}];
      try { el.vid.currentTime = st.trimStart; el.bg.currentTime = st.trimStart; } catch (e) {}
      save(); sync(); renderPanel(); buildThumbs();
    };
    el.vid.addEventListener("loadedmetadata", meta);
    if (el.vid.readyState >= 1) meta();
    el.vid.addEventListener("play", () => {
      el.play.innerHTML = ix("pause"); el.big.innerHTML = ix("pause");
      el.stage.classList.add("playing");
      if (st.fit === "blur") el.bg.play().catch(() => {});
      syncMusic(false);
    });
    el.vid.addEventListener("pause", () => {
      el.play.innerHTML = ix("play"); el.big.innerHTML = ix("play");
      el.stage.classList.remove("playing");
      if (el.audio) el.audio.pause();
    });
    el.vid.addEventListener("click", () => { el.vid.paused ? el.vid.play().catch(() => {}) : el.vid.pause(); });
    el.big.addEventListener("click", () => { el.vid.paused ? el.vid.play().catch(() => {}) : el.vid.pause(); });
    el.play.addEventListener("click", () => { el.vid.paused ? el.vid.play().catch(() => {}) : el.vid.pause(); });
    el.snd.addEventListener("click", () => setSound(st.muted));
    el.name.addEventListener("input", () => {
      st.title = el.name.value.slice(0, 80) || "Untitled edit";
      save();
    });

    root.addEventListener("click", e => {
      const t = e.target;
      const tool = t.closest("[data-tool]");
      if (tool) {
        const k = tool.dataset.tool;
        if (k === "split") return splitAtPlayhead();
        if (k === "ai") return autoEdit();
        st.tool = k; save(); sync(); renderPanel(); return;
      }
      const zone = t.closest("[data-zone]");
      if (zone) {
        const i = Number(zone.dataset.zone);
        st.sel = i; st.tool = "filter";
        if (st.zones[i]) { el.vid.currentTime = st.zones[i].from; st.look = st.zones[i].look; }
        save(); sync(); renderPanel(); return;
      }
      const look = t.closest("[data-look].vne-look"); if (look) return applyLook(look.dataset.look);
      const voice = t.closest("[data-voice]"); if (voice) return applyVoice(voice.dataset.voice);
      const mus = t.closest("[data-music]"); if (mus) return setMusic(mus.dataset.music);
      const q = t.closest("[data-quality]"); if (q) return setQuality(q.dataset.quality);
      const fit = t.closest("[data-fitopt]"); if (fit) return setFit(fit.dataset.fitopt);
      const sp = t.closest("[data-speed]"); if (sp) return setSpeed(sp.dataset.speed);
      const asp = t.closest("[data-aspect]"); if (asp) return setAspect(asp.dataset.aspect);
      if (t.closest("[data-gradereset]")) return resetGrade();
      const vngo = t.closest("[data-vngo]");
      if (vngo) { st.sel = -1; st.tool = vngo.dataset.vngo; save(); sync(); renderPanel(); return; }
      const pre = t.closest("[data-preset]"); if (pre) return applyPreset(pre.dataset.preset);
      const stk = t.closest("[data-sticker]"); if (stk) return addSticker(stk.dataset.sticker);
      const rms = t.closest("[data-rmsticker]"); if (rms) return removeSticker(Number(rms.dataset.rmsticker));
      const src = t.closest("[data-src]"); if (src) {
        mark();
        st.source = src.dataset.src; st.job = ""; st.clip = "";
        st.duration = 0; st.trimStart = 0; st.trimEnd = 0; st.zones = []; st.stickers = []; st.sel = -1;
        el.thumbs = []; el.thumbsFor = "";
        el.vid.src = st.source; el.bg.src = st.source;
        el.vid.load(); el.bg.load(); el.vid.play().catch(() => {});
        save(); sync(); renderPanel(); return;
      }
      const trim = t.closest("[data-trimact]"); if (trim) {
        mark();
        const a = trim.dataset.trimact, now = el.vid.currentTime || 0;
        if (a === "in") { st.trimStart = clamp(now, 0, (st.trimEnd || durOf()) - 0.4); st.zones = []; }
        if (a === "out") { st.trimEnd = clamp(now, st.trimStart + 0.4, durOf()); st.zones = []; }
        if (a === "reset") { st.trimStart = 0; st.trimEnd = durOf(); st.zones = []; }
        if (!st.zones.length) st.zones = [{from: st.trimStart, to: st.trimEnd, look: st.look, why: "the whole clip"}];
        save(); sync(); renderPanel(); return;
      }
      const ed = t.closest("[data-ed]"); if (!ed) return;
      const a = ed.dataset.ed;
      if (a === "back") { go("library"); return; }
      if (a === "undo") return undo();
      if (a === "redo") return redo();
      if (a === "gemini") { if (S?.status?.ai?.ready) autoEdit(); else openAiSetup(); return; }
      if (a === "export") return exportClip();
      if (a === "auto") return autoEdit();
      if (a === "skipb") { el.vid.currentTime = Math.max(st.trimStart, (el.vid.currentTime || 0) - 2); syncMusic(true); return; }
      if (a === "skipf") { el.vid.currentTime = Math.min(st.trimEnd || durOf(), (el.vid.currentTime || 0) + 2); syncMusic(true); return; }
      if (a === "fit") return setFit(st.fit === "blur" ? "fill" : "blur");
    });

    el.panel.addEventListener("click", e => {
      const s2 = e.target.closest("#edSnd2"); if (s2) return setSound(st.muted);
      const b = e.target.closest("[data-ed]"); if (b && b.dataset.ed === "export") return exportClip();
    });
    el.panel.addEventListener("input", e => {
      const t = e.target;
      if (t.id === "edStrength") {
        mark();
        st.strength = Number(t.value) || 1;
        const sv = el.panel.querySelector("#edSv"); if (sv) sv.textContent = st.strength.toFixed(1);
        sync(); save(); return;
      }
      if (t.id === "edCaption") {
        mark();
        st.text = t.value.slice(0, 60);
        el.ov.textContent = st.text;
        const blk = el.trkText.querySelector(".vne-block.text");
        if (blk) { blk.textContent = st.text || "Add a caption"; blk.title = st.text; }
        save(); return;
      }
      if (t.id === "edTrimStart" || t.id === "edTrimEnd") {
        mark();
        const v = Number(t.value) || 0;
        if (t.id === "edTrimStart") st.trimStart = clamp(v, 0, (st.trimEnd || durOf()) - 0.3);
        else st.trimEnd = clamp(v, st.trimStart + 0.3, durOf());
        if (!st.zones.length) st.zones = [{from: st.trimStart, to: st.trimEnd, look: st.look, why: "the whole clip"}];
        el.vid.currentTime = t.id === "edTrimStart" ? st.trimStart : Math.max(st.trimStart, st.trimEnd - 0.2);
        const av = el.panel.querySelector("#edTrimStartV"), bv = el.panel.querySelector("#edTrimEndV"), lv = el.panel.querySelector("#edTrimLen");
        if (av) av.textContent = fmtT(st.trimStart);
        if (bv) bv.textContent = fmtT(st.trimEnd);
        if (lv) lv.textContent = fmtT((st.trimEnd - st.trimStart) / (st.speed || 1));
        save(); sync(); return;
      }
      const fields = {
        edBright: ["brightness", "edBrightV", 2, ""],
        edContrast: ["contrast", "edContrastV", 2, ""],
        edSat: ["saturation", "edSatV", 2, ""],
        edWarm: ["warmth", "edWarmV", 2, ""],
        edFadeIn: ["fadeIn", "edFadeInV", 1, "s"],
        edFadeOut: ["fadeOut", "edFadeOutV", 1, "s"],
        edVol: ["volume", "edVolV", 0, "%"],
        edMusicVol: ["musicVol", "edMusicVolV", 0, "%"],
      };
      if (fields[t.id]) {
        mark();
        const [key, labId, dp, unit] = fields[t.id];
        st[key] = Number(t.value) || 0;
        const lab = el.panel.querySelector("#" + labId);
        if (lab) lab.textContent = unit === "%" ? Math.round(st[key] * 100) + "%" : st[key].toFixed(dp) + unit;
        save(); sync(); return;
      }
    });

    el.ruler.addEventListener("pointerdown", e => {
      e.preventDefault();
      el.drag = true;
      seekEvent(e);
      const move = ev => { if (el.drag) seekEvent(ev); };
      const up = () => { el.drag = false; removeEventListener("pointermove", move); removeEventListener("pointerup", up); };
      addEventListener("pointermove", move);
      addEventListener("pointerup", up);
    });
    root.addEventListener("pointerdown", e => {
      const h = e.target.closest("[data-handle]");
      if (!h) return;
      e.preventDefault(); e.stopPropagation();
      mark();
      const lane = el.trkVideo.querySelector(".vne-thumbs");
      if (!lane) return;
      const rect = lane.getBoundingClientRect();
      const which = h.dataset.handle;
      const move = ev => {
        const r = clamp((ev.clientX - rect.left) / rect.width, 0, 1) * durOf();
        if (which === "start") st.trimStart = clamp(r, 0, (st.trimEnd || durOf()) - 0.3);
        else st.trimEnd = clamp(r, st.trimStart + 0.3, durOf());
        if (!st.zones.length) st.zones = [{from: st.trimStart, to: st.trimEnd, look: st.look, why: "the whole clip"}];
        sync();
      };
      const up = () => { save(); renderPanel(); removeEventListener("pointermove", move); removeEventListener("pointerup", up); };
      addEventListener("pointermove", move);
      addEventListener("pointerup", up);
    });

    renderPanel();
    sync();
    el.vid.play().catch(() => {});
    cancelAnimationFrame(el.raf);
    el.raf = requestAnimationFrame(tick);

    if (!el.resizeBound) {
      el.resizeBound = true;
      addEventListener("resize", () => {
        if (el.root && document.body.contains(el.root)) sizeStage();
      });
    }
    if (!el.keyBound) {
      el.keyBound = true;
      addEventListener("keydown", e => {
        if (!el.root || !document.body.contains(el.root)) return;
        const tag = (e.target.tagName || "").toLowerCase();
        if (tag === "input" || tag === "textarea") return;
        const mod = e.ctrlKey || e.metaKey;
        if (mod && e.key.toLowerCase() === "z") { e.preventDefault(); e.shiftKey ? redo() : undo(); }
        else if (mod && e.key.toLowerCase() === "y") { e.preventDefault(); redo(); }
      });
    }

    // Leaving the editor must take the sound with it: the preview and the music bed are not in the page any more.
    const stopAll = () => {
      if (el.session !== session) return;      // an older mount must never stop the one on screen
      try { document.body.classList.remove("editing"); } catch (e) {}
      try { el.vid.pause(); } catch (e) {}
      try { el.bg.pause(); } catch (e) {}
      try { if (el.audio) el.audio.pause(); } catch (e) {}
      cancelAnimationFrame(el.raf);
    };
    try { el.obs?.disconnect(); } catch (e) {}
    const parent = root.parentNode;
    if (parent) {
      el.obs = new MutationObserver(() => {
        if (!parent.contains(root)) { stopAll(); el.obs.disconnect(); }
      });
      el.obs.observe(parent, {childList: true});
    }
    if (!el.hideBound) {
      el.hideBound = true;
      addEventListener("pagehide", () => { try { el.vid.pause(); if (el.audio) el.audio.pause(); } catch (e) {} });
    }
  }

  /* ------------------------------------------------------------------ Gemini key setup */
  async function openAiSetup() {
    const dlg = document.getElementById("aisetup");
    if (!dlg) return;
    const admin = !!S?.status?.user?.is_admin;
    const ai = S?.status?.ai || {};
    const canSet = admin || !!ai.can_set;
    dlg.innerHTML = `<div class="ais">
      <div class="ais-head"><div class="ais-spark"><img src="/brand/gemini-mark.svg" alt=""></div>
        <div><h2>Connect Gemini</h2><p>One key turns on clipping, moment-reading and the Edit Studio's auto edit.</p></div>
        <button class="ais-x" data-ais="close" aria-label="Close">${ic("x")}</button></div>
      ${ai.ready ? `<div class="ais-msg ok on">${ic("check")} Gemini is already connected. Paste a new key only if you want to replace it.</div>` : ""}
      ${canSet ? `<div class="ais-steps">
        <div><b>1</b><span>Open <a href="https://aistudio.google.com/apikey" target="_blank" rel="noopener">Google AI Studio → API keys</a> and press <b>Create API key</b>. It is free to start.</span></div>
        <div><b>2</b><span>Copy the key and paste it below. New Gemini keys start with <b>AQ</b>; older <b>AIza</b> keys still work.</span></div>
        <div><b>3</b><span>Press <b>Save &amp; test</b>. Gemini answers in a second when the key works.</span></div>
      </div>
      <label>Gemini API key<input id="aisKey" type="password" autocomplete="off" spellcheck="false" placeholder="${ai.has_key ? "A key is saved — paste a new one to replace it" : "AQ… or AIza…"}"></label>
      <label>Model <span style="text-transform:none;letter-spacing:0;font-weight:500;color:var(--dim)">(leave empty to use the best default)</span><input id="aisModel" placeholder="gemini-2.5-flash" spellcheck="false"></label>
      <div class="ais-row"><button class="btn primary" data-ais="save">${ic("check")}Save &amp; test</button>
        <button class="btn" data-ais="close">Later</button></div>
      <div class="ais-msg" id="aisMsg"></div>
      <div class="ais-foot">Your key stays on this device, in <b>data/ai.json</b>, and is sent only to Google. You can remove it any time from <b>AI</b>.</div>`
      : `<div class="ais-msg bad on">${ic("warn")} Only the owner of this server can add the key. Sign in as the owner, then open <b>AI</b> and connect Gemini. Everything else in the studio still works.</div>
      <div class="ais-row"><a class="btn primary" href="/login" style="text-decoration:none">${ic("lock")}Sign in as the owner</a><button class="btn" data-ais="close">Got it</button></div>`}
    </div>`;
    dlg.onclick = async ev => {
      const b = ev.target.closest("[data-ais]");
      if (!b) return;
      const a = b.dataset.ais;
      if (a === "close") return dlg.close();
      if (a !== "save") return;
      const key = (dlg.querySelector("#aisKey")?.value || "").replace(/\s+/g, "");
      const msg = dlg.querySelector("#aisMsg");
      const say = (text, kind) => { msg.className = "ais-msg on" + (kind ? " " + kind : ""); msg.innerHTML = text; };
      if (!key) return say(`${ic("warn")} Paste your Gemini key first.`, "bad");
      if (key.length < 16) return say(`${ic("warn")} That key looks too short. Copy the whole key from Google AI Studio — new keys start with AQ.`, "bad");
      b.disabled = true;
      say(`<span class="spin" style="width:13px;height:13px;border-width:2px"></span> Checking your key…`);
      try {
        let models = [];
        try {
          const r = await send("/api/ai/models", {provider: "gemini", base_url: "", key});
          models = (r.models || []).slice(0, 3);
        } catch (e) { return say(`${ic("warn")} ${esc(e.message || "That key did not work.")}`, "bad"); }
        const typed = dlg.querySelector("#aisModel")?.value.trim() || "";
        const model = typed || models[0] || "gemini-2.5-flash";
        await send("/api/ai", {provider: "gemini", models: model, base_url: "", key}, "PUT");
        let ok = true, why = "";
        try { await send("/api/ai/test"); } catch (e) { ok = false; why = e.message || ""; }
        S.status = await api("/api/status");
        try { drawShell(); } catch (e) {}
        if (ok) {
          say(`${ic("check")} <b>Gemini is connected.</b> ${esc(model)} answered. The agent and auto edit are live now.`, "ok");
          st.zones = []; save();
          if (el.root) { sync(); renderPanel(); }
          setTimeout(() => { try { dlg.close(); } catch (e) {} }, 1400);
          toast("Gemini connected. Try Auto cut in the Edit Studio.", "ok");
        } else {
          say(`${ic("warn")} The key is saved, but the test failed. ${esc(why)}`, "bad");
        }
      } catch (e) {
        say(`${ic("warn")} ${esc(e.message || "The key could not be saved.")}`, "bad");
      } finally { b.disabled = false; }
    };
    if (!dlg.open) dlg.showModal();
  }

  // Banner, sidebar AI card and any "Connect Gemini" button open the setup without leaving the page.
  document.addEventListener("click", e => {
    const done = e.target.closest("[data-edout]");
    if (done) { try { document.getElementById("edout")?.close(); } catch (err) {} return; }
    const b = e.target.closest('[data-act="aisetup"], [data-ais-open]');
    if (!b) return;
    e.preventDefault();
    openAiSetup();
  });

  function openClip(jid, cid) {
    const j = (S.jobs || []).find(x => x.id === jid);
    const c = j && (j.clips || []).find(x => x.id === cid);
    if (!j || !c) return toast("That clip is not ready yet.", "bad");
    if (c.status !== "done") return toast("That clip is still being made. Open it when it's done.", "bad");
    Object.assign(st, {job: j.id, clip: c.id, source: `/media/${j.id}/${c.file}`,
      title: (c.title || c.hook || "Untitled clip").slice(0, 80),
      text: (c.hook || c.title || "WATCH THIS").toUpperCase().slice(0, 48),
      duration: 0, trimStart: 0, trimEnd: 0, zones: [], stickers: [], sel: -1, muted: true,
      fit: "fill", tool: "filter"});
    save();
    try { const dl = document.getElementById("clipdlg"); if (dl && dl.open) dl.close(); } catch (e) {}
    go("editor");
  }

  window.AishaEditor = {mount, openClip};
})();
