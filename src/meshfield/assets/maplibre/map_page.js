/* Carte PC MapLibre. Le fond raster vient du serveur local. Les objets sont au-dessus. */
const origin = window.__TILE_ORIGIN__ || "";
const emptyCollection = { type: "FeatureCollection", features: [] };

function copyEmpty() {
  return { type: "FeatureCollection", features: [] };
}

let basemapToken = "plan";
let currentCredit = "";
let styleMode = "raster";
let styleGeneration = 0;
let overlaySpecs = [];

function rasterStyle() {
  return withOverlays({
    version: 8,
    sources: {
      basemap: {
        type: "raster",
        tiles: [origin + MapBridge.basemapTilePath(basemapToken)],
        tileSize: 256,
        maxzoom: 19,
        attribution: "",
      },
      tact: { type: "geojson", data: copyEmpty() },
      draft: { type: "geojson", data: copyEmpty() },
      selectbox: { type: "geojson", data: copyEmpty() },
      mission: { type: "geojson", data: copyEmpty() },
    },
    layers: [
      { id: "basemap", type: "raster", source: "basemap" },
      {
        id: "tact-fill",
        type: "fill",
        source: "tact",
        filter: ["==", ["geometry-type"], "Polygon"],
        paint: {
          "fill-color": ["coalesce", ["get", "fillColor"], "#f0a202"],
          "fill-opacity": ["coalesce", ["get", "fillOpacity"], 0.22],
        },
      },
      {
        id: "tact-outline-case",
        type: "line",
        source: "tact",
        filter: ["==", ["geometry-type"], "Polygon"],
        paint: {
          "line-color": "#0a0e0c",
          "line-width": ["+", ["coalesce", ["get", "lineWidth"], 4], 2],
          "line-opacity": 0.9,
        },
      },
      {
        id: "tact-outline",
        type: "line",
        source: "tact",
        filter: ["all", ["==", ["geometry-type"], "Polygon"], ["!=", ["get", "dash"], 1]],
        paint: {
          "line-color": ["coalesce", ["get", "lineColor"], "#f0a202"],
          "line-width": ["coalesce", ["get", "lineWidth"], 4],
        },
      },
      {
        id: "tact-outline-dash",
        type: "line",
        source: "tact",
        filter: ["all", ["==", ["geometry-type"], "Polygon"], ["==", ["get", "dash"], 1]],
        paint: {
          "line-color": ["coalesce", ["get", "lineColor"], "#e8fff2"],
          "line-width": ["coalesce", ["get", "lineWidth"], 4],
          "line-dasharray": [2, 1],
        },
      },
      {
        id: "tact-line-case",
        type: "line",
        source: "tact",
        filter: ["==", ["geometry-type"], "LineString"],
        paint: {
          "line-color": "#0a0e0c",
          "line-width": ["+", ["coalesce", ["get", "lineWidth"], 3], 2],
          "line-opacity": 0.9,
        },
      },
      {
        id: "tact-line",
        type: "line",
        source: "tact",
        filter: ["all", ["==", ["geometry-type"], "LineString"], ["!=", ["get", "dash"], 1]],
        paint: {
          "line-color": ["coalesce", ["get", "lineColor"], "#d7e6da"],
          "line-width": ["coalesce", ["get", "lineWidth"], 3],
        },
      },
      {
        id: "tact-line-dash",
        type: "line",
        source: "tact",
        filter: ["all", ["==", ["geometry-type"], "LineString"], ["==", ["get", "dash"], 1]],
        paint: {
          "line-color": ["coalesce", ["get", "lineColor"], "#f0a202"],
          "line-width": ["coalesce", ["get", "lineWidth"], 3],
          "line-dasharray": [2, 1],
        },
      },
      {
        id: "mission-line",
        type: "line",
        source: "mission",
        paint: {
          "line-color": ["coalesce", ["get", "lineColor"], "#3ddc6e"],
          "line-width": ["coalesce", ["get", "lineWidth"], 2],
          "line-opacity": ["coalesce", ["get", "lineOpacity"], 0.85],
        },
      },
      {
        id: "draft-line",
        type: "line",
        source: "draft",
        filter: ["==", ["geometry-type"], "LineString"],
        paint: {
          "line-color": ["coalesce", ["get", "lineColor"], "#f0a202"],
          "line-width": ["coalesce", ["get", "lineWidth"], 3],
          "line-dasharray": [2, 1],
        },
      },
      {
        id: "draft-circle",
        type: "circle",
        source: "draft",
        filter: ["==", ["geometry-type"], "Point"],
        paint: {
          "circle-radius": ["coalesce", ["get", "circleRadius"], 6],
          "circle-color": ["coalesce", ["get", "circleColor"], "#f0a202"],
          "circle-stroke-color": "#ffffff",
          "circle-stroke-width": 2,
        },
      },
      {
        id: "tact-symbol-shadow",
        type: "symbol",
        source: "tact",
        filter: ["==", ["geometry-type"], "Point"],
        layout: {
          "icon-image": ["coalesce", ["get", "iconImage"], "glyph-disk"],
          "icon-size": ["*", ["coalesce", ["get", "iconSize"], 0.3], 1.08],
          "icon-allow-overlap": true,
          "icon-ignore-placement": true,
        },
        paint: {
          "icon-color": "#0a0e0c",
          "icon-opacity": 0.9,
          "icon-halo-color": "#0a0e0c",
          "icon-halo-width": 1.3,
          "icon-halo-blur": 0.25,
        },
      },
      {
        id: "tact-symbol",
        type: "symbol",
        source: "tact",
        filter: ["==", ["geometry-type"], "Point"],
        layout: {
          "icon-image": ["coalesce", ["get", "iconImage"], "glyph-disk"],
          "icon-size": ["coalesce", ["get", "iconSize"], 0.3],
          "icon-allow-overlap": true,
          "icon-ignore-placement": true,
        },
        paint: {
          "icon-color": ["coalesce", ["get", "iconColor"], "#d7e6da"],
          "icon-opacity": ["coalesce", ["get", "iconOpacity"], 1],
          "icon-halo-color": "#f7fff8",
          "icon-halo-width": 1,
        },
      },
      {
        id: "select-fill",
        type: "fill",
        source: "selectbox",
        paint: { "fill-color": "#3ddc6e", "fill-opacity": 0.15 },
      },
      {
        id: "select-line",
        type: "line",
        source: "selectbox",
        paint: { "line-color": "#e8fff2", "line-width": 2, "line-dasharray": [2, 1] },
      },
    ],
  });
}

function overlaySourceSpec(layer) {
  if (layer.type === "hillshade") {
    return {
      type: "raster-dem",
      encoding: "terrarium",
      tiles: [origin + "/v2/hill/{z}/{x}/{y}.png"],
      tileSize: 256,
      maxzoom: 15,
    };
  }
  const raw = String(layer.id).replace(/^overlay-/, "");
  return {
    type: "raster",
    tiles: [origin + "/overlay/" + raw + "/{z}/{x}/{y}.png"],
    tileSize: 256,
  };
}

function overlayPaint(layer) {
  if (layer.type === "hillshade") {
    return { "hillshade-exaggeration": layer.paint["hillshade-exaggeration"] };
  }
  return { "raster-opacity": layer.paint["raster-opacity"] };
}

function withOverlays(style) {
  const stack = MapBridge.overlayStack(overlaySpecs);
  stack.layers.forEach(function (layer, index) {
    style.sources[layer.source] = overlaySourceSpec(layer);
    style.layers.splice(1 + index, 0, {
      id: layer.id,
      type: layer.type,
      source: layer.source,
      paint: overlayPaint(layer),
    });
  });
  return style;
}

function ensureOverlays() {
  const style = rasterStyle();
  Object.keys(style.sources).forEach(function (id) {
    if (id === "basemap" || id.indexOf("overlay-") === 0) return;
    if (!map.getSource(id)) map.addSource(id, style.sources[id]);
  });
  style.layers.forEach(function (layer) {
    if (layer.id === "basemap" || layer.id.indexOf("overlay-") === 0) return;
    if (!map.getLayer(layer.id)) map.addLayer(layer);
  });
}

function syncOverlayLayers() {
  const stack = MapBridge.overlayStack(overlaySpecs);
  const wanted = {};
  stack.layers.forEach(function (layer) { wanted[layer.id] = true; });
  const current = map.getStyle();
  (current.layers || []).slice().forEach(function (layer) {
    if (layer.id.indexOf("overlay-") === 0 && !wanted[layer.id]) {
      if (map.getLayer(layer.id)) map.removeLayer(layer.id);
      if (map.getSource(layer.source)) map.removeSource(layer.source);
    }
  });
  const before = map.getLayer("tact-fill") ? "tact-fill" : undefined;
  stack.layers.forEach(function (layer) {
    if (!map.getSource(layer.source)) {
      map.addSource(layer.source, overlaySourceSpec(layer));
    }
    const paint = overlayPaint(layer);
    const paintKey = layer.type === "hillshade" ? "hillshade-exaggeration" : "raster-opacity";
    if (!map.getLayer(layer.id)) {
      map.addLayer({
        id: layer.id,
        type: layer.type,
        source: layer.source,
        paint: paint,
      }, before);
    } else {
      map.setPaintProperty(layer.id, paintKey, paint[paintKey]);
    }
  });
}

