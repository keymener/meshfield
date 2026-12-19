"use strict";

const assert = require("assert");
const path = require("path");
const bridge = require(path.join(
  __dirname,
  "..",
  "src",
  "meshfield",
  "assets",
  "maplibre",
  "map_bridge.js"
));

assert.strictEqual(bridge.basemapToken("plan"), "plan");
assert.strictEqual(bridge.basemapToken("sat"), "sat");
assert.strictEqual(bridge.basemapToken("eox"), "eox");
assert.strictEqual(bridge.basemapToken("autre"), "plan");
assert.strictEqual(bridge.catalogId("plan"), "ign-plan");
assert.strictEqual(bridge.catalogId("sat"), "ign-ortho");
assert.strictEqual(bridge.catalogId("eox"), "eox-cloudless");
assert.strictEqual(bridge.basemapToken("ofm"), "ofm");
assert.strictEqual(bridge.catalogId("ofm"), "openfreemap");
assert.strictEqual(bridge.openfreemapStyle, "https://tiles.openfreemap.org/styles/liberty");
assert.ok(!bridge.openfreemapStyle.includes("natural-earth"));
assert.strictEqual(bridge.basemapTilePath("eox"), "/v2/eox/{z}/{x}/{y}.png");
assert.strictEqual(bridge.basemapTilePath("sat"), "/v2/sat/{z}/{x}/{y}.png");
assert.ok(!bridge.basemapTilePath("plan").includes("openfreemap"));

const collection = bridge.tacticalCollection([
  { kind: "waypoint", object_id: 4, icon: 1, points: [[48.1, 2.2]] },
  { kind: "route", object_id: 8, points: [[48.0, 2.0], [48.2, 2.4]] },
  { kind: "polygon", object_id: 9, points: [[48.0, 2.0], [48.1, 2.2], [48.0, 2.4]] },
], { selected: new Set(["waypoint:4"]), now: 0, pulses: {} });

assert.strictEqual(collection.type, "FeatureCollection");
assert.strictEqual(collection.features.length, 3);
const point = collection.features.find((feature) => feature.geometry.type === "Point");
const line = collection.features.find((feature) => feature.geometry.type === "LineString");
const polygon = collection.features.find((feature) => feature.geometry.type === "Polygon");
assert.strictEqual(point.properties.layer, "tact");
assert.strictEqual(point.properties.key, "waypoint:4");
assert.strictEqual(point.properties.iconImage, "glyph-triangle");
assert.strictEqual(point.properties.iconColor, "#e8fff2");
assert.strictEqual(point.properties.iconSize, 0.36);
assert.deepStrictEqual(point.geometry.coordinates, [2.2, 48.1]);
assert.strictEqual(line.properties.layer, "tact");
assert.strictEqual(line.properties.kind, "route");
assert.strictEqual(line.properties.lineColor, "#d7e6da");
assert.strictEqual(line.properties.dash, 0);
assert.strictEqual(polygon.properties.kind, "polygon");
assert.strictEqual(polygon.properties.fillColor, "#c5d0c8");
assert.strictEqual(polygon.properties.dash, 0);
assert.strictEqual(polygon.geometry.coordinates[0][0][0], 2.0);
assert.ok(collection.features.every((feature) => feature.properties.layer === "tact"));

