"""
Demo Web UI & Server

Provides a browser-based chat UI that shows the full Genesys → Middleware → Foundry
message flow with a trace panel showing payloads at each hop.
"""

import json
import logging
from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import HTMLResponse, JSONResponse

from genesys_simulator import GenesysSimulator
from middleware import process_message, cleanup_conversation
from realtime_voice import handle_realtime_voice
import config

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Genesys ↔ Foundry Agent Demo")
simulator = GenesysSimulator()

HTML_PAGE = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Genesys ↔ Azure AI Foundry Agent Demo</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: 'Segoe UI', sans-serif; background: #f0f2f5; height: 100vh; display: flex; flex-direction: column; }

  .header {
    background: linear-gradient(135deg, #0078d4, #004578);
    color: white; padding: 16px 24px; display: flex; align-items: center; gap: 16px;
  }
  .header h1 { font-size: 18px; font-weight: 600; }
  .header .badge { background: rgba(255,255,255,0.2); padding: 4px 12px; border-radius: 12px; font-size: 12px; }
  .mode-badge { background: #ff8c00 !important; }

  .main { display: flex; flex: 1; overflow: hidden; }

  /* Architecture diagram panel */
  .arch-panel {
    width: 280px; background: white; border-right: 1px solid #e0e0e0; padding: 20px;
    overflow-y: auto; flex-shrink: 0;
  }
  .arch-panel h3 { font-size: 14px; color: #333; margin-bottom: 16px; }
  .flow-step {
    padding: 12px; margin-bottom: 8px; border-radius: 8px; border: 2px solid #e0e0e0;
    font-size: 13px; transition: all 0.3s;
  }
  .flow-step.active { border-color: #0078d4; background: #f0f7ff; }
  .flow-step .label { font-weight: 600; color: #333; }
  .flow-step .desc { color: #666; font-size: 11px; margin-top: 4px; }
  .flow-arrow { text-align: center; color: #999; font-size: 18px; margin: 4px 0; }

  /* Chat panel */
  .chat-panel { flex: 1; display: flex; flex-direction: column; }
  .chat-header {
    background: white; padding: 12px 20px; border-bottom: 1px solid #e0e0e0;
    display: flex; align-items: center; gap: 12px;
  }
  .chat-header .avatar {
    width: 36px; height: 36px; border-radius: 50%; background: #0078d4;
    display: flex; align-items: center; justify-content: center; color: white; font-size: 16px;
  }
  .chat-header .info .name { font-weight: 600; font-size: 14px; }
  .chat-header .info .status { font-size: 12px; color: #28a745; }

  .messages { flex: 1; overflow-y: auto; padding: 20px; display: flex; flex-direction: column; gap: 12px; min-height: 0; }
  .message {
    max-width: 70%; padding: 10px 16px; border-radius: 16px; font-size: 14px;
    line-height: 1.5; animation: fadeIn 0.3s;
  }
  @keyframes fadeIn { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: translateY(0); } }
  .message.customer { align-self: flex-end; background: #0078d4; color: white; border-bottom-right-radius: 4px; }
  .message.bot { align-self: flex-start; background: white; color: #333; border: 1px solid #e0e0e0; border-bottom-left-radius: 4px; }
  .message.system { align-self: center; background: #fff3cd; color: #856404; font-size: 12px; border-radius: 8px; }
  .typing { align-self: flex-start; background: white; border: 1px solid #e0e0e0; border-radius: 16px; padding: 10px 16px; }
  .typing span { display: inline-block; width: 8px; height: 8px; background: #999; border-radius: 50%; margin: 0 2px;
    animation: bounce 1.4s infinite; }
  .typing span:nth-child(2) { animation-delay: 0.2s; }
  .typing span:nth-child(3) { animation-delay: 0.4s; }
  @keyframes bounce { 0%,80%,100% { transform: translateY(0); } 40% { transform: translateY(-6px); } }

  .input-area {
    background: white; padding: 16px 20px; border-top: 1px solid #e0e0e0;
    display: flex; gap: 12px; flex-shrink: 0; position: relative; z-index: 10;
  }
  .input-area input {
    flex: 1; padding: 10px 16px; border: 1px solid #ddd; border-radius: 24px;
    font-size: 14px; outline: none;
  }
  .input-area input:focus { border-color: #0078d4; }
  .input-area button {
    background: #0078d4; color: white; border: none; border-radius: 24px;
    padding: 10px 24px; cursor: pointer; font-size: 14px; font-weight: 600;
  }
  .input-area button:hover { background: #106ebe; }
  .input-area button:disabled { background: #ccc; cursor: not-allowed; }

  /* Trace panel */
  .trace-panel {
    width: 380px; background: #1e1e1e; color: #d4d4d4; border-left: 1px solid #333;
    overflow-y: auto; flex-shrink: 0; font-family: 'Cascadia Code', 'Consolas', monospace; font-size: 12px;
  }
  .trace-panel h3 { color: #fff; padding: 16px; font-size: 13px; border-bottom: 1px solid #333; }
  .trace-entry { padding: 12px 16px; border-bottom: 1px solid #2d2d2d; }
  .trace-entry .trace-label {
    font-size: 11px; font-weight: 600; text-transform: uppercase; margin-bottom: 6px;
  }
  .trace-label.genesys { color: #ff6b6b; }
  .trace-label.middleware { color: #ffd93d; }
  .trace-label.foundry { color: #6bcb77; }
  .trace-json { white-space: pre-wrap; word-break: break-all; color: #9cdcfe; }

  .quick-actions { padding: 8px 20px; background: white; border-top: 1px solid #eee; display: flex; gap: 8px; flex-wrap: wrap; position: relative; z-index: 10; }
  .quick-btn {
    padding: 6px 14px; border: 1px solid #ddd; border-radius: 16px; background: #f8f9fa;
    cursor: pointer; font-size: 12px; color: #555; position: relative; z-index: 10;
  }
  .quick-btn:hover { background: #e9ecef; border-color: #0078d4; color: #0078d4; }

  /* Channel toggle */
  .channel-toggle {
    display: flex; gap: 0; background: white; border-bottom: 1px solid #e0e0e0;
  }
  .channel-btn {
    flex: 1; padding: 10px; border: none; background: #f8f9fa; cursor: pointer;
    font-size: 13px; font-weight: 600; color: #666; transition: all 0.2s;
    border-bottom: 3px solid transparent;
  }
  .channel-btn.active { background: white; color: #0078d4; border-bottom-color: #0078d4; }
  .channel-btn:hover:not(.active) { background: #e9ecef; }

  /* Voice UI */
  .voice-area { display: none; flex-direction: column; align-items: center; padding: 40px 20px; gap: 20px; flex: 1; }
  .voice-area.visible { display: flex; }
  .mic-btn {
    width: 80px; height: 80px; border-radius: 50%; border: none; cursor: pointer;
    font-size: 32px; transition: all 0.3s; position: relative;
    background: #0078d4; color: white; box-shadow: 0 4px 15px rgba(0,120,212,0.3);
  }
  .mic-btn:hover { transform: scale(1.05); box-shadow: 0 6px 20px rgba(0,120,212,0.4); }
  .mic-btn.recording {
    background: #d13438; animation: pulse 1.5s infinite;
    box-shadow: 0 4px 15px rgba(209,52,56,0.4);
  }
  @keyframes pulse { 0%,100% { box-shadow: 0 0 0 0 rgba(209,52,56,0.4); } 50% { box-shadow: 0 0 0 20px rgba(209,52,56,0); } }
  .voice-status { font-size: 14px; color: #666; text-align: center; min-height: 20px; }
  .voice-transcript {
    width: 100%; max-width: 400px; min-height: 60px; padding: 12px 16px;
    background: #f8f9fa; border-radius: 12px; font-size: 14px; color: #333;
    text-align: center; border: 1px solid #e0e0e0;
  }
  .voice-waveform {
    display: flex; align-items: center; gap: 3px; height: 40px;
  }
  .voice-waveform .bar {
    width: 4px; background: #0078d4; border-radius: 2px;
    animation: wave 0.8s infinite ease-in-out;
  }
  .voice-waveform .bar:nth-child(1) { animation-delay: 0s; height: 10px; }
  .voice-waveform .bar:nth-child(2) { animation-delay: 0.1s; height: 20px; }
  .voice-waveform .bar:nth-child(3) { animation-delay: 0.2s; height: 30px; }
  .voice-waveform .bar:nth-child(4) { animation-delay: 0.3s; height: 20px; }
  .voice-waveform .bar:nth-child(5) { animation-delay: 0.4s; height: 10px; }
  .voice-waveform .bar:nth-child(6) { animation-delay: 0.1s; height: 25px; }
  .voice-waveform .bar:nth-child(7) { animation-delay: 0.3s; height: 15px; }
  @keyframes wave { 0%,100% { transform: scaleY(1); } 50% { transform: scaleY(2.5); } }
  .voice-waveform.hidden { display: none; }
  .speaker-indicator {
    display: none; align-items: center; gap: 8px; font-size: 13px; color: #28a745;
  }
  .speaker-indicator.active { display: flex; }
  .speaker-icon { animation: speakerPulse 0.6s infinite alternate; }
  @keyframes speakerPulse { from { opacity: 0.5; } to { opacity: 1; } }
</style>
</head>
<body>
  <div class="header">
    <h1>IT Service Desk — Level 1 Support Agent</h1>
    <span class="badge" id="modeBadge">LIVE MODE</span>
    <span class="badge">Genesys ↔ Foundry Integration</span>
  </div>

  <div class="main">
    <!-- Architecture flow -->
    <div class="arch-panel">
      <h3>Message Flow</h3>
      <div class="flow-step" id="step-customer"><div class="label">👤 Employee</div><div class="desc">Reports IT issue via Genesys chat</div></div>
      <div class="flow-arrow">↓</div>
      <div class="flow-step" id="step-genesys"><div class="label">📞 Genesys Cloud</div><div class="desc">Bot Connector routes to IT agent</div></div>
      <div class="flow-arrow">↓</div>
      <div class="flow-step" id="step-middleware"><div class="label">🔄 Middleware API</div><div class="desc">Session mgmt, ticket creation</div></div>
      <div class="flow-arrow">↓</div>
      <div class="flow-step" id="step-foundry"><div class="label">🤖 L1 Support Agent</div><div class="desc">Diagnoses, resolves, or escalates</div></div>
      <div class="flow-arrow">↓</div>
      <div class="flow-step" id="step-response"><div class="label">🎫 Resolution</div><div class="desc">Fix applied or ticket escalated to L2</div></div>
    </div>

    <!-- Chat -->
    <div class="chat-panel">
      <div class="chat-header">
        <div class="avatar">IT</div>
        <div class="info">
          <div class="name">IT Service Desk — Level 1 Agent</div>
          <div class="status" id="botStatus">● Online</div>
        </div>
      </div>

      <!-- Channel toggle -->
      <div class="channel-toggle">
        <button class="channel-btn active" id="chatTabBtn" onclick="switchChannel('chat')">💬 Web Chat</button>
        <button class="channel-btn" id="voiceTabBtn" onclick="switchChannel('voice')">📞 Voice (IVR via Genesys ASR)</button>
        <button class="channel-btn" id="rtVoiceTabBtn" onclick="switchChannel('rtvoice')">🎙 Voice (Foundry Real-Time)</button>
      </div>

      <!-- Chat messages -->
      <div class="messages" id="messages">
        <div class="message bot">Hello! I'm your IT Support assistant. I can help with password resets, VPN issues, software requests, hardware problems, and more. What can I help you with today?</div>
      </div>

      <!-- Voice UI (hidden by default) -->
      <div class="voice-area" id="voiceArea">
        <div style="font-size:13px; color:#999; margin-bottom:8px;">Simulates Genesys IVR: Caller speaks → ASR (speech-to-text) → Foundry Agent → TTS (text-to-speech)</div>
        <div class="voice-waveform hidden" id="waveform">
          <div class="bar"></div><div class="bar"></div><div class="bar"></div>
          <div class="bar"></div><div class="bar"></div><div class="bar"></div><div class="bar"></div>
        </div>
        <button class="mic-btn" id="micBtn" onclick="toggleVoiceForChannel()">🎤</button>
        <div class="voice-status" id="voiceStatus">Click the microphone and speak your IT issue</div>
        <div class="voice-transcript" id="voiceTranscript">Your speech will appear here...</div>
        <div class="speaker-indicator" id="speakerIndicator">
          <span class="speaker-icon">🔊</span> Agent is speaking...
        </div>
      </div>

      <div class="quick-actions" id="quickActions">
        <button class="quick-btn" onclick="sendQuick('I need to reset my password')">🔑 Password Reset</button>
        <button class="quick-btn" onclick="sendQuick('My VPN is not connecting')">🌐 VPN Issue</button>
        <button class="quick-btn" onclick="sendQuick('I need to install new software')">📦 Software Request</button>
        <button class="quick-btn" onclick="sendQuick('My laptop is very slow and keeps freezing')">💻 Hardware Issue</button>
        <button class="quick-btn" onclick="sendQuick('Outlook is not syncing my emails')">📧 Email Problem</button>
        <button class="quick-btn" onclick="sendQuick('Check my ticket status')">📋 Ticket Status</button>
        <button class="quick-btn" onclick="sendQuick('I want to speak to a human agent')">🧑 Escalate to L2</button>
      </div>
      <div class="input-area" id="inputArea">
        <input type="text" id="userInput" placeholder="Type your message..." onkeypress="if(event.key==='Enter')sendMessage()">
        <button onclick="sendMessage()" id="sendBtn">Send</button>
      </div>
    </div>

    <!-- Trace panel -->
    <div class="trace-panel">
      <h3>🔍 API Message Trace</h3>
      <div id="traceLog">
        <div class="trace-entry">
          <div class="trace-label middleware">System</div>
          <div class="trace-json">Waiting for messages...\nSend a message to see the full\nGenesys → Middleware → Foundry\npayload flow.</div>
        </div>
      </div>
    </div>
  </div>

<script>
  let conversationId = null;
  let sending = false;

  async function initConversation() {
    const resp = await fetch('/api/conversation', { method: 'POST' });
    const data = await resp.json();
    conversationId = data.conversation_id;
    addTrace('genesys', 'New Conversation', data);
  }

  function addMessage(text, role) {
    const el = document.createElement('div');
    el.className = 'message ' + role;
    el.textContent = text;
    document.getElementById('messages').appendChild(el);
    document.getElementById('messages').scrollTop = 999999;
  }

  function showTyping() {
    const el = document.createElement('div');
    el.className = 'typing';
    el.id = 'typingIndicator';
    el.innerHTML = '<span></span><span></span><span></span>';
    document.getElementById('messages').appendChild(el);
    document.getElementById('messages').scrollTop = 999999;
  }

  function hideTyping() {
    const el = document.getElementById('typingIndicator');
    if (el) el.remove();
  }

  function highlightStep(stepId) {
    document.querySelectorAll('.flow-step').forEach(s => s.classList.remove('active'));
    document.getElementById(stepId)?.classList.add('active');
  }

  function addTrace(type, label, data) {
    const entry = document.createElement('div');
    entry.className = 'trace-entry';
    entry.innerHTML = '<div class="trace-label ' + type + '">' + label + '</div>' +
      '<div class="trace-json">' + JSON.stringify(data, null, 2) + '</div>';
    const log = document.getElementById('traceLog');
    log.insertBefore(entry, log.firstChild);
  }

  async function sendMessage() {
    const input = document.getElementById('userInput');
    const text = input.value.trim();
    if (!text || sending) return;

    sending = true;
    document.getElementById('sendBtn').disabled = true;
    input.value = '';

    if (!conversationId) await initConversation();

    addMessage(text, 'customer');
    highlightStep('step-customer');

    await new Promise(r => setTimeout(r, 300));
    highlightStep('step-genesys');

    showTyping();

    try {
      const resp = await fetch('/api/message', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ conversation_id: conversationId, text: text }),
      });
      const data = await resp.json();

      addTrace('genesys', '→ Bot Connector Request', data.trace.genesys_request);

      await new Promise(r => setTimeout(r, 200));
      highlightStep('step-middleware');
      addTrace('middleware', '→ Middleware Processing', { conversationId: conversationId, threadMapping: 'active' });

      await new Promise(r => setTimeout(r, 200));
      highlightStep('step-foundry');
      addTrace('foundry', '→ Foundry Agent Response', { agentReply: data.trace.foundry_response });

      await new Promise(r => setTimeout(r, 200));
      highlightStep('step-response');
      addTrace('genesys', '← Bot Connector Response', data.trace.genesys_response);

      hideTyping();

      if (data.response.type === 'Transfer') {
        addMessage(data.response.text, 'bot');
        addMessage('🔄 Transferring to live agent...', 'system');
        document.getElementById('botStatus').textContent = '● Transferred to Agent';
        document.getElementById('botStatus').style.color = '#ff8c00';
      } else if (data.response.type === 'Disconnect') {
        addMessage(data.response.text, 'bot');
        addMessage('Session ended', 'system');
      } else {
        addMessage(data.response.text, 'bot');
      }
    } catch (err) {
      hideTyping();
      addMessage('Error: ' + err.message, 'system');
      addTrace('middleware', 'Error', { error: err.message });
    }

    sending = false;
    document.getElementById('sendBtn').disabled = false;
    input.focus();
  }

  function sendQuick(text) {
    document.getElementById('userInput').value = text;
    sendMessage();
  }

  // Check mode
  fetch('/api/status').then(r => r.json()).then(d => {
    if (d.mock_mode) {
      document.getElementById('modeBadge').textContent = 'MOCK MODE';
      document.getElementById('modeBadge').classList.add('mode-badge');
    }
  });

  // ==================== VOICE MODE ====================
  let currentChannel = 'chat';
  let recognition = null;
  let isRecording = false;
  const synth = window.speechSynthesis;

  // Flow step descriptions for each channel
  const flowDescriptions = {
    chat: {
      customer: { label: '👤 Employee', desc: 'Reports IT issue via Genesys chat' },
      genesys:  { label: '📞 Genesys Cloud', desc: 'Bot Connector routes to IT agent' },
      middleware: { label: '🔄 Middleware API', desc: 'Session mgmt, ticket creation' },
      foundry: { label: '🤖 L1 Support Agent', desc: 'Diagnoses, resolves, or escalates' },
      response: { label: '🎫 Resolution', desc: 'Fix applied or ticket escalated to L2' },
    },
    voice: {
      customer: { label: '🎤 Caller', desc: 'Speaks IT issue via phone/IVR' },
      genesys:  { label: '📞 Genesys Cloud', desc: 'ASR converts speech → text' },
      middleware: { label: '🔄 Middleware API', desc: 'Routes text to Foundry agent' },
      foundry: { label: '🤖 L1 Support Agent', desc: 'Processes text, generates reply' },
      response: { label: '🔊 Voice Response', desc: 'TTS converts text → speech to caller' },
    },
    rtvoice: {
      customer: { label: '🎤 Caller', desc: 'Speaks via phone — audio streamed live' },
      genesys:  { label: '📞 Genesys AudioHook', desc: 'Streams raw audio via WebSocket' },
      middleware: { label: '🔄 Audio Bridge', desc: 'Forwards audio stream to Foundry' },
      foundry: { label: '🤖 Foundry Voice Agent', desc: 'Real-time STT + LLM + TTS (native)' },
      response: { label: '🔊 Audio Stream Back', desc: 'Agent voice streamed back to caller' },
    }
  };

  function switchChannel(channel) {
    currentChannel = channel;
    document.getElementById('chatTabBtn').classList.toggle('active', channel === 'chat');
    document.getElementById('voiceTabBtn').classList.toggle('active', channel === 'voice');
    document.getElementById('rtVoiceTabBtn').classList.toggle('active', channel === 'rtvoice');

    document.getElementById('messages').style.display = channel === 'chat' ? 'flex' : 'none';
    document.getElementById('inputArea').style.display = channel === 'chat' ? 'flex' : 'none';
    document.getElementById('quickActions').style.display = channel === 'chat' ? 'flex' : 'none';

    const voiceArea = document.getElementById('voiceArea');
    if (channel === 'voice' || channel === 'rtvoice') {
      voiceArea.classList.add('visible');
      if (channel === 'rtvoice') {
        document.getElementById('voiceStatus').textContent = 'Real-Time Voice: Audio streams directly to Foundry Agent (native STT+LLM+TTS)';
      } else {
        document.getElementById('voiceStatus').textContent = 'Click the microphone and speak your IT issue';
      }
    } else {
      voiceArea.classList.remove('visible');
      stopRecording();
    }

    // Update flow diagram labels
    const desc = flowDescriptions[channel];
    for (const [key, val] of Object.entries(desc)) {
      const step = document.getElementById('step-' + key);
      if (step) {
        step.querySelector('.label').textContent = val.label;
        step.querySelector('.desc').textContent = val.desc;
      }
    }
  }

  function toggleVoice() {
    if (isRecording) {
      stopRecording();
    } else {
      startRecording();
    }
  }

  function startRecording() {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      document.getElementById('voiceStatus').textContent = 'Speech recognition not supported in this browser. Use Chrome or Edge.';
      return;
    }

    recognition = new SpeechRecognition();
    recognition.lang = 'en-US';
    recognition.interimResults = true;
    recognition.continuous = false;

    recognition.onstart = () => {
      isRecording = true;
      document.getElementById('micBtn').classList.add('recording');
      document.getElementById('micBtn').textContent = '⏹';
      document.getElementById('voiceStatus').textContent = 'Listening... speak your IT issue';
      document.getElementById('voiceTranscript').textContent = '';
      document.getElementById('waveform').classList.remove('hidden');
      highlightStep('step-customer');
      addTrace('genesys', '🎤 Voice Session Started', { channel: 'voice', asrEngine: 'Genesys ASR (simulated via Web Speech API)' });
    };

    recognition.onresult = (event) => {
      let transcript = '';
      for (let i = 0; i < event.results.length; i++) {
        transcript += event.results[i][0].transcript;
      }
      document.getElementById('voiceTranscript').textContent = transcript;
    };

    recognition.onend = () => {
      isRecording = false;
      document.getElementById('micBtn').classList.remove('recording');
      document.getElementById('micBtn').textContent = '🎤';
      document.getElementById('waveform').classList.add('hidden');

      const transcript = document.getElementById('voiceTranscript').textContent.trim();
      if (transcript && transcript !== 'Your speech will appear here...') {
        processVoiceMessage(transcript);
      } else {
        document.getElementById('voiceStatus').textContent = 'No speech detected. Click the microphone and try again.';
      }
    };

    recognition.onerror = (event) => {
      isRecording = false;
      document.getElementById('micBtn').classList.remove('recording');
      document.getElementById('micBtn').textContent = '🎤';
      document.getElementById('waveform').classList.add('hidden');
      document.getElementById('voiceStatus').textContent = 'Error: ' + event.error + '. Please try again.';
    };

    recognition.start();
  }

  function stopRecording() {
    if (recognition && isRecording) {
      recognition.stop();
    }
  }

  async function processVoiceMessage(spokenText) {
    document.getElementById('voiceStatus').textContent = 'Processing your request...';
    document.getElementById('micBtn').disabled = true;

    // Show in chat too
    addMessage('[Voice] ' + spokenText, 'customer');

    if (!conversationId) await initConversation();

    // Trace differs based on channel
    highlightStep('step-genesys');
    if (currentChannel === 'rtvoice') {
      addTrace('genesys', '🎤 Audio Stream → Genesys AudioHook', {
        protocol: 'WebSocket (wss://)',
        audioFormat: 'PCM 16-bit, 16kHz mono',
        genesysFeature: 'AudioHook Integration',
        flow: 'Audio streamed directly — no intermediate text'
      });
      await new Promise(r => setTimeout(r, 200));
      highlightStep('step-middleware');
      addTrace('middleware', '🔄 Audio Bridge → Foundry Real-Time API', {
        endpoint: '/realtime',
        protocol: 'WebSocket',
        model: 'gpt-5 (voice-enabled)',
        processing: 'Foundry handles STT + LLM + TTS natively',
        transcription: spokenText
      });
    } else {
      addTrace('genesys', '🎤 ASR → Text (Genesys Speech-to-Text)', {
        spokenInput: spokenText,
        confidence: 0.94,
        language: 'en-US',
        asrEngine: 'Genesys Cloud ASR'
      });
      await new Promise(r => setTimeout(r, 300));
      highlightStep('step-middleware');
    }

    try {
      const resp = await fetch('/api/message', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ conversation_id: conversationId, text: spokenText }),
      });
      const data = await resp.json();

      addTrace('middleware', '→ Middleware Processing', {
        inputChannel: 'voice',
        conversationId: conversationId,
        textForwarded: spokenText
      });

      await new Promise(r => setTimeout(r, 200));
      highlightStep('step-foundry');
      addTrace('foundry', '→ Foundry Agent Response', { agentReply: data.trace.foundry_response });

      await new Promise(r => setTimeout(r, 200));
      highlightStep('step-response');

      const replyText = data.response.text;

      // Trace: TTS
      if (currentChannel === 'rtvoice') {
        addTrace('foundry', '🔊 Foundry Native Voice Response', {
          mode: 'Real-Time Audio Stream',
          processing: 'STT → LLM → TTS all inside Foundry',
          latency: '~300ms first-byte',
          voice: 'Azure Neural Voice (alloy)',
          textGenerated: replyText.substring(0, 80) + '...'
        });
      } else {
        addTrace('genesys', '🔊 Text → Speech (Genesys TTS)', {
          textToSpeak: replyText.substring(0, 100) + '...',
          ttsEngine: 'Genesys Cloud TTS',
          voice: 'en-US-Neural'
        });
      }

      // Show in chat
      addMessage('[Voice] ' + replyText, 'bot');

      if (data.response.type === 'Transfer') {
        addMessage('🔄 Transferring call to live agent...', 'system');
        document.getElementById('voiceStatus').textContent = 'Transferring to Level 2 support...';
      } else {
        // Speak the response using browser TTS (simulating Genesys TTS)
        document.getElementById('voiceStatus').textContent = 'Agent is responding...';
        await speakResponse(replyText);
        document.getElementById('voiceStatus').textContent = 'Click the microphone to continue the conversation';
      }
    } catch (err) {
      document.getElementById('voiceStatus').textContent = 'Error: ' + err.message;
      addTrace('middleware', 'Error', { error: err.message });
    }

    document.getElementById('micBtn').disabled = false;
  }

  function speakResponse(text) {
    return new Promise((resolve) => {
      // Strip markdown-style formatting for cleaner speech
      const cleanText = text.replace(/[*#|_`]/g, '').replace(/\n+/g, '. ').replace(/\s+/g, ' ');

      const utterance = new SpeechSynthesisUtterance(cleanText);
      utterance.lang = 'en-US';
      utterance.rate = 1.0;
      utterance.pitch = 1.0;

      // Pick a good voice if available
      const voices = synth.getVoices();
      const preferred = voices.find(v => v.name.includes('Microsoft') && v.lang.startsWith('en'));
      if (preferred) utterance.voice = preferred;

      const indicator = document.getElementById('speakerIndicator');

      utterance.onstart = () => { indicator.classList.add('active'); };
      utterance.onend = () => { indicator.classList.remove('active'); resolve(); };
      utterance.onerror = () => { indicator.classList.remove('active'); resolve(); };

      synth.speak(utterance);
    });
  }

  // Preload voices
  if (synth) synth.getVoices();

  // ==================== REAL-TIME VOICE (WebSocket to Foundry) ====================
  let rtWs = null;
  let audioContext = null;
  let mediaStream = null;
  let scriptProcessor = null;
  let isRtRecording = false;
  let audioQueue = [];
  let isPlaying = false;

  function toggleVoiceForChannel() {
    if (currentChannel === 'rtvoice') {
      toggleRealTimeVoice();
    } else if (currentChannel === 'voice') {
      toggleVoice();
    }
  }

  async function toggleRealTimeVoice() {
    if (isRtRecording) {
      stopRealTimeVoice();
    } else {
      await startRealTimeVoice();
    }
  }

  async function startRealTimeVoice() {
    try {
      // Get microphone
      mediaStream = await navigator.mediaDevices.getUserMedia({ audio: { sampleRate: 24000, channelCount: 1 } });
      audioContext = new AudioContext({ sampleRate: 24000 });

      const source = audioContext.createMediaStreamSource(mediaStream);
      scriptProcessor = audioContext.createScriptProcessor(4096, 1, 1);

      source.connect(scriptProcessor);
      scriptProcessor.connect(audioContext.destination);

      // Connect WebSocket to our server
      const wsUrl = `ws://${window.location.host}/ws/realtime-voice`;
      rtWs = new WebSocket(wsUrl);

      rtWs.onopen = () => {
        isRtRecording = true;
        document.getElementById('micBtn').classList.add('recording');
        document.getElementById('micBtn').textContent = '⏹';
        document.getElementById('voiceStatus').textContent = 'Connected to Foundry Voice Agent — speak now';
        document.getElementById('waveform').classList.remove('hidden');

        highlightStep('step-customer');
        addTrace('foundry', '🔗 WebSocket Connected to Foundry Real-Time API', {
          endpoint: '/ws/realtime-voice',
          audioFormat: 'PCM16 24kHz mono',
          model: 'gpt-5 (voice-enabled)',
          turnDetection: 'server_vad'
        });
      };

      rtWs.onmessage = (event) => {
        const msg = JSON.parse(event.data);
        handleRtMessage(msg);
      };

      rtWs.onclose = () => {
        stopRealTimeVoice();
        document.getElementById('voiceStatus').textContent = 'Voice session ended. Click mic to reconnect.';
      };

      rtWs.onerror = (err) => {
        document.getElementById('voiceStatus').textContent = 'Connection error. Make sure server is running.';
        stopRealTimeVoice();
      };

      // Stream audio chunks
      scriptProcessor.onaudioprocess = (e) => {
        if (!isRtRecording || !rtWs || rtWs.readyState !== WebSocket.OPEN) return;

        const inputData = e.inputBuffer.getChannelData(0);
        // Convert float32 to PCM16
        const pcm16 = new Int16Array(inputData.length);
        for (let i = 0; i < inputData.length; i++) {
          pcm16[i] = Math.max(-32768, Math.min(32767, inputData[i] * 32768));
        }
        // Base64 encode
        const bytes = new Uint8Array(pcm16.buffer);
        let binary = '';
        for (let i = 0; i < bytes.length; i++) {
          binary += String.fromCharCode(bytes[i]);
        }
        const base64Audio = btoa(binary);

        rtWs.send(JSON.stringify({ type: 'audio', data: base64Audio }));
      };

    } catch (err) {
      document.getElementById('voiceStatus').textContent = 'Microphone access denied or not available: ' + err.message;
    }
  }

  function stopRealTimeVoice() {
    isRtRecording = false;
    document.getElementById('micBtn').classList.remove('recording');
    document.getElementById('micBtn').textContent = '🎤';
    document.getElementById('waveform').classList.add('hidden');

    if (scriptProcessor) { scriptProcessor.disconnect(); scriptProcessor = null; }
    if (mediaStream) { mediaStream.getTracks().forEach(t => t.stop()); mediaStream = null; }
    if (audioContext) { audioContext.close(); audioContext = null; }
    if (rtWs && rtWs.readyState === WebSocket.OPEN) { rtWs.close(); }
    rtWs = null;
  }

  function handleRtMessage(msg) {
    switch (msg.type) {
      case 'status':
        document.getElementById('voiceStatus').textContent = msg.message;
        addTrace('middleware', 'Status', { message: msg.message });
        break;

      case 'audio':
        // Decode and play audio from Foundry
        highlightStep('step-response');
        document.getElementById('speakerIndicator').classList.add('active');
        playAudioChunk(msg.data);
        break;

      case 'transcript':
        if (msg.role === 'user') {
          document.getElementById('voiceTranscript').textContent = msg.text;
          addMessage('[You said] ' + msg.text, 'customer');
          highlightStep('step-genesys');
          addTrace('foundry', '🎤 Foundry STT (real-time transcription)', {
            role: 'user', text: msg.text, engine: 'Foundry built-in Whisper'
          });
        } else {
          addMessage('[Agent said] ' + msg.text, 'bot');
          highlightStep('step-foundry');
          addTrace('foundry', '🤖 Agent Response (voice-native)', {
            role: 'assistant', text: msg.text, voice: 'alloy', delivery: 'audio stream'
          });
        }
        break;

      case 'transcript_delta':
        // Partial transcript update
        document.getElementById('voiceStatus').textContent = 'Agent: ' + msg.text;
        break;

      case 'speak_text':
        // Mock mode: use browser TTS
        document.getElementById('speakerIndicator').classList.add('active');
        speakResponse(msg.text).then(() => {
          document.getElementById('speakerIndicator').classList.remove('active');
        });
        break;

      case 'turn_complete':
        document.getElementById('speakerIndicator').classList.remove('active');
        document.getElementById('voiceStatus').textContent = 'Your turn — speak now';
        highlightStep('step-customer');
        break;

      case 'error':
        document.getElementById('voiceStatus').textContent = 'Error: ' + msg.message;
        addTrace('foundry', 'Error', { error: msg.message });
        break;
    }
  }

  function playAudioChunk(base64Audio) {
    // Decode base64 PCM16 and play via AudioContext
    if (!audioContext || audioContext.state === 'closed') {
      audioContext = new AudioContext({ sampleRate: 24000 });
    }
    const binary = atob(base64Audio);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
    const pcm16 = new Int16Array(bytes.buffer);
    const float32 = new Float32Array(pcm16.length);
    for (let i = 0; i < pcm16.length; i++) float32[i] = pcm16[i] / 32768;

    const buffer = audioContext.createBuffer(1, float32.length, 24000);
    buffer.getChannelData(0).set(float32);
    const source = audioContext.createBufferSource();
    source.buffer = buffer;
    source.connect(audioContext.destination);
    source.start();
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
    return {"status": "running", "mock_mode": config.MOCK_MODE}


@app.post("/api/conversation")
async def create_conversation():
    conv = simulator.start_conversation()
    return {
        "conversation_id": conv.conversation_id,
        "bot_session_id": conv.bot_session_id,
        "participant_id": conv.participant_id,
    }


@app.post("/api/message")
async def send_message(request: Request):
    body = await request.json()
    conversation_id = body.get("conversation_id", "")
    text = body.get("text", "")

    # Step 1: Genesys Simulator creates Bot Connector request
    genesys_request = simulator.send_customer_message(conversation_id, text)

    # Step 2: Middleware processes through Foundry agent
    foundry_response = process_message(genesys_request)

    # Step 3: Feed response back to Genesys Simulator
    simulator.receive_bot_response(conversation_id, foundry_response)

    return {
        "response": foundry_response,
        "trace": {
            "genesys_request": genesys_request,
            "foundry_response": foundry_response.get("text", ""),
            "genesys_response": foundry_response,
        },
    }


@app.get("/api/conversations")
async def list_conversations():
    return simulator.list_active_conversations()


@app.get("/api/conversation/{conversation_id}/log")
async def get_conversation_log(conversation_id: str):
    return simulator.get_interaction_log(conversation_id)


@app.websocket("/ws/realtime-voice")
async def realtime_voice_ws(websocket: WebSocket):
    """WebSocket endpoint for real-time voice streaming to Foundry Agent."""
    await handle_realtime_voice(websocket)