function setOverlays(specs) {
  overlaySpecs = Array.isArray(specs) ? specs : [];
  whenMap(syncOverlayLayers);
}

function traceGlyph(ctx, name) {
  ctx.beginPath();
  if (name === "triangle") {
    ctx.moveTo(32, 8);
    ctx.lineTo(56, 54);
    ctx.lineTo(8, 54);
    ctx.closePath();
    return;
  }
  if (name === "diamond") {
    ctx.moveTo(32, 6);
    ctx.lineTo(58, 32);
    ctx.lineTo(32, 58);
    ctx.lineTo(6, 32);
    ctx.closePath();
    return;
  }
  if (name === "cross") {
    const c = 32;
    const t = 9;
    const r = 26;
    ctx.moveTo(c - t, c - r);
    ctx.lineTo(c + t, c - r);
    ctx.lineTo(c + t, c - t);
    ctx.lineTo(c + r, c - t);
    ctx.lineTo(c + r, c + t);
    ctx.lineTo(c + t, c + t);
    ctx.lineTo(c + t, c + r);
    ctx.lineTo(c - t, c + r);
    ctx.lineTo(c - t, c + t);
    ctx.lineTo(c - r, c + t);
    ctx.lineTo(c - r, c - t);
    ctx.lineTo(c - t, c - t);
    ctx.closePath();
    return;
  }
  ctx.arc(32, 32, 22, 0, Math.PI * 2);
  ctx.closePath();
}

function ensureGlyphs() {
  if (!map || typeof map.addImage !== "function") return;
  if (typeof map.isStyleLoaded === "function" && !map.isStyleLoaded()) return;
  ["disk", "triangle", "diamond", "cross"].forEach(function (name) {
    [false, true].forEach(function (hollow) {
      const id = "glyph-" + name + (hollow ? "-hollow" : "");
      if (map.hasImage && map.hasImage(id)) return;
      const canvas = document.createElement("canvas");
      canvas.width = 64;
      canvas.height = 64;
      const ctx = canvas.getContext("2d");
      ctx.clearRect(0, 0, 64, 64);
      ctx.fillStyle = "#ffffff";
      ctx.strokeStyle = "#ffffff";
      ctx.lineWidth = 8;
      ctx.lineJoin = "round";
      ctx.lineCap = "round";
      traceGlyph(ctx, name);
      if (hollow) ctx.stroke();
      else ctx.fill();
      map.addImage(id, ctx.getImageData(0, 0, 64, 64), { sdf: true });
    });
  });
}

function paintCredit() {
  const inner = document.querySelector(".maplibregl-ctrl-attrib-inner");
  if (inner && currentCredit) inner.textContent = currentCredit;
}

function switchStyle(mode) {
  styleMode = mode;
  styleGeneration += 1;
  const generation = styleGeneration;
  mapReady = false;
  const next = mode === "vector" ? MapBridge.openfreemapStyle : rasterStyle();
  map.once("style.load", function () {
    if (generation !== styleGeneration) return;
    ensureOverlays();
    ensureGlyphs();
    syncOverlayLayers();
    mapReady = true;
    const zoomIn = document.querySelector(".maplibregl-ctrl-zoom-in");
    const zoomOut = document.querySelector(".maplibregl-ctrl-zoom-out");
    if (zoomIn) zoomIn.title = t("map_zoom_in");
    if (zoomOut) zoomOut.title = t("map_zoom_out");
    if (mode === "vector") paintCredit();
    else applyBasemap();
    const queued = readyQueue.splice(0);
    queued.forEach(function (fn) { fn(); });
    drawTactical();
    refreshDraft();
    if (lastMissionPayload) paintMission(lastMissionPayload);
  });
  map.setStyle(next);
}

const map = new maplibregl.Map({
  container: "map",
  style: rasterStyle(),
  center: [2.4, 46.6],
  zoom: 6,
  maxZoom: 19,
  attributionControl: true,
  dragRotate: false,
  pitchWithRotate: false,
  boxZoom: false,
  keyboard: false,
  fadeDuration: 0,
});

map.addControl(new maplibregl.NavigationControl({ showCompass: true, visualizePitch: false }), "top-left");
map.addControl(new maplibregl.ScaleControl({ maxWidth: 110, unit: "metric" }), "bottom-left");

let mapReady = false;
const readyQueue = [];
function whenMap(fn) {
  if (mapReady) fn();
  else readyQueue.push(fn);
}

function applyBasemap() {
  paintCredit();
  if (styleMode === "vector") return;
  const source = map.getSource("basemap");
  if (!source || !source.setTiles) return;
  const path = MapBridge.basemapTilePath(basemapToken);
  source.setTiles([origin + path + "?v=" + Date.now()]);
  source.attribution = currentCredit;
}

function setBasemap(token, attribution) {
  const next = MapBridge.basemapToken(token);
  if (typeof attribution === "string") currentCredit = attribution;
  const mode = next === "ofm" ? "vector" : "raster";
  basemapToken = next;
  if (mode !== styleMode) {
    switchStyle(mode);
    return;
  }
  whenMap(applyBasemap);
}

function redrawTiles() {
  whenMap(applyBasemap);
}

function focusImportedBasemap(west, south, east, north, minZ, maxZ) {
  whenMap(function () {
    if (Number.isFinite(minZ)) map.setMinZoom(minZ);
    if (Number.isFinite(maxZ) && maxZ >= 1) map.setMaxZoom(maxZ);
    if ([west, south, east, north].every(Number.isFinite)) {
      map.fitBounds([[west, south], [east, north]], {
        padding: 28,
        maxZoom: Number.isFinite(maxZ) ? maxZ : 16,
      });
    }
    applyBasemap();
  });
}

const markers = new Map();
const nodeById = new Map();
const pulsing = new Set();
const pulseUntil = new Map();
let didFit = false;
let tactPopup = null;

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, function (char) {
    return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char];
  });
}

function formatWhen(epoch) {
  if (!epoch) return "—";
  const date = new Date(epoch * 1000);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString(undefined);
}

function popupHtml(node) {
  const battery = node.battery == null ? "—" : node.battery + " %";
  const altitude = node.altitude == null ? "—" : node.altitude + " m";
  const who = node.is_local ? t("map_popup_this_radio") : "";
  return (
    '<div class="popup"><b>' + escapeHtml(node.long_name || node.short_name) +
    escapeHtml(who) + "</b><br>" +
    escapeHtml(node.short_name || "") + "<br>" + escapeHtml(t("map_popup_battery", { value: battery })) +
    "<br>" + escapeHtml(t("map_popup_altitude", { value: altitude })) +
    "<br>" + escapeHtml(t("map_popup_last_heard", { value: formatWhen(node.last_heard) })) +
    "</div>"
  );
}

function htmlMarker(lngLat, html, anchor, className) {
  const el = document.createElement("div");
  el.className = className || "node-icon";
  el.innerHTML = html;
  return new maplibregl.Marker({ element: el, anchor: anchor || "center" }).setLngLat(lngLat).addTo(map);
}

function paintPulse(id) {
  const marker = markers.get(id);
  if (!marker) return;
  const root = marker.getElement();
  if (root) root.style.zIndex = pulsing.has(id) ? "1000" : "";
  const pill = root ? root.querySelector(".node-pill") : null;
  if (pill) pill.classList.toggle("alert", pulsing.has(id));
}

function stopPulse(id) {
  pulseUntil.delete(id);
  pulsing.delete(id);
  paintPulse(id);
}

function stopPulses(ids) {
  (ids || []).forEach(stopPulse);
}

function pulseNode(id, hold) {
  const until = hold ? Infinity : Date.now() + 9000;
  const current = pulseUntil.get(id);
  if (current === Infinity && !hold) return;
  if (typeof current === "number" && current >= until) return;
  pulseUntil.set(id, until);
  pulsing.add(id);
  paintPulse(id);
  if (until !== Infinity) {
    setTimeout(function () {
      if (pulseUntil.get(id) === until) stopPulse(id);
    }, 9100);
  }
}

function bindNode(marker, node) {
  const el = marker.getElement();
  el.onclick = function (event) {
    event.stopPropagation();
    if (window.tact) window.tact.openNode(node.id);
  };
}

function fmtAge(ageS) {
  if (ageS == null || !isFinite(ageS)) return "";
  const s = Math.max(0, Math.floor(ageS));
  if (s < 60) return s + "s";
  if (s < 3600) return Math.floor(s / 60) + " min";
  return Math.floor(s / 3600) + " h";
}
const FRESH_COLOR = { ok: "#22c55e", warn: "#ffb000", bad: "#ef4444", unknown: "#9ca3af" };

