// Shared by both family pages: loading notes, playing them, and recording.
const MAX_SECONDS = 25;  // Saaras accepts up to 30 seconds per request
const $ = id => document.getElementById(id);
const api = "/api" + location.pathname;
const player = new Audio();

async function loadFamily() {
  const response = await fetch(api);
  if (!response.ok) throw new Error("load failed");
  return response.json();
}

function play(note, kind, onEnd) {
  player.onended = onEnd || null;
  player.src = `${api}/notes/${note.id}/${kind}`;
  return player.play();
}

// Reads letters and finds flags and nudges. Nobody waits for it, and asking twice is harmless.
const finish = id => { fetch(`${api}/notes/${id}/finish`, { method: "POST", keepalive: true }).catch(() => {}); };

const markPlayed = note => fetch(`${api}/notes/${note.id}/played`, { method: "POST" });

// Reload when the page is open and in view, so new notes appear by themselves.
function keepFresh(refresh) {
  setInterval(() => { if (!document.hidden) refresh().catch(() => {}); }, 8000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh().catch(() => {}); });
}

// Whether the browser is about to show its microphone pop-up. Older browsers can't tell us.
async function willAsk() {
  try {
    return (await navigator.permissions.query({ name: "microphone" })).state === "prompt";
  } catch {
    return false;
  }
}

// text: { record, stop, sending, resend, sent, left(seconds), mic, allow (optional), errors: {code: message}, failed }
function setUpRecorder(text, onSent) {
  const button = $("record"), status = $("status");
  let recorder, timer, unsent;
  const show = (message, done = false) => {
    status.textContent = message;
    status.classList.toggle("done", done);
  };
  function idle() {
    button.disabled = false;
    button.classList.remove("recording");
    button.textContent = unsent ? text.resend : text.record;
  }

  async function start() {
    button.disabled = true;
    player.pause();
    let stream;
    if (text.allow && await willAsk()) {  // explain the pop-up before it covers the page
      show(text.allow);
      await new Promise(done => setTimeout(done, 2500));
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      idle();
      return show(text.mic);
    }
    const chunks = [];
    recorder = new MediaRecorder(stream);
    recorder.ondataavailable = e => chunks.push(e.data);
    recorder.onstop = () => {
      clearInterval(timer);
      stream.getTracks().forEach(track => track.stop());
      send(new Blob(chunks, { type: recorder.mimeType }));
    };
    recorder.start();
    button.disabled = false;
    button.textContent = text.stop;
    button.classList.add("recording");
    let left = MAX_SECONDS;
    show(text.left(left));
    timer = setInterval(() => {
      left -= 1;
      if (left <= 0) return stop();
      show(text.left(left));
    }, 1000);
  }

  function stop() {
    if (recorder.state !== "recording") return;
    button.disabled = true;
    recorder.stop();
  }

  async function send(recording) {
    unsent = null;
    button.disabled = true;
    button.classList.remove("recording");
    button.textContent = text.sending;
    show("");
    const form = new FormData();
    form.append("audio", recording, "note");
    try {
      const response = await fetch(`${api}/notes`, { method: "POST", body: form });
      if (response.ok) {
        show(text.sent, true);
        onSent(await response.json()).catch(() => {});
      } else {
        const problem = await response.json().catch(() => ({}));
        if (response.status >= 500) unsent = recording;
        show(text.errors ? text.errors[problem.code] || text.failed : problem.message || text.failed);
      }
    } catch {
      unsent = recording;  // keep it, so nobody has to say it twice
      show(text.failed);
    }
    idle();
  }

  button.onclick = () => {
    if (recorder && recorder.state === "recording") stop();
    else if (unsent) send(unsent);
    else start();
  };
  idle();
}

// Keeps the talking, plus a short breath around it. If it finds too little, it changes nothing and Sarvam decides.
function cutSilence(samples, rate) {
  const step = Math.round(rate * 0.02), loudness = [];
  for (let i = 0; i + step <= samples.length; i += step) {
    let sum = 0;
    for (let j = i; j < i + step; j++) sum += samples[j] * samples[j];
    loudness.push(Math.sqrt(sum / step));
  }
  const loud = [...loudness].sort((a, b) => a - b)[Math.floor(loudness.length * 0.95)] || 0;
  const talking = loudness.map(level => level > Math.max(0.004, loud * 0.1));
  if (talking.filter(Boolean).length * 0.02 < 4) return samples;
  const keep = talking.map((_, i) => talking.slice(Math.max(0, i - 8), i + 9).some(Boolean));  // 0.16 seconds each side
  const kept = [];
  keep.forEach((yes, i) => { if (yes) kept.push(samples.subarray(i * step, (i + 1) * step)); });
  const result = new Float32Array(kept.length * step);
  kept.forEach((part, i) => result.set(part, i * step));
  return result;
}

// Voice cloning needs a WAV file, which browsers don't record directly.
// With trim, it also cuts silence, because Sarvam rejects clips that start late or pause for long.
async function toWav(recording, trim = false) {
  const context = new AudioContext();
  const sound = await context.decodeAudioData(await recording.arrayBuffer());
  context.close();
  const samples = trim ? cutSilence(sound.getChannelData(0), sound.sampleRate) : sound.getChannelData(0);
  const view = new DataView(new ArrayBuffer(44 + samples.length * 2));
  const word = (at, letters) => [...letters].forEach((letter, i) => view.setUint8(at + i, letter.charCodeAt(0)));
  word(0, "RIFF"); view.setUint32(4, 36 + samples.length * 2, true);
  word(8, "WAVEfmt "); view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, sound.sampleRate, true); view.setUint32(28, sound.sampleRate * 2, true);
  view.setUint16(32, 2, true); view.setUint16(34, 16, true);
  word(36, "data"); view.setUint32(40, samples.length * 2, true);
  samples.forEach((s, i) => view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, s)) * 32767, true));
  return new Blob([view], { type: "audio/wav" });
}
