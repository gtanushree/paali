// One voice session with the Paali agent over LiveKit.
//
// Push-to-talk: the microphone track stays muted until the button is held. Pressing unmutes it
// and calls the agent's `start_turn`; releasing calls `end_turn`, or `cancel_turn` for a tap
// too short to be speech. The agent says "ready" once it can take a turn; the button waits for
// that. Escalation calls (the browser "phone") keep the microphone open, and the agent ends
// turns on silence.
//
// The noise switch mixes factory noise into the microphone *before* it is published, so the
// agent hears what a phone on a loud floor would send. It is synthetic (brown noise, mains hum,
// loom beats) until a recording of a real floor replaces it.

const { Room, RoomEvent, Track, LocalAudioTrack } = window.LivekitClient;

const NOISE_RMS = { 0: 0, 85: 0.05, 95: 0.16, 100: 0.28 };
const MIN_TURN_MS = 350;

export class VoiceSession {
  constructor({ onSaid, onHeard, onSubtitle, onReady, onEnd, onLevel } = {}) {
    this.onSaid = onSaid ?? (() => {});
    this.onHeard = onHeard ?? (() => {});
    this.onSubtitle = onSubtitle ?? (() => {});
    this.onReady = onReady ?? (() => {});
    this.onEnd = onEnd ?? (() => {});
    this.onLevel = onLevel ?? (() => {});
    this.room = null;
    this.track = null;
    this.audio = null;
    this.noiseGain = null;
    this.ready = false;
    this.ended = false;
    this.turn = null; // { startedAt, started: Promise }
  }

  // Ask for the microphone first, before the server sets up a room: if it is refused, no
  // agent is left waiting in an empty room.
  async openMic({ noise = 0 } = {}) {
    const mic = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    this.audio = new AudioContext();
    await this.audio.resume();
    const source = this.audio.createMediaStreamSource(mic);
    const mixed = this.audio.createMediaStreamDestination();
    source.connect(mixed);
    this.noiseGain = this.audio.createGain();
    const loop = this.audio.createBufferSource();
    loop.buffer = factoryNoise(this.audio);
    loop.loop = true;
    loop.connect(this.noiseGain).connect(mixed);
    loop.start();
    this.setNoise(noise);
    this.meter(mixed.stream);
    this.mixed = mixed;
    this.mic = mic;
  }

  async start(joined, { pushToTalk = true } = {}) {
    this.pushToTalk = pushToTalk;
    this.room = new Room({ adaptiveStream: true, dynacast: true });
    this.room.registerTextStreamHandler("paali.state", async (reader) => {
      const state = JSON.parse(await reader.readAll());
      if (state.ready) this.markReady();
      else if ("subtitle" in state) this.onSubtitle(state);
      else if ("heard" in state) this.onHeard(state);
      else if ("said" in state) {
        this.markReady();
        this.onSaid(state);
      }
    });
    this.room.on(RoomEvent.TrackSubscribed, (track) => {
      if (track.kind !== Track.Kind.Audio) return;
      const el = track.attach();
      el.dataset.paali = "1";
      document.body.append(el);
      el.play?.().catch(() => {});
    });
    this.room.on(RoomEvent.AudioPlaybackStatusChanged, () => {
      if (!this.room.canPlaybackAudio) this.room.startAudio().catch(() => {});
    });
    this.room.on(RoomEvent.Disconnected, () => this.finish());
    await this.room.connect(joined.url, joined.token);
    await this.room.startAudio().catch(() => {});
    this.track = new LocalAudioTrack(this.mixed.stream.getAudioTracks()[0], undefined, false);
    await this.room.localParticipant.publishTrack(this.track, { source: Track.Source.Microphone });
    if (pushToTalk) await this.track.mute();
    this.agent = await this.waitForAgent();
  }

  markReady() {
    if (this.ready) return;
    this.ready = true;
    this.onReady();
  }

  async waitForAgent() {
    for (let i = 0; i < 200; i += 1) {
      const agent = [...this.room.remoteParticipants.values()].find((p) => p.isAgent);
      if (agent) return agent.identity;
      await new Promise((resolve) => setTimeout(resolve, 100));
    }
    throw new Error("Paali did not join the session");
  }