function setNodes(nodes, fit) {
  whenMap(function () {
    const seen = new Set();
    const positions = [];
    (nodes || []).forEach(function (node) {
      if (node.latitude == null || node.longitude == null) return;
      seen.add(node.id);
      nodeById.set(node.id, node);
      positions.push([node.longitude, node.latitude]);
      // Forme + couleur de fraîcheur + âge (grisé si ancien) + libellé contrasté.
      const fresh = FRESH_COLOR[node.fresh] || FRESH_COLOR.unknown;
      const stale = node.fresh === "bad" || node.fresh === "unknown";
      const cls = (node.is_local ? "node-pill local" : "node-pill") + (stale ? " stale" : "") + (pulsing.has(node.id) ? " alert" : "");
      const dot = '<span class="fresh-dot" style="background:' + fresh + '"></span>';
      const age = node.age_s != null ? '<span class="age">' + escapeHtml(fmtAge(node.age_s)) + "</span>" : "";
      // Badge d'état de la dernière instruction : icône + libellé + heure (jamais couleur seule).
      const instr = node.instr
        ? '<span class="node-instr st-' + escapeHtml(String(node.instr.status || "")) + '">' +
          escapeHtml(String(node.instr.glyph || "")) + " " + escapeHtml(String(node.instr.label || "")) +
          (node.instr.time ? " " + escapeHtml(String(node.instr.time)) : "") + "</span>"
        : "";
      const html = '<div class="' + cls + '" title="' + escapeHtml(node.long_name || node.short_name || "?") + '">' +
        dot + escapeHtml(node.short_name || "?") + age + instr + "</div>";
      const existing = markers.get(node.id);
      if (existing) {
        existing.setLngLat([node.longitude, node.latitude]);
        existing.getElement().innerHTML = html;
        bindNode(existing, node);
      } else {
        const marker = htmlMarker([node.longitude, node.latitude], html, "top", "node-icon");
        marker.getElement().style.zIndex = "600";
        bindNode(marker, node);
        markers.set(node.id, marker);
      }
    });
    Array.from(markers.keys()).forEach(function (id) {
      if (!seen.has(id)) {
        markers.get(id).remove();
        markers.delete(id);
        nodeById.delete(id);
      }
    });
    paintEmpty();
    placeFloats();
    if (positions.length && (fit || !didFit)) {
      const lons = positions.map(function (p) { return p[0]; });
      const lats = positions.map(function (p) { return p[1]; });
      map.fitBounds([
        [Math.min.apply(null, lons), Math.min.apply(null, lats)],
        [Math.max.apply(null, lons), Math.max.apply(null, lats)],
      ], { padding: 32, maxZoom: 14 });
      didFit = true;
    }
    Array.from(pulsing).forEach(paintPulse);
    paintEdgeHints();
  });
}

/* Indicateurs de bord : nœuds visibles mais hors écran → pastille avec flèche. */
function paintEdgeHints() {
  if (!map || !map.getBounds) return;
  const host = document.getElementById("edge-hints");
  if (!host) return;
  const bounds = map.getBounds();
  const w = map.getContainer().clientWidth;
  const h = map.getContainer().clientHeight;
  const seen = new Set();
  nodeById.forEach(function (node, id) {
    if (node.latitude == null || node.longitude == null) return;
    if (bounds.contains([node.longitude, node.latitude])) return;
    seen.add(id);
    const p = map.project([node.longitude, node.latitude]);
    const pad = 26;
    const x = Math.max(pad, Math.min(w - pad, p.x));
    const y = Math.max(pad, Math.min(h - pad, p.y));
    let arrow = "●";
    if (p.x < pad) arrow = "◀";
    else if (p.x > w - pad) arrow = "▶";
    else if (p.y < pad) arrow = "▲";
    else if (p.y > h - pad) arrow = "▼";
    let el = host.querySelector('[data-node="' + id + '"]');
    if (!el) {
      el = document.createElement("div");
      el.className = "edge-hint";
      el.dataset.node = id;
      host.appendChild(el);
    }
    el.style.left = x + "px";
    el.style.top = y + "px";
    el.innerHTML = '<span class="arrow">' + arrow + "</span>" + escapeHtml(node.short_name || "?");
  });
  Array.from(host.children).forEach(function (el) {
    if (!seen.has(el.dataset.node)) el.remove();
  });
}

/* « Tout voir » : cadre tous les nœuds + objets tactiques. */
function fitAllContent() {
  whenMap(function () {
    const lons = [];
    const lats = [];
    nodeById.forEach(function (node) {
      if (node.latitude != null && node.longitude != null) {
        lons.push(node.longitude);
        lats.push(node.latitude);
      }
    });
    (tacticalObjects || []).forEach(function (o) {
      (o.points || []).forEach(function (pt) {
        if (pt && pt.length === 2) { lats.push(pt[0]); lons.push(pt[1]); }
      });
    });
    if (!lons.length) return;
    map.fitBounds(
      [[Math.min.apply(null, lons), Math.min.apply(null, lats)], [Math.max.apply(null, lons), Math.max.apply(null, lats)]],
      { padding: 48, maxZoom: 16 }
    );
  });
}

/* Fond simplifié / désaturé (option opération). */
function setDesaturated(on) {
  const root = document.querySelector(".maplibregl-map");
  if (root) root.classList.toggle("desaturated", !!on);
}

map.on("moveend", function () { paintEdgeHints(); });
map.on("zoomend", function () { paintEdgeHints(); });
document.getElementById("mode-fit").addEventListener("click", fitAllContent);

/* Échap = annulation de l'outil de dessin actif (comme le bouton Annuler). */
document.addEventListener("keydown", function (event) {
  if (event.key !== "Escape") return;
  if (drawMode !== "off") {
    event.preventDefault();
    clearDraft();
    paintModes();
  }
});

function focusNode(lat, lon) {
  whenMap(function () {
    map.easeTo({ center: [lon, lat], zoom: Math.max(map.getZoom(), 15) });
  });
}

function viewBounds() {
  const bounds = map.getBounds();
  return JSON.stringify(MapBridge.viewBoundsObject({
    south: bounds.getSouth(),
    west: bounds.getWest(),
    north: bounds.getNorth(),
    east: bounds.getEast(),
  }, map.getZoom()));
}

let tacticalObjects = [];
const tacticalPulse = new Map();
const tactMarks = [];
const tactLabelEntries = [];
const draftMarks = [];
let drawMode = "off";
let draft = [];
let routePick = null;
let routeEdit = null;
let swallowDraw = false;
let measureLabelMark = null;
let measurePlaceAt = 0;
let pointSeries = 0;
let pointSeriesOpen = false;
let pointIcon = 0;
let pointPlaceAt = 0;
const selected = new Set();
let menuItem = null;
let composer = null;
let composerIcon = 0;
let selectStart = null;
let selectEnd = null;
let suppressBox = false;
let undoTimer = 0;
let mailId = "";
const notes = new Map();

function setTactical(objects) {
  tacticalObjects = objects || [];
  const live = new Set(tacticalObjects.map(MapBridge.tacticalKey));
  Array.from(selected).forEach(function (key) {
    if (!live.has(key)) selected.delete(key);
  });
  whenMap(function () {
    drawTactical();
    paintEmpty();
  });
}

function drawingBlocksMap() {
  return drawMode === "point" || drawMode === "zone" || drawMode === "route" || drawMode === "measure";
}

function shortTactLabel(item) {
  const raw = item.label || item.note || (String(item.kind || "obj") + " " + String(item.object_id || ""));
  return String(raw).replace(/\s+/g, " ").trim().slice(0, 14);
}

function chipParts(item) {
  const title = String(item.title || item.label || "").replace(/\s+/g, " ").trim();
  const note = String(item.note || "").replace(/\s+/g, " ").trim();
  const who = String(item.author || "").replace(/\s+/g, " ").trim().slice(0, 18);
  const sync = String(item.sync || "").replace(/\s+/g, " ").trim();
  return {
    title: title || "?",
    note: note && note !== title ? note.slice(0, 32) : "",
    who: who,
    sync: sync,
  };
}

function chipHtml(item) {
  const part = chipParts(item);
  const code = String(item.sync_code || "stored");
  let html = '<div class="tact-chip" data-sync="' + escapeHtml(code) + '">';
  html += '<div class="tact-chip-title">' + escapeHtml(part.title) + "</div>";
  if (part.sync || part.who) {
    html += '<div class="tact-chip-meta">';
    if (part.sync) html += '<span class="tact-sync">' + escapeHtml(part.sync) + "</span>";
    if (part.who) html += '<span class="tact-who">' + escapeHtml(part.who) + "</span>";
    html += "</div>";
  }
  if (part.note) html += '<div class="tact-chip-note">' + escapeHtml(part.note) + "</div>";
  html += "</div>";
  return html;
}

function chipMetrics(item) {
  const part = chipParts(item);
  const lines = [part.title];
  const meta = [part.sync, part.who].filter(Boolean).join(" · ");
  if (meta) lines.push(meta);
  if (part.note) lines.push(part.note);
  const longest = lines.reduce(function (max, line) { return Math.max(max, line.length); }, 4);
  const width = Math.ceil(Math.min(148, Math.max(52, longest * 5.7 + 16)));
  const height = 6 + lines.length * 12;
  return { width: width, height: height, baseY: 12, half: width / 2 };
}

