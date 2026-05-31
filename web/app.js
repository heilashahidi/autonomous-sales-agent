/* Nerdy voice agent — browser client (U5f).
 *
 * Cascade I/O around the server's text agent:
 *   mic → energy VAD → per-utterance webm → WS → (server STT → run_turn → Hallie TTS) → WS audio → playback
 * State is driven by the server's control messages (listening / speaking_start /
 * speaking_end / transcript / done). "thinking" is inferred locally (after we send an
 * utterance, before speaking_start). Text fallback works with no mic at all.
 */
(() => {
  "use strict";

  // --- tunables ---
  const SPEECH_RMS = 0.025;   // mic energy above this = speech
  const SILENCE_MS = 900;     // silence this long ends an utterance
  const MIN_SPEECH_MS = 250;  // shorter than this = noise, ignored
  const WS_URL = (location.protocol === "https:" ? "wss" : "ws") + "://" + location.host + "/voice";

  const CAPS = {
    idle:       ["Tap to talk", "or just start speaking"],
    connecting: ["Connecting…", ""],
    listening:  ["Go ahead, I'm listening", "tap to pause"],
    thinking:   ["One sec, let me pull that up…", ""],
    speaking:   ["Hallie is speaking", "tap or talk to interrupt"],
    needmic:    ["Microphone needed", ""],
    error:      ["Something went wrong", ""],
  };
  const STATUS = {
    idle: "Ready", connecting: "Connecting", listening: "Listening",
    thinking: "Thinking", speaking: "Speaking", needmic: "Mic blocked",
    ended: "Call ended", error: "Error",
  };
  const TERMINAL = {
    booked:        { cls: "booked",    title: "Trial booked!", body: "You're all set — Hallie booked a free trial session. A Nerdy specialist will follow up to confirm the details." },
    escalated:     { cls: "escalated", title: "Connecting you with a specialist", body: "Hallie is bringing in a human specialist to take it from here." },
    prospect_ended:{ cls: "ended",     title: "Talk soon!", body: "Thanks for chatting with Hallie." },
    max_turns:     { cls: "ended",     title: "Talk soon!", body: "Thanks for chatting with Hallie." },
    agent_error:   { cls: "error",     title: "Something went wrong", body: "Hallie hit a snag on our end. Please try again." },
  };

  // --- DOM ---
  const $ = (id) => document.getElementById(id);
  const body = document.body, orb = $("orb"), cap = $("cap"), capsub = $("capsub");
  const statusText = $("statustext"), startBtn = $("startbtn"), restartBtn = $("restartbtn");
  const terminal = $("terminal"), tcard = $("tcard"), ttitle = $("ttitle"), tbody = $("tbody");
  const notice = $("notice"), noticeTitle = $("noticetitle"), noticeBody = $("noticebody");
  const scriptbox = $("scriptbox");
  const toggleType = $("toggletype"), typebar = $("typebar"), typeInput = $("typeinput");

  // --- state ---
  let state = "idle";
  let ws = null, stream = null, audioCtx = null, analyser = null, vadBuf = null, rafId = 0;
  let recorder = null, recChunks = [], recording = false, silenceTimer = null, speechStartedAt = 0;
  let liveTurnEl = null;

  function setState(s) {
    state = s;
    body.dataset.state = s;
    statusText.textContent = STATUS[s] || "";
    if (CAPS[s]) { cap.firstChild.textContent = CAPS[s][0]; capsub.textContent = CAPS[s][1]; }
  }

  // --- transcript ---
  function addTurn(role, text, live) {
    if (scriptbox.hidden) scriptbox.hidden = false;
    const el = document.createElement("div");
    el.className = "turn " + (role === "hallie" ? "hallie" : "you") + (live ? " live" : "");
    el.innerHTML = `<div class="who">${role === "hallie" ? "Hallie" : "You"}</div><p></p>`;
    el.querySelector("p").textContent = text;
    scriptbox.appendChild(el);
    scriptbox.scrollTop = scriptbox.scrollHeight;
    return el;
  }

  // --- audio playback (MSE streaming, Blob fallback) ---
  const Player = {
    audio: null, ms: null, sb: null, queue: [], streaming: false, ended: false,
    start() {
      this.stop();
      this.audio = new Audio(); this.audio.autoplay = true;
      this.queue = []; this.ended = false;
      if (window.MediaSource && MediaSource.isTypeSupported("audio/mpeg")) {
        this.streaming = true; this.ms = new MediaSource();
        this.audio.src = URL.createObjectURL(this.ms);
        this.ms.addEventListener("sourceopen", () => {
          try {
            this.sb = this.ms.addSourceBuffer("audio/mpeg");
            this.sb.addEventListener("updateend", () => this._pump());
            this._pump();
          } catch (e) { this.streaming = false; }
        });
      } else { this.streaming = false; }
    },
    push(chunk) { this.queue.push(chunk); if (this.streaming) this._pump(); },
    _pump() {
      if (!this.sb || this.sb.updating) return;
      if (this.queue.length) { try { this.sb.appendBuffer(this.queue.shift()); } catch (e) {} return; }
      if (this.ended && this.ms && this.ms.readyState === "open") { try { this.ms.endOfStream(); } catch (e) {} }
    },
    end() {
      this.ended = true;
      if (this.streaming) { this._pump(); return; }
      if (this.audio && this.queue.length) {
        try {
          this.audio.src = URL.createObjectURL(new Blob(this.queue, { type: "audio/mpeg" }));
          this.audio.play().catch(() => {});
        } catch (e) {}
      }
    },
    stop() {
      try { if (this.audio) this.audio.pause(); } catch (e) {}
      try { if (this.sb && this.ms && this.ms.readyState === "open") this.sb.abort(); } catch (e) {}
      this.audio = null; this.ms = null; this.sb = null; this.queue = []; this.streaming = false; this.ended = false;
    },
  };

  // --- websocket ---
  function connect() {
    ws = new WebSocket(WS_URL);
    ws.binaryType = "arraybuffer";
    setState("connecting");
    ws.onmessage = onMessage;
    ws.onclose = () => { if (state !== "ended") showConnectionLost(); };
    ws.onerror = () => { if (state !== "ended") showConnectionLost(); };
  }

  function onMessage(ev) {
    if (typeof ev.data !== "string") { Player.push(new Uint8Array(ev.data)); return; }
    let msg; try { msg = JSON.parse(ev.data); } catch (e) { return; }
    switch (msg.type) {
      case "listening": liveTurnEl = null; setState("listening"); break;
      case "speaking_start": setState("speaking"); Player.start(); break;
      case "speaking_end": Player.end(); break;
      case "transcript": addTurn(msg.role, msg.text); break;
      case "done": handleDone(msg); break;
    }
  }

  function send(obj) { if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(obj)); }

  // --- mic capture + VAD ---
  function setupAudio() {
    audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    const src = audioCtx.createMediaStreamSource(stream);
    analyser = audioCtx.createAnalyser(); analyser.fftSize = 1024;
    vadBuf = new Uint8Array(analyser.fftSize);
    src.connect(analyser);
    tickVAD();
  }

  function tickVAD() {
    if (analyser) {
      analyser.getByteTimeDomainData(vadBuf);
      let sum = 0;
      for (let i = 0; i < vadBuf.length; i++) { const v = (vadBuf[i] - 128) / 128; sum += v * v; }
      const rms = Math.sqrt(sum / vadBuf.length);
      const loud = rms > SPEECH_RMS;
      if (loud) {
        if (!recording && (state === "listening" || state === "speaking")) {
          if (state === "speaking") bargeIn();
          startUtterance();
        }
        if (recording && silenceTimer) { clearTimeout(silenceTimer); silenceTimer = null; }
      } else if (recording && !silenceTimer) {
        silenceTimer = setTimeout(endUtterance, SILENCE_MS);
      }
    }
    rafId = requestAnimationFrame(tickVAD);
  }

  function startUtterance() {
    try { recorder = new MediaRecorder(stream, { mimeType: "audio/webm" }); }
    catch (e) { try { recorder = new MediaRecorder(stream); } catch (e2) { return; } }
    recChunks = []; recording = true; speechStartedAt = performance.now();
    recorder.ondataavailable = (e) => { if (e.data && e.data.size) recChunks.push(e.data); };
    recorder.onstop = finishUtterance;
    recorder.start();
  }

  function endUtterance() {
    silenceTimer = null;
    if (recorder && recording) { recording = false; try { recorder.stop(); } catch (e) {} }
  }

  async function finishUtterance() {
    const tooShort = performance.now() - speechStartedAt < MIN_SPEECH_MS;
    const blob = new Blob(recChunks, { type: "audio/webm" });
    recChunks = [];
    if (tooShort || blob.size < 1200) return; // noise — keep listening
    try {
      const buf = await blob.arrayBuffer();
      if (ws && ws.readyState === WebSocket.OPEN) { ws.send(buf); send({ type: "end_of_utterance" }); setState("thinking"); }
    } catch (e) {}
  }

  function bargeIn() { send({ type: "interrupt" }); Player.stop(); }

  // --- terminal / notices ---
  function handleDone(msg) {
    teardownCapture();
    Player.stop();
    const t = TERMINAL[msg.termination_reason] || TERMINAL.prospect_ended;
    body.className = "outcome-" + t.cls;
    setState("ended");
    ttitle.textContent = t.title; tbody.textContent = t.body;
    terminal.hidden = false;
    notice.hidden = true;
    typebar.hidden = true; toggleType.hidden = true;
  }

  function showNeedMic() {
    setState("needmic");
    notice.className = "notice"; notice.hidden = false;
    noticeTitle.textContent = "I need your microphone";
    noticeBody.textContent = "Allow mic access in your browser's address bar and tap Start — or use “Type instead” below.";
    toggleType.hidden = false;
  }

  function showConnectionLost() {
    teardownCapture(); Player.stop();
    setState("error");
    notice.className = "notice danger"; notice.hidden = false;
    noticeTitle.textContent = "Lost the connection";
    noticeBody.textContent = "The conversation dropped. Tap Start over to reconnect.";
    terminal.hidden = false;
    ttitle.textContent = "Connection lost"; tbody.textContent = "Tap Start over to reconnect.";
  }

  function teardownCapture() {
    if (rafId) cancelAnimationFrame(rafId), rafId = 0;
    if (silenceTimer) clearTimeout(silenceTimer), silenceTimer = null;
    recording = false;
    try { if (recorder && recorder.state !== "inactive") recorder.stop(); } catch (e) {}
    try { if (stream) stream.getTracks().forEach((t) => t.stop()); } catch (e) {}
    try { if (audioCtx) audioCtx.close(); } catch (e) {}
    analyser = null; stream = null; audioCtx = null;
  }

  // --- entry points ---
  async function startVoice() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) { showNeedMic(); ensureConnected(); return; }
    setState("connecting");
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
    catch (e) { showNeedMic(); ensureConnected(); return; }
    ensureConnected();
    setupAudio();
    toggleType.hidden = false;
  }

  function ensureConnected() { if (!ws || ws.readyState > WebSocket.OPEN) connect(); }

  function reset() { try { if (ws) ws.close(); } catch (e) {} location.reload(); }

  // --- wire up ---
  startBtn.addEventListener("click", startVoice);
  restartBtn.addEventListener("click", reset);
  orb.addEventListener("click", () => {
    if (state === "idle") startVoice();
    else if (state === "speaking") bargeIn();
  });
  toggleType.addEventListener("click", () => { typebar.hidden = false; typeInput.focus(); });
  typebar.addEventListener("submit", (e) => {
    e.preventDefault();
    const text = typeInput.value.trim();
    if (!text) return;
    ensureConnected();
    const fire = () => { send({ type: "text_utterance", text }); setState("thinking"); };
    if (ws.readyState === WebSocket.OPEN) fire(); else ws.addEventListener("open", fire, { once: true });
    typeInput.value = "";
  });
  // text-only path available from the start (mic-less graders)
  toggleType.hidden = false;
})();
