/**
 * Retro-CRT Diagnostic Bench (2322 SVG Flowcharts A/B/C + Oscilloscope Probe)
 * and Vault Stage I-V Relay Parity Lock Hacking Terminal Modal.
 *
 * Strictly zero-CDN, zero-build, zero-innerHTML, safe SVG via createElementNS,
 * and never passes null/undefined to native Element.prototype.append().
 */

import { el, showToast } from "/web/js/ui_shared.js?v=20";

const SVG_NS = "http://www.w3.org/2000/svg";

const CHART_LAYOUTS = {
  A: {
    width: 640,
    height: 278,
    nodes: {
      S: { x: 64, y: 124 },
      A: { x: 184, y: 124 },
      cir_top: { x: 280, y: 50 },
      sq_1: { x: 376, y: 124 },
      F: { x: 544, y: 124 },
      cir_bot_left: { x: 184, y: 218 },
      cir_bot_right: { x: 376, y: 218 },
      dia_mishap: { x: 468, y: 218 },
      mishap: { x: 566, y: 218 },
    },
  },
  B: {
    width: 760,
    height: 332,
    nodes: {
      S: { x: 56, y: 152 },
      cir_ul: { x: 120, y: 58 },
      A: { x: 158, y: 152 },
      C: { x: 268, y: 102 },
      cir_top: { x: 382, y: 48 },
      sq_top: { x: 492, y: 102 },
      dia_tr: { x: 608, y: 56 },
      B: { x: 268, y: 198 },
      sq_mid1: { x: 382, y: 176 },
      sq_mid2: { x: 510, y: 176 },
      F: { x: 686, y: 176 },
      cir_bl: { x: 176, y: 274 },
      dia_bl: { x: 298, y: 278 },
      cir_bm: { x: 416, y: 274 },
      cir_br: { x: 534, y: 274 },
      dia_br: { x: 622, y: 278 },
      mishap: { x: 706, y: 278 },
    },
  },
  C: {
    width: 840,
    height: 376,
    nodes: {
      cir_tl: { x: 88, y: 48 },
      dia_tl: { x: 272, y: 48 },
      dia_tr: { x: 632, y: 48 },
      cir_u1: { x: 216, y: 116 },
      cir_u2: { x: 356, y: 116 },
      cir_u3: { x: 496, y: 116 },
      cir_u4: { x: 636, y: 116 },
      S: { x: 58, y: 188 },
      A: { x: 154, y: 188 },
      B: { x: 274, y: 188 },
      C: { x: 394, y: 188 },
      sq_m1: { x: 514, y: 188 },
      sq_m2: { x: 634, y: 188 },
      F: { x: 768, y: 188 },
      cir_bl: { x: 154, y: 266 },
      sq_b1: { x: 282, y: 266 },
      sq_b2: { x: 410, y: 266 },
      sq_b3: { x: 538, y: 266 },
      cir_bm: { x: 648, y: 266 },
      dia_bl: { x: 340, y: 336 },
      dia_br: { x: 580, y: 336 },
      mishap: { x: 768, y: 336 },
    },
  },
};

const SHORT_CODE_MAP = {
  S: "S",
  A: "A",
  B: "B",
  C: "C",
  F: "F",
  mishap: "☠",
  sq_1: "1",
  sq_top: "T",
  sq_mid1: "M1",
  sq_mid2: "M2",
  sq_m1: "M1",
  sq_m2: "M2",
  sq_b1: "B1",
  sq_b2: "B2",
  sq_b3: "B3",
  cir_top: "LP",
  cir_bot_left: "RL",
  cir_bot_right: "HL",
  cir_ul: "UL",
  cir_bl: "BL",
  cir_bm: "BM",
  cir_br: "BR",
  cir_tl: "TL",
  cir_u1: "U1",
  cir_u2: "U2",
  cir_u3: "U3",
  cir_u4: "U4",
  dia_mishap: "!",
  dia_tr: "!",
  dia_tl: "!",
  dia_bl: "!",
  dia_br: "!",
};

/**
 * Safe SVG element builder compatible with real browsers and Node mock DOM.
 * Always uses createElementNS and setAttribute("class", ...); skips null/undefined/false.
 */
export function svgEl(tag, attrs = {}, ...children) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) {
      continue;
    }
    if (key === "className") {
      node.setAttribute("class", String(value));
    } else if (key === "dataset" && typeof value === "object") {
      for (const [dKey, dVal] of Object.entries(value)) {
        if (dVal !== null && dVal !== undefined) {
          node.dataset[dKey] = String(dVal);
        }
      }
    } else if (key.startsWith("on") && typeof value === "function") {
      node.addEventListener(key.slice(2).toLowerCase(), value);
    } else {
      node.setAttribute(key, String(value));
    }
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) {
      continue;
    }
    node.append(
      child instanceof Node ? child : document.createTextNode(String(child))
    );
  }
  return node;
}