function labelMetrics(text, kind, item) {
  if (kind === "chip") return chipMetrics(item || {});
  const label = String(text || "?").slice(0, 14);
  const pill = kind === "pill";
  const charW = pill ? 7.2 : 6.6;
  const width = Math.ceil(Math.min(120, Math.max(28, label.length * charW + (pill ? 12 : 8))));
  // Centre vertical du label sous le point (ancrage "top" + offset de base).
  return { width: width, height: pill ? 21 : 14, baseY: pill ? 15 : 13, half: width / 2 };
}

function candidateOffsets(half) {
  const stepX = Math.max(22, half * 0.7);
  const list = [{ dx: 0, dy: 0 }];
  for (let r = 1; r <= 6; r++) {
    list.push({ dx: r * stepX, dy: 0 });
    list.push({ dx: -r * stepX, dy: 0 });
    list.push({ dx: Math.round((r * stepX) / 2), dy: r * 13 });
    list.push({ dx: -Math.round((r * stepX) / 2), dy: r * 13 });
    list.push({ dx: Math.round((r * stepX) / 2), dy: -r * 13 });
    list.push({ dx: -Math.round((r * stepX) / 2), dy: -r * 13 });
  }
  return list;
}

// Retourne un shift {dx,dy} par entrée, ou null si aucune place libre (→ masquer).
function resolveLabelShifts(entries) {
  const placed = [];
  return entries.map(function (e) {
    const cands = candidateOffsets(e.half);
    for (let i = 0; i < cands.length; i++) {
      const cx = e.pt.x + cands[i].dx;
      const cy = e.pt.y + e.baseY + cands[i].dy;
      let hit = false;
      for (let j = 0; j < placed.length; j++) {
        const o = placed[j];
        if (
          Math.abs(cx - o.x) < e.half + o.half + 4 &&
          Math.abs(cy - o.y) < (e.height + o.height) / 2 + 2
        ) {
          hit = true;
          break;
        }
      }
      if (!hit) {
        placed.push({ x: cx, y: cy, half: e.half, height: e.height });
        return cands[i];
      }
    }
    return null;
  });
}

// Recalcule les décalages de TOUS les labels (pastilles nœuds + labels tactiques)
// pour éviter les chevauchements ; recalculé au pan et au zoom.
function relayoutLabels() {
  if (!mapReady) return;
  const entries = [];
  markers.forEach(function (marker, id) {
    const node = nodeById.get(id);
    if (!node || node.latitude == null || node.longitude == null) return;
    entries.push({
      mark: marker,
      pt: map.project([node.longitude, node.latitude]),
      text: node.short_name || "?",
      kind: "pill",
    });
  });
  tactLabelEntries.forEach(function (e) {
    entries.push({ mark: e.mark, pt: map.project(e.lngLat), text: e.text, kind: "chip", item: e.item });
  });
  const metrics = entries.map(function (e) {
    const m = labelMetrics(e.text, e.kind, e.item);
    return { mark: e.mark, kind: e.kind, pt: e.pt, half: m.half, height: m.height, baseY: m.baseY };
  });
  const shifts = resolveLabelShifts(metrics);
  metrics.forEach(function (m, i) {
    const s = shifts[i] || { dx: 0, dy: 0 };
    m.mark.setOffset([s.dx, (m.kind === "pill" ? 4 : 11) + s.dy]);
    m.mark.getElement().classList.toggle("label-hidden", shifts[i] === null);
  });
}

function clearMarks(list) {
  list.forEach(function (mark) { mark.remove(); });
  list.length = 0;
}

function pulseObject() {
  const out = {};
  tacticalPulse.forEach(function (until, key) { out[key] = until; });
  return out;
}

function drawTactical() {
  ensureGlyphs();
  clearMarks(tactMarks);
  const data = MapBridge.tacticalCollection(tacticalObjects, {
    selected: selected,
    pulses: pulseObject(),
    now: Date.now(),
  });
  const source = map.getSource("tact");
  if (source) source.setData(data);
  const labelPending = [];
  tacticalObjects.forEach(function (item) {
    const points = (item.points || []).map(MapBridge.toLngLat).filter(Boolean);
    if (item.kind === "route" && points.length >= 2) {
      labelPending.push({ lngLat: points[0], item: item, text: shortTactLabel(item) });
      points.forEach(function (lngLat, index) {
        const mark = htmlMarker(
          lngLat,
          '<div class="step-num">' + (index + 1) + "</div>",
          "center",
          "node-icon"
        );
        mark.getElement().addEventListener("mousedown", function (event) {
          event.stopPropagation();
          if (drawMode === "route") {
            swallowDraw = true;
            return;
          }
        });
        if (!drawingBlocksMap()) bindMark(mark, item);
        tactMarks.push(mark);
      });
      return;
    }
    if (item.kind === "polygon" && points.length >= 3) {
      labelPending.push({
        lngLat: points[Math.floor(points.length / 2)] || points[0],
        item: item,
        text: shortTactLabel(item),
      });
      return;
    }
    if (points.length) {
      labelPending.push({ lngLat: points[0], item: item, text: shortTactLabel(item) });
    }
  });
  tactLabelEntries.length = 0;
  labelPending.forEach(function (entry) {
    const mark = htmlMarker(
      entry.lngLat,
      chipHtml(entry.item),
      "top",
      "node-icon"
    );
    mark.getElement().style.pointerEvents = "none";
    tactMarks.push(mark);
    tactLabelEntries.push({ mark: mark, lngLat: entry.lngLat, text: entry.text, item: entry.item });
  });
  relayoutLabels();
}

function bindMark(marker, item) {
  marker.getElement().addEventListener("click", function (event) {
    event.stopPropagation();
    if (drawingBlocksMap()) {
      placeDraw(eventToLatLng(marker.getLngLat()));
      return;
    }
    if (drawMode === "select") {
      toggleSelected(MapBridge.tacticalKey(item));
      return;
    }
    showTacticalPopup(item);
  });
  marker.getElement().addEventListener("contextmenu", function (event) {
    event.preventDefault();
    event.stopPropagation();
    openMenu(event, item);
  });
}

function eventToLatLng(lngLat) {
  return { lat: lngLat.lat, lng: lngLat.lng };
}

function toggleSelected(key) {
  if (selected.has(key)) selected.delete(key);
  else selected.add(key);
  drawTactical();
  paintModes();
}

function showTacticalPopup(item) {
  const tip = MapBridge.toLngLat(item.points && item.points[0]);
  if (!tip) return;
  if (tactPopup) tactPopup.remove();
  tactPopup = new maplibregl.Popup({ closeButton: false, offset: 12 })
    .setLngLat(tip)
    .setHTML(tacticalPopup(item))
    .addTo(map);
}

function openTacticalPopup(key) {
  whenMap(function () {
    focusTactical(key);
    const item = tacticalObjects.find(function (candidate) {
      return MapBridge.tacticalKey(candidate) === key;
    });
    if (!item) return;
    drawTactical();
    showTacticalPopup(item);
  });
}

function pulseTactical(key) {
  const until = Date.now() + 9000;
  tacticalPulse.set(key, until);
  whenMap(drawTactical);
  setTimeout(function () {
    if (tacticalPulse.get(key) === until) {
      tacticalPulse.delete(key);
      whenMap(drawTactical);
    }
  }, 9100);
}

function stopTacticalPulse(key) {
  if (!tacticalPulse.has(key)) return;
  tacticalPulse.delete(key);
  whenMap(drawTactical);
}

function focusTactical(key) {
  whenMap(function () {
    const item = tacticalObjects.find(function (candidate) {
      return MapBridge.tacticalKey(candidate) === key;
    });
    const points = item && item.points ? item.points : [];
    if (!points.length) return;
    if (item.kind === "polygon" && points.length >= 3) {
      const ring = points.map(MapBridge.toLngLat).filter(Boolean);
      const lons = ring.map(function (p) { return p[0]; });
      const lats = ring.map(function (p) { return p[1]; });
      map.fitBounds([
        [Math.min.apply(null, lons), Math.min.apply(null, lats)],
        [Math.max.apply(null, lons), Math.max.apply(null, lats)],
      ], { padding: 40, maxZoom: 16 });
      return;
    }
    const tip = MapBridge.toLngLat(points[0]);
    if (tip) map.easeTo({ center: tip, zoom: Math.max(map.getZoom(), 15) });
  });
}

const EARTH_M = 6371000;
function haversineM(a, b) {
  const p = MapBridge.asLatLon(a);
  const q = MapBridge.asLatLon(b);
  if (!p || !q) return 0;
  const toRad = Math.PI / 180;
  const phi1 = p[0] * toRad;
  const phi2 = q[0] * toRad;
  const dPhi = (q[0] - p[0]) * toRad;
  const dLam = (q[1] - p[1]) * toRad;
  const h = Math.sin(dPhi / 2) * Math.sin(dPhi / 2) +
    Math.cos(phi1) * Math.cos(phi2) * Math.sin(dLam / 2) * Math.sin(dLam / 2);
  return 2 * EARTH_M * Math.asin(Math.min(1, Math.sqrt(h)));
}
function formatDistanceM(meters) {
  if (!Number.isFinite(meters) || meters < 0) return "";
  if (meters < 1000) return Math.round(meters) + " m";
  return (meters / 1000).toFixed(2) + " km";
}
function pathDistanceLabel(points) {
  if (!points || points.length < 2) return "";
  const segs = [];
  for (let i = 1; i < points.length; i += 1) {
    const meters = haversineM(points[i - 1], points[i]);
    if (Number.isFinite(meters)) segs.push(meters);
  }
  if (!segs.length) return "";
  const total = segs.reduce(function (s, v) { return s + v; }, 0);
  const label = formatDistanceM(total);
  if (!label) return "";
  if (segs.length === 1) return label;
  if (segs.length <= 6) return label + " (" + segs.map(formatDistanceM).join(" + ") + ")";
  return label + " · " + t("map_segments", { n: segs.length });
}

