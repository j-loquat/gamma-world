/**
 * Zero-CDN Procedural Web Audio API Wasteland Soundscape & RPG SFX.
 *
 * Persists user preference in localStorage (`gw_sound_pref_v1`) while respecting
 * browser autoplay policies: if previously enabled, arms cleanly and starts audio
 * smoothly on the first user gesture. Produces terrain/location-reactive ambient
 * beds (Haven hearth crackle, wasteland wind, Geiger clicks, Ancient ruin drone)
 * and crisp vintage 1978 tabletop/sci-fi SFX cues.
 */

const STORAGE_KEY = "gw_sound_pref_v1";

class WastelandAudioEngine {
  constructor() {
    this.enabled = false;
    this.armed = false;
    this.unlocked = false;
    this.ctx = null;
    this.masterGain = null;
    this.ambientGain = null;
    this.noiseNode = null;
    this.noiseFilter = null;
    this.droneOsc = null;
    this.droneGain = null;
    this.geigerTimer = null;
    this.hearthTimer = null;
    this.weatherTimer = null;
    this.currentTerrain = "clear";
    this.currentWatch = 2;
    this.currentPoi = null;
    this.currentLocation = "haven";
    this.currentWeather = "clear_sky";
    this.listeners = new Set();
    this._gestureHandler = null;

    this._restorePreference();
  }