function clampDial(val) {
  const n = Math.round(Number(val));
  if (!Number.isFinite(n)) return 4;
  return Math.max(1, Math.min(7, n));
}

function shortNodeCode(nodeId, nodeDef) {
  if (SHORT_CODE_MAP[nodeId]) return SHORT_CODE_MAP[nodeId];
  if (nodeDef?.shape === "diamond") return "!";
  if (nodeDef?.result === "mishap") return "☠";
  if (nodeDef?.result === "figured_out") return "F";
  return String(nodeId || "?").slice(0, 3).toUpperCase();
}

function resolveChartLayout(chartMeta) {
  const chartId = String(chartMeta?.id || "A").toUpperCase();
  const preset = CHART_LAYOUTS[chartId];
  const nodesMap = chartMeta?.nodes && typeof chartMeta.nodes === "object"
    ? chartMeta.nodes
    : {};
  const nodeIds = Object.keys(nodesMap);
  const positions = {};

  if (preset) {
    let fallbackIdx = 0;
    for (const id of nodeIds) {
      if (preset.nodes[id]) {
        positions[id] = preset.nodes[id];
      } else {
        positions[id] = {
          x: 70 + (fallbackIdx % 6) * 105,
          y: 44 + Math.floor(fallbackIdx / 6) * 68,
        };
        fallbackIdx += 1;
      }
    }
    return { width: preset.width, height: preset.height, positions, chartId };
  }

  const cols = Math.max(4, Math.ceil(Math.sqrt(nodeIds.length || 1)));
  nodeIds.forEach((id, idx) => {
    positions[id] = {
      x: 70 + (idx % cols) * 116,
      y: 56 + Math.floor(idx / cols) * 76,
    };
  });
  const rows = Math.max(2, Math.ceil((nodeIds.length || 1) / cols));
  return {
    width: Math.max(480, cols * 116 + 40),
    height: Math.max(220, rows * 76 + 44),
    positions,
    chartId,
  };
}

function extractUniqueEdges(chartMeta) {
  const seen = new Set();
  const edges = [];

  if (Array.isArray(chartMeta?.edges)) {
    for (const e of chartMeta.edges) {
      const from = e?.from || e?.source;
      const to = e?.to || e?.target;
      if (!from || !to || from === to) continue;
      const key = `${from}->${to}`;
      if (!seen.has(key)) {
        seen.add(key);
        edges.push({ from, to });
      }
    }
    return edges;
  }

  const nodes = chartMeta?.nodes && typeof chartMeta.nodes === "object"
    ? chartMeta.nodes
    : {};
  for (const [fromId, nodeDef] of Object.entries(nodes)) {
    const outcomes = Array.isArray(nodeDef?.outcomes) ? nodeDef.outcomes : [];
    for (const o of outcomes) {
      const toId = o?.next_node;
      if (!toId || toId === fromId || !nodes[toId]) continue;
      const key = `${fromId}->${toId}`;
      if (!seen.has(key)) {
        seen.add(key);
        edges.push({ from: fromId, to: toId });
      }
    }
  }
  return edges;
}

function buildEdgePath(fromPt, toPt, hasReverse) {
  const dx = toPt.x - fromPt.x;
  const dy = toPt.y - fromPt.y;
  const dist = Math.hypot(dx, dy) || 1;
  const padStart = 20;
  const padEnd = 22;
  const sx = fromPt.x + (dx / dist) * Math.min(padStart, dist * 0.35);
  const sy = fromPt.y + (dy / dist) * Math.min(padStart, dist * 0.35);
  const ex = toPt.x - (dx / dist) * Math.min(padEnd, dist * 0.35);
  const ey = toPt.y - (dy / dist) * Math.min(padEnd, dist * 0.35);

  if (hasReverse) {
    const nx = -dy / dist;
    const ny = dx / dist;
    const mx = (sx + ex) / 2 + nx * 16;
    const my = (sy + ey) / 2 + ny * 16;
    return `M ${sx.toFixed(1)} ${sy.toFixed(1)} Q ${mx.toFixed(1)} ${my.toFixed(1)} ${ex.toFixed(1)} ${ey.toFixed(1)}`;
  }
  return `M ${sx.toFixed(1)} ${sy.toFixed(1)} L ${ex.toFixed(1)} ${ey.toFixed(1)}`;
}

/**
 * Render an interactive retro-CRT SVG flowchart for 1978 Examination Charts A, B, or C.
 */
