/**
 * Zero-CDN Procedural Web Audio API Wasteland Soundscape & RPG SFX.
 *
 * Defaults to OFF (muted) until toggled on by user gesture so it never auto-plays.
 * Produces gentle terrain-reactive ambient beds (wind, Geiger clicks, ruin drone,
 * hearth warmth) and crisp vintage tabletop/sci-fi SFX cues.
 */

const STORAGE_KEY = "gw_sound_pref_v1";

class WastelandAudioEngine {
  constructor() {
    this.enabled = false;
    this.ctx = null;
    this.masterGain = null;
    this.ambientGain = null;
    this.noiseNode = null;
    this.noiseFilter = null;
    this.droneOsc = null;
    this.droneGain = null;
    this.geigerTimer = null;
    this.currentTerrain = "clear";
    this.currentWatch = 2;
    this.listeners = new Set();
  }

  isEnabled() {
    return this.enabled;
  }

  onChange(fn) {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  _notify() {
    for (const fn of this.listeners) {
      try {
        fn(this.enabled);
      } catch {
        // ignore listener errors
      }
    }
  }

  _ensureContext() {
    if (this.ctx) {
      if (this.ctx.state === "suspended") {
        this.ctx.resume().catch(() => {});
      }
      return this.ctx;
    }
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return null;

    const ctx = new AudioCtx();
    const master = ctx.createGain();
    master.gain.value = 0.24;
    master.connect(ctx.destination);

    const ambGain = ctx.createGain();
    ambGain.gain.value = 0.0;
    ambGain.connect(master);

    // Filtered soft wasteland wind (2-second looping brown-ish noise buffer)
    const sampleRate = ctx.sampleRate;
    const bufferLen = sampleRate * 2;
    const buffer = ctx.createBuffer(1, bufferLen, sampleRate);
    const data = buffer.getChannelData(0);
    let last = 0;
    for (let i = 0; i < bufferLen; i += 1) {
      const white = Math.random() * 2 - 1;
      last = (last + 0.03 * white) / 1.03;
      data[i] = last * 2.2;
    }

    const noise = ctx.createBufferSource();
    noise.buffer = buffer;
    noise.loop = true;

    const filter = ctx.createBiquadFilter();
    filter.type = "bandpass";
    filter.frequency.value = 340;
    filter.Q.value = 1.4;

    noise.connect(filter);
    filter.connect(ambGain);
    noise.start();

    // Subtle vintage 1978 analog synth drone for ruins / vaults / night
    const drone = ctx.createOscillator();
    drone.type = "triangle";
    drone.frequency.value = 65.4; // C2
    const droneGain = ctx.createGain();
    droneGain.gain.value = 0.0;
    drone.connect(droneGain);
    droneGain.connect(master);
    drone.start();

    this.ctx = ctx;
    this.masterGain = master;
    this.ambientGain = ambGain;
    this.noiseNode = noise;
    this.noiseFilter = filter;
    this.droneOsc = drone;
    this.droneGain = droneGain;
    return ctx;
  }

  toggle() {
    return this.setEnabled(!this.enabled);
  }

  setEnabled(next) {
    const want = Boolean(next);
    this.enabled = want;
    try {
      localStorage.setItem(STORAGE_KEY, want ? "on" : "off");
    } catch {
      // ignore storage failure
    }
    if (want) {
      const ctx = this._ensureContext();
      if (ctx) {
        this._applyAmbience();
        this.playSfx("chime");
      }
    } else {
      this._stopGeiger();
      if (this.ctx && this.ambientGain && this.droneGain) {
        const now = this.ctx.currentTime;
        this.ambientGain.gain.setTargetAtTime(0.0, now, 0.15);
        this.droneGain.gain.setTargetAtTime(0.0, now, 0.15);
      }
    }
    this._notify();
    return this.enabled;
  }

  setAmbience(terrain = "clear", watch = 2, poi = null) {
    this.currentTerrain = String(terrain || "clear").toLowerCase();
    this.currentWatch = Number(watch || 2);
    this.currentPoi = poi ? String(poi).toLowerCase() : null;
    if (this.enabled) {
      this._ensureContext();
      this._applyAmbience();
    }
  }

  _stopGeiger() {
    if (this.geigerTimer) {
      clearTimeout(this.geigerTimer);
      this.geigerTimer = null;
    }
  }

  _scheduleGeiger() {
    this._stopGeiger();
    if (!this.enabled || !this.ctx) return;
    if (this.currentTerrain !== "radioactive_zones" && this.currentPoi !== "rad_hotspot") {
      return;
    }
    const delay = 220 + Math.random() * 780;
    this.geigerTimer = setTimeout(() => {
      if (!this.enabled || !this.ctx) return;
      this._geigerTick();
      this._scheduleGeiger();
    }, delay);
  }

  _geigerTick() {
    if (!this.ctx || !this.masterGain) return;
    const now = this.ctx.currentTime;
    const osc = this.ctx.createOscillator();
    const gain = this.ctx.createGain();
    osc.type = "square";
    osc.frequency.setValueAtTime(1600 + Math.random() * 900, now);
    gain.gain.setValueAtTime(0.06, now);
    gain.gain.exponentialRampToValueAtTime(0.0008, now + 0.014);
    osc.connect(gain);
    gain.connect(this.masterGain);
    osc.start(now);
    osc.stop(now + 0.016);
  }

  _applyAmbience() {
    if (!this.ctx || !this.ambientGain || !this.noiseFilter || !this.droneGain || !this.droneOsc) {
      return;
    }
    const now = this.ctx.currentTime;
    const terrain = this.currentTerrain;
    const poi = this.currentPoi;
    const isNight = this.currentWatch >= 5;

    let windFreq = 340;
    let windVol = 0.18;
    let droneFreq = 65.4;
    let droneVol = isNight ? 0.045 : 0.015;

    if (poi === "settlement") {
      windFreq = 240;
      windVol = 0.14;
      droneFreq = 98.0; // warm G2 hearth tone
      droneVol = 0.03;
    } else if (poi === "vault_objective" || terrain === "ruins") {
      windFreq = 260;
      windVol = 0.2;
      droneFreq = 73.4; // D2 eerie ancient hum
      droneVol = 0.055;
    } else if (terrain === "radioactive_zones" || poi === "rad_hotspot") {
      windFreq = 480;
      windVol = 0.22;
      droneFreq = 82.4; // E2 tense glow
      droneVol = 0.05;
    } else if (terrain === "forest" || terrain === "water_areas") {
      windFreq = 420;
      windVol = 0.16;
      droneFreq = 61.7;
      droneVol = 0.025;
    } else if (terrain === "mountains" || terrain === "desert") {
      windFreq = 560;
      windVol = 0.24;
      droneFreq = 58.3;
      droneVol = 0.02;
    }

    this.noiseFilter.frequency.setTargetAtTime(windFreq, now, 0.35);
    this.ambientGain.gain.setTargetAtTime(windVol, now, 0.35);
    this.droneOsc.frequency.setTargetAtTime(droneFreq, now, 0.4);
    this.droneGain.gain.setTargetAtTime(droneVol, now, 0.4);

    if (terrain === "radioactive_zones" || poi === "rad_hotspot") {
      this._scheduleGeiger();
    } else {
      this._stopGeiger();
    }
  }

  _tone(freq, duration, { type = "sine", vol = 0.2, endFreq = null, delay = 0 } = {}) {
    if (!this.ctx || !this.masterGain) return;
    const start = this.ctx.currentTime + delay;
    const osc = this.ctx.createOscillator();
    const gain = this.ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, start);
    if (endFreq !== null) {
      osc.frequency.exponentialRampToValueAtTime(Math.max(20, endFreq), start + duration);
    }
    gain.gain.setValueAtTime(0.001, start);
    gain.gain.linearRampToValueAtTime(vol, start + 0.012);
    gain.gain.exponentialRampToValueAtTime(0.0008, start + duration);
    osc.connect(gain);
    gain.connect(this.masterGain);
    osc.start(start);
    osc.stop(start + duration + 0.02);
  }

