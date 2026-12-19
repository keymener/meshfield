# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Logique Mission carte : suivi, bounds, traces, alertes, ETA (sans UI)."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from meshfield.i18n import t

EARTH_M = 6_371_000.0
MARGIN_RATIO = 0.12
MIN_SPAN_M = 90.0
SAMPLE_MIN_M = 20.0
FOLLOW_THROTTLE_S = 1.5
PROXIMITY_M = 100.0
RALLY_ICON = 2


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance orthodromique en mètres."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return 2 * EARTH_M * math.asin(min(1.0, math.sqrt(a)))


def meters_to_deg_lat(meters: float) -> float:
    return meters / 111_320.0


def meters_to_deg_lon(meters: float, lat: float) -> float:
    scale = 111_320.0 * max(0.2, math.cos(math.radians(lat)))
    return meters / scale


def should_sample(
    previous: tuple[float, float] | None,
    lat: float,
    lon: float,
    min_m: float = SAMPLE_MIN_M,
) -> bool:
    if previous is None:
        return True
    return haversine_m(previous[0], previous[1], lat, lon) >= min_m


def as_lat_lon(point) -> tuple[float, float] | None:
    """Normalise [lat,lon], (lat,lon) ou dict lat/lon|lng → (lat, lon)."""
    if point is None:
        return None
    if isinstance(point, dict):
        if "lat" not in point:
            return None
        lon = point.get("lon", point.get("lng"))
        if lon is None:
            return None
        try:
            return float(point["lat"]), float(lon)
        except (TypeError, ValueError):
            return None
    if isinstance(point, (list, tuple)) and len(point) >= 2:
        try:
            return float(point[0]), float(point[1])
        except (TypeError, ValueError):
            return None
    return None


def normalize_path_points(points) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for point in points or []:
        pair = as_lat_lon(point)
        if pair is not None:
            out.append(pair)
    return out


def path_length_m(points: list[tuple[float, float]]) -> float:
    path = normalize_path_points(points)
    if len(path) < 2:
        return 0.0
    total = 0.0
    for i in range(1, len(path)):
        total += haversine_m(path[i - 1][0], path[i - 1][1], path[i][0], path[i][1])
    return total


def segment_lengths_m(points: list[tuple[float, float]]) -> list[float]:
    path = normalize_path_points(points)
    if len(path) < 2:
        return []
    return [
        haversine_m(path[i - 1][0], path[i - 1][1], path[i][0], path[i][1])
        for i in range(1, len(path))
    ]


def path_distance_label(points: list[tuple[float, float]]) -> str:
    """Libellé FR : total (+ segments si peu nombreux)."""
    segs = segment_lengths_m(points)
    if not segs:
        return ""
    total = sum(segs)
    label = format_distance_m(total)
    if len(segs) == 1:
        return label
    if len(segs) <= 6:
        return f"{label} ({' + '.join(format_distance_m(s) for s in segs)})"
    return f"{label} · {len(segs)} segments"


def expand_bounds(
    points: list[tuple[float, float]],
    margin_ratio: float = MARGIN_RATIO,
    min_span_m: float = MIN_SPAN_M,
) -> tuple[float, float, float, float] | None:
    """Retourne (south, west, north, east) avec marge relative et plancher métrique."""
    if not points:
        return None
    lats = [p[0] for p in points]
    lons = [p[1] for p in points]
    south, north = min(lats), max(lats)
    west, east = min(lons), max(lons)
    mid_lat = (south + north) / 2.0
    mid_lon = (west + east) / 2.0
    height_m = max(haversine_m(south, mid_lon, north, mid_lon), min_span_m)
    width_m = max(haversine_m(mid_lat, west, mid_lat, east), min_span_m)
    pad_h = max(height_m * margin_ratio, min_span_m * margin_ratio)
    pad_w = max(width_m * margin_ratio, min_span_m * margin_ratio)
    south -= meters_to_deg_lat(pad_h)
    north += meters_to_deg_lat(pad_h)
    west -= meters_to_deg_lon(pad_w, mid_lat)
    east += meters_to_deg_lon(pad_w, mid_lat)
    return south, west, north, east