export function renderArtifactFlowchartSvg(
  chartMeta,
  currentNodeId,
  historyNodes = []
) {
  if (!chartMeta || typeof chartMeta !== "object" || !chartMeta.nodes) {
    return null;
  }

  const { width, height, positions, chartId } = resolveChartLayout(chartMeta);
  const edges = extractUniqueEdges(chartMeta);
  const edgeKeys = new Set(edges.map((e) => `${e.from}->${e.to}`));

  const normalizedHistory = Array.isArray(historyNodes)
    ? historyNodes.map((n) => (typeof n === "string" ? n : n?.id)).filter(Boolean)
    : [];
  const historySet = new Set(normalizedHistory);
  const visitedEdges = new Set();
  for (let i = 0; i < normalizedHistory.length - 1; i += 1) {
    const a = normalizedHistory[i];
    const b = normalizedHistory[i + 1];
    if (a && b && a !== b) {
      visitedEdges.add(`${a}->${b}`);
    }
  }

  const activeId = currentNodeId || chartMeta.start_node || chartMeta.start || "S";
  const markerDimId = `crt-arrow-dim-${chartId}`;
  const markerLitId = `crt-arrow-lit-${chartId}`;

  const defs = svgEl(
    "defs",
    {},
    svgEl(
      "marker",
      {
        id: markerDimId,
        viewBox: "0 0 10 10",
        refX: "8",
        refY: "5",
        markerWidth: "5",
        markerHeight: "5",
        orient: "auto-start-reverse",
      },
      svgEl("path", { d: "M 0 1 L 10 5 L 0 9 z", fill: "rgba(122, 240, 168, 0.34)" })
    ),
    svgEl(
      "marker",
      {
        id: markerLitId,
        viewBox: "0 0 10 10",
        refX: "8",
        refY: "5",
        markerWidth: "6",
        markerHeight: "6",
        orient: "auto-start-reverse",
      },
      svgEl("path", { d: "M 0 1 L 10 5 L 0 9 z", fill: "#e6b868" })
    )
  );

  // Subtle CRT schematic gridlines
  const gridGroup = svgEl("g", { className: "crt-svg-grid", "aria-hidden": "true" });
  for (let gx = 40; gx < width; gx += 40) {
    gridGroup.append(
      svgEl("line", { x1: gx, y1: 0, x2: gx, y2: height, className: "crt-grid-line" })
    );
  }
  for (let gy = 40; gy < height; gy += 40) {
    gridGroup.append(
      svgEl("line", { x1: 0, y1: gy, x2: width, y2: gy, className: "crt-grid-line" })
    );
  }

  // Edges layer
  const edgeGroup = svgEl("g", { className: "crt-flowchart-edges" });
  for (const edge of edges) {
    const fromPt = positions[edge.from];
    const toPt = positions[edge.to];
    if (!fromPt || !toPt) continue;
    const isVisited = visitedEdges.has(`${edge.from}->${edge.to}`);
    const hasReverse = edgeKeys.has(`${edge.to}->${edge.from}`);
    edgeGroup.append(
      svgEl("path", {
        d: buildEdgePath(fromPt, toPt, hasReverse),
        className: `crt-edge${isVisited ? " is-visited-edge" : ""}`,
        "marker-end": `url(#${isVisited ? markerLitId : markerDimId})`,
        dataset: { from: edge.from, to: edge.to },
      })
    );
  }

  // Nodes layer
  const nodeGroup = svgEl("g", { className: "crt-flowchart-nodes" });
  for (const [nodeId, nodeDef] of Object.entries(chartMeta.nodes)) {
    const pt = positions[nodeId];
    if (!pt) continue;
    const shape = String(nodeDef?.shape || "square").toLowerCase();
    const isMishap = nodeId === "mishap" || nodeDef?.result === "mishap";
    const isDanger = shape === "diamond" || isMishap;
    const isTerminal = Boolean(nodeDef?.terminal) && !isMishap;
    const isActive = nodeId === activeId;
    const isVisited = !isActive && historySet.has(nodeId);

    const classes = ["crt-node", `shape-${shape}`];
    if (isActive) classes.push("is-active");
    else if (isVisited) classes.push("is-visited");
    if (isDanger) classes.push("is-danger");
    if (isTerminal) classes.push("is-terminal");

    let glyphEl = null;
    if (shape === "circle") {
      glyphEl = svgEl("circle", { cx: pt.x, cy: pt.y, r: "17", className: "crt-node-shape" });
    } else if (shape === "diamond") {
      const pts = `${pt.x},${pt.y - 21} ${pt.x + 22},${pt.y} ${pt.x},${pt.y + 21} ${pt.x - 22},${pt.y}`;
      glyphEl = svgEl("polygon", { points: pts, className: "crt-node-shape" });
    } else if (shape === "terminal") {
      glyphEl = svgEl("rect", {
        x: pt.x - 26,
        y: pt.y - 18,
        width: "52",
        height: "36",
        rx: "12",
        className: "crt-node-shape",
      });
    } else {
      glyphEl = svgEl("rect", {
        x: pt.x - 19,
        y: pt.y - 17,
        width: "38",
        height: "34",
        rx: "4",
        className: "crt-node-shape",
      });
    }

    const codeText = shortNodeCode(nodeId, nodeDef);
    const titleText = `${nodeDef?.label || nodeId}${nodeDef?.prompt ? ` — ${nodeDef.prompt}` : ""}`;

    nodeGroup.append(
      svgEl(
        "g",
        {
          className: classes.join(" "),
          dataset: { nodeId },
          "aria-label": titleText,
        },
        svgEl("title", {}, titleText),
        glyphEl,
        svgEl(
          "text",
          {
            x: pt.x,
            y: pt.y + 4,
            "text-anchor": "middle",
            className: "crt-node-label",
          },
          codeText
        )
      )
    );
  }

  const svg = svgEl(
    "svg",
    {
      className: "crt-flowchart-svg",
      viewBox: `0 0 ${width} ${height}`,
      role: "img",
      "aria-label": `${chartMeta.title || `Chart ${chartId}`} diagnostic schematic`,
    },
    defs,
    svgEl("rect", {
      x: 0,
      y: 0,
      width,
      height,
      className: "crt-svg-backdrop",
    }),
    gridGroup,
    edgeGroup,
    nodeGroup
  );

  const activeNodeDef = chartMeta.nodes[activeId] || {};

  return el(
    "div",
    { className: "crt-flowchart-wrap", dataset: { chartId } },
    el(
      "div",
      { className: "crt-flowchart-head" },
      el(
        "span",
        { className: "crt-eyebrow" },
        `2322 DIAGNOSTIC SCHEMATIC · CHART ${chartId} · NODE: ${activeNodeDef.label || activeId}`
      ),
      el(
        "div",
        { className: "crt-legend" },
        el("span", { className: "crt-legend-item is-active" }, "● Active"),
        el("span", { className: "crt-legend-item is-visited" }, "● Visited"),
        el("span", { className: "crt-legend-item is-danger" }, "◆ Hazard"),
        el("span", { className: "crt-legend-item is-terminal" }, "■ Goal")
      )
    ),
    svg
  );
}