  playSfx(kind) {
    if (!this.enabled) return;
    const ctx = this._ensureContext();
    if (!ctx) return;

    switch (kind) {
      case "step":
        this._tone(160, 0.08, { type: "triangle", vol: 0.22, endFreq: 95 });
        this._tone(580, 0.09, { type: "sine", vol: 0.09, endFreq: 740, delay: 0.05 });
        break;
      case "dice":
        this._tone(420, 0.04, { type: "triangle", vol: 0.14, endFreq: 280, delay: 0 });
        this._tone(510, 0.04, { type: "triangle", vol: 0.15, endFreq: 310, delay: 0.05 });
        this._tone(620, 0.06, { type: "triangle", vol: 0.18, endFreq: 420, delay: 0.11 });
        break;
      case "discovery":
      case "chime":
        this._tone(440, 0.18, { type: "triangle", vol: 0.18, delay: 0 });
        this._tone(554.4, 0.2, { type: "triangle", vol: 0.18, delay: 0.09 });
        this._tone(659.3, 0.32, { type: "sine", vol: 0.2, delay: 0.18 });
        break;
      case "signature":
        this._tone(330, 0.24, { type: "sine", vol: 0.18, endFreq: 660, delay: 0 });
        this._tone(495, 0.28, { type: "triangle", vol: 0.16, endFreq: 880, delay: 0.07 });
        break;
      case "hazard":
        this._tone(310, 0.14, { type: "sawtooth", vol: 0.14, endFreq: 185, delay: 0 });
        this._tone(260, 0.18, { type: "sawtooth", vol: 0.14, endFreq: 130, delay: 0.12 });
        break;
      case "camp":
        this._tone(261.6, 0.35, { type: "sine", vol: 0.15, delay: 0 });
        this._tone(329.6, 0.4, { type: "sine", vol: 0.14, delay: 0.12 });
        this._tone(392.0, 0.48, { type: "triangle", vol: 0.14, delay: 0.24 });
        break;
      case "laser":
        this._tone(1180, 0.17, { type: "sawtooth", vol: 0.16, endFreq: 180 });
        break;
      case "hit":
        this._tone(150, 0.11, { type: "sawtooth", vol: 0.22, endFreq: 48 });
        break;
      case "victory":
        this._tone(392, 0.16, { type: "triangle", vol: 0.18, delay: 0 });
        this._tone(493.9, 0.16, { type: "triangle", vol: 0.18, delay: 0.11 });
        this._tone(587.3, 0.18, { type: "triangle", vol: 0.2, delay: 0.22 });
        this._tone(784, 0.45, { type: "sine", vol: 0.22, delay: 0.33 });
        break;
      default:
        this._tone(520, 0.09, { type: "sine", vol: 0.12 });
    }
  }
}

export const wastelandAudio = new WastelandAudioEngine();