def collect_mission_points(
    follow: tuple[float, float] | None,
    nodes: list[tuple[float, float]],
    tactical_points: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    points: list[tuple[float, float]] = []
    if follow is not None:
        points.append(follow)
    points.extend(nodes)
    points.extend(tactical_points)
    return points


def point_in_polygon(lat: float, lon: float, ring: list[tuple[float, float]]) -> bool:
    """Ray casting ; ring = [(lat, lon), ...] ≥ 3."""
    if len(ring) < 3:
        return False
    inside = False
    j = len(ring) - 1
    for i, (yi, xi) in enumerate(ring):
        yj, xj = ring[j]
        # xi/yi = lon/lat
        if ((yi > lat) != (yj > lat)) and (
            lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-15) + xi
        ):
            inside = not inside
        j = i
    return inside


def nearest_point_m(lat: float, lon: float, points: list[tuple[float, float]]) -> float | None:
    if not points:
        return None
    return min(haversine_m(lat, lon, p[0], p[1]) for p in points)


def eta_seconds(distance_m: float, speed_mps: float | None) -> float | None:
    if distance_m < 0:
        return None
    if speed_mps is None or speed_mps < 0.3:
        return None
    return distance_m / speed_mps


def format_distance_m(meters: float) -> str:
    if meters < 1000:
        return f"{meters:.0f} m"
    return f"{meters / 1000.0:.2f} km"


def format_age_s(age_s: float | None) -> str:
    if age_s is None:
        return "—"
    age = max(0, int(age_s))
    if age < 60:
        return f"{age} s"
    if age < 3600:
        return f"{age // 60} min"
    return f"{age // 3600} h"