  _restorePreference() {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved === "on") {
        this.enabled = true;
        this.armed = true;
        this._attachAutoUnlockListeners();
      }
    } catch {
      // ignore storage errors
    }
  }

  _attachAutoUnlockListeners() {
    if (this._gestureHandler || typeof window === "undefined") return;
    this._gestureHandler = (event) => {
      // Ignore clicks directly on the sound toggle button so it can toggle cleanly
      if (
        event?.target &&
        typeof event.target.closest === "function" &&
        event.target.closest("#sound-toggle-btn")
      ) {
        return;
      }
      this._detachAutoUnlockListeners();
      if (!this.enabled) return;
      const ctx = this._ensureContext();
      if (ctx) {
        this.armed = false;
        this.unlocked = true;
        this._applyAmbience();
        this._notify();
      }
    };
    window.addEventListener("pointerdown", this._gestureHandler, { passive: true });
    window.addEventListener("keydown", this._gestureHandler, { passive: true });
  }

  _detachAutoUnlockListeners() {
    if (!this._gestureHandler || typeof window === "undefined") return;
    window.removeEventListener("pointerdown", this._gestureHandler);
    window.removeEventListener("keydown", this._gestureHandler);
    this._gestureHandler = null;
  }

  isEnabled() {
    return this.enabled;
  }

  isArmed() {
    return this.enabled && this.armed && !this.unlocked;
  }

  onChange(fn) {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  _notify() {
    for (const fn of this.listeners) {
      try {
        fn(this.enabled, this.isArmed());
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

    try {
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

      // Subtle vintage 1978 analog synth drone for ruins / vaults / night / hearth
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
    } catch {
      return null;
    }
  }

  toggle() {
    return this.setEnabled(!this.enabled);
  }

  setEnabled(next) {
    const want = Boolean(next);
    this.enabled = want;
    this.armed = false;
    this._detachAutoUnlockListeners();

    try {
      localStorage.setItem(STORAGE_KEY, want ? "on" : "off");
    } catch {
      // ignore storage failure
    }

    if (want) {
      const ctx = this._ensureContext();
      if (ctx) {
        this.unlocked = true;
        this._applyAmbience();
        this.playSfx("chime");
      }
    } else {
      this._stopGeiger();
      this._stopHearthCrackle();
      this._stopWeatherFx();
      if (this.ctx && this.ambientGain && this.droneGain) {
        const now = this.ctx.currentTime;
        this.ambientGain.gain.setTargetAtTime(0.0, now, 0.15);
        this.droneGain.gain.setTargetAtTime(0.0, now, 0.15);
      }
    }
    this._notify();
    return this.enabled;
  }

  /**
   * Updates active ambient bed. Accepts either positional `(terrain, watch, poi, weather)`
   * or an options object `{ terrain, watch, poi, location, weather }`.
   */
  setAmbience(terrainOrOpts = "clear", watch = 2, poi = null, weather = null) {
    if (terrainOrOpts && typeof terrainOrOpts === "object") {
      this.currentTerrain = String(terrainOrOpts.terrain || "clear").toLowerCase();
      this.currentWatch = Number(terrainOrOpts.watch ?? 2);
      this.currentPoi = terrainOrOpts.poi ? String(terrainOrOpts.poi).toLowerCase() : null;
      if (terrainOrOpts.location !== undefined) {
        this.currentLocation = terrainOrOpts.location
          ? String(terrainOrOpts.location).toLowerCase()
          : null;
      }
      if (terrainOrOpts.weather !== undefined && terrainOrOpts.weather !== null) {
        this.currentWeather = String(terrainOrOpts.weather).trim().toLowerCase() || "clear_sky";
      }
    } else {
      this.currentTerrain = String(terrainOrOpts || "clear").toLowerCase();
      this.currentWatch = Number(watch || 2);
      this.currentPoi = poi ? String(poi).toLowerCase() : null;
      if (weather !== null && weather !== undefined) {
        this.currentWeather = String(weather).trim().toLowerCase() || "clear_sky";
      }
      if (this.currentTerrain === "haven" || this.currentPoi === "settlement") {
        this.currentLocation = "haven";
      }
    }

    if (this.enabled && !this.isArmed()) {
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

  _stopHearthCrackle() {
    if (this.hearthTimer) {
      clearTimeout(this.hearthTimer);
      this.hearthTimer = null;
    }
  }

  _scheduleHearthCrackle() {
    this._stopHearthCrackle();
    if (!this.enabled || !this.ctx) return;
    const isHaven =
      this.currentTerrain === "haven" ||
      this.currentPoi === "settlement" ||
      this.currentLocation === "haven";
    if (!isHaven) return;

    const delay = 520 + Math.random() * 1450;
    this.hearthTimer = setTimeout(() => {
      if (!this.enabled || !this.ctx) return;
      this._hearthPop();
      this._scheduleHearthCrackle();
    }, delay);
  }

  _hearthPop() {
    if (!this.ctx || !this.masterGain) return;
    const now = this.ctx.currentTime;
    const osc = this.ctx.createOscillator();
    const filter = this.ctx.createBiquadFilter();
    const gain = this.ctx.createGain();

    osc.type = "triangle";
    osc.frequency.setValueAtTime(240 + Math.random() * 360, now);
    osc.frequency.exponentialRampToValueAtTime(75, now + 0.028);

    filter.type = "bandpass";
    filter.frequency.value = 680 + Math.random() * 420;
    filter.Q.value = 2.0;

    gain.gain.setValueAtTime(0.001, now);
    gain.gain.linearRampToValueAtTime(0.032 + Math.random() * 0.02, now + 0.004);
    gain.gain.exponentialRampToValueAtTime(0.0006, now + 0.034);

    osc.connect(filter);
    filter.connect(gain);
    gain.connect(this.masterGain);
    osc.start(now);
    osc.stop(now + 0.038);
  }

  _stopWeatherFx() {
    if (this.weatherTimer) {
      clearTimeout(this.weatherTimer);
      this.weatherTimer = null;
    }
  }

  _scheduleWeatherFx() {
    this._stopWeatherFx();
    if (!this.enabled || !this.ctx) return;
    if (this.currentLocation === "referee" || this.currentLocation === "haven") {
      return;
    }
    const weather = this.currentWeather;
    if (weather !== "acid_drizzle" && weather !== "ion_static") {
      return;
    }
    const delay =
      weather === "acid_drizzle"
        ? 140 + Math.random() * 340
        : 320 + Math.random() * 880;
    this.weatherTimer = setTimeout(() => {
      if (!this.enabled || !this.ctx) return;
      if (weather === "acid_drizzle") {
        this._acidDropletTick();
      } else {
        this._ionStaticCrackle();
      }
      this._scheduleWeatherFx();
    }, delay);
  }

  _acidDropletTick() {
    if (!this.ctx || !this.masterGain) return;
    const now = this.ctx.currentTime;
    const osc = this.ctx.createOscillator();
    const gain = this.ctx.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(1400 + Math.random() * 1400, now);
    osc.frequency.exponentialRampToValueAtTime(420 + Math.random() * 240, now + 0.032);
    gain.gain.setValueAtTime(0.001, now);
    gain.gain.linearRampToValueAtTime(0.022 + Math.random() * 0.015, now + 0.004);
    gain.gain.exponentialRampToValueAtTime(0.0006, now + 0.038);
    osc.connect(gain);
    gain.connect(this.masterGain);
    osc.start(now);
    osc.stop(now + 0.042);
  }

  _ionStaticCrackle() {
    if (!this.ctx || !this.masterGain) return;
    const now = this.ctx.currentTime;
    const osc = this.ctx.createOscillator();
    const filter = this.ctx.createBiquadFilter();
    const gain = this.ctx.createGain();
    osc.type = "sawtooth";
    osc.frequency.setValueAtTime(2100 + Math.random() * 1900, now);
    filter.type = "highpass";
    filter.frequency.value = 1800;
    gain.gain.setValueAtTime(0.025 + Math.random() * 0.018, now);
    gain.gain.exponentialRampToValueAtTime(0.0007, now + 0.022);
    osc.connect(filter);
    filter.connect(gain);
    gain.connect(this.masterGain);
    osc.start(now);
    osc.stop(now + 0.025);
  }

  _applyAmbience() {
    if (!this.ctx || !this.ambientGain || !this.noiseFilter || !this.droneGain || !this.droneOsc) {
      return;
    }
    const now = this.ctx.currentTime;
    const terrain = this.currentTerrain;
    const poi = this.currentPoi;
    const loc = this.currentLocation;
    const isNight = this.currentWatch >= 5;

    let windFreq = 340;
    let windVol = 0.16;
    let droneFreq = 65.4;
    let droneVol = isNight ? 0.045 : 0.015;
    let wantHearth = false;

    if (loc === "referee") {
      windFreq = 260;
      windVol = 0.07;
      droneFreq = 73.4;
      droneVol = 0.012;
    } else if (loc === "combat") {
      windFreq = 440;
      windVol = 0.16;
      droneFreq = 55.0; // tense A1 combat pulse
      droneVol = 0.055;
    } else if (terrain === "haven" || poi === "settlement" || loc === "haven") {
      windFreq = 215;
      windVol = 0.12;
      droneFreq = 98.0; // warm G2 hearth tone
      droneVol = 0.032;
      wantHearth = true;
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

    if (loc !== "referee" && loc !== "haven") {
      switch (this.currentWeather) {
        case "dust_squall":
          windFreq += 180;
          windVol = Math.min(0.32, windVol + 0.08);
          break;
        case "acid_drizzle":
          windFreq += 90;
          windVol = Math.min(0.3, windVol + 0.04);
          break;
        case "ion_static":
          windFreq += 120;
          droneFreq += 6;
          droneVol = Math.min(0.09, droneVol + 0.015);
          break;
        case "phosphor_fog":
          windFreq = Math.max(160, windFreq - 50);
          droneVol = Math.min(0.09, droneVol + 0.02);
          break;
        case "spore_drift":
          windFreq = Math.max(170, windFreq - 30);
          droneVol = Math.min(0.085, droneVol + 0.015);
          break;
        default:
          break;
      }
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

    if (wantHearth) {
      this._scheduleHearthCrackle();
    } else {
      this._stopHearthCrackle();
    }

    this._scheduleWeatherFx();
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

    if (this.armed) {
      this.armed = false;
      this.unlocked = true;
      this._detachAutoUnlockListeners();
      this._applyAmbience();
      this._notify();
    }

    switch (kind) {
      case "step":
        this._tone(160, 0.08, { type: "triangle", vol: 0.22, endFreq: 95 });
        this._tone(580, 0.09, { type: "sine", vol: 0.09, endFreq: 740, delay: 0.05 });
        break;
      case "dice":
      case "dice_clack":
        this._tone(420, 0.038, { type: "triangle", vol: 0.14, endFreq: 260, delay: 0 });
        this._tone(530, 0.04, { type: "triangle", vol: 0.16, endFreq: 310, delay: 0.045 });
        this._tone(650, 0.055, { type: "triangle", vol: 0.18, endFreq: 410, delay: 0.095 });
        break;
      case "coin_clink":
        this._tone(1318.5, 0.09, { type: "triangle", vol: 0.15, endFreq: 1396, delay: 0 });
        this._tone(1760.0, 0.22, { type: "sine", vol: 0.16, delay: 0.055 });
        break;
      case "artifact_ping":
        this._tone(620, 0.16, { type: "sine", vol: 0.16, endFreq: 980, delay: 0 });
        this._tone(1240, 0.26, { type: "triangle", vol: 0.13, endFreq: 1180, delay: 0.09 });
        break;
      case "fanfare_milestone":
        this._tone(523.25, 0.15, { type: "triangle", vol: 0.18, delay: 0 });
        this._tone(659.25, 0.15, { type: "triangle", vol: 0.19, delay: 0.11 });
        this._tone(783.99, 0.18, { type: "triangle", vol: 0.2, delay: 0.22 });
        this._tone(1046.5, 0.48, { type: "sine", vol: 0.22, delay: 0.34 });
        break;
      case "hazard":
      case "hazard_alarm":
        this._tone(310, 0.14, { type: "sawtooth", vol: 0.14, endFreq: 185, delay: 0 });
        this._tone(260, 0.18, { type: "sawtooth", vol: 0.15, endFreq: 130, delay: 0.12 });
        if (kind === "hazard_alarm") {
          this._tone(340, 0.14, { type: "square", vol: 0.1, endFreq: 220, delay: 0.26 });
        }
        break;
      case "companion_chirp":
        this._tone(880, 0.07, { type: "sine", vol: 0.14, endFreq: 1175, delay: 0 });
        this._tone(1175, 0.06, { type: "triangle", vol: 0.13, endFreq: 988, delay: 0.065 });
        this._tone(1046.5, 0.11, { type: "sine", vol: 0.14, endFreq: 1318, delay: 0.12 });
        break;
      case "camp":
      case "campfire_crackle":
        this._hearthPop();
        this._tone(261.6, 0.34, { type: "sine", vol: 0.14, delay: 0.02 });
        this._tone(329.6, 0.38, { type: "sine", vol: 0.13, delay: 0.14 });
        this._tone(392.0, 0.46, { type: "triangle", vol: 0.13, delay: 0.26 });
        break;
      case "panel_shift":
        this._tone(240, 0.045, { type: "sine", vol: 0.08, endFreq: 340 });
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
      case "laser":
        this._tone(1180, 0.17, { type: "sawtooth", vol: 0.16, endFreq: 180 });
        break;
      case "hit":
        this._tone(150, 0.11, { type: "sawtooth", vol: 0.22, endFreq: 48 });
        break;
      case "monster_hit":
        this._tone(118, 0.16, { type: "sawtooth", vol: 0.24, endFreq: 42, delay: 0 });
        this._tone(210, 0.09, { type: "square", vol: 0.11, endFreq: 68, delay: 0.03 });
        break;
      case "shield_block":
        this._tone(740, 0.14, { type: "triangle", vol: 0.16, endFreq: 480, delay: 0 });
        this._tone(1480, 0.2, { type: "sine", vol: 0.12, endFreq: 1120, delay: 0.03 });
        break;
      case "heal_chime":
        this._tone(392.0, 0.16, { type: "sine", vol: 0.15, delay: 0 });
        this._tone(493.88, 0.18, { type: "sine", vol: 0.15, delay: 0.09 });
        this._tone(587.33, 0.22, { type: "sine", vol: 0.16, delay: 0.18 });
        this._tone(783.99, 0.34, { type: "triangle", vol: 0.16, delay: 0.27 });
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
