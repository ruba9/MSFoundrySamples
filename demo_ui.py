"""
Genesys Mimic — IT Service Desk Voice Agent Demo

Simulates a Genesys Cloud CX phone call. The browser captures your
microphone audio and streams it through the AudioHook bridge to the
Foundry Realtime API. Foundry handles STT, reasoning, and TTS natively.

This is exactly what happens in production, minus the phone line.
"""

import json
import logging
from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import HTMLResponse

from realtime_voice import handle_realtime_voice
import config

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Genesys Mimic — Foundry Voice Agent")

HTML_PAGE = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Genesys Mimic — IT Service Desk</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: 'Segoe UI', sans-serif; background: #0a0a1a; color: #e0e0e0; height: 100vh; display: flex; flex-direction: column; }

  .header {
    background: linear-gradient(135deg, #1a1a2e, #16213e);
    padding: 16px 24px; display: flex; align-items: center; gap: 16px;
    border-bottom: 1px solid #2a2a4a;
  }
  .header h1 { font-size: 18px; font-weight: 600; color: #fff; }
  .badge { background: rgba(255,255,255,0.1); padding: 4px 12px; border-radius: 12px; font-size: 12px; color: #aaa; }
  .badge.live { background: rgba(40,167,69,0.2); color: #28a745; }

  .main { display: flex; flex: 1; overflow: hidden; }

  .phone-panel {
    flex: 1; display: flex; flex-direction: column; align-items: center;
    justify-content: center; padding: 40px; gap: 24px;
    background: radial-gradient(ellipse at center, #1a1a2e 0%, #0a0a1a 70%);
  }

  .phone-frame {
    width: 340px; background: #1e1e2e; border-radius: 24px; padding: 32px 24px;
    border: 2px solid #2a2a4a; box-shadow: 0 20px 60px rgba(0,0,0,0.5);
    display: flex; flex-direction: column; align-items: center; gap: 20px;
  }

  .caller-info { text-align: center; }
  .caller-info .name { font-size: 20px; font-weight: 600; color: #fff; }
  .caller-info .number { font-size: 14px; color: #888; margin-top: 4px; }
  .caller-info .label { font-size: 11px; color: #5c6bc0; text-transform: uppercase; letter-spacing: 1px; margin-top: 8px; }

  .call-timer { font-size: 28px; font-weight: 300; color: #fff; font-variant-numeric: tabular-nums; }

  .waveform { display: flex; align-items: center; gap: 3px; height: 40px; }
  .waveform .bar {
    width: 4px; background: #5c6bc0; border-radius: 2px;
    animation: wave 0.8s infinite ease-in-out;
  }
  .waveform .bar:nth-child(1) { animation-delay: 0s; height: 8px; }
  .waveform .bar:nth-child(2) { animation-delay: 0.1s; height: 16px; }
  .waveform .bar:nth-child(3) { animation-delay: 0.2s; height: 28px; }
  .waveform .bar:nth-child(4) { animation-delay: 0.15s; height: 20px; }
  .waveform .bar:nth-child(5) { animation-delay: 0.3s; height: 12px; }
  .waveform .bar:nth-child(6) { animation-delay: 0.05s; height: 24px; }
  .waveform .bar:nth-child(7) { animation-delay: 0.25s; height: 14px; }
  .waveform.hidden { visibility: hidden; }
  @keyframes wave { 0%,100% { transform: scaleY(1); } 50% { transform: scaleY(2.2); } }

  .call-status { font-size: 14px; color: #888; text-align: center; min-height: 40px; line-height: 1.4; }

  .transcript-bubble {
    width: 100%; padding: 12px 16px; border-radius: 12px; font-size: 13px;
    min-height: 48px; line-height: 1.4; transition: all 0.3s;
  }
  .transcript-bubble.user { background: rgba(92,107,192,0.15); color: #8e99f3; border: 1px solid rgba(92,107,192,0.3); }
  .transcript-bubble.agent { background: rgba(40,167,69,0.1); color: #81c784; border: 1px solid rgba(40,167,69,0.2); }

  .call-btn {
    width: 64px; height: 64px; border-radius: 50%; border: none; cursor: pointer;
    font-size: 24px; transition: all 0.3s; margin-top: 8px;
  }
  .call-btn.start { background: #28a745; color: #fff; box-shadow: 0 4px 15px rgba(40,167,69,0.4); }
  .call-btn.start:hover { transform: scale(1.05); box-shadow: 0 6px 20px rgba(40,167,69,0.5); }
  .call-btn.end { background: #d13438; color: #fff; box-shadow: 0 4px 15px rgba(209,52,56,0.4); }
  .call-btn.end:hover { transform: scale(1.05); }

  .speaker-label { display: none; align-items: center; gap: 6px; font-size: 12px; color: #81c784; }
  .speaker-label.active { display: flex; }
  .speaker-icon { animation: pulse 0.6s infinite alternate; }
  @keyframes pulse { from { opacity: 0.4; } to { opacity: 1; } }

  .trace-panel {
    width: 420px; background: #111; border-left: 1px solid #2a2a4a;
    overflow-y: auto; flex-shrink: 0; font-family: 'Cascadia Code', 'Consolas', monospace; font-size: 12px;
  }
  .trace-panel h3 { color: #aaa; padding: 16px; font-size: 13px; border-bottom: 1px solid #222; }
  .trace-entry { padding: 10px 16px; border-bottom: 1px solid #1a1a1a; }
  .trace-label { font-size: 10px; font-weight: 600; text-transform: uppercase; margin-bottom: 4px; letter-spacing: 0.5px; }
  .trace-label.genesys { color: #ff6b6b; }
  .trace-label.bridge { color: #ffd93d; }
  .trace-label.foundry { color: #6bcb77; }
  .trace-json { white-space: pre-wrap; word-break: break-all; color: #7a7a9a; font-size: 11px; }

  .flow-bar { display: flex; gap: 0; background: #111; border-bottom: 1px solid #2a2a4a; }
  .flow-step {
    flex: 1; padding: 10px 12px; text-align: center; font-size: 11px; color: #444;
    border-right: 1px solid #2a2a4a; transition: all 0.3s;
  }
  .flow-step:last-child { border-right: none; }
  .flow-step.active { color: #fff; }
  .flow-step.active.caller { background: rgba(74,144,217,0.15); color: #4a90d9; }
  .flow-step.active.genesys { background: rgba(255,107,53,0.15); color: #ff6b35; }
  .flow-step.active.bridge { background: rgba(0,120,212,0.15); color: #0078d4; }
  .flow-step.active.foundry { background: rgba(92,45,145,0.15); color: #b39ddb; }
  .flow-step .step-icon { font-size: 16px; }
  .flow-step .step-label { margin-top: 2px; }
</style>
</head>
<body>
  <div class="header">
    <h1>Genesys Mimic — IT Service Desk Voice Agent</h1>
    <span class="badge live" id="statusBadge">DISCONNECTED</span>
    <span class="badge">AudioHook &#8594; Foundry Realtime API</span>
  </div>

  <div class="flow-bar">
    <div class="flow-step caller" id="flow-caller"><div class="step-icon">&#x1F4DE;</div><div class="step-label">Caller (You)</div></div>
    <div class="flow-step genesys" id="flow-genesys"><div class="step-icon">&#x1F504;</div><div class="step-label">Genesys AudioHook</div></div>
    <div class="flow-step bridge" id="flow-bridge"><div class="step-icon">&#x1F310;</div><div class="step-label">Audio Bridge</div></div>
    <div class="flow-step foundry" id="flow-foundry"><div class="step-icon">&#x1F916;</div><div class="step-label">Foundry Realtime</div></div>
  </div>

  <div class="main">
    <div class="phone-panel">
      <div class="phone-frame">
        <div class="caller-info">
          <div class="name">IT Service Desk</div>
          <div class="number">+1 (800) 555-HELP</div>
          <div class="label">Genesys Cloud CX (Simulated)</div>
        </div>
        <div class="call-timer" id="callTimer">00:00</div>
        <div class="waveform hidden" id="waveform">
          <div class="bar"></div><div class="bar"></div><div class="bar"></div>
          <div class="bar"></div><div class="bar"></div><div class="bar"></div><div class="bar"></div>
        </div>
        <div class="call-status" id="callStatus">Press the green button to start a call.<br/>Your mic streams audio to Foundry via AudioHook.</div>
        <div class="transcript-bubble user" id="userTranscript" style="display:none;"></div>
        <div class="transcript-bubble agent" id="agentTranscript" style="display:none;"></div>
        <div class="speaker-label" id="speakerLabel"><span class="speaker-icon">&#x1F50A;</span> Agent speaking...</div>
        <button class="call-btn start" id="callBtn" onclick="toggleCall()">&#x1F4DE;</button>
      </div>
    </div>

    <div class="trace-panel">
      <h3>AudioHook Message Trace</h3>
      <div id="traceLog">
        <div class="trace-entry">
          <div class="trace-label bridge">System</div>
          <div class="trace-json">Ready. Start a call to see the full\nGenesys AudioHook flow in real time.</div>
        </div>
      </div>
    </div>
  </div>

<script>
  let ws = null, audioContext = null, mediaStream = null, scriptProcessor = null;
  let isInCall = false, timerInterval = null, callSeconds = 0;

  function addTrace(type, label, data) {
    const e = document.createElement('div');
    e.className = 'trace-entry';
    e.innerHTML = '<div class="trace-label '+type+'">'+label+'</div><div class="trace-json">'+JSON.stringify(data,null,2)+'</div>';
    document.getElementById('traceLog').insertBefore(e, document.getElementById('traceLog').firstChild);
  }

  function highlightFlow(s) {
    document.querySelectorAll('.flow-step').forEach(el => el.classList.remove('active'));
    if (s) document.getElementById('flow-'+s)?.classList.add('active');
  }

  function updateTimer() {
    callSeconds++;
    document.getElementById('callTimer').textContent =
      String(Math.floor(callSeconds/60)).padStart(2,'0') + ':' + String(callSeconds%60).padStart(2,'0');
  }

  async function toggleCall() { isInCall ? endCall() : await startCall(); }

  async function startCall() {
    try {
      mediaStream = await navigator.mediaDevices.getUserMedia({ audio: { sampleRate: 24000, channelCount: 1 } });
      audioContext = new AudioContext({ sampleRate: 24000 });
      const source = audioContext.createMediaStreamSource(mediaStream);
      scriptProcessor = audioContext.createScriptProcessor(4096, 1, 1);
      source.connect(scriptProcessor);
      scriptProcessor.connect(audioContext.destination);

      ws = new WebSocket('ws://'+window.location.host+'/ws/realtime-voice');

      ws.onopen = () => {
        isInCall = true;
        document.getElementById('callBtn').className = 'call-btn end';
        document.getElementById('callBtn').innerHTML = '&#x1F4F5;';
        document.getElementById('waveform').classList.remove('hidden');
        document.getElementById('statusBadge').textContent = 'LIVE';
        document.getElementById('callStatus').textContent = 'Connected. Speak your IT issue...';
        callSeconds = 0;
        timerInterval = setInterval(updateTimer, 1000);
        highlightFlow('genesys');
        addTrace('genesys','AudioHook WebSocket opened',{protocol:'wss://',audio:'PCM16 24kHz mono'});
      };

      ws.onmessage = (ev) => handleMsg(JSON.parse(ev.data));
      ws.onclose = () => endCall();
      ws.onerror = () => { document.getElementById('callStatus').textContent='Connection failed.'; endCall(); };

      scriptProcessor.onaudioprocess = (e) => {
        if (!isInCall || !ws || ws.readyState !== 1) return;
        const inp = e.inputBuffer.getChannelData(0);
        const pcm = new Int16Array(inp.length);
        for (let i=0;i<inp.length;i++) pcm[i]=Math.max(-32768,Math.min(32767,inp[i]*32768));
        const b = new Uint8Array(pcm.buffer);
        let s=''; for(let i=0;i<b.length;i++) s+=String.fromCharCode(b[i]);
        ws.send(JSON.stringify({type:'audio',data:btoa(s)}));
        highlightFlow('bridge');
      };
    } catch(err) {
      document.getElementById('callStatus').textContent = 'Mic error: '+err.message;
    }
  }

  function endCall() {
    isInCall = false;
    if (timerInterval) { clearInterval(timerInterval); timerInterval=null; }
    if (scriptProcessor) { scriptProcessor.disconnect(); scriptProcessor=null; }
    if (mediaStream) { mediaStream.getTracks().forEach(t=>t.stop()); mediaStream=null; }
    if (audioContext && audioContext.state!=='closed') { audioContext.close(); audioContext=null; }
    if (ws && ws.readyState===1) ws.close();
    ws=null;
    document.getElementById('callBtn').className='call-btn start';
    document.getElementById('callBtn').innerHTML='&#x1F4DE;';
    document.getElementById('waveform').classList.add('hidden');
    document.getElementById('statusBadge').textContent='DISCONNECTED';
    document.getElementById('callStatus').textContent='Call ended. Press green to call again.';
    document.getElementById('speakerLabel').classList.remove('active');
    document.getElementById('userTranscript').style.display='none';
    document.getElementById('agentTranscript').style.display='none';
    highlightFlow(null);
    addTrace('genesys','AudioHook closed',{reason:'Call ended'});
  }

  function handleMsg(m) {
    switch(m.type) {
      case 'status':
        document.getElementById('callStatus').textContent=m.message;
        addTrace('bridge','Status',{message:m.message});
        break;
      case 'audio':
        highlightFlow('foundry');
        document.getElementById('speakerLabel').classList.add('active');
        playChunk(m.data);
        break;
      case 'transcript':
        if(m.role==='user'){
          document.getElementById('userTranscript').textContent='You: '+m.text;
          document.getElementById('userTranscript').style.display='block';
          highlightFlow('caller');
          addTrace('foundry','Whisper STT',{text:m.text});
        } else {
          document.getElementById('agentTranscript').textContent='Agent: '+m.text;
          document.getElementById('agentTranscript').style.display='block';
          highlightFlow('foundry');
          addTrace('foundry','Agent response',{text:m.text});
        }
        break;
      case 'transcript_delta':
        document.getElementById('callStatus').textContent=m.text;
        break;
      case 'speak_text':
        document.getElementById('speakerLabel').classList.add('active');
        const u=new SpeechSynthesisUtterance(m.text.replace(/[*#|_`]/g,''));
        u.lang='en-US';
        u.onend=()=>document.getElementById('speakerLabel').classList.remove('active');
        speechSynthesis.speak(u);
        break;
      case 'turn_complete':
        document.getElementById('speakerLabel').classList.remove('active');
        document.getElementById('callStatus').textContent='Listening...';
        highlightFlow('caller');
        addTrace('bridge','Turn complete',{next:'Waiting for caller'});
        break;
      case 'error':
        document.getElementById('callStatus').textContent='Error: '+m.message;
        addTrace('bridge','Error',{error:m.message});
        break;
    }
  }

  function playChunk(b64) {
    if(!audioContext||audioContext.state==='closed') audioContext=new AudioContext({sampleRate:24000});
    const bin=atob(b64), bytes=new Uint8Array(bin.length);
    for(let i=0;i<bin.length;i++) bytes[i]=bin.charCodeAt(i);
    const pcm=new Int16Array(bytes.buffer), f=new Float32Array(pcm.length);
    for(let i=0;i<pcm.length;i++) f[i]=pcm[i]/32768;
    const buf=audioContext.createBuffer(1,f.length,24000);
    buf.getChannelData(0).set(f);
    const src=audioContext.createBufferSource();
    src.buffer=buf; src.connect(audioContext.destination); src.start();
  }
</script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
async def home():
    return HTML_PAGE


@app.get("/api/status")
async def status():
    return {"status": "running", "mock_mode": config.MOCK_MODE, "endpoint": config.FOUNDRY_ENDPOINT or "(not set)"}


@app.websocket("/ws/realtime-voice")
async def realtime_voice_ws(websocket: WebSocket):
    await handle_realtime_voice(websocket)