def format_eta(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    total = max(0, int(seconds))
    if total < 60:
        return f"{total} s"
    if total < 3600:
        return f"{total // 60} min"
    return f"{total // 3600} h {(total % 3600) // 60:02d}"


@dataclass
class TraceBuffer:
    """Polyligne locale (pas de flood mesh). Échantillonnage > SAMPLE_MIN_M."""

    min_m: float = SAMPLE_MIN_M
    points: list[tuple[float, float]] = field(default_factory=list)
    stamps: list[float] = field(default_factory=list)

    def clear(self) -> None:
        self.points.clear()
        self.stamps.clear()

    def offer(self, lat: float, lon: float, at: float | None = None) -> bool:
        moment = time.time() if at is None else float(at)
        prev = self.points[-1] if self.points else None
        if not should_sample(prev, lat, lon, self.min_m):
            return False
        self.points.append((float(lat), float(lon)))
        self.stamps.append(moment)
        return True

    def length_m(self) -> float:
        return path_length_m(self.points)

    def recent_speed_mps(self, window_s: float = 120.0) -> float | None:
        if len(self.points) < 2:
            return None
        end_t = self.stamps[-1]
        start_i = 0
        for i in range(len(self.stamps) - 1, -1, -1):
            if end_t - self.stamps[i] > window_s:
                start_i = i
                break
        if start_i >= len(self.points) - 1:
            start_i = max(0, len(self.points) - 2)
        dist = path_length_m(self.points[start_i:])
        dt = self.stamps[-1] - self.stamps[start_i]
        if dt < 1.0:
            return None
        return dist / dt

    def sample_at(self, ratio: float) -> tuple[float, float] | None:
        if not self.points:
            return None
        if len(self.points) == 1:
            return self.points[0]
        ratio = min(1.0, max(0.0, float(ratio)))
        total = self.length_m()
        if total <= 0:
            return self.points[0]
        target = total * ratio
        walked = 0.0
        for i in range(1, len(self.points)):
            seg = haversine_m(
                self.points[i - 1][0],
                self.points[i - 1][1],
                self.points[i][0],
                self.points[i][1],
            )
            if walked + seg >= target:
                if seg < 1e-6:
                    return self.points[i]
                t = (target - walked) / seg
                lat = self.points[i - 1][0] + t * (self.points[i][0] - self.points[i - 1][0])
                lon = self.points[i - 1][1] + t * (self.points[i][1] - self.points[i - 1][1])
                return lat, lon
            walked += seg
        return self.points[-1]


@dataclass
class AlertEvent:
    kind: str  # enter_zone | leave_zone | near_point | leave_point
    label: str
    object_key: str


def evaluate_geo_alerts(
    lat: float,
    lon: float,
    zones: list[tuple[str, list[tuple[float, float]]]],
    points: list[tuple[str, float, float]],
    inside: set[str],
    near: set[str],
    proximity_m: float = PROXIMITY_M,
) -> tuple[list[AlertEvent], set[str], set[str]]:
    """Compare position aux zones/points ; met à jour les ensembles d'état."""
    events: list[AlertEvent] = []
    now_inside: set[str] = set()
    for key, ring in zones:
        if point_in_polygon(lat, lon, ring):
            now_inside.add(key)
            if key not in inside:
                events.append(AlertEvent("enter_zone", t("alert_enter_zone", target=key), key))
        elif key in inside:
            events.append(AlertEvent("leave_zone", t("alert_leave_zone", target=key), key))
    now_near: set[str] = set()
    for key, plat, plon in points:
        dist = haversine_m(lat, lon, plat, plon)
        if dist <= proximity_m:
            now_near.add(key)
            if key not in near:
                events.append(AlertEvent("near_point", t("alert_near_point", target=key, dist=format_distance_m(dist)), key))
        elif key in near:
            events.append(AlertEvent("leave_point", t("alert_leave_point", target=key), key))
    return events, now_inside, now_near


@dataclass
class MissionController:
    """État Mission côté PC / tests : une cible de suivi, traces locales, options."""

    follow_id: str | None = None
    follow_active: bool = False
    follow_paused: bool = False
    record_trace: bool = False
    multi_breadcrumb: bool = False
    alerts_on: bool = False
    night: bool = False
    lock: bool = False
    replay_on: bool = False
    replay_ratio: float = 0.0
    proximity_m: float = PROXIMITY_M
    last_fit_at: float = 0.0
    primary: TraceBuffer = field(default_factory=TraceBuffer)
    crumbs: dict[str, TraceBuffer] = field(default_factory=dict)
    alert_inside: set[str] = field(default_factory=set)
    alert_near: set[str] = field(default_factory=set)
    notice: str = ""

    def start_follow(self, node_id: str | None, has_gps: bool) -> str:
        if not node_id:
            self.follow_active = False
            self.notice = t("notice_follow_choose")
            return self.notice
        if not has_gps:
            self.follow_id = node_id
            self.follow_active = False
            self.notice = t("notice_no_gps_node")
            return self.notice
        self.follow_id = node_id
        self.follow_active = True
        self.follow_paused = False
        self.notice = t("notice_follow_active")
        return self.notice

    def stop_follow(self) -> None:
        self.follow_active = False
        self.follow_paused = False
        self.notice = t("notice_follow_stopped")

    def pause_by_pan(self) -> None:
        if self.follow_active and not self.follow_paused:
            self.follow_paused = True
            self.notice = t("notice_follow_paused")

    def resume(self) -> None:
        if self.follow_active:
            self.follow_paused = False
            self.notice = t("notice_follow_resumed")

    def throttle_ready(self, now: float | None = None) -> bool:
        moment = time.time() if now is None else float(now)
        if moment - self.last_fit_at < FOLLOW_THROTTLE_S:
            return False
        self.last_fit_at = moment
        return True

    def offer_position(self, node_id: str, lat: float, lon: float, picked: bool) -> None:
        if self.record_trace and node_id == self.follow_id:
            self.primary.offer(lat, lon)
        if self.multi_breadcrumb and picked and node_id != self.follow_id:
            buf = self.crumbs.setdefault(node_id, TraceBuffer())
            buf.offer(lat, lon)

    def clear_primary_trace(self) -> None:
        self.primary.clear()
        self.notice = t("notice_trace_cleared")

    def clear_all_crumbs(self) -> None:
        self.crumbs.clear()
        self.notice = t("notice_crumbs_cleared")

    def banner(
        self,
        last_heard_age_s: float | None,
        rally_distance_m: float | None = None,
        speed_mps: float | None = None,
    ) -> str:
        parts = [
            t("banner_trace", dist=format_distance_m(self.primary.length_m())),
            t("banner_contact", age=format_age_s(last_heard_age_s)),
        ]
        if rally_distance_m is not None:
            parts.append(t("banner_rally", dist=format_distance_m(rally_distance_m)))
            parts.append(t("banner_eta", eta=format_eta(eta_seconds(rally_distance_m, speed_mps))))
        if self.follow_paused:
            parts.append(t("banner_pause"))
        elif self.follow_active:
            parts.append(t("banner_follow"))
        if self.lock:
            parts.append(t("banner_lock"))
        if self.night:
            parts.append(t("banner_night"))
        return " · ".join(parts)