const marked = bridge.tacticalCollection([
  { kind: "waypoint", object_id: 1, icon: 3, sync_code: "displayed", points: [[48.1, 2.2]] },
  { kind: "waypoint", object_id: 2, icon: 0, sync_code: "unconfirmed", points: [[48.2, 2.3]] },
  { kind: "waypoint", object_id: 3, icon: 2, sync_code: "pending", points: [[48.3, 2.4]] },
  { kind: "waypoint", object_id: 5, icon: 1, sync_code: "quota_wait", points: [[48.4, 2.5]] },
  { kind: "waypoint", object_id: 11, icon: 3, sync_code: "received", points: [[48.5, 2.6]] },
  { kind: "route", object_id: 6, sync_code: "pending", points: [[48.0, 2.0], [48.2, 2.4]] },
  { kind: "route", object_id: 7, sync_code: "displayed", points: [[48.0, 2.1], [48.2, 2.5]] },
  { kind: "polygon", object_id: 10, sync_code: "unconfirmed", points: [[48.0, 2.0], [48.1, 2.2], [48.0, 2.4]] },
], { now: 0, pulses: {} });
const byKey = Object.fromEntries(marked.features.map((feature) => [feature.properties.key, feature.properties]));
assert.strictEqual(byKey["waypoint:1"].iconImage, "glyph-cross");
assert.strictEqual(byKey["waypoint:1"].iconColor, "#3ddc6e");
assert.strictEqual(byKey["waypoint:1"].iconOpacity, 1);
assert.strictEqual(byKey["waypoint:2"].iconImage, "glyph-disk-hollow");
assert.strictEqual(byKey["waypoint:2"].iconColor, "#ff5a5a");
assert.strictEqual(byKey["waypoint:3"].iconImage, "glyph-diamond");
assert.strictEqual(byKey["waypoint:3"].iconColor, "#f0a202");
assert.strictEqual(byKey["waypoint:3"].iconOpacity, 0.55);
assert.strictEqual(byKey["waypoint:5"].iconImage, "glyph-triangle");
assert.strictEqual(byKey["waypoint:5"].iconColor, "#f0a202");
assert.strictEqual(byKey["waypoint:11"].iconImage, "glyph-cross");
assert.strictEqual(byKey["waypoint:11"].iconColor, "#00c2ff");
assert.strictEqual(byKey["waypoint:11"].iconOpacity, 1);
assert.strictEqual(byKey["route:6"].dash, 1);
assert.strictEqual(byKey["route:6"].lineColor, "#f0a202");
assert.strictEqual(byKey["route:7"].dash, 0);
assert.strictEqual(byKey["route:7"].lineColor, "#3ddc6e");
assert.strictEqual(byKey["polygon:10"].dash, 0);
assert.strictEqual(byKey["polygon:10"].lineColor, "#ff5a5a");
assert.strictEqual(byKey["polygon:10"].lineWidth, 6);
assert.strictEqual(byKey["polygon:10"].fillColor, "#c5d0c8");

const pulsed = bridge.tacticalCollection([
  { kind: "waypoint", object_id: 1, icon: 3, sync_code: "displayed", points: [[48.1, 2.2]] },
  { kind: "route", object_id: 6, sync_code: "pending", points: [[48.0, 2.0], [48.2, 2.4]] },
], { now: 10, pulses: { "waypoint:1": 50, "route:6": 50 } });
const hotPoint = pulsed.features.find((feature) => feature.properties.key === "waypoint:1");
const hotLine = pulsed.features.find((feature) => feature.properties.key === "route:6");
assert.strictEqual(hotPoint.properties.iconColor, "#ff5a5a");
assert.strictEqual(hotPoint.properties.iconImage, "glyph-cross");
assert.strictEqual(hotPoint.properties.iconSize, 0.42);
assert.strictEqual(hotLine.properties.dash, 0);
assert.strictEqual(hotLine.properties.lineColor, "#f0a202");

const bounds = bridge.viewBoundsObject(
  { south: 48, west: 2, north: 49, east: 3 },
  12
);
assert.deepStrictEqual(Object.keys(bounds).sort(), ["east", "north", "south", "west", "zoom"]);
assert.strictEqual(bounds.zoom, 12);

const stack = bridge.overlayStack([
  { id: "a", visible: true, opacity: 40 },
  { id: "b", visible: true, opacity: 75 },
  { id: "c", visible: false, opacity: 10 },
]);
assert.ok(stack.order.indexOf("overlay-a") < stack.order.indexOf("layer_waypoints"));
assert.ok(stack.order.indexOf("overlay-b") < stack.order.indexOf("layer_waypoints"));
assert.strictEqual(stack.order.indexOf("overlay-c"), -1);
assert.strictEqual(stack.layers.length, 2);
assert.strictEqual(stack.layers[0].paint["raster-opacity"], 0.4);
assert.strictEqual(stack.layers[1].paint["raster-opacity"], 0.75);

const shade = bridge.overlayStack([
  { id: "hillshade", kind: "hillshade", visible: true, opacity: 40 },
  { id: "local", visible: true, opacity: 80 },
]);
assert.ok(shade.order.indexOf("overlay-hillshade") < shade.order.indexOf("layer_waypoints"));
assert.strictEqual(shade.layers[0].type, "hillshade");
assert.strictEqual(shade.layers[0].encoding, "terrarium");
assert.strictEqual(shade.layers[0].paint["hillshade-exaggeration"], 0.4);
assert.strictEqual(shade.layers[0].paint["raster-opacity"], undefined);
assert.strictEqual(shade.layers[1].paint["raster-opacity"], 0.8);

console.log("map bridge ok");