function tacticalPopup(item) {
  const title = item.kind === "polygon" ? t("map_title_zone") : (item.kind === "route" ? t("map_title_route") : t("map_title_point"));
  const dist = item.kind === "route" ? pathDistanceLabel(item.points || []) : "";
  return (
    '<div class="popup"><b>' + escapeHtml(title) + " " + escapeHtml(item.object_id) + "</b><br>" +
    escapeHtml(item.author ? t("map_popup_emitted_by", { author: item.author }) : (item.source_id || t("map_popup_local"))) +
    (dist ? "<br>" + escapeHtml(t("map_popup_distance", { value: dist })) : "") +
    (item.note ? "<br>" + escapeHtml(item.note) : "") +
    (item.sync ? "<br>" + escapeHtml(item.sync) : "") + "</div>"
  );
}

function paintModes() {
  const root = map.getContainer();
  // Aide courte de l'outil actif (l'outil actif est aussi surligné en vert).
  const hints = {
    point: t("map_hint_point"),
    zone: t("map_hint_zone"),
    route: t("map_hint_route"),
    measure: t("map_hint_measure"),
    select: t("map_hint_select"),
    off: "",
  };
  const hint = document.getElementById("draw-hint");
  if (hint) hint.textContent = hints[drawMode] || "";
  const drawing = drawingBlocksMap();
  if (drawing) {
    map.dragPan.disable();
    map.doubleClickZoom.disable();
  } else if (!selectStart) {
    map.dragPan.enable();
    map.doubleClickZoom.enable();
  }
  root.classList.toggle("mode-point", drawMode === "point");
  root.classList.toggle("mode-zone", drawMode === "zone");
  root.classList.toggle("mode-route", drawMode === "route");
  root.classList.toggle("mode-measure", drawMode === "measure");
  root.classList.toggle("mode-select", drawMode === "select");
  document.getElementById("mode-point").classList.toggle("active", drawMode === "point");
  document.getElementById("mode-zone").classList.toggle("active", drawMode === "zone");
  document.getElementById("mode-route").classList.toggle("active", drawMode === "route");
  document.getElementById("mode-measure").classList.toggle("active", drawMode === "measure");
  document.getElementById("mode-select").classList.toggle("active", drawMode === "select");
  const routeTools = drawMode === "route";
  ["route-drop", "route-up", "route-down"].forEach(function (id) {
    document.getElementById(id).hidden = !routeTools;
  });
  // Terminer / Annuler / Tout effacer visibles uniquement en mode édition.
  const editTools = drawingBlocksMap();
  ["mode-done", "mode-cancel", "mode-wipe"].forEach(function (id) {
    document.getElementById(id).hidden = !editTools;
  });
  document.getElementById("route-up").disabled = routePick === null || routePick <= 0;
  document.getElementById("route-down").disabled = routePick === null || routePick >= draft.length - 1;
  const done = document.getElementById("mode-done");
  done.disabled = !(
    (drawMode === "point" && (draft.length >= 1 || pointSeries >= 1)) ||
    (drawMode === "zone" && draft.length >= 3) ||
    (drawMode === "route" && draft.length >= 2)
  );
  if (drawMode === "measure") done.disabled = true;
  const count = document.getElementById("draft-count");
  if (drawMode !== "point") count.title = "";
  count.classList.toggle("measure-live", drawMode === "measure" && draft.length >= 2);
  if (drawMode === "measure") {
    if (draft.length < 2) {
      count.textContent = draft.length ? t("map_count_measure_one") : t("map_count_measure_start");
    } else {
      count.textContent = t("mode_measure") + " · " + pathDistanceLabel(draft);
    }
  } else if (drawMode === "route") {
    const missing = Math.max(0, 2 - draft.length);
    const dist = draft.length >= 2 ? " · " + pathDistanceLabel(draft) : "";
    count.textContent = missing
      ? t("map_count_steps_remaining", { n: draft.length, missing: missing }) + dist
      : t("map_count_steps_done", { n: draft.length }) + dist;
  } else if (drawMode === "zone") {
    const missing = Math.max(0, 3 - draft.length);
    count.textContent = missing
      ? t("map_count_vertices_remaining", { n: draft.length, missing: missing })
      : t("map_count_vertices_done", { n: draft.length });
  } else if (drawMode === "point") {
    const n = draft.length || pointSeries;
    count.textContent = n
      ? (n === 1 ? t("map_count_point_one") : t("map_count_point_many", { n: n }))
      : t("map_count_draft");
    count.title = t("map_count_draft_tip");
  } else if (selected.size) count.textContent = t("map_count_selection", { n: selected.size });
  else count.textContent = "";
  paintPointIcons();
}

function paintPointIcons() {
  const host = document.getElementById("point-icons");
  if (!host) return;
  host.hidden = drawMode !== "point";
  host.querySelectorAll("button").forEach(function (chip) {
    chip.classList.toggle("active", Number(chip.getAttribute("data-icon")) === pointIcon);
  });
}

function enterPointSeries() {
  pointSeriesOpen = true;
  pointSeries = 0;
  if (window.tact) window.tact.notePointSeries(true);
}

function leavePointSeries() {
  if (!pointSeriesOpen) return;
  pointSeriesOpen = false;
  pointSeries = 0;
  if (window.tact) window.tact.notePointSeries(false);
}

function setPointSeriesCount(n) {
  const value = Number(n);
  pointSeries = Number.isFinite(value) && value > 0 ? Math.floor(value) : 0;
  if (drawMode === "point") paintModes();
}

/** Brouillon série (lat, lon, icon) — marqueurs locaux, pas encore sur le mesh. */
function setPointSeriesDraft(points) {
  const rows = Array.isArray(points) ? points : [];
  draft = rows.map(function (row) {
    if (!Array.isArray(row) || row.length < 2) return null;
    const lat = Number(row[0]);
    const lon = Number(row[1]);
    const icon = row.length > 2 ? Number(row[2]) : 0;
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) return null;
    return [lat, lon, Number.isFinite(icon) ? icon : 0];
  }).filter(Boolean);
  pointSeries = draft.length;
  pointSeriesOpen = true;
  whenMap(function () {
    refreshDraft();
    paintModes();
  });
}

function paintEmpty() {
  const empty = document.getElementById("empty");
  const bare = !tacticalObjects.length && !markers.size;
  empty.hidden = !bare;
  empty.textContent = t("map_empty_canvas");
}

function refreshDraft() {
  clearMarks(draftMarks);
  if (measureLabelMark) {
    measureLabelMark.remove();
    measureLabelMark = null;
  }
  const ring = draft.map(MapBridge.toLngLat).filter(Boolean);
  const features = [];
  ring.forEach(function (lngLat, index) {
    if (drawMode === "route") return;
    features.push({
      type: "Feature",
      geometry: { type: "Point", coordinates: lngLat },
      properties: {
        circleRadius: drawMode === "measure" ? (index === 0 ? 8 : 6) : (index === 0 ? 7 : 5),
        circleColor: drawMode === "measure" ? "#c084fc" : (index === 0 ? "#ff5a5a" : "#f0a202"),
      },
    });
  });
  if (drawMode === "route") {
    ring.forEach(function (lngLat, index) {
      const picked = routePick === index;
      const mark = htmlMarker(
        lngLat,
        '<div class="step-num' + (picked ? " pick" : "") + '">' + (index + 1) + "</div>",
        "center",
        "node-icon"
      );
      mark.getElement().addEventListener("mousedown", function (event) {
        event.stopPropagation();
        swallowDraw = true;
        routePick = index;
        refreshDraft();
      });
      draftMarks.push(mark);
    });
  }
  // Série de points : marqueurs seuls (pas de trait), comme Android.
  if (ring.length >= 2 && drawMode !== "point") {
    const closed = (drawMode !== "route" && drawMode !== "measure" && ring.length >= 3)
      ? ring.concat([ring[0]])
      : ring.slice();
    features.push({
      type: "Feature",
      geometry: { type: "LineString", coordinates: closed },
      properties: {
        lineColor: drawMode === "measure" ? "#c084fc" : (drawMode === "route" ? "#6eb6ff" : "#f0a202"),
        lineWidth: drawMode === "measure" ? 5 : 3,
      },
    });
    if (drawMode === "measure") {
      const label = pathDistanceLabel(draft);
      if (label) {
        measureLabelMark = htmlMarker(
          ring[ring.length - 1],
          "<span>" + escapeHtml(label) + "</span>",
          "left",
          "measure-label"
        );
      }
    }
  }
  const source = map.getSource("draft");
  if (source) source.setData({ type: "FeatureCollection", features: features });
  paintModes();
}

