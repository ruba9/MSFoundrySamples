// Genysis voice ticketing agent — browser client
const SAMPLE_RATE = 24000;

const els = {
  status: document.getElementById("status"),
  dot: document.querySelector(".dot"),
  transcript: document.getElementById("transcript"),
  toolList: document.getElementById("toolList"),
  callBtn: document.getElementById("callBtn"),
  muteBtn: document.getElementById("muteBtn"),
  textForm: document.getElementById("textForm"),
  textInput: document.getElementById("textInput"),
};

let ws = null;
let audioCtx = null;
let micStream = null;
let procNode = null;
let sourceNode = null;
let playHead = 0;
let liveSources = [];
let inCall = false;
let micEnabled = false;

// track streaming assistant message element
let agentEl = null;

function setStatus(s, live = false) {
  els.status.textContent = s;
  els.dot.classList.toggle("live", live);
}

function isArabic(text) {
  return /[\u0600-\u06FF]/.test(text || "");
}

function addMessage(who, text) {
  const div = document.createElement("div");
  div.className = `msg ${who}` + (isArabic(text) ? " rtl" : "");
  div.innerHTML = `<span class="who">${who === "user" ? "Caller" : "Genysis"}</span>`;
  const body = document.createElement("span");
  body.textContent = text;
  div.appendChild(body);
  els.transcript.appendChild(div);
  els.transcript.scrollTop = els.transcript.scrollHeight;
  return body;
}

function logTool(text) {
  const li = document.createElement("li");
  li.textContent = text;
  els.toolList.prepend(li);
}

// ---- audio playback ----
function playPCM16(base64) {
  const bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
  const int16 = new Int16Array(bytes.buffer);
  const float32 = new Float32Array(int16.length);
  for (let i = 0; i < int16.length; i++) float32[i] = int16[i] / 0x8000;
  const buf = audioCtx.createBuffer(1, float32.length, SAMPLE_RATE);
  buf.copyToChannel(float32, 0);
  const src = audioCtx.createBufferSource();
  src.buffer = buf;
  src.connect(audioCtx.destination);
  const now = audioCtx.currentTime;
  if (playHead < now) playHead = now;
  src.start(playHead);
  playHead += buf.duration;
  liveSources.push(src);
  src.onended = () => (liveSources = liveSources.filter((s) => s !== src));
}

function stopPlayback() {
  liveSources.forEach((s) => {
    try { s.stop(); } catch (e) {}
  });
  liveSources = [];
  playHead = 0;
}

// ---- mic capture ----
function floatToPCM16Base64(float32) {
  const int16 = new Int16Array(float32.length);
  for (let i = 0; i < float32.length; i++) {
    let s = Math.max(-1, Math.min(1, float32[i]));
    int16[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
  }
  const bytes = new Uint8Array(int16.buffer);
  let bin = "";
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return btoa(bin);
}

async function startCall() {
  audioCtx = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: SAMPLE_RATE });
  if (audioCtx.state === "suspended") await audioCtx.resume();
  micStream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });

  ws = new WebSocket(`ws://${location.host}/ws`);
  ws.onopen = () => setStatus("connecting…");
  ws.onclose = () => { if (inCall) endCall(); };
  ws.onerror = () => setStatus("connection error");
  ws.onmessage = onServerMessage;

  ws.addEventListener("open", () => {
    sourceNode = audioCtx.createMediaStreamSource(micStream);
    procNode = audioCtx.createScriptProcessor(4096, 1, 1);
    sourceNode.connect(procNode);
    procNode.connect(audioCtx.destination);
    procNode.onaudioprocess = (e) => {
      if (!ws || ws.readyState !== WebSocket.OPEN || !micEnabled) return;
      const data = e.inputBuffer.getChannelData(0);
      ws.send(JSON.stringify({ type: "audio", audio: floatToPCM16Base64(data) }));
    };
  });

  inCall = true;
  els.callBtn.textContent = "End call";
  els.callBtn.classList.add("active");
  els.muteBtn.disabled = false;
  setMic(true);
  setStatus("live", true);
}

function setMic(on) {
  micEnabled = on;
  els.muteBtn.textContent = on ? "🎤 Mic on" : "🎤 Mic off";
  els.muteBtn.classList.toggle("on", on);
  if (!on) stopPlayback();
}

function endCall() {
  inCall = false;
  micEnabled = false;
  stopPlayback();
  if (procNode) { procNode.disconnect(); procNode.onaudioprocess = null; }
  if (sourceNode) sourceNode.disconnect();
  if (micStream) micStream.getTracks().forEach((t) => t.stop());
  if (ws && ws.readyState === WebSocket.OPEN) ws.close();
  if (audioCtx) audioCtx.close();
  audioCtx = null; ws = null;
  els.callBtn.textContent = "Start call";
  els.callBtn.classList.remove("active");
  els.muteBtn.disabled = true;
  els.muteBtn.textContent = "🎤 Mic off";
  els.muteBtn.classList.remove("on");
  setStatus("idle");
}

function onServerMessage(ev) {
  const msg = JSON.parse(ev.data);
  switch (msg.type) {
    case "ready":
      setStatus("live", true);
      break;
    case "audio":
      playPCM16(msg.audio);
      break;
    case "user.transcript":
      if (msg.text) addMessage("user", msg.text);
      break;
    case "assistant.delta":
      if (!agentEl) agentEl = addMessage("agent", "");
      agentEl.textContent += msg.text;
      if (isArabic(agentEl.textContent)) agentEl.parentElement.classList.add("rtl");
      els.transcript.scrollTop = els.transcript.scrollHeight;
      break;
    case "assistant.done":
      agentEl = null;
      break;
    case "speech.started":
      stopPlayback();
      break;
    case "tool.start":
      logTool(`▶ ${msg.name}(${JSON.stringify(msg.args)})`);
      break;
    case "tool.result":
      logTool(`✔ ${msg.name} → ${truncate(msg.result, 220)}`);
      break;
    case "error":
      logTool(`⚠ ${JSON.stringify(msg.error)}`);
      break;
  }
}

function truncate(s, n) {
  return s && s.length > n ? s.slice(0, n) + "…" : s;
}

els.callBtn.addEventListener("click", () => (inCall ? endCall() : startCall().catch((e) => {
  setStatus("mic error");
  logTool("⚠ " + e.message);
})));

els.muteBtn.addEventListener("click", () => setMic(!micEnabled));

els.textForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const text = els.textInput.value.trim();
  if (!text) return;
  addMessage("user", text);
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: "text", text }));
  } else {
    logTool("⚠ Start the call first to connect.");
  }
  els.textInput.value = "";
});