function buildSineWavePath(freq, amp, phase, width = 360, height = 124, samples = 96) {
  const midY = height / 2;
  const cycles = 1.2 + Number(freq) * 0.55;
  const ampPx = 10 + Number(amp) * 6.5;
  const phaseRad = Number(phase) * (Math.PI / 3.5);
  const parts = [];
  for (let i = 0; i <= samples; i += 1) {
    const t = i / samples;
    const x = t * width;
    const y = midY - Math.sin(t * cycles * Math.PI * 2 + phaseRad) * ampPx;
    parts.push(`${i === 0 ? "M" : "L"} ${x.toFixed(1)} ${y.toFixed(1)}`);
  }
  return parts.join(" ");
}

/**
 * Render the inline 2322 Oscilloscope Diagnostic Probe mini-game widget.
 * Never alters core 1978 flow — players can always skip to classic instant roll.
 */
export function renderOscilloscopeProbeWidget({
  challenge,
  onVerified = null,
  onSkip = null,
  ctx = null,
} = {}) {
  const target = {
    freq: clampDial(challenge?.target?.freq ?? 4),
    amp: clampDial(challenge?.target?.amp ?? 4),
    phase: clampDial(challenge?.target?.phase ?? 4),
  };
  const current = {
    freq: clampDial(challenge?.initial?.freq ?? 1),
    amp: clampDial(challenge?.initial?.amp ?? 1),
    phase: clampDial(challenge?.initial?.phase ?? 1),
  };
  const telemetry = challenge?.telemetry || {};
  const telemetryMode = String(telemetry.mode || "clear_2322");
  const garbled = Boolean(telemetry.garbled);
  const maxError = Number(challenge?.max_error ?? 0);

  let busy = false;

  const lockPillEl = el("span", { className: "crt-lock-pill" }, "");
  const probePathEl = svgEl("path", {
    d: buildSineWavePath(current.freq, current.amp, current.phase),
    className: "crt-wave-probe",
  });
  const targetPathEl = svgEl("path", {
    d: buildSineWavePath(target.freq, target.amp, target.phase),
    className: "crt-wave-target",
  });

  const errorBannerEl = el(
    "div",
    { className: "crt-error-banner", role: "alert", hidden: true },
    ""
  );

  const dialReadouts = {};
  const dialButtons = { freq: [], amp: [], phase: [] };

  function computeLockStats() {
    const error =
      Math.abs(current.freq - target.freq) +
      Math.abs(current.amp - target.amp) +
      Math.abs(current.phase - target.phase);
    const lockPct = Math.max(0, Math.min(100, Math.round(100 - error * 12)));
    return { error, lockPct, inTolerance: error <= maxError };
  }

  function syncUi() {
    const { error, lockPct, inTolerance } = computeLockStats();
    probePathEl.setAttribute(
      "d",
      buildSineWavePath(current.freq, current.amp, current.phase)
    );
    lockPillEl.textContent = inTolerance
      ? `Signal Lock: ${lockPct}% · READY`
      : `Signal Lock: ${lockPct}%`;
    lockPillEl.className = `crt-lock-pill${inTolerance ? " is-locked" : ""}`;
    lockPillEl.setAttribute("data-crt-lock-error", String(error));

    for (const key of ["freq", "amp", "phase"]) {
      if (dialReadouts[key]) {
        dialReadouts[key].textContent = String(current[key]);
      }
      const [decBtn, incBtn] = dialButtons[key];
      if (decBtn) decBtn.disabled = busy || current[key] <= 1;
      if (incBtn) incBtn.disabled = busy || current[key] >= 7;
    }
    submitBtn.disabled = busy;
    skipBtn.disabled = busy;
  }

  function adjustDial(key, dir) {
    if (busy) return;
    const next = clampDial(current[key] + dir);
    if (next === current[key]) return;
    current[key] = next;
    ctx?.audio?.playSfx("panel_shift");
    syncUi();
  }

  const scopeGrid = svgEl("g", { className: "crt-scope-grid", "aria-hidden": "true" });
  for (let gx = 45; gx < 360; gx += 45) {
    scopeGrid.append(
      svgEl("line", { x1: gx, y1: 0, x2: gx, y2: 124, className: "crt-grid-line" })
    );
  }
  for (let gy = 31; gy < 124; gy += 31) {
    scopeGrid.append(
      svgEl("line", {
        x1: 0,
        y1: gy,
        x2: 360,
        y2: gy,
        className: gy === 62 ? "crt-grid-axis" : "crt-grid-line",
      })
    );
  }

  const scopeSvg = svgEl(
    "svg",
    {
      className: "crt-scope-svg",
      viewBox: "0 0 360 124",
      role: "img",
      "aria-label": "2322 oscilloscope target carrier and live diagnostic probe waveforms",
    },
    svgEl("rect", { x: 0, y: 0, width: 360, height: 124, className: "crt-svg-backdrop" }),
    scopeGrid,
    targetPathEl,
    probePathEl
  );

  const dialMeta = [
    { key: "freq", label: garbled ? "FRQ?" : "FREQ", fullName: "Frequency" },
    { key: "amp", label: garbled ? "AMP?" : "AMP", fullName: "Amplitude" },
    { key: "phase", label: garbled ? "PHS?" : "PHASE", fullName: "Phase" },
  ];

  const dialGrid = el(
    "div",
    { className: "crt-dial-grid" },
    ...dialMeta.map(({ key, label, fullName }) => {
      const decBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-sm crt-dial-btn",
          dataset: { crtDial: key, crtDir: "-1" },
          "aria-label": `Decrease ${fullName}`,
          onClick: () => adjustDial(key, -1),
        },
        "−"
      );
      const readoutEl = el(
        "span",
        {
          className: "crt-dial-readout",
          dataset: { crtDialValue: key },
          "aria-live": "polite",
        },
        String(current[key])
      );
      const incBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-sm crt-dial-btn",
          dataset: { crtDial: key, crtDir: "1" },
          "aria-label": `Increase ${fullName}`,
          onClick: () => adjustDial(key, 1),
        },
        "+"
      );
      dialReadouts[key] = readoutEl;
      dialButtons[key] = [decBtn, incBtn];

      return el(
        "div",
        {
          className: "crt-dial-row",
          tabindex: "0",
          title: `${fullName} dial (1–7). Use −/+ buttons or ArrowLeft/ArrowRight.`,
          onKeydown: (ev) => {
            if (ev.key === "ArrowLeft") {
              ev.preventDefault();
              adjustDial(key, -1);
            } else if (ev.key === "ArrowRight") {
              ev.preventDefault();
              adjustDial(key, 1);
            }
          },
        },
        el("span", { className: "crt-dial-label" }, label),
        el("div", { className: "crt-dial-controls" }, decBtn, readoutEl, incBtn)
      );
    })
  );

  const submitBtn = el(
    "button",
    {
      type: "button",
      className: "btn btn-sm crt-submit-btn",
      dataset: { crtProbeSubmit: "true" },
      onClick: async () => {
        if (busy) return;
        busy = true;
        errorBannerEl.hidden = true;
        errorBannerEl.textContent = "";
        submitBtn.textContent = "Locking…";
        syncUi();
        try {
          const res = await ctx.apiJson("/api/artifacts/probe/verify", {
            method: "POST",
            body: JSON.stringify({
              challenge_token: challenge.challenge_token,
              freq: current.freq,
              amp: current.amp,
              phase: current.phase,
            }),
          });
          ctx?.audio?.playSfx(res.matched ? "artifact_ping" : "hazard_alarm");
          if (typeof onVerified === "function") {
            onVerified(res);
          }
        } catch (err) {
          busy = false;
          submitBtn.textContent = "⚡ Lock Probe & Apply";
          errorBannerEl.hidden = false;
          errorBannerEl.textContent = err?.message || "Probe verification failed.";
          syncUi();
        }
      },
    },
    "⚡ Lock Probe & Apply"
  );

  const skipBtn = el(
    "button",
    {
      type: "button",
      className: "btn btn-secondary btn-sm",
      dataset: { crtProbeSkip: "true" },
      onClick: () => {
        if (typeof onSkip === "function") {
          onSkip();
        }
      },
    },
    "Classic 1978 Quick Roll"
  );

  const headerLabel = garbled
    ? "▒▒▓ 2322 S1GN@L C0RRUPT // 0xFF ▓▒▒"
    : String(telemetry.label || "2322 Telemetry Online").toUpperCase();

  const panel = el(
    "div",
    {
      className: `crt-console-panel is-probe${garbled ? " is-garbled" : ""}`,
      dataset: { crtTelemetry: telemetryMode },
      role: "region",
      "aria-label": "2322 Oscilloscope Diagnostic Probe",
    },
    el(
      "div",
      { className: "crt-console-header" },
      el(
        "div",
        { className: "crt-console-title-group" },
        el("span", { className: "crt-eyebrow" }, headerLabel),
        telemetry.companion_translator
          ? el(
              "span",
              { className: "crt-companion-badge" },
              `Translated by ${telemetry.companion_translator}`
            )
          : null
      ),
      lockPillEl
    ),
    telemetry.hint
      ? el(
          "p",
          { className: "crt-hint-line" },
          garbled
            ? telemetry.hint
            : `${telemetry.hint} (Drift tolerance: ±${maxError})`
        )
      : null,
    el(
      "div",
      { className: "crt-scope-frame" },
      scopeSvg,
      el(
        "div",
        { className: "crt-scope-legend" },
        el("span", { className: "crt-legend-target" }, "--- Target Carrier"),
        el("span", { className: "crt-legend-probe" }, "─── Live Probe")
      )
    ),
    dialGrid,
    errorBannerEl,
    el("div", { className: "crt-console-actions" }, submitBtn, skipBtn)
  );

  syncUi();
  return panel;
}