function clearDraft() {
  leavePointSeries();
  draft = [];
  routePick = null;
  routeEdit = null;
  drawMode = "off";
  whenMap(function () {
    refreshDraft();
    drawTactical();
  });
}

function setDrawMode(mode) {
  if (mode === "point") {
    if (drawMode !== "point") enterPointSeries();
  } else if (drawMode === "point") {
    leavePointSeries();
  }
  drawMode = mode;
  if (mode !== "zone" && mode !== "route" && mode !== "measure") {
    draft = [];
    routePick = null;
    routeEdit = null;
  }
  whenMap(function () {
    refreshDraft();
    drawTactical();
  });
}

document.getElementById("mode-point").addEventListener("click", function () {
  setDrawMode(drawMode === "point" ? "off" : "point");
});
document.getElementById("mode-zone").addEventListener("click", function () {
  if (drawMode === "zone") {
    setDrawMode("off");
    return;
  }
  draft = [];
  setDrawMode("zone");
});
document.getElementById("mode-route").addEventListener("click", function () {
  if (drawMode === "route") {
    setDrawMode("off");
    return;
  }
  draft = [];
  routePick = null;
  routeEdit = null;
  setDrawMode("route");
});
document.getElementById("mode-measure").addEventListener("click", function () {
  if (drawMode === "measure") {
    clearDraft();
    return;
  }
  draft = [];
  routePick = null;
  routeEdit = null;
  setDrawMode("measure");
});
document.getElementById("route-drop").addEventListener("click", function () {
  if (drawMode !== "route" || !draft.length) return;
  const index = routePick === null ? draft.length - 1 : routePick;
  draft.splice(index, 1);
  routePick = null;
  refreshDraft();
});
document.getElementById("route-up").addEventListener("click", function () { moveRouteStep(-1); });
document.getElementById("route-down").addEventListener("click", function () { moveRouteStep(1); });
function moveRouteStep(delta) {
  if (routePick === null) return;
  const target = routePick + delta;
  if (target < 0 || target >= draft.length) return;
  const step = draft.splice(routePick, 1)[0];
  draft.splice(target, 0, step);
  routePick = target;
  refreshDraft();
}
function finishRoute() {
  if (drawMode !== "route" || draft.length < 2 || !window.tact) return;
  const editing = routeEdit;
  routeEdit = null;
  routePick = null;
  drawMode = "off";
  paintModes();
  window.tact.commitRoute(JSON.stringify({
    points: draft,
    objectId: editing ? editing.objectId : -1,
    note: editing ? (editing.note || "") : "",
    uuid: editing ? (editing.uuid || "") : "",
    lockId: editing ? !!editing.lockId : false,
  }));
}
function loadRouteDraft(payload) {
  if (pointSeriesOpen) leavePointSeries();
  routeEdit = {
    objectId: Number(payload.objectId),
    note: payload.note || "",
    uuid: payload.uuid || "",
    lockId: !!payload.lockId,
  };
  draft = payload.points || [];
  routePick = null;
  drawMode = "route";
  whenMap(refreshDraft);
}
document.getElementById("point-icons").addEventListener("click", function (event) {
  const chip = event.target && event.target.closest ? event.target.closest("button") : null;
  if (!chip) return;
  const value = Number(chip.getAttribute("data-icon"));
  pointIcon = Number.isFinite(value) ? value : 0;
  paintPointIcons();
});
document.getElementById("mode-done").addEventListener("click", function () {
  if (drawMode === "point") {
    if (window.tact) window.tact.finishPointSeries();
    else clearDraft();
    return;
  }
  if (drawMode === "route") {
    finishRoute();
    return;
  }
  if (drawMode !== "zone" || draft.length < 3 || !window.tact) return;
  const raw = JSON.stringify(draft);
  drawMode = "off";
  paintModes();
  window.tact.commitZone(raw);
});
document.getElementById("mode-cancel").addEventListener("click", function () {
  clearDraft();
});
document.getElementById("mode-select").addEventListener("click", function () {
  closeMenu();
  setDrawMode(drawMode === "select" ? "off" : "select");
});
document.getElementById("composer-ok").addEventListener("click", publishComposer);
document.getElementById("composer-cancel").addEventListener("click", closeComposer);
document.querySelectorAll(".icon-chip").forEach(function (chip) {
  chip.addEventListener("click", function () {
    const value = Number(chip.getAttribute("data-icon"));
    composerIcon = Number.isFinite(value) ? value : 0;
    paintIcons();
  });
});
document.getElementById("undo-btn").addEventListener("click", function () {
  hideUndo();
  if (window.tact) window.tact.undoDelete();
});
document.getElementById("mail-close").addEventListener("click", closeMail);
document.getElementById("menu-delete").addEventListener("click", function () {
  const item = menuItem;
  closeMenu();
  if (item && window.tact) window.tact.deleteTactical(item.kind, Number(item.object_id));
});
document.getElementById("menu-selection").addEventListener("click", function () {
  closeMenu();
  deleteSelection();
});
document.getElementById("menu-edit").addEventListener("click", function () {
  const item = menuItem;
  closeMenu();
  if (item && window.tact) window.tact.armEdit(item.kind, Number(item.object_id));
});
const wipe = document.getElementById("mode-wipe");
let wipeTimer = 0;
function cancelWipe() {
  clearTimeout(wipeTimer);
  wipe.classList.remove("holding");
}
wipe.addEventListener("pointerdown", function (event) {
  event.preventDefault();
  wipe.classList.add("holding");
  clearTimeout(wipeTimer);
  wipeTimer = setTimeout(function () {
    wipe.classList.remove("holding");
    if (window.tact) window.tact.deleteAll();
  }, 700);
});
wipe.addEventListener("pointerup", cancelWipe);
wipe.addEventListener("pointerleave", cancelWipe);
wipe.addEventListener("pointercancel", cancelWipe);

function placeDraw(latlng) {
  if (!latlng) return;
  const lat = typeof latlng.lat === "number" ? latlng.lat : Number(latlng[0]);
  const lng = typeof latlng.lng === "number" ? latlng.lng : (
    typeof latlng.lon === "number" ? latlng.lon : Number(latlng[1])
  );
  if (!Number.isFinite(lat) || !Number.isFinite(lng)) return;
  if (drawMode === "point") {
    const now = Date.now();
    if (now - pointPlaceAt < 80) return;
    pointPlaceAt = now;
    if (window.tact) window.tact.placeSeriesPoint(lat, lng, pointIcon);
    return;
  }
  if (drawMode === "measure") {
    const now = Date.now();
    if (now - measurePlaceAt < 80) return;
    measurePlaceAt = now;
    if (draft.length >= 28) return;
    draft.push([lat, lng]);
    refreshDraft();
    return;
  }
  if (drawMode === "route") {
    if (swallowDraw) {
      swallowDraw = false;
      return;
    }
    if (draft.length >= 28) return;
    routePick = null;
    draft.push([lat, lng]);
    refreshDraft();
    return;
  }
  if (drawMode !== "zone" || draft.length >= 28) return;
  if (draft.length >= 3) {
    const first = map.project(MapBridge.toLngLat(draft[0]));
    const here = map.project([lng, lat]);
    const dx = first.x - here.x;
    const dy = first.y - here.y;
    if (dx * dx + dy * dy < 16 * 16) {
      const raw = JSON.stringify(draft);
      drawMode = "off";
      paintModes();
      drawTactical();
      if (window.tact) window.tact.commitZone(raw);
      return;
    }
  }
  draft.push([lat, lng]);
  refreshDraft();
}

function ignoredTarget(target) {
  return target && target.closest && target.closest(
    ".maplibregl-ctrl, .maplibregl-popup, .node-pill, .node-icon"
  );
}

const TACT_LAYERS = [
  "tact-fill", "tact-outline-case", "tact-outline", "tact-outline-dash",
  "tact-line-case", "tact-line", "tact-line-dash", "tact-symbol-shadow", "tact-symbol",
];

map.on("mousedown", function (event) {
  const mouse = event.originalEvent;
  if (!mouse || mouse.button !== 0) return;
  if (drawingBlocksMap()) {
    if (ignoredTarget(mouse.target)) return;
    if (swallowDraw) {
      swallowDraw = false;
      return;
    }
    placeDraw(event.lngLat);
    return;
  }
  const shift = mouse.shiftKey && drawMode === "off";
  if (suppressBox) {
    suppressBox = false;
    return;
  }
  if (drawMode !== "select" && !shift) return;
  if (ignoredTarget(mouse.target)) return;
  selectStart = event.lngLat;
  selectEnd = event.lngLat;
  map.dragPan.disable();
  setSelectBox(selectStart, selectEnd);
});

