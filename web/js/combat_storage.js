/**
 * Per-Explorer Play Mode & Isolated Referee Mode Combat Storage.
 *
 * Play mode stores one combat snapshot per explorer (`charId`) inside a single
 * versioned map (`gw_active_combat_play_v2`), while transparently reading and
 * migrating legacy single-slot keys (`gw_active_combat_play_v1`,
 * `gw_active_combat_v1`) without discarding other explorers' active fights.
 */

export const ACTIVE_COMBAT_PLAY_MAP_STORAGE_KEY = "gw_active_combat_play_v2";
export const ACTIVE_COMBAT_PLAY_LEGACY_KEY = "gw_active_combat_play_v1";
export const ACTIVE_COMBAT_REFEREE_STORAGE_KEY = "gw_active_combat_referee_v1";
export const ACTIVE_COMBAT_LEGACY_STORAGE_KEY = "gw_active_combat_v1";
export const COMBAT_EXPEDITION_CTX_KEY = "gw_combat_expedition_ctx_v1";

const ADHOC_PLAY_KEY = "__adhoc__";

function safeGetItem(storageName, key) {
  try {
    const store = typeof window !== "undefined" ? window[storageName] : null;
    return store ? store.getItem(key) : null;
  } catch {
    return null;
  }
}

function safeSetItem(storageName, key, value) {
  try {
    const store = typeof window !== "undefined" ? window[storageName] : null;
    if (!store) return false;
    store.setItem(key, value);
    return true;
  } catch {
    return false;
  }
}

function safeRemoveItem(storageName, key) {
  try {
    const store = typeof window !== "undefined" ? window[storageName] : null;
    if (store) {
      store.removeItem(key);
    }
  } catch {
    // ignore storage errors
  }
}

