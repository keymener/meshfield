/* Pont carte PC : jeton de fond et objets tactiques au-dessus du raster.
   Pas de dépendance MapLibre : testable par Node. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  root.MapBridge = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  const SYNC_GREEN = "#3ddc6e";
  const SYNC_AMBER = "#f0a202";
  const SYNC_RED = "#ff5a5a";
  const SYNC_NEUTRAL = "#d7e6da";
  const SYNC_INCOMING = "#00c2ff";
  const SELECT_COLOR = "#e8fff2";
  const ZONE_FILL = "#c5d0c8";
  const ICON_SIZE = 0.3;
  const ICON_SIZE_PICKED = 0.36;
  const ICON_SIZE_HOT = 0.42;

  // Style public figé : liberty. Ce n'est pas une tuile PNG.
  const OPENFREEMAP_STYLE = "https://tiles.openfreemap.org/styles/liberty";

  function basemapToken(token) {
    if (token === "sat") return "sat";
    if (token === "eox") return "eox";
    if (token === "ofm") return "ofm";
    return "plan";
  }

  function catalogId(token) {
    const kind = basemapToken(token);
    if (kind === "sat") return "ign-ortho";
    if (kind === "eox") return "eox-cloudless";
    if (kind === "ofm") return "openfreemap";
    return "ign-plan";
  }

  function basemapTilePath(token) {
    return "/v2/" + basemapToken(token) + "/{z}/{x}/{y}.png";
  }

  function tacticalKey(item) {
    return String((item && item.kind) || "waypoint") + ":" + String(item ? item.object_id : "");
  }

  function selectedHas(selected, key) {
    if (!selected) return false;
    if (typeof selected.has === "function") return selected.has(key);
    if (Array.isArray(selected)) return selected.indexOf(key) !== -1;
    return !!selected[key];
  }

  function asLatLon(point) {
    if (!point) return null;
    if (typeof point.lat === "number" && (typeof point.lng === "number" || typeof point.lon === "number")) {
      return [point.lat, typeof point.lng === "number" ? point.lng : point.lon];
    }
    if (Array.isArray(point) && point.length >= 2) {
      const lat = Number(point[0]);
      const lon = Number(point[1]);
      if (Number.isFinite(lat) && Number.isFinite(lon)) return [lat, lon];
    }
    return null;
  }

  function toLngLat(point) {
    const ll = asLatLon(point);
    return ll ? [ll[1], ll[0]] : null;
  }

  function glyphName(icon) {
    const n = Number(icon);
    if (n === 1) return "triangle";
    if (n === 2) return "diamond";
    if (n === 3) return "cross";
    return "disk";
  }

  function syncPaint(code) {
    if (code === "displayed") {
      return { color: SYNC_GREEN, opacity: 1, hollow: 0, dash: 0, thick: 0 };
    }
    if (code === "pending" || code === "quota_wait") {
      return { color: SYNC_AMBER, opacity: 0.55, hollow: 0, dash: 1, thick: 0 };
    }
    if (code === "unconfirmed") {
      return { color: SYNC_RED, opacity: 1, hollow: 1, dash: 0, thick: 1 };
    }
    if (code === "received") {
      return { color: SYNC_INCOMING, opacity: 1, hollow: 0, dash: 0, thick: 0 };
    }
    return { color: SYNC_NEUTRAL, opacity: 1, hollow: 0, dash: 0, thick: 0 };
  }

  function roleIcon(icon, hollow) {
    return "glyph-" + glyphName(icon) + (hollow ? "-hollow" : "");
  }

  function feature(geometryType, coordinates, properties) {
    return {
      type: "Feature",
      geometry: { type: geometryType, coordinates: coordinates },
      properties: properties,
    };
  }

  function tacticalCollection(objects, state) {
    state = state || {};
    const now = typeof state.now === "number" ? state.now : 0;
    const pulses = state.pulses || {};
    const features = [];
    (objects || []).forEach(function (item) {
      const ring = (item.points || []).map(toLngLat).filter(Boolean);
      const key = tacticalKey(item);
      const hot = typeof pulses[key] === "number" && pulses[key] > now;
      const picked = selectedHas(state.selected, key);
      const paint = syncPaint(item.sync_code);
      if (item.kind === "route" && ring.length >= 2) {
        features.push(feature("LineString", ring, {
          key: key,
          layer: "tact",
          kind: "route",
          lineColor: hot ? SYNC_AMBER : (picked ? SELECT_COLOR : paint.color),
          lineWidth: hot ? 8 : (picked || paint.thick ? 6 : 3),
          dash: !hot && !picked && paint.dash ? 1 : 0,
        }));
        return;
      }
      if (item.kind === "polygon" && ring.length >= 3) {
        features.push(feature("Polygon", [ring.concat([ring[0]])], {
          key: key,
          layer: "tact",
          kind: "polygon",
          lineColor: hot ? SYNC_AMBER : (picked ? SELECT_COLOR : paint.color),
          lineWidth: hot ? 8 : (picked || paint.thick ? 6 : 4),
          fillColor: hot ? SYNC_RED : ZONE_FILL,
          fillOpacity: hot ? 0.62 : (picked ? 0.42 : 0.34),
          dash: !hot && !picked && paint.dash ? 1 : 0,
        }));
        return;
      }
      if (!ring.length) return;
      const hollow = !hot && !picked && paint.hollow;
      features.push(feature("Point", ring[0], {
        key: key,
        layer: "tact",
        kind: item.kind || "waypoint",
        iconImage: roleIcon(item.icon, hollow),
        iconColor: hot ? SYNC_RED : (picked ? SELECT_COLOR : paint.color),
        iconOpacity: hot || picked ? 1 : paint.opacity,
        iconSize: hot ? ICON_SIZE_HOT : (picked ? ICON_SIZE_PICKED : ICON_SIZE),
        iconHalo: hot || picked ? 1.6 : (paint.dash ? 1.8 : (hollow ? 1.2 : 0.6)),
      }));
    });
    return { type: "FeatureCollection", features: features };
  }

  function overlayStack(overlays) {
    const layers = [];
    (overlays || []).forEach(function (item) {
      if (!item || !item.visible) return;
      const raw = Math.round(Number(item.opacity));
      const percent = Math.max(0, Math.min(100, raw === raw ? raw : 0));
      const id = "overlay-" + String(item.id || "");
      const amount = percent / 100;
      if (item.kind === "hillshade") {
        layers.push({
          id: id,
          type: "hillshade",
          source: id,
          encoding: "terrarium",
          paint: { "hillshade-exaggeration": amount },
        });
        return;
      }
      layers.push({
        id: id,
        type: "raster",
        source: id,
        paint: { "raster-opacity": amount },
      });
    });
    const order = ["basemap"];
    layers.forEach(function (layer) { order.push(layer.id); });
    order.push("layer_waypoints");
    return { layers: layers, order: order };
  }

  function viewBoundsObject(bounds, zoom) {
    return {
      south: bounds.south,
      west: bounds.west,
      north: bounds.north,
      east: bounds.east,
      zoom: zoom,
    };
  }

  return {
    basemapToken: basemapToken,
    catalogId: catalogId,
    basemapTilePath: basemapTilePath,
    openfreemapStyle: OPENFREEMAP_STYLE,
    overlayStack: overlayStack,
    tacticalKey: tacticalKey,
    tacticalCollection: tacticalCollection,
    viewBoundsObject: viewBoundsObject,
    asLatLon: asLatLon,
    toLngLat: toLngLat,
  };
});