  setNoise(level) {
    if (!this.noiseGain) return;
    this.noiseGain.gain.setTargetAtTime(NOISE_RMS[level] ?? 0, this.audio.currentTime, 0.05);
  }

  // Resolves once the agent is listening, so the screen says "Listening" only when it is.
  press() {
    if (!this.pushToTalk || !this.ready || this.turn) return null;
    const started = (async () => {
      await this.track.unmute();
      await this.rpc("start_turn");
    })();
    this.turn = { startedAt: performance.now(), started };
    return started;
  }

  async release() {
    const turn = this.turn;
    if (!turn) return;
    this.turn = null;
    await turn.started;
    const short = performance.now() - turn.startedAt < MIN_TURN_MS;
    await this.rpc(short ? "cancel_turn" : "end_turn");
    await this.track.mute();
    return !short;
  }

  async rpc(method) {
    try {
      await this.room.localParticipant.performRpc({
        destinationIdentity: this.agent,
        method,
        payload: "",
        responseTimeout: 15000,
      });
    } catch (error) {
      console.warn(`rpc ${method} failed`, error);
    }
  }

  meter(stream) {
    const analyser = this.audio.createAnalyser();
    analyser.fftSize = 512;
    this.audio.createMediaStreamSource(stream).connect(analyser);
    const data = new Float32Array(analyser.fftSize);
    const tick = () => {
      if (this.ended) return;
      analyser.getFloatTimeDomainData(data);
      let sum = 0;
      for (const v of data) sum += v * v;
      this.onLevel(Math.min(1, Math.sqrt(sum / data.length) * 4), Boolean(this.turn) || !this.pushToTalk);
      requestAnimationFrame(tick);
    };
    tick();
  }

  async stop() {
    if (this.room) await this.room.disconnect();
    this.finish();
  }

  finish() {
    if (this.ended) return;
    this.ended = true;
    this.mic?.getTracks().forEach((t) => t.stop());
    this.audio?.close();
    document.querySelectorAll("audio[data-paali]").forEach((el) => el.remove());
    this.onEnd();
  }
}

// Eight seconds of loop-able shop-floor noise, normalised to an RMS of 1.
function factoryNoise(context) {
  const rate = context.sampleRate;
  const length = rate * 8;
  const buffer = context.createBuffer(1, length, rate);
  const out = buffer.getChannelData(0);
  let brown = 0;
  let sum = 0;
  const beat = Math.round(rate * 0.24);
  for (let i = 0; i < length; i += 1) {
    brown = 0.985 * brown + (Math.random() * 2 - 1) * 0.15;
    const t = i / rate;
    const hum = Math.sin(2 * Math.PI * 50 * t) + 0.5 * Math.sin(2 * Math.PI * 100 * t) + 0.3 * Math.sin(2 * Math.PI * 150 * t);
    const sinceBeat = i % beat;
    const knock = sinceBeat < rate * 0.03 ? (Math.random() * 2 - 1) * Math.exp(-sinceBeat / (rate * 0.008)) * 3 : 0;
    out[i] = brown + 0.25 * hum + knock;
    sum += out[i] * out[i];
  }
  const scale = 1 / Math.sqrt(sum / length);
  for (let i = 0; i < length; i += 1) out[i] *= scale;
  return buffer;
}

// A short two-tone ring for the supervisor's phone, made in the browser.
export function ringOnce() {
  try {
    const ctx = new AudioContext();
    const now = ctx.currentTime;
    for (const [i, f] of [[0, 880], [0.18, 660], [0.5, 880], [0.68, 660]]) {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.frequency.value = f;
      gain.gain.setValueAtTime(0.0001, now + i);
      gain.gain.exponentialRampToValueAtTime(0.12, now + i + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + i + 0.16);
      osc.connect(gain).connect(ctx.destination);
      osc.start(now + i);
      osc.stop(now + i + 0.18);
    }
    setTimeout(() => ctx.close(), 1200);
  } catch {
    // no audio available; the screen still shows the call
  }
}