map.on("click", function (event) {
  closeMenu();
  if (drawMode === "measure" && event && event.lngLat) {
    placeDraw(event.lngLat);
    return;
  }
  if (drawingBlocksMap() || !mapReady) return;
  const hits = map.queryRenderedFeatures(event.point, { layers: TACT_LAYERS });
  if (!hits.length) return;
  const key = hits[0].properties && hits[0].properties.key;
  const item = tacticalObjects.find(function (candidate) {
    return MapBridge.tacticalKey(candidate) === key;
  });
  if (!item) return;
  if (drawMode === "select") {
    toggleSelected(key);
    return;
  }
  showTacticalPopup(item);
});

map.on("contextmenu", function (event) {
  if (!mapReady) return;
  const hits = map.queryRenderedFeatures(event.point, { layers: TACT_LAYERS });
  if (hits.length) {
    const key = hits[0].properties && hits[0].properties.key;
    const item = tacticalObjects.find(function (candidate) {
      return MapBridge.tacticalKey(candidate) === key;
    });
    if (item && event.originalEvent) {
      event.originalEvent.preventDefault();
      openMenu(event.originalEvent, item);
      return;
    }
  }
  if (!selected.size) {
    closeMenu();
    return;
  }
  if (event.originalEvent) openMenu(event.originalEvent, null);
});

map.on("mousemove", function (event) {
  if (!selectStart) return;
  selectEnd = event.lngLat;
  setSelectBox(selectStart, selectEnd);
});

function setSelectBox(a, b) {
  const source = map.getSource("selectbox");
  if (!source) return;
  const ring = [
    [a.lng, a.lat],
    [b.lng, a.lat],
    [b.lng, b.lat],
    [a.lng, b.lat],
    [a.lng, a.lat],
  ];
  source.setData({
    type: "Feature",
    geometry: { type: "Polygon", coordinates: [ring] },
    properties: {},
  });
}

function boxBounds(a, b) {
  return {
    south: Math.min(a.lat, b.lat),
    north: Math.max(a.lat, b.lat),
    west: Math.min(a.lng, b.lng),
    east: Math.max(a.lng, b.lng),
  };
}

function finishSelect() {
  if (!selectStart || !selectEnd) return;
  const a = selectStart;
  const b = selectEnd;
  selectStart = null;
  selectEnd = null;
  const source = map.getSource("selectbox");
  if (source) source.setData(copyEmpty());
  if (!drawingBlocksMap()) map.dragPan.enable();
  const bounds = boxBounds(a, b);
  const corner = map.project([bounds.west, bounds.north]);
  const other = map.project([bounds.east, bounds.south]);
  if (Math.abs(corner.x - other.x) < 8 && Math.abs(corner.y - other.y) < 8) return;
  tacticalObjects.forEach(function (item) {
    const points = (item.points || []).map(MapBridge.asLatLon).filter(Boolean);
    const span = item.kind === "route" ? 2 : 3;
    let hit = false;
    if (item.kind === "polygon" || item.kind === "route") {
      if (points.length >= span) {
        let south = Infinity;
        let north = -Infinity;
        let west = Infinity;
        let east = -Infinity;
        points.forEach(function (p) {
          south = Math.min(south, p[0]);
          north = Math.max(north, p[0]);
          west = Math.min(west, p[1]);
          east = Math.max(east, p[1]);
        });
        hit = south <= bounds.north && north >= bounds.south && west <= bounds.east && east >= bounds.west;
      }
    } else {
      hit = points.some(function (p) {
        return p[0] >= bounds.south && p[0] <= bounds.north && p[1] >= bounds.west && p[1] <= bounds.east;
      });
    }
    if (hit) selected.add(MapBridge.tacticalKey(item));
  });
  drawTactical();
  paintModes();
}
map.on("mouseup", finishSelect);
window.addEventListener("mouseup", finishSelect);
map.on("move", placeFloats);

function openMenu(event, item) {
  menuItem = item;
  const menu = document.getElementById("menu");
  const one = document.getElementById("menu-delete");
  const many = document.getElementById("menu-selection");
  const edit = document.getElementById("menu-edit");
  one.hidden = !item;
  many.hidden = selected.size < 1;
  many.textContent = t("map_delete_selection_count", { n: selected.size });
  edit.hidden = !item || item.deleted;
  menu.hidden = false;
  const x = Math.min(event.clientX, window.innerWidth - 200);
  const y = Math.min(event.clientY, window.innerHeight - 160);
  menu.style.left = x + "px";
  menu.style.top = y + "px";
}

function closeMenu() {
  document.getElementById("menu").hidden = true;
  menuItem = null;
}

function deleteSelection() {
  const rows = tacticalObjects.filter(function (item) {
    return selected.has(MapBridge.tacticalKey(item));
  }).map(function (item) {
    return { kind: item.kind, object_id: Number(item.object_id) };
  });
  if (rows.length && window.tact) window.tact.deleteSelection(JSON.stringify(rows));
}

function clearSelection() {
  selected.clear();
  whenMap(drawTactical);
  paintModes();
}

function paintIcons() {
  const point = composer && composer.kind === "waypoint";
  const names = [t("map_icon_generic"), t("map_icon_danger"), t("map_icon_rally"), t("map_icon_health")];
  document.getElementById("composer-swatch").hidden = !point;
  document.getElementById("composer-kind").hidden = !point;
  if (point) {
    document.getElementById("composer-kind").textContent = names[composerIcon] || names[0];
    document.getElementById("composer-swatch").style.background = ({ 0: "#3ddc6e", 1: "#ff5a5a", 2: "#f0a202", 3: "#6eb6ff" })[composerIcon] || "#d7e6da";
  }
  document.querySelectorAll(".icon-chip").forEach(function (chip) {
    chip.hidden = !point;
    chip.classList.toggle("active", Number(chip.getAttribute("data-icon")) === composerIcon);
  });
}

function openComposer(payload) {
  composer = payload || null;
  if (!composer) return;
  closeMenu();
  composerIcon = Number(composer.icon) || 0;
  const title = composer.kind === "polygon" ? t("map_title_zone") : (composer.kind === "route" ? t("map_title_route") : t("map_title_point"));
  let heading = (composer.editing ? t("map_title_edit_prefix") : "") + title + " " + composer.objectId;
  if (composer.kind === "route" && Array.isArray(composer.points)) {
    const dist = pathDistanceLabel(composer.points);
    if (dist) heading += " · " + dist;
  }
  document.getElementById("composer-title").textContent = heading;
  document.getElementById("composer-id").value = composer.objectId;
  document.getElementById("composer-id").disabled = !!composer.lockId;
  document.getElementById("composer-id").readOnly = !!composer.lockId;
  document.getElementById("composer-note").value = composer.note || "";
  document.getElementById("composer-ok").textContent = composer.editing ? t("map_composer_save") : t("map_composer_place");
  document.getElementById("composer").hidden = false;
  paintIcons();
  document.getElementById("composer-note").focus();
}

function closeComposer() {
  composer = null;
  document.getElementById("composer").hidden = true;
  document.getElementById("composer-id").disabled = false;
  document.getElementById("composer-id").readOnly = false;
  clearDraft();
}

function publishComposer() {
  if (!composer || !window.tact) return;
  const typed = Number(document.getElementById("composer-id").value);
  const ident = composer.lockId
    ? Number(composer.objectId)
    : (Number.isFinite(typed) ? typed : composer.objectId);
  const note = document.getElementById("composer-note").value || "";
  window.tact.publishDraft(
    composer.kind,
    ident,
    composer.kind === "waypoint" ? composerIcon : 0,
    note,
    JSON.stringify(composer.points || []),
    composer.uuid || ""
  );
}

function showUndo(text) {
  document.getElementById("undo-text").textContent = text;
  const bar = document.getElementById("undo");
  bar.style.bottom = document.getElementById("composer").hidden ? "12px" : "76px";
  bar.hidden = false;
  clearTimeout(undoTimer);
  undoTimer = setTimeout(function () {
    hideUndo();
    if (window.tact) window.tact.dropUndo();
  }, 8000);
}

function hideUndo() {
  clearTimeout(undoTimer);
  document.getElementById("undo").hidden = true;
}

function hubAction(action, text) {
  if (!window.tact || !mailId) return;
  window.tact.nodeHub(action, mailId, text || "");
}

function hubButton(item, cls) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = cls || "";
  btn.textContent = item.label || item.id;
  if (item.active) btn.classList.add("active");
  if (cls && item.active) btn.classList.add("active");
  btn.title = item.tip || item.label || "";
  btn.addEventListener("click", function () { hubAction(item.id); });
  return btn;
}

function showNodeHub(payload) {
  payload = payload || {};
  mailId = payload.id || "";
  document.getElementById("mail-title").textContent = payload.title || t("map_node_default");
  document.getElementById("mail-meta").textContent = payload.meta || "";
  // Popup simplifiée : 3 actions principales, puis les secondaires en rangée
  // compacte (pas de « Plus »), « Effacer » isolé en rouge en bas. Pas de chat ici.
  const actions = document.getElementById("mail-actions");
  actions.innerHTML = "";
  (payload.main || []).forEach(function (item) { actions.appendChild(hubButton(item, "hub-main")); });
  const more = payload.more || [];
  if (more.length) {
    const sep = document.createElement("span");
    sep.className = "hub-sep";
    actions.appendChild(sep);
    more.forEach(function (item) { actions.appendChild(hubButton(item, "hub-more-btn")); });
  }
  const dangerBox = document.getElementById("mail-danger");
  if (dangerBox) {
    dangerBox.innerHTML = "";
    (payload.danger || []).forEach(function (item) { dangerBox.appendChild(hubButton(item, "hub-danger-btn")); });
    dangerBox.hidden = !(payload.danger || []).length;
  }
  document.getElementById("mail").hidden = false;
  placeFloats();
}