/**
 * Launch the Vault Stage I-V Relay Parity Lock Hacking Terminal inside ctx.openDialog().
 * Always keeps a 1-click "Classic 1978 Quick Roll" escape hatch.
 */
export async function openVaultHackTerminalModal({
  ctx,
  charId,
  room = null,
  delve = null,
  onResolved = null,
  onQuickRoll = null,
} = {}) {
  if (!ctx || typeof ctx.apiJson !== "function" || typeof ctx.openDialog !== "function") {
    return null;
  }

  let challenge;
  try {
    challenge = await ctx.apiJson("/api/expedition/vault-delve/hack/start", {
      method: "POST",
      body: JSON.stringify({ char_id: charId }),
    });
  } catch (err) {
    const msg = err?.message || "Could not establish CRT terminal uplink.";
    if (typeof ctx.showToast === "function") {
      ctx.showToast(msg, "danger", 3600);
    } else {
      showToast(msg, "danger", 3600);
    }
    return null;
  }

  const telemetry = challenge?.telemetry || {};
  const telemetryMode = String(telemetry.mode || "clear_2322");
  const garbled = Boolean(telemetry.garbled);
  const initialNodes = Array.isArray(challenge.initial_nodes)
    ? challenge.initial_nodes.map(Boolean)
    : [false, false, false, false];
  const switchMasks = Array.isArray(challenge.switch_masks)
    ? challenge.switch_masks
    : [[0, 1], [1, 2], [2, 3], [0, 2, 3]];
  const maxMoves = Math.max(1, Number(challenge.max_moves || 4));

  let nodes = [...initialNodes];
  let moves = [];
  let busy = false;

  const movesReadout = el(
    "span",
    { className: "crt-stat-pill", dataset: { crtHackMoves: "true" } },
    ""
  );
  const alignedReadout = el(
    "span",
    { className: "crt-stat-pill", dataset: { crtHackAligned: "true" } },
    ""
  );
  const errorBannerEl = el(
    "div",
    { className: "crt-error-banner", role: "alert", hidden: true },
    ""
  );

  // Live 4-Bus Relay Circuit SVG
  const busPositions = [52, 144, 236, 328];
  const busRects = [];
  const busStateLabels = [];
  const busGroups = [];
  const traceSegments = [];

  for (let i = 0; i < 3; i += 1) {
    const seg = svgEl("line", {
      x1: busPositions[i] + 32,
      y1: 50,
      x2: busPositions[i + 1] - 32,
      y2: 50,
      className: "crt-relay-trace",
    });
    traceSegments.push(seg);
  }

  for (let i = 0; i < 4; i += 1) {
    const cx = busPositions[i];
    const rect = svgEl("rect", {
      x: cx - 32,
      y: 26,
      width: 64,
      height: 48,
      rx: 6,
      className: "crt-relay-bus-box",
    });
    const busName = svgEl(
      "text",
      { x: cx, y: 46, "text-anchor": "middle", className: "crt-relay-bus-id" },
      `BUS-0${i + 1}`
    );
    const stateText = svgEl(
      "text",
      { x: cx, y: 63, "text-anchor": "middle", className: "crt-relay-bus-state" },
      "OFFLINE"
    );
    const group = svgEl(
      "g",
      { className: "crt-relay-node", dataset: { busIndex: String(i) } },
      rect,
      busName,
      stateText
    );
    busRects.push(rect);
    busStateLabels.push(stateText);
    busGroups.push(group);
  }

  const relaySvg = svgEl(
    "svg",
    {
      className: "crt-relay-svg",
      viewBox: "0 0 380 100",
      role: "img",
      "aria-label": "Four-bus Vault relay parity circuit diagram",
    },
    svgEl("rect", { x: 0, y: 0, width: 380, height: 100, className: "crt-svg-backdrop" }),
    ...traceSegments,
    ...busGroups
  );

  const switchBtns = [];
  const switchCounts = [];

  function syncUi() {
    const alignedCount = nodes.filter(Boolean).length;
    const allOnline = alignedCount === 4;

    movesReadout.textContent = `Moves: ${moves.length} / ${maxMoves}`;
    alignedReadout.textContent = `Aligned: ${alignedCount}/4`;
    alignedReadout.className = `crt-stat-pill${allOnline ? " is-locked" : ""}`;

    for (let i = 0; i < 4; i += 1) {
      const online = Boolean(nodes[i]);
      busGroups[i].setAttribute(
        "class",
        `crt-relay-node ${online ? "is-online" : "is-offline"}`
      );
      busStateLabels[i].textContent = online ? "ONLINE" : "OFFLINE";
    }
    for (let i = 0; i < 3; i += 1) {
      const lit = Boolean(nodes[i] && nodes[i + 1]);
      traceSegments[i].setAttribute(
        "class",
        `crt-relay-trace${lit ? " is-online" : ""}`
      );
    }

    const counts = [0, 0, 0, 0];
    for (const m of moves) {
      if (m >= 0 && m < 4) counts[m] += 1;
    }
    for (let i = 0; i < switchBtns.length; i += 1) {
      const c = counts[i];
      switchBtns[i].disabled = busy || moves.length >= maxMoves;
      switchBtns[i].classList.toggle("is-engaged", c % 2 === 1);
      switchBtns[i].setAttribute("aria-pressed", String(c % 2 === 1));
      switchCounts[i].textContent = c > 0 ? `×${c}` : "";
    }
    submitBtn.disabled = busy;
    resetBtn.disabled = busy || moves.length === 0;
    quickRollBtn.disabled = busy;
  }

  const switchGrid = el(
    "div",
    { className: "crt-switch-grid" },
    ...switchMasks.map((mask, idx) => {
      const countBadge = el("span", { className: "crt-switch-count" }, "");
      const busSub = garbled
        ? "???·??"
        : `BUS ${mask.map((m) => Number(m) + 1).join("·")}`;
      const btn = el(
        "button",
        {
          type: "button",
          className: "btn crt-switch-btn",
          dataset: { crtRelaySwitch: String(idx) },
          "aria-pressed": "false",
          onClick: () => {
            if (busy || moves.length >= maxMoves) return;
            moves.push(idx);
            for (const busIdx of mask) {
              const targetIdx = Number(busIdx);
              if (targetIdx >= 0 && targetIdx < 4) {
                nodes[targetIdx] = !nodes[targetIdx];
              }
            }
            ctx?.audio?.playSfx("panel_shift");
            syncUi();
          },
        },
        el("span", { className: "crt-switch-top" }, `SW-${idx + 1}`, countBadge),
        el("span", { className: "crt-switch-sub" }, busSub)
      );
      switchBtns.push(btn);
      switchCounts.push(countBadge);
      return btn;
    })
  );

  const submitBtn = el(
    "button",
    {
      type: "button",
      className: "btn crt-submit-btn",
      dataset: { crtHackSubmit: "true" },
      onClick: async () => {
        if (busy) return;
        busy = true;
        errorBannerEl.hidden = true;
        errorBannerEl.textContent = "";
        submitBtn.textContent = "Transmitting…";
        syncUi();
        try {
          const verifyRes = await ctx.apiJson(
            "/api/expedition/vault-delve/hack/verify",
            {
              method: "POST",
              body: JSON.stringify({
                challenge_token: challenge.challenge_token,
                moves: [...moves],
              }),
            }
          );
          ctx?.audio?.playSfx(verifyRes.solved ? "artifact_ping" : "hazard_alarm");
          if (typeof ctx.closeDialog === "function") {
            ctx.closeDialog();
          }
          if (typeof onResolved === "function") {
            onResolved(verifyRes);
          }
        } catch (err) {
          busy = false;
          submitBtn.textContent = "⚡ Transmit Override (+2)";
          errorBannerEl.hidden = false;
          errorBannerEl.textContent = err?.message || "Relay override check failed.";
          syncUi();
        }
      },
    },
    "⚡ Transmit Override (+2)"
  );

  const resetBtn = el(
    "button",
    {
      type: "button",
      className: "btn btn-secondary btn-sm",
      dataset: { crtHackReset: "true" },
      onClick: () => {
        if (busy) return;
        moves = [];
        nodes = [...initialNodes];
        ctx?.audio?.playSfx("panel_shift");
        syncUi();
      },
    },
    "Reset Relays"
  );

  const quickRollBtn = el(
    "button",
    {
      type: "button",
      className: "btn btn-secondary btn-sm",
      dataset: { crtHackQuickroll: "true" },
      onClick: () => {
        if (typeof ctx.closeDialog === "function") {
          ctx.closeDialog();
        }
        if (typeof onQuickRoll === "function") {
          onQuickRoll();
        }
      },
    },
    "Classic 1978 Quick Roll"
  );

  const bannerTitle = garbled
    ? "▒▒▓ R3L@Y P@R1TY L0CK // 0xFF ▓▒▒"
    : String(telemetry.label || "2322 Telemetry Online").toUpperCase();

  const content = el(
    "div",
    {
      className: `crt-terminal-modal${garbled ? " is-garbled" : ""}`,
      dataset: { crtTelemetry: telemetryMode },
    },
    el(
      "div",
      { className: "crt-console-header" },
      el(
        "div",
        { className: "crt-console-title-group" },
        el("span", { className: "crt-eyebrow" }, bannerTitle),
        telemetry.companion_translator
          ? el(
              "span",
              { className: "crt-companion-badge" },
              `Translated by ${telemetry.companion_translator}`
            )
          : null
      ),
      el("div", { className: "crt-stat-row" }, movesReadout, alignedReadout)
    ),
    telemetry.hint ? el("p", { className: "crt-hint-line" }, telemetry.hint) : null,
    challenge.hint_text
      ? el("p", { className: "crt-hint-sub" }, challenge.hint_text)
      : null,
    el("div", { className: "crt-relay-frame" }, relaySvg),
    switchGrid,
    errorBannerEl,
    el("div", { className: "crt-console-actions" }, submitBtn, resetBtn, quickRollBtn)
  );

  syncUi();

  const roomLabel = room?.code
    ? `${room.code}${room?.name ? ` · ${room.name}` : ""}`
    : challenge.room_code || "Vault Relay";
  const stageNum = challenge.security_stage || delve?.security_stage || 1;

  ctx.openDialog({
    title: garbled
      ? "▓▓ 2322 CR7 T3RM1N@L ▓▓"
      : `Stage ${stageNum} I.D. Terminal Override`,
    subtitle: `${delve?.title || "Ancient Vault"} · ${roomLabel}`,
    content,
  });

  return challenge;
}
