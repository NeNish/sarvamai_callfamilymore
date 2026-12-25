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

const markPlayed = note => fetch(`${api}/notes/${note.id}/played`, { method: "POST" });

// Reload when the page is open and in view, so new notes appear by themselves.
function keepFresh(refresh) {
  setInterval(() => { if (!document.hidden) refresh().catch(() => {}); }, 8000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh().catch(() => {}); });
}

// text: { record, stop, sending, resend, sent, left(seconds), mic, errors: {code: message}, failed }
function setUpRecorder(text, onSent) {
  const button = $("record"), status = $("status");
  let recorder, timer, unsent;
  const show = message => { status.textContent = message; };
  function idle() {
    button.disabled = false;
    button.classList.remove("recording");
    button.textContent = unsent ? text.resend : text.record;
  }

  async function start() {
    button.disabled = true;
    player.pause();
    let stream;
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
        show(text.sent);
        onSent().catch(() => {});
      } else {
        const problem = await response.json().catch(() => ({}));
        if (response.status >= 500) unsent = recording;
        show((text.errors && text.errors[problem.code]) || (text.errors ? text.failed : problem.message || text.failed));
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