function closeMail() {
  mailId = "";
  document.getElementById("mail").hidden = true;
}

function showNodeNote(id, who, text) {
  notes.set(id || "?", { who: who || t("map_note_default"), text: text || "", until: Date.now() + 12000 });
  placeFloats();
  setTimeout(placeFloats, 12100);
}

function placeFloats() {
  const host = document.getElementById("toasts");
  if (!host) return;
  host.innerHTML = "";
  const now = Date.now();
  notes.forEach(function (note, id) {
    if (note.until < now) {
      notes.delete(id);
      return;
    }
    const bubble = document.createElement("button");
    bubble.type = "button";
    bubble.className = "toast";
    bubble.textContent = note.who + " : " + note.text;
    bubble.addEventListener("click", function () {
      if (window.tact && id !== "?") window.tact.openNode(id);
    });
    const marker = markers.get(id);
    if (marker && mapReady) {
      const ll = marker.getLngLat();
      const point = map.project([ll.lng, ll.lat]);
      bubble.style.position = "fixed";
      bubble.style.left = (point.x + 28) + "px";
      bubble.style.top = Math.max(56, point.y - 8) + "px";
    }
    host.appendChild(bubble);
  });
  const mail = document.getElementById("mail");
  if (!mail.hidden && mailId && markers.get(mailId) && mapReady) {
    const ll = markers.get(mailId).getLngLat();
    const point = map.project([ll.lng, ll.lat]);
    mail.style.left = Math.min(point.x + 16, window.innerWidth - 340) + "px";
    mail.style.top = Math.max(56, point.y - 8) + "px";
  } else if (!mail.hidden) {
    mail.style.left = "46px";
    mail.style.top = "72px";
  }
}

function mapShortcut(action) {
  const typing = document.activeElement &&
    (document.activeElement.tagName === "INPUT" || document.activeElement.tagName === "TEXTAREA");
  if (action === "delete") {
    if (typing) return;
    if (selected.size) deleteSelection();
    return;
  }
  if (action !== "escape") return;
  if (!document.getElementById("menu").hidden) {
    closeMenu();
    return;
  }
  if (composer) {
    closeComposer();
    return;
  }
  if (!document.getElementById("mail").hidden) {
    closeMail();
    return;
  }
  if (drawMode !== "off" || draft.length) {
    clearDraft();
    return;
  }
  clearSelection();
}

document.addEventListener("keydown", function (event) {
  if (event.key === "Escape") mapShortcut("escape");
  if (event.key === "Delete" || (event.key === "Backspace" && event.target === document.body)) {
    mapShortcut("delete");
  }
  if (event.key === "Enter" && composer && event.target && event.target.id === "composer-note") {
    event.preventDefault();
    publishComposer();
  }
});

let missionReplay = null;
let missionLock = false;
let lockPressTimer = 0;

function setMissionChrome(opts) {
  opts = opts || {};
  document.body.classList.toggle("mission-night", !!opts.night);
  document.body.classList.toggle("mission-big", !!opts.big);
  missionLock = !!opts.lock;
  document.getElementById("mission-lock").classList.toggle("on", missionLock);
}

let lastMissionPayload = null;

function paintMission(payload) {
    payload = payload || {};
    if (missionReplay) {
      missionReplay.remove();
      missionReplay = null;
    }
    const colors = ["#6eb6ff", "#f0a202", "#ff5a5a", "#c084fc", "#34d399", "#fb7185"];
    const features = [];
    let colorIndex = 0;
    const crumbs = payload.crumbs || {};
    Object.keys(crumbs).forEach(function (key) {
      const pts = (crumbs[key] || []).map(MapBridge.toLngLat).filter(Boolean);
      if (pts.length < 2) return;
      features.push({
        type: "Feature",
        geometry: { type: "LineString", coordinates: pts },
        properties: { lineColor: colors[colorIndex % colors.length], lineWidth: 2, lineOpacity: 0.8 },
      });
      colorIndex += 1;
    });
    const primary = (payload.primary || []).map(MapBridge.toLngLat).filter(Boolean);
    if (primary.length >= 2) {
      // Trace en dégradé : sombre (ancien) → vif (récent, fin de la trace).
      for (let i = 0; i + 1 < primary.length; i++) {
        const t = primary.length > 1 ? i / (primary.length - 1) : 1;
        const r = Math.round(0x1a + (0x3d - 0x1a) * t);
        const g = Math.round(0x6e + (0xdc - 0x6e) * t);
        const b = Math.round(0x35 + (0x6e - 0x35) * t);
        features.push({
          type: "Feature",
          geometry: { type: "LineString", coordinates: [primary[i], primary[i + 1]] },
          properties: {
            lineColor: "rgb(" + r + "," + g + "," + b + ")",
            lineWidth: 3,
            lineOpacity: 0.55 + 0.4 * t,
          },
        });
      }
    }
    const source = map.getSource("mission");
    if (source) source.setData({ type: "FeatureCollection", features: features });
    if (payload.replay && payload.replay.length === 2) {
      const at = MapBridge.toLngLat(payload.replay);
      if (at) missionReplay = htmlMarker(at, '<div class="mission-replay"></div>', "center", "node-icon");
    }
}

function setMissionTraces(payload) {
  lastMissionPayload = payload || {};
  whenMap(function () { paintMission(lastMissionPayload); });
}

function fitMissionBounds(south, west, north, east) {
  if ([south, west, north, east].some(function (v) { return typeof v !== "number"; })) return;
  whenMap(function () {
    map.fitBounds([[west, south], [east, north]], { maxZoom: 17 });
  });
}

function missionViewBounds() {
  return viewBounds();
}

map.on("dragstart", function () {
  if (window.tact && window.tact.missionPan) window.tact.missionPan();
});
map.on("zoomstart", function () {
  if (window.tact && window.tact.missionPan) window.tact.missionPan();
});
map.on("zoomend", function () {
  if (mapReady) drawTactical();
});

(function bindLockGesture() {
  const overlay = document.getElementById("mission-lock");
  function arm() {
    clearTimeout(lockPressTimer);
    lockPressTimer = setTimeout(function () {
      if (window.tact && window.tact.missionUnlock) window.tact.missionUnlock();
    }, 700);
  }
  function cancel() { clearTimeout(lockPressTimer); }
  overlay.addEventListener("mousedown", arm);
  overlay.addEventListener("mouseup", cancel);
  overlay.addEventListener("mouseleave", cancel);
  overlay.addEventListener("touchstart", function (e) { e.preventDefault(); arm(); }, { passive: false });
  overlay.addEventListener("touchend", cancel);
  overlay.addEventListener("touchcancel", cancel);
})();

function bindTacticalBridge() {
  // WebView2 (qtwebview2) : window.qtwebview2.api.<slot>(...) → Promise.
  // Ancien QWebChannel (qt.webChannelTransport) plus utilisé sur PC.
  const api = window.qtwebview2 && window.qtwebview2.api;
  if (!api) {
    setTimeout(bindTacticalBridge, 40);
    return;
  }
  const names = [
    "placePoint", "placeSeriesPoint", "finishPointSeries", "notePointSeries",
    "commitZone", "commitRoute", "publishDraft", "deleteTactical",
    "deleteSelection", "deleteAll", "undoDelete", "dropUndo", "armEdit",
    "openNode", "nodeHub", "missionPan", "viewMoved", "missionUnlock",
  ];
  window.tact = {};
  names.forEach(function (name) {
    window.tact[name] = function () {
      const args = Array.prototype.slice.call(arguments);
      try {
        const ret = api[name].apply(null, args);
        if (ret && typeof ret.then === "function") ret.catch(function () {});
      } catch (_err) { /* ignore */ }
    };
  });
  reportViewCenter();
}

function reportViewCenter() {
  if (!window.tact || !window.tact.viewMoved || !mapReady) return;
  const center = map.getCenter();
  window.tact.viewMoved(center.lat, center.lng);
}

map.on("moveend", function () {
  reportViewCenter();
  relayoutLabels();
});
map.on("load", function () {
  if (styleGeneration !== 0) return;
  mapReady = true;
  const zoomIn = document.querySelector(".maplibregl-ctrl-zoom-in");
  const zoomOut = document.querySelector(".maplibregl-ctrl-zoom-out");
  if (zoomIn) zoomIn.title = t("map_zoom_in");
  if (zoomOut) zoomOut.title = t("map_zoom_out");
  applyBasemap();
  ensureGlyphs();
  syncOverlayLayers();
  const queued = readyQueue.splice(0);
  queued.forEach(function (fn) { fn(); });
  map.resize();
  reportViewCenter();
});
window.addEventListener("resize", function () { map.resize(); });
bindTacticalBridge();