function readJsonFromStorages(key) {
  const raw = safeGetItem("localStorage", key) ?? safeGetItem("sessionStorage", key);
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

function writeJsonWithFallback(key, value) {
  let serialized;
  try {
    serialized = JSON.stringify(value);
  } catch {
    return false;
  }
  if (safeSetItem("localStorage", key, serialized)) {
    safeRemoveItem("sessionStorage", key);
    return true;
  }
  return safeSetItem("sessionStorage", key, serialized);
}

function isValidCombatSnapshotShape(snap) {
  return Boolean(
    snap &&
      typeof snap === "object" &&
      !Array.isArray(snap) &&
      snap.active === true &&
      snap.creature &&
      snap.profile &&
      Array.isArray(snap.monsters)
  );
}

function isLegacyRefereeSnapshot(snap) {
  return Boolean(snap && typeof snap === "object" && snap.combatMode === "referee" && !snap.fromExpedition);
}

function resolveSnapshotCharId(snap) {
  return String(snap?.initialCharId || snap?.explorer?.id || "").trim();
}

function resolvePlayMapKey(charId) {
  const cid = String(charId || "").trim();
  return cid || ADHOC_PLAY_KEY;
}

function removeLegacyPlayKeys(charIdFilter = null) {
  const filterId =
    charIdFilter !== null && charIdFilter !== undefined ? String(charIdFilter).trim() : null;

  for (const key of [ACTIVE_COMBAT_PLAY_LEGACY_KEY, ACTIVE_COMBAT_LEGACY_STORAGE_KEY]) {
    const legacySnap = readJsonFromStorages(key);
    if (key === ACTIVE_COMBAT_LEGACY_STORAGE_KEY && isLegacyRefereeSnapshot(legacySnap)) {
      continue;
    }
    if (filterId !== null) {
      if (!legacySnap) {
        continue;
      }
      const legacyOwner = resolvePlayMapKey(resolveSnapshotCharId(legacySnap));
      if (legacyOwner !== filterId) {
        continue;
      }
    }
    safeRemoveItem("localStorage", key);
    safeRemoveItem("sessionStorage", key);
  }
}

function removeLegacyRefereeKey() {
  const legacySnap = readJsonFromStorages(ACTIVE_COMBAT_LEGACY_STORAGE_KEY);
  if (legacySnap && !isLegacyRefereeSnapshot(legacySnap)) {
    return;
  }
  safeRemoveItem("localStorage", ACTIVE_COMBAT_LEGACY_STORAGE_KEY);
  safeRemoveItem("sessionStorage", ACTIVE_COMBAT_LEGACY_STORAGE_KEY);
}

export function buildCombatEncounterKey({
  charId = "",
  expeditionId = "",
  encounterId = "",
  sectorName = "",
  q = null,
  r = null,
  creatureSlug = "",
  encounterType = "",
} = {}) {
  const cid = String(charId || "").trim();
  const expId = String(expeditionId || "").trim().toLowerCase();
  const encId = String(encounterId || "").trim().toLowerCase();
  const sec = String(sectorName || "").trim().toLowerCase();
  const hasCoords =
    q !== null &&
    q !== undefined &&
    r !== null &&
    r !== undefined &&
    Number.isFinite(Number(q)) &&
    Number.isFinite(Number(r));
  const coords = hasCoords ? `${Number(q)},${Number(r)}` : "";
  const target = String(creatureSlug || encounterType || "").trim().toLowerCase();
  if (!cid || (!expId && !encId && !sec && !coords && !target)) {
    return "";
  }
  if (expId || encId) {
    return `${cid}::${expId}::${encId}::${sec}::${coords}::${target}`;
  }
  return `${cid}::${sec}::${coords}::${target}`;
}

export function isPlayCombatDefeatPendingSync(snap) {
  return Boolean(
    isValidCombatSnapshotShape(snap) &&
      snap.outcome === "defeat" &&
      Boolean(snap.fromExpedition) &&
      !snap.expeditionReturnSynced
  );
}

export function isPlayCombatVictoryPendingSync(snap) {
  return Boolean(
    isValidCombatSnapshotShape(snap) &&
      (snap.outcome === "victory" || snap.outcome === "retreated") &&
      Boolean(snap.fromExpedition) &&
      !snap.expeditionReturnSynced
  );
}

export function isPlayCombatSnapshotUnresolved(snap) {
  if (!isValidCombatSnapshotShape(snap)) {
    return false;
  }
  if (snap.expeditionReturnSynced) {
    return false;
  }
  if (isPlayCombatDefeatPendingSync(snap)) {
    return true;
  }
  if (isPlayCombatVictoryPendingSync(snap)) {
    return true;
  }
  if (snap.outcome || snap.aftermath || snap.aftermathClaimed) {
    return false;
  }
  return snap.monsters.some((m) => m && m.alive && Number(m.current_hp || 0) > 0);
}

export function doesPlayCombatSnapshotMatch(
  snap,
  {
    charId = null,
    expeditionId = "",
    encounterId = "",
    encounterKey = "",
    sectorName = "",
    q = null,
    r = null,
    creatureSlug = "",
  } = {}
) {
  if (!isPlayCombatSnapshotUnresolved(snap)) return false;
  const snapCharId = resolveSnapshotCharId(snap);
  if (!charId || !snapCharId || String(snapCharId) !== String(charId)) {
    return false;
  }

  const targetExpId = String(expeditionId || "").trim();
  const snapExpId = String(snap.expeditionContext?.expedition_id || "").trim();
  if (targetExpId && snapExpId && targetExpId !== snapExpId) {
    return false;
  }

  const targetEncId = String(encounterId || "").trim();
  const snapEncId = String(snap.expeditionContext?.encounter_id || "").trim();
  if (targetEncId && snapEncId) {
    return targetEncId === snapEncId;
  }

  if (encounterKey && snap.encounterKey && String(snap.encounterKey) === String(encounterKey)) {
    return true;
  }

  const snapSector = String(
    snap.expeditionContext?.sector_name || snap.expeditionSector || ""
  )
    .trim()
    .toLowerCase();
  const targetSector = String(sectorName || "").trim().toLowerCase();
  const snapQ = snap.expeditionContext?.q;
  const snapR = snap.expeditionContext?.r;
  const hasSnapCoords =
    snapQ !== null &&
    snapQ !== undefined &&
    snapR !== null &&
    snapR !== undefined &&
    Number.isFinite(Number(snapQ)) &&
    Number.isFinite(Number(snapR));
  const hasTargetCoords =
    q !== null &&
    q !== undefined &&
    r !== null &&
    r !== undefined &&
    Number.isFinite(Number(q)) &&
    Number.isFinite(Number(r));

  if (
    snapSector &&
    targetSector &&
    snapSector === targetSector &&
    hasSnapCoords &&
    hasTargetCoords &&
    Number(snapQ) === Number(q) &&
    Number(snapR) === Number(r)
  ) {
    const snapSlug = String(snap.selectedCreatureSlug || snap.creature?.slug || "")
      .trim()
      .toLowerCase();
    const targetSlug = String(creatureSlug || "").trim().toLowerCase();
    if (!targetSlug || !snapSlug || snapSlug === targetSlug) {
      return true;
    }
    return Boolean(snap.fromExpedition);
  }
  return false;
}

export function readPlayCombatMap() {
  const map = {};
  const v2Data = readJsonFromStorages(ACTIVE_COMBAT_PLAY_MAP_STORAGE_KEY);
  if (v2Data && typeof v2Data === "object" && !Array.isArray(v2Data)) {
    for (const [key, value] of Object.entries(v2Data)) {
      if (isValidCombatSnapshotShape(value)) {
        map[String(key)] = value;
      }
    }
  }

  const legacyPlaySnap = readJsonFromStorages(ACTIVE_COMBAT_PLAY_LEGACY_KEY);
  if (isValidCombatSnapshotShape(legacyPlaySnap)) {
    const legacyKey = resolvePlayMapKey(resolveSnapshotCharId(legacyPlaySnap));
    if (!(legacyKey in map)) {
      map[legacyKey] = legacyPlaySnap;
    }
  }

  const legacyCombinedSnap = readJsonFromStorages(ACTIVE_COMBAT_LEGACY_STORAGE_KEY);
  if (isValidCombatSnapshotShape(legacyCombinedSnap) && !isLegacyRefereeSnapshot(legacyCombinedSnap)) {
    const legacyKey = resolvePlayMapKey(resolveSnapshotCharId(legacyCombinedSnap));
    if (!(legacyKey in map)) {
      map[legacyKey] = legacyCombinedSnap;
    }
  }

  return map;
}

export function writePlayCombatSnapshot(charId, snapshot) {
  if (!isValidCombatSnapshotShape(snapshot)) {
    return false;
  }
  const map = readPlayCombatMap();
  const resolvedKey = resolvePlayMapKey(charId || resolveSnapshotCharId(snapshot));
  map[resolvedKey] = snapshot;
  const saved = writeJsonWithFallback(ACTIVE_COMBAT_PLAY_MAP_STORAGE_KEY, map);
  if (saved) {
    removeLegacyPlayKeys();
  }
  return saved;
}

export function clearPlayCombatSnapshotForChar(charId = null) {
  if (charId === null || charId === undefined || String(charId).trim() === "") {
    safeRemoveItem("localStorage", ACTIVE_COMBAT_PLAY_MAP_STORAGE_KEY);
    safeRemoveItem("sessionStorage", ACTIVE_COMBAT_PLAY_MAP_STORAGE_KEY);
    removeLegacyPlayKeys();
    safeRemoveItem("sessionStorage", COMBAT_EXPEDITION_CTX_KEY);
    return;
  }

  const targetKey = String(charId).trim();
  const map = readPlayCombatMap();
  if (targetKey in map) {
    delete map[targetKey];
  }

  if (Object.keys(map).length > 0) {
    writeJsonWithFallback(ACTIVE_COMBAT_PLAY_MAP_STORAGE_KEY, map);
  } else {
    safeRemoveItem("localStorage", ACTIVE_COMBAT_PLAY_MAP_STORAGE_KEY);
    safeRemoveItem("sessionStorage", ACTIVE_COMBAT_PLAY_MAP_STORAGE_KEY);
  }
  removeLegacyPlayKeys(targetKey);
}

export function clearFinishedPlayCombatSnapshotForChar(charId = null) {
  const map = readPlayCombatMap();
  if (charId !== null && charId !== undefined && String(charId).trim() !== "") {
    const targetKey = String(charId).trim();
    const snap = map[targetKey];
    if (snap && !isPlayCombatSnapshotUnresolved(snap)) {
      clearPlayCombatSnapshotForChar(targetKey);
    } else if (!snap) {
      // Ensure a finished legacy snapshot belonging strictly to this explorer is cleared
      const legacyPlay = readJsonFromStorages(ACTIVE_COMBAT_PLAY_LEGACY_KEY);
      if (
        isValidCombatSnapshotShape(legacyPlay) &&
        resolvePlayMapKey(resolveSnapshotCharId(legacyPlay)) === targetKey &&
        !isPlayCombatSnapshotUnresolved(legacyPlay)
      ) {
        removeLegacyPlayKeys(targetKey);
      }
    }
    return;
  }

  for (const [key, snap] of Object.entries(map)) {
    if (!isPlayCombatSnapshotUnresolved(snap)) {
      clearPlayCombatSnapshotForChar(key);
    }
  }
}

export function readRawCombatSnapshot(mode, charId = null) {
  if (mode === "referee") {
    const primary = readJsonFromStorages(ACTIVE_COMBAT_REFEREE_STORAGE_KEY);
    if (isValidCombatSnapshotShape(primary)) {
      return primary;
    }
    const legacy = readJsonFromStorages(ACTIVE_COMBAT_LEGACY_STORAGE_KEY);
    if (isValidCombatSnapshotShape(legacy) && isLegacyRefereeSnapshot(legacy)) {
      return legacy;
    }
    return null;
  }

  const map = readPlayCombatMap();
  if (charId !== null && charId !== undefined && String(charId).trim() !== "") {
    return map[String(charId).trim()] || null;
  }

  const entries = Object.values(map);
  return entries.find((snap) => isPlayCombatSnapshotUnresolved(snap)) || entries[0] || null;
}

export function writeRefereeCombatSnapshot(snapshot) {
  if (!isValidCombatSnapshotShape(snapshot)) {
    return false;
  }
  const saved = writeJsonWithFallback(ACTIVE_COMBAT_REFEREE_STORAGE_KEY, snapshot);
  if (saved) {
    removeLegacyRefereeKey();
  }
  return saved;
}

export function clearRefereeCombatSnapshot() {
  safeRemoveItem("localStorage", ACTIVE_COMBAT_REFEREE_STORAGE_KEY);
  safeRemoveItem("sessionStorage", ACTIVE_COMBAT_REFEREE_STORAGE_KEY);
  removeLegacyRefereeKey();
}

export function getActivePlayCombatSnapshot(filter = null) {
  const map = readPlayCombatMap();
  const includeFinished = Boolean(filter && filter.includeFinished);
  const targetCharId =
    filter && filter.charId !== undefined && filter.charId !== null
      ? String(filter.charId).trim()
      : "";
  const hasSpecificFilter = Boolean(
    filter &&
      (filter.expeditionId ||
        filter.encounterId ||
        filter.encounterKey ||
        filter.sectorName ||
        filter.creatureSlug ||
        (filter.q !== undefined && filter.q !== null) ||
        (filter.r !== undefined && filter.r !== null))
  );

  if (targetCharId) {
    const snap = map[targetCharId] || null;
    if (!snap) return null;
    if (includeFinished) {
      return snap;
    }
    if (!isPlayCombatSnapshotUnresolved(snap)) {
      return null;
    }
    if (!hasSpecificFilter) {
      return snap;
    }
    return doesPlayCombatSnapshotMatch(snap, filter) ? snap : null;
  }

  if (hasSpecificFilter) {
    for (const snap of Object.values(map)) {
      if (includeFinished) {
        return snap;
      }
      if (doesPlayCombatSnapshotMatch(snap, filter)) {
        return snap;
      }
    }
    return null;
  }

  const entries = Object.values(map);
  if (includeFinished) {
    return entries[0] || null;
  }
  return entries.find((snap) => isPlayCombatSnapshotUnresolved(snap)) || null;
}
