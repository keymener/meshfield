# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Lien radio Meshtastic (USB série ou BLE), hors du fil de l'interface."""

from __future__ import annotations

import logging
import time
from typing import Any

from PySide6.QtCore import QObject, QTimer, Signal, Slot

from meshfield.applog import (
    get_logger,
    packet_hop,
    preview_text,
    summarize_tactical,
)
from meshfield.i18n import t
from meshfield.tactical import (
    MSG_ACK2,
    MSG_NODE_STATUS,
    TACTICAL_PORT_NUM,
    encode_object,
    inspect_payload,
    new_uuid,
    send_payload,
)

log = get_logger("radio")
TX_HOP_LIMIT = 3

# "Mute node link" watchdog: total RX silence while a wantAck TX stays
# unanswered. Generous thresholds to avoid false positives: the truth probe
# goes out every ~3 min and the local node's answer arrives within 2–23 s
# when the link is healthy (field observation).
LINK_MUTE_SILENCE_S = 240.0
LINK_MUTE_ACK_S = 60.0
LINK_MUTE_CHECK_MS = 5_000

# Service GATT Meshtastic (identique Android / ble_interface).
BLE_SERVICE_UUID = "6ba1b218-15a8-461f-9fa8-5dcae273eafd"
LINK_SERIAL = "serial"
LINK_BLE = "ble"


def list_serial_ports() -> list[tuple[str, str]]:
    """Paires (nom COM, libellé affiché)."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    ports = []
    for port in list_ports.comports():
        description = (port.description or "").strip()
        if description and description.lower() not in {"n/a", "sans titre"}:
            label = f"{port.device} — {description}"
        else:
            label = port.device
        ports.append((port.device, label))
    return ports


def open_serial_interface(port: str) -> Any:
    import meshtastic.serial_interface

    return meshtastic.serial_interface.SerialInterface(devPath=port, timeout=30)


def open_ble_interface(address: str) -> Any:
    """Ouvre un nœud via BLE (Bleak / meshtastic.ble_interface)."""
    from meshtastic.ble_interface import BLEInterface

    return BLEInterface(address=address, timeout=60)


def open_link_interface(mode: str, endpoint: str) -> Any:
    """Factory par défaut : série (COM) ou BLE (adresse / nom)."""
    kind = (mode or LINK_SERIAL).strip().lower()
    target = (endpoint or "").strip()
    if not target:
        raise ValueError("endpoint vide")
    if kind == LINK_BLE:
        return open_ble_interface(target)
    return open_serial_interface(target)


def scan_ble_devices() -> list[tuple[str, str]]:
    """Paires (adresse BLE, libellé). Filtre le service Meshtastic."""
    from meshfield.applog import ensure_stdio

    # meshtastic.ble_interface.scan → sys.stdout.flush() (casse si exe windowed).
    ensure_stdio()
    from meshtastic.ble_interface import BLEInterface

    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    for device in BLEInterface.scan():
        address = str(getattr(device, "address", "") or "").strip()
        if not address or address.lower() in seen:
            continue
        seen.add(address.lower())
        name = str(getattr(device, "name", "") or "").strip()
        label = f"{name} — {address}" if name else address
        found.append((address, label))
    return found


def format_link_error(mode: str, endpoint: str, exc: BaseException) -> str:
    """Message d'échec lisible (Bluetooth off, timeout, appairage Windows…)."""
    from meshfield.i18n import t

    kind = (mode or LINK_SERIAL).strip().lower()
    target = (endpoint or "").strip() or "?"
    text = str(exc or "").strip()
    lower = text.lower()
    kind_attr = str(getattr(exc, "kind", "") or "")
    if kind == LINK_BLE:
        if kind_attr == "device_not_found" or "no meshtastic ble" in lower:
            return t("error_ble_not_found", target=target)
        if kind_attr == "multiple_devices" or "more than one meshtastic" in lower:
            return t("error_ble_multiple_nodes")
        if any(
            token in lower
            for token in (
                "bluetooth turned off",
                "bluetooth is turned off",
                "adapter",
                "no bluetooth",
                "bluetooth radio",
                "powered off",
            )
        ):
            return t("error_ble_unavailable")
        if any(token in lower for token in ("pair", "pin", "bonding", "authenticate")):
            return t("error_ble_pairing_required", target=target)
        if any(token in lower for token in ("timeout", "timed out", "time out")):
            return t("error_ble_timeout", target=target)
        if text:
            return t("error_ble_open_failed_detail", target=target, text=text)
        return t("error_ble_open_failed", target=target)
    if text:
        return t("error_serial_open_failed_detail", target=target, text=text)
    return t("error_serial_open_failed", target=target)


def normalize_node(node_id: str, node: dict, local_num: int | None = None) -> dict:
    user = node.get("user") or {}
    position = node.get("position") or {}
    metrics = node.get("deviceMetrics") or {}
    lat = position.get("latitude")
    lon = position.get("longitude")
    if lat is None and position.get("latitudeI") is not None:
        lat = position["latitudeI"] * 1e-7
    if lon is None and position.get("longitudeI") is not None:
        lon = position["longitudeI"] * 1e-7
    if lat is not None and lon is not None:
        lat = float(lat)
        lon = float(lon)
        if abs(lat) < 1e-8 and abs(lon) < 1e-8:
            lat = None
            lon = None
        elif not (-90 <= lat <= 90 and -180 <= lon <= 180):
            lat = None
            lon = None
    battery = metrics.get("batteryLevel")
    if battery is not None:
        try:
            battery = int(battery)
        except (TypeError, ValueError):
            battery = None
    last_heard = node.get("lastHeard") or None
    if last_heard:
        try:
            last_heard = int(last_heard)
        except (TypeError, ValueError):
            last_heard = None
    altitude = position.get("altitude")
    if not isinstance(altitude, (int, float)):
        altitude = None
    else:
        altitude = int(altitude)
    sats = position.get("satsInView")
    if sats is None:
        sats = position.get("sats_in_view")
    if sats is not None:
        try:
            sats = int(sats)
        except (TypeError, ValueError):
            sats = None
    fix_type = position.get("fixType")
    if fix_type is None:
        fix_type = position.get("fix_type")
    if fix_type is not None:
        try:
            fix_type = int(fix_type)
        except (TypeError, ValueError):
            fix_type = None
    voltage = metrics.get("voltage")
    if voltage is not None:
        try:
            voltage = float(voltage)
            if voltage <= 0:
                voltage = None
        except (TypeError, ValueError):
            voltage = None
    number = node.get("num")
    snr = node.get("snr")
    if not isinstance(snr, (int, float)):
        snr = None
    is_local = local_num is not None and number == local_num
    # Miroir Android MeshFrames.heardChannel : champ omis / 0 = canal primaire.
    # Le nœud local n'est pas un hearer (toujours listé à part).
    heard_channel = None
    if not is_local and number != 0:
        raw_channel = node.get("channel")
        if raw_channel is None:
            heard_channel = 0
        else:
            try:
                heard_channel = max(0, int(raw_channel))
            except (TypeError, ValueError):
                heard_channel = 0
    return {
        "id": user.get("id") or str(node_id),
        "num": number,
        "short_name": str(user.get("shortName") or "?"),
        "long_name": str(user.get("longName") or ""),
        "battery": battery,
        "voltage": voltage,
        "last_heard": last_heard,
        "latitude": lat,
        "longitude": lon,
        "altitude": altitude,
        "sats_in_view": sats,
        "fix_type": fix_type,
        "snr": snr,
        "is_local": is_local,
        "heard_channel": heard_channel,
    }


def _field(obj, name: str, default=None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _role_value(role) -> int:
    if isinstance(role, str):
        return {"DISABLED": 0, "PRIMARY": 1, "SECONDARY": 2}.get(role, 0)
    try:
        return int(role or 0)
    except (TypeError, ValueError):
        return 0


def _psk_bytes(value) -> bytes:
    if isinstance(value, str):
        return value.encode("utf-8", errors="ignore")
    try:
        return bytes(value or b"")
    except (TypeError, ValueError):
        return b""


def _as_dict(obj) -> dict:
    if obj is None:
        return {}
    if isinstance(obj, dict):
        return obj
    if getattr(obj, "DESCRIPTOR", None) is None:
        return {}
    try:
        from google.protobuf.json_format import MessageToDict

        data = MessageToDict(obj)
    except Exception:
        log.debug("MessageToDict impossible (protobuf inattendu)", exc_info=True)
        return {}
    return data if isinstance(data, dict) else {}


def _nested(data: dict, *names: str) -> dict:
    for name in names:
        value = data.get(name)
        if isinstance(value, dict):
            return value
    return {}


def _first(data: dict, *names: str) -> Any:
    for name in names:
        if name in data and data[name] not in (None, ""):
            return data[name]
    return None


def _percent(value) -> str | None:
    if value is None or value == "":
        return None
    try:
        return f"{float(value):.0f} %"
    except (TypeError, ValueError):
        return str(value)


def _hours(seconds) -> str | None:
    try:
        total = int(seconds)
    except (TypeError, ValueError):
        return None
    if total < 0:
        return None
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days:
        return f"{days} j {hours} h"
    if hours:
        return f"{hours} h {minutes} min"
    return f"{minutes} min"


def describe_local_device(interface) -> dict:
    """Résumé et lignes de l'appareil branché en USB. Sans clés ni secrets."""
    lines: list[str] = []

    def add(label: str, value) -> None:
        if value is None or value == "":
            return
        lines.append(f"{label} : {value}")

    node: dict = {}
    try:
        raw = interface.getMyNodeInfo() or {}
        if isinstance(raw, dict):
            node = raw
    except Exception:
        log.debug("getMyNodeInfo illisible", exc_info=True)
        node = {}
    user = node.get("user") or {}
    metrics = node.get("deviceMetrics") or {}
    local_num = node.get("num")
    normalized = normalize_node(str(user.get("id") or local_num or ""), node, local_num)
    my_info = getattr(interface, "myInfo", None)
    info = _as_dict(my_info)
    meta = _as_dict(getattr(interface, "metadata", None))
    local_node = getattr(interface, "localNode", None)
    config = _as_dict(getattr(local_node, "localConfig", None))
    device = _nested(config, "device")
    lora = _nested(config, "lora")
    power = _nested(config, "power")
    position_cfg = _nested(config, "position")

    node_id = normalized.get("id") or ""
    short_name = normalized.get("short_name") if normalized.get("short_name") != "?" else ""
    long_name = normalized.get("long_name") or ""
    hardware = _first(meta, "hwModel", "hw_model") or user.get("hwModel") or ""
    firmware = _first(meta, "firmwareVersion", "firmware_version") or ""
    role = _first(device, "role") or _first(meta, "role") or user.get("role") or ""
    region = _first(lora, "region") or ""
    preset = _first(lora, "modemPreset", "modem_preset") or ""
    hop = _first(lora, "hopLimit", "hop_limit")
    power_dbm = _first(lora, "txPower", "tx_power")
    battery = normalized.get("battery")
    voltage = _first(metrics, "voltage")
    air = _percent(_first(metrics, "airUtilTx", "air_util_tx"))
    channel_use = _percent(_first(metrics, "channelUtilization", "channel_utilization"))
    uptime = _hours(_first(metrics, "uptimeSeconds", "uptime_seconds"))

    add(t("device_label_id"), node_id)
    if local_num is not None:
        try:
            add(t("device_label_number"), f"{int(local_num)} ({int(local_num):08x})")
        except (TypeError, ValueError):
            add(t("device_label_number"), local_num)
    add(t("device_label_short_name"), short_name)
    add(t("device_label_long_name"), long_name)
    add(t("device_label_model"), hardware)
    add(t("device_label_role"), role)
    add(t("device_label_firmware"), firmware)
    add(t("device_label_edition"), _first(info, "firmwareEdition", "firmware_edition"))
    add(t("device_label_environment"), _first(info, "pioEnv", "pio_env"))
    add(t("device_label_min_version"), _first(info, "minAppVersion", "min_app_version"))
    add(t("device_label_reboots"), _first(info, "rebootCount", "reboot_count"))
    device_id = getattr(my_info, "device_id", b"") if my_info is not None else b""
    if isinstance(device_id, (bytes, bytearray)) and device_id:
        add(t("device_label_hw_id"), bytes(device_id).hex())
    node_count = _first(info, "nodedbCount", "nodedb_count")
    if node_count is None:
        raw_nodes = getattr(interface, "nodes", None)
        if isinstance(raw_nodes, dict):
            node_count = len(raw_nodes)
    add(t("device_label_nodes_mem"), node_count)
    if battery is not None:
        try:
            add(t("device_label_battery"), t("battery_usb") if int(battery) > 100 else f"{battery} %")
        except (TypeError, ValueError):
            add(t("device_label_battery"), f"{battery} %")
    if voltage is not None:
        try:
            v = float(voltage)
            if v > 0:
                add(t("device_label_voltage"), f"{v:.2f} V")
        except (TypeError, ValueError):
            add(t("device_label_voltage"), voltage)
    add(t("device_label_uptime"), uptime)
    add(t("device_label_channel_util"), channel_use)
    add(t("device_label_airtime"), air)
    if normalized.get("snr") is not None:
        add("SNR", f"{float(normalized['snr']):.1f} dB")
    add(t("device_label_region"), region)
    add(t("device_label_preset"), preset)
    add(t("device_label_band"), _first(lora, "bandwidth"))
    add(t("device_label_spreading"), _first(lora, "spreadFactor", "spread_factor"))
    add(t("device_label_coding_rate"), _first(lora, "codingRate", "coding_rate"))
    if hop is not None:
        add(t("device_label_hops"), hop)
    if power_dbm is not None:
        add(t("device_label_power"), f"{power_dbm} dBm")
    add(t("device_label_rf_channel"), _first(lora, "channelNum", "channel_num"))
    frequency = _first(lora, "overrideFrequency", "override_frequency")
    if frequency:
        add(t("device_label_frequency"), f"{frequency} MHz")
    if _first(lora, "txEnabled", "tx_enabled") is False:
        add(t("device_label_tx"), t("device_label_tx_off"))
    if _first(power, "isPowerSaving", "is_power_saving"):
        add(t("device_label_power_saving"), t("device_label_yes"))
    if _first(position_cfg, "gpsEnabled", "gps_enabled"):
        add(t("device_label_gps"), t("device_label_yes"))
    elif _first(position_cfg, "fixedPosition", "fixed_position"):
        add(t("device_label_position"), t("device_label_position_fixed"))
    if normalized.get("latitude") is not None and normalized.get("longitude") is not None:
        add(
            t("device_label_position"),
            f"{float(normalized['latitude']):.5f}, {float(normalized['longitude']):.5f}",
        )
    if normalized.get("altitude") is not None:
        add(t("device_label_altitude"), f"{normalized['altitude']} m")
    if meta.get("hasWifi"):
        add("Wi-Fi", t("device_label_yes"))
    if meta.get("hasBluetooth"):
        add("Bluetooth", t("device_label_yes"))
    if meta.get("hasEthernet"):
        add("Ethernet", t("device_label_yes"))
    if user.get("isLicensed"):
        add(t("device_label_radio_license"), t("device_label_yes"))

    connection: list[str] = []
    if node_id:
        connection.append(node_id)
    if short_name:
        connection.append(short_name)
    elif long_name:
        connection.append(long_name)
    if hardware:
        connection.append(str(hardware))
    if firmware:
        connection.append(str(firmware))
    if role:
        connection.append(str(role))

    radio: list[str] = []
    energy = []
    if battery is not None:
        try:
            # 101 = alimenté USB, pas de batterie.
            energy.append(t("battery_usb") if int(battery) > 100 else f"{battery}%")
        except (TypeError, ValueError):
            energy.append(f"{battery}%")
    if voltage is not None:
        try:
            v = float(voltage)
            if v > 0:
                energy.append(f"{v:.2f}V")
        except (TypeError, ValueError):
            pass
    if energy:
        radio.append(" ".join(energy))
    if air:
        radio.append(t("device_airtime_short", value=air))
    radio_bits = " ".join(str(part) for part in (region, preset) if part)
    if radio_bits:
        radio.append(radio_bits)
    if hop is not None:
        radio.append(t("device_hops_short", count=hop))

    gps: list[str] = []
    if normalized.get("latitude") is not None and normalized.get("longitude") is not None:
        gps.append(
            f"{float(normalized['latitude']):.4f},{float(normalized['longitude']):.4f}"
        )

    groups = {
        "connection": " · ".join(connection),
        "radio": " · ".join(radio),
        "gps": " · ".join(gps),
    }
    battery_pct: int | None = None
    if battery is not None:
        try:
            battery_pct = int(battery)
        except (TypeError, ValueError):
            battery_pct = None
    chrome = {
        "short_name": short_name or (node_id[-4:] if node_id else "—"),
        "battery": battery_pct,
        "gps_fix": bool(
            normalized.get("latitude") is not None
            and normalized.get("longitude") is not None
        ),
    }
    bits = [part for part in (groups["connection"], groups["radio"], groups["gps"]) if part]
    return {
        "summary": " · ".join(bits),
        "summary_groups": groups,
        "chrome": chrome,
        "region": str(region or ""),
        "modem_preset": str(preset or ""),
        "lines": lines,
    }


def channel_label(name: str, index: int, role: int) -> str:
    """Nom affiché : celui du nœud s'il existe, jamais un « privé » générique."""
    cleaned = (name or "").strip()
    if cleaned:
        return cleaned
    if role == 1:
        return t("label_main_channel")
    return t("label_channel_n", channel=index)


def active_channel_index(channels: list[dict]) -> int:
    """Index du canal réellement utilisé : le rôle PRIMARY, sinon le premier."""
    for channel in channels or []:
        if str(channel.get("role") or "") != "PRIMARY":
            continue
        try:
            return int(channel.get("index") if channel.get("index") is not None else 0)
        except (TypeError, ValueError):
            return 0
    if channels:
        try:
            return int(channels[0].get("index") if channels[0].get("index") is not None else 0)
        except (TypeError, ValueError):
            return 0
    return 0


def list_channels(interface) -> list[dict]:
    """Canaux utilisables de la radio. Les entrées désactivées sont ignorées."""
    node = getattr(interface, "localNode", None)
    raw = _field(node, "channels", None) or []
    if not raw:
        # Config encore en cours : la lib remplit `_localChannels` avant setChannels.
        raw = getattr(interface, "_localChannels", None) or []
    found: dict[int, dict] = {}
    for position, channel in enumerate(raw):
        if channel is None:
            continue
        role = _role_value(_field(channel, "role", 0))
        settings = _field(channel, "settings", None)
        name = str(_field(settings, "name", "") or "").strip()
        psk = _psk_bytes(_field(settings, "psk", b""))
        raw_index = _field(channel, "index", None)
        try:
            index = int(raw_index) if raw_index is not None and raw_index != "" else position
        except (TypeError, ValueError):
            index = position
        if role == 0 or (role == 2 and not name and not psk):
            found.pop(index, None)
            continue
        found[index] = {
            "index": index,
            "name": channel_label(name, index, role),
            "role": "PRIMARY" if role == 1 else "SECONDARY",
            "private": role == 2,
        }
    if not found:
        return [{"index": 0, "name": t("label_main_channel"), "role": "PRIMARY", "private": False}]
    return [found[key] for key in sorted(found)]


def filter_map_nodes(
    nodes: list[dict],
    mode: str,
    picked: set[str],
    heard: set[str],
) -> list[dict]:
    """Nœuds à dessiner : tous, ceux cochés, ou ceux entendus sur un canal."""
    if mode == "picked":
        return [node for node in nodes if node.get("id") in picked]
    if mode == "channel":
        return [
            node
            for node in nodes
            if node.get("is_local") or node.get("id") in heard
        ]
    return list(nodes)


def filter_channel_peers(
    nodes: list[dict],
    members: set[str],
    my_id: str = "",
) -> list[dict]:
    """Garde la radio locale et les nœuds membres du canal actif."""
    allowed = {str(item) for item in (members or set()) if item}
    if my_id:
        allowed.add(str(my_id))
    return [
        node
        for node in nodes
        if node.get("is_local")
        or (node.get("id") and str(node.get("id")) in allowed)
    ]


def node_on_channel(node_id: str, members: set[str], my_id: str = "", is_local: bool = False) -> bool:
    """True si le nœud appartient au canal actif (ou est la radio locale)."""
    if is_local:
        return True
    nid = str(node_id or "")
    if not nid:
        return False
    if my_id and nid == str(my_id):
        return True
    return nid in {str(item) for item in (members or set()) if item}


def is_broadcast(node_id: str) -> bool:
    return str(node_id or "") in {"", "^all", "!ffffffff", "4294967295"}


def packet_source_id(packet: dict) -> str:
    """Identifiant nœud émetteur (`!xxxxxxxx`), même si seul `from` numérique est présent."""
    value = packet.get("fromId") or packet.get("from_id") or ""
    if value:
        return str(value)
    raw = packet.get("from")
    if isinstance(raw, int):
        return f"!{raw & 0xFFFFFFFF:08x}"
    if isinstance(raw, str) and raw.isdigit():
        return f"!{int(raw) & 0xFFFFFFFF:08x}"
    return ""


def peer_for_packet(from_id: str, to_id: str, my_id: str) -> str:
    """Identifiant de l'autre nœud pour un message direct, sinon chaîne vide."""
    if is_broadcast(to_id):
        return ""
    if my_id and to_id == my_id:
        return from_id or ""
    if my_id and from_id == my_id:
        return to_id or ""
    return from_id or to_id or ""


DELIVERY_PENDING = "pending"
DELIVERY_SENT = "sent"
DELIVERY_OK = "ok"
DELIVERY_HEARD = "heard"
DELIVERY_TIMEOUT = "timeout"
DELIVERY_RELAYED = "relayed"
DELIVERY_FAIL = "fail"
DELIVERY_NAK = "nak"

_DELIVERY_STATES = frozenset(
    {
        DELIVERY_PENDING,
        DELIVERY_SENT,
        DELIVERY_OK,
        DELIVERY_HEARD,
        DELIVERY_TIMEOUT,
        DELIVERY_RELAYED,
        DELIVERY_FAIL,
        DELIVERY_NAK,
    }
)

_NAK_REASON_KEYS = {
    "NO_ROUTE": "nak_no_route",
    "GOT_NAK": "nak_got_nak",
    "TIMEOUT": "nak_timeout",
    "NO_INTERFACE": "nak_no_interface",
    "MAX_RETRANSMIT": "nak_max_retransmit",
    "NO_CHANNEL": "nak_no_channel",
    "TOO_LARGE": "nak_too_large",
    "NO_RESPONSE": "nak_no_response",
    "DUTY_CYCLE_LIMIT": "nak_duty_cycle",
    "BAD_REQUEST": "nak_bad_request",
    "NOT_AUTHORIZED": "nak_not_authorized",
    "PKI_FAILED": "nak_pki_failed",
    "PKI_UNKNOWN_PUBKEY": "nak_pki_unknown",
}


def ack_matches_destination(packet: dict, dest_id: str) -> bool:
    """Vrai seulement si l'accusé vient du nœud à qui le message était adressé."""
    if not dest_id or not isinstance(packet, dict):
        return False
    from_id = str(packet.get("fromId") or "")
    if from_id == dest_id:
        return True
    source = packet.get("from")
    if dest_id.startswith("!") and source is not None:
        try:
            return int(dest_id[1:], 16) == int(source)
        except (TypeError, ValueError):
            return False
    return False


def _nak_detail(reason: str) -> str:
    key = _NAK_REASON_KEYS.get(reason or "", "")
    if key:
        return t(key)
    if reason:
        return reason.replace("_", " ").lower()
    return t("delivery_fallback_failed")


def describe_delivery(kind: str, state: str, reason: str = "") -> str:
    """Libellé court localisé d'un accusé d'émission.

    Chaîne : en attente → envoyé → (relayé) → reçu par le nœud → acquitté,
    plus les anomalies échec (NAK) et sans accusé (expiré).
    """
    if state in (DELIVERY_PENDING, "pending"):
        return t("ack_pending")
    if state in (DELIVERY_SENT, "sent"):
        return t("ack_sent")
    if state in (DELIVERY_TIMEOUT, "timeout"):
        return t("ack_timeout")
    if state in (DELIVERY_RELAYED, "relayed"):
        return t("ack_relayed")
    if state in (DELIVERY_HEARD, "heard"):
        return t("ack_received")
    if state in (DELIVERY_OK, "ok"):
        return t("ack_acked") if kind == "direct" else t("ack_received")
    if state.startswith("nak") or state == DELIVERY_NAK:
        if ":" in state:
            _, nak_reason = state.split(":", 1)
            reason = reason or nak_reason
        detail = _nak_detail(reason)
        return t("ack_failed", detail=detail)
    if state in (DELIVERY_FAIL, "fail"):
        detail = _nak_detail(reason) if reason else t("delivery_fallback_failed")
        return t("ack_failed", detail=detail)
    return state


def delivery_glyph(status: str, direction: str = "out", *, ack_kind: str = "mesh") -> str:
    """Icône d'état — toujours affichée AVEC le libellé texte (jamais la couleur seule)."""
    if direction == "in":
        return "↓"
    base = _delivery_base_status((status or "").strip())
    if base == DELIVERY_PENDING:
        return "…"
    if base == DELIVERY_SENT:
        return "➤"
    if base == DELIVERY_RELAYED:
        return "↗"
    if base == DELIVERY_HEARD:
        return "▼"
    if base == DELIVERY_OK:
        return "✓✓" if ack_kind == "direct" else "✓"
    if base == DELIVERY_TIMEOUT:
        return "⚠"
    if base in (DELIVERY_NAK, DELIVERY_FAIL):
        return "✗"
    return "?"


def _delivery_base_status(status: str) -> str:
    text = (status or "").strip()
    if not text:
        return ""
    lower = text.lower()
    if lower in _DELIVERY_STATES:
        return lower
    if lower.startswith("nak:"):
        return DELIVERY_NAK
    if lower in (t("ack_pending").lower(), "en attente"):
        return DELIVERY_PENDING
    if lower in (t("ack_sent").lower(), "envoyé"):
        return DELIVERY_SENT
    if lower in (t("ack_timeout").lower(), t("ack_unconfirmed").lower(), "sans accusé", "non confirmé"):
        return DELIVERY_TIMEOUT
    if lower in (t("ack_relayed").lower(), "relayé"):
        return DELIVERY_RELAYED
    if lower == t("ack_heard").lower() or lower == "entendu":
        return DELIVERY_HEARD
    if lower == t("ack_received").lower() or lower in ("reçu", "acquitté") or lower == t("ack_acked").lower():
        return DELIVERY_OK
    if lower.startswith("échec") or lower.startswith("non reçu") or lower.startswith("echec"):
        return DELIVERY_NAK
    return text


def _delivery_reason_from_status(status: str) -> str:
    text = (status or "").strip()
    if ":" in text:
        return text.split(":", 1)[1]
    return ""


def delivery_tone(status: str, direction: str = "out") -> str:
    """Couleur de jalon (appui visuel, jamais seule) : green si reçu/acquitté,
    red si échec ou sans accusé (alerte), amber sinon."""
    if direction == "in":
        return "green"
    base = _delivery_base_status(status)
    if base == DELIVERY_OK:
        return "green"
    if base in (DELIVERY_NAK, DELIVERY_FAIL, DELIVERY_TIMEOUT):
        return "red"
    if isinstance(base, str) and (base.startswith("non reçu") or base.startswith("échec")):
        return "red"
    if isinstance(status, str) and "pas reçu" in status.lower():
        return "red"
    return "amber"


def delivery_label(status: str, direction: str = "out", *, ack_kind: str = "mesh") -> str:
    """Libellé court affiché à côté du jalon."""
    if direction == "in":
        return t("ack_received_upper")
    text = (status or "").strip()
    if not text:
        return t("ack_unknown")
    base = _delivery_base_status(text)
    if base in _DELIVERY_STATES:
        reason = _delivery_reason_from_status(text)
        shown = describe_delivery(ack_kind, DELIVERY_NAK if base == DELIVERY_NAK else base, reason)
        return shown.upper()
    return text.upper()


def parse_text_packet(packet: dict) -> dict | None:
    if not isinstance(packet, dict):
        return None
    channel = packet.get("channel", 0) or 0
    try:
        channel = int(channel)
    except (TypeError, ValueError):
        channel = 0
    decoded = packet.get("decoded") or {}
    text = decoded.get("text")
    if not isinstance(text, str) or text == "":
        payload = decoded.get("payload")
        if isinstance(payload, (bytes, bytearray)):
            text = bytes(payload).decode("utf-8", errors="replace")
        else:
            return None
    if not isinstance(text, str) or text == "":
        return None
    return {
        "text": text,
        "from_id": packet.get("fromId") or "",
        "to_id": packet.get("toId") or "",
        "channel": channel,
        "packet_id": packet.get("id"),
    }


class RadioWorker(QObject):
    """Ouvre le lien radio (série ou BLE) dans le fil où cet objet est déplacé."""

    connected = Signal(str, str)
    disconnected = Signal(str)
    nodes_changed = Signal(list)
    message_in = Signal(dict)
    message_out = Signal(dict)
    delivery = Signal(dict)
    channels_changed = Signal(list)
    local_changed = Signal(dict)
    tactical_in = Signal(dict)
    tactical_sync = Signal(dict)
    send_failed = Signal(str)
    error = Signal(str)
    scan_started = Signal()
    devices_found = Signal(list)
    scan_failed = Signal(str)
    connect_requested = Signal(str, str)
    disconnect_requested = Signal()
    scan_requested = Signal()
    send_requested = Signal(str, int, str)
    tactical_send_requested = Signal(dict)
    shutdown_requested = Signal()
    stopped = Signal()
    # Mute-link watchdog: (mute, RX silence in seconds).
    link_mute = Signal(bool, float)

    def __init__(self, interface_factory=None, scan_factory=None) -> None:
        super().__init__()
        self._factory = interface_factory or open_link_interface
        self._scan_factory = scan_factory or scan_ble_devices
        self._interface = None
        self._local_num: int | None = None
        self._pub = None
        self._listening = False
        self._awaiting: dict[int, str] = {}
        # Corrélation wantAck mesh ↔ TX tactique (libellé court pour les logs).
        self._awaiting_tact: dict[int, str] = {}
        # Dédup RX mesh (PRIVATE_APP / texte) : id paquet → ordre d'arrivée.
        self._seen_mesh: dict[int, None] = {}
        self._scanning = False
        # Mute-link watchdog: monotonic timestamp of any incoming packet and
        # of wantAck TXs still awaiting an answer.
        self._last_rx_at = 0.0
        self._awaiting_since: dict[int, float] = {}
        self._mute = False
        self._mute_timer = QTimer(self)
        self._mute_timer.setInterval(LINK_MUTE_CHECK_MS)
        self._mute_timer.timeout.connect(self._check_link_mute)

    def _remember_mesh_rx(self, packet_id: int) -> bool:
        """True si ce mesh id est nouveau ; False si déjà vu (doublon LoRa)."""
        pid = int(packet_id or 0)
        if pid == 0:
            return True
        if pid in self._seen_mesh:
            return False
        self._seen_mesh[pid] = None
        while len(self._seen_mesh) > 256:
            oldest = next(iter(self._seen_mesh))
            self._seen_mesh.pop(oldest, None)
        return True

    def _note_rx(self) -> None:
        """Timestamp any incoming packet: proof the node link is alive."""
        self._last_rx_at = time.monotonic()

    def _set_mute(self, mute: bool, silence_s: float) -> None:
        if mute == self._mute:
            return
        self._mute = mute
        if mute:
            log.warning(
                "Lien nœud muet : silence RX %.0fs, TX wantAck sans réponse",
                silence_s,
            )
        else:
            log.info("Lien nœud rétabli : paquets RX à nouveau reçus.")
        self.link_mute.emit(mute, silence_s)

    def _check_link_mute(self, now: float | None = None) -> None:
        """Watchdog: link is "mute" on total RX silence AND unanswered wantAck TX.

        Both conditions avoid false positives: alone on the channel, a healthy
        node still answers its own wantAck TXs (local auto-ACK); and plain RX
        silence with nothing awaiting an answer is not enough to conclude.
        """
        if self._interface is None:
            return
        instant = time.monotonic() if now is None else now
        silence = instant - self._last_rx_at if self._last_rx_at else 0.0
        oldest_unacked = max(
            (instant - ts for ts in self._awaiting_since.values()), default=0.0
        )
        mute = silence >= LINK_MUTE_SILENCE_S and oldest_unacked >= LINK_MUTE_ACK_S
        self._set_mute(mute, silence)

    @Slot(str, str)
    def open_link(self, mode: str, endpoint: str) -> None:
        self.close_port()
        kind = (mode or LINK_SERIAL).strip().lower() or LINK_SERIAL
        target = (endpoint or "").strip()
        if not target:
            if kind == LINK_BLE:
                self.error.emit(t("status_choose_ble_node"))
            else:
                self.error.emit(t("status_choose_com_port"))
            return
        log.info("Connexion %s → %s", kind, target)
        try:
            self._subscribe()
            interface = self._factory(kind, target)
        except SystemExit as exc:
            self._interface = None
            self._unsubscribe()
            message = format_link_error(kind, target, exc)
            log.error("Échec connexion %s %s : %s", kind, target, message)
            self.error.emit(message)
            return
        except Exception as exc:
            self._interface = None
            self._unsubscribe()
            message = format_link_error(kind, target, exc)
            log.error("Échec connexion %s %s : %s", kind, target, message)
            self.error.emit(message)
            return
        self._interface = interface
        self._watch_channel_updates(interface)
        my_id = ""
        self._local_num = None
        try:
            info = interface.getMyNodeInfo() or {}
            user = info.get("user") or {}
            my_id = user.get("id") or ""
            if info.get("num") is not None:
                self._local_num = info.get("num")
        except Exception:
            log.debug("getMyNodeInfo impossible à la connexion", exc_info=True)
            info = {}
        if self._local_num is None:
            my_info = getattr(interface, "myInfo", None)
            self._local_num = getattr(my_info, "my_node_num", None)
        log.info("Connecté %s endpoint=%s my_id=%s", kind, target, my_id or "?")
        # Watchdog: the connection counts as RX activity; the monitoring
        # timer starts with the link.
        self._last_rx_at = time.monotonic()
        self._set_mute(False, 0.0)
        self._mute_timer.start()
        self.connected.emit(target, my_id)
        self.nodes_changed.emit(self.snapshot())
        self.channels_changed.emit(list_channels(interface))
        self._emit_local()

    @Slot(str)
    def open_port(self, port: str) -> None:
        """Compatibilité : ouvre en série (tests / anciens appels)."""
        self.open_link(LINK_SERIAL, port)

    @Slot()
    def scan_ble(self) -> None:
        if self._scanning:
            return
        self._scanning = True
        self.scan_started.emit()
        log.info("Scan BLE démarré")
        try:
            devices = list(self._scan_factory() or [])
        except Exception as exc:
            self._scanning = False
            message = format_link_error(LINK_BLE, "scan", exc)
            log.error("Scan BLE échoué : %s", message)
            self.scan_failed.emit(message)
            return
        self._scanning = False
        cleaned: list[tuple[str, str]] = []
        for item in devices:
            if isinstance(item, (tuple, list)) and len(item) >= 2:
                address, label = str(item[0] or ""), str(item[1] or item[0] or "")
            else:
                continue
            if address:
                cleaned.append((address, label or address))
        log.info("Scan BLE : %s nœud(s)", len(cleaned))
        self.devices_found.emit(cleaned)

    @Slot()
    def close_port(self) -> None:
        interface = self._interface
        had = interface is not None
        self._interface = None
        self._local_num = None
        self._awaiting.clear()
        self._awaiting_tact.clear()
        self._awaiting_since.clear()
        self._seen_mesh.clear()
        self._mute_timer.stop()
        self._set_mute(False, 0.0)
        self._unsubscribe()
        if interface is not None:
            try:
                interface.close()
            except Exception:
                log.debug("Fermeture de l'interface radio impossible", exc_info=True)
        if had:
            log.info("Lien radio fermé")

    def _relax_tx_queue(self, interface) -> None:
        """Évite la boucle sans plafond de MeshInterface si free==0 (bouchon PC)."""
        status = getattr(interface, "queueStatus", None)
        if status is None:
            return
        try:
            free = int(getattr(status, "free", 0) or 0)
        except (TypeError, ValueError):
            free = 0
        if free > 0:
            return
        try:
            status.free = 1
        except Exception:
            log.debug("queueStatus.free impossible à forcer", exc_info=True)
            try:
                interface.queueStatus = None
            except Exception:
                log.debug("queueStatus impossible à réinitialiser", exc_info=True)

    @Slot(str, int, str)
    def send_text(self, text: str, channel: int = 0, dest_id: str = "") -> None:
        interface = self._interface
        if interface is None:
            self.send_failed.emit(t("hint_send_impossible_connect"))
            return
        cleaned = text.strip()
        if not cleaned:
            return
        try:
            channel_index = int(channel)
        except (TypeError, ValueError):
            channel_index = 0
        self._relax_tx_queue(interface)
        try:
            if dest_id:
                sent = interface.sendText(
                    cleaned,
                    destinationId=dest_id,
                    channelIndex=channel_index,
                    wantAck=True,
                    onResponse=self.onAckNak,
                )
            else:
                sent = interface.sendText(
                    cleaned,
                    channelIndex=channel_index,
                    wantAck=True,
                    onResponse=self.onAckNak,
                )
        except Exception as exc:
            log.error("TX texte échoué ch=%s dest=%s : %s", channel_index, dest_id or "^all", exc)
            self.send_failed.emit(t("error_send_text_failed", detail=exc))
            return
        packet_id = int(getattr(sent, "id", 0) or 0)
        if packet_id:
            self._awaiting[packet_id] = dest_id or ""
            self._awaiting_since[packet_id] = time.monotonic()
        name = t("label_me")
        try:
            short = interface.getShortName()
            if short:
                name = short
        except Exception:
            log.debug("getShortName impossible", exc_info=True)
        log.info(
            "TX texte id=%s ch=%s dest=%s len=%s «%s»",
            packet_id,
            channel_index,
            dest_id or "^all",
            len(cleaned.encode("utf-8")),
            preview_text(cleaned),
        )
        self.message_out.emit(
            {
                "text": cleaned,
                "sender_name": name,
                "channel": channel_index,
                "peer_id": dest_id or "",
                "packet_id": packet_id,
                "ack_kind": "direct" if dest_id else "mesh",
            }
        )

    @Slot(dict)
    def send_tactical(self, info: dict) -> None:
        interface = self._interface
        if interface is None:
            self.send_failed.emit(t("hint_send_impossible_connect"))
            return
        try:
            channel = int(info.get("channel") or 0)
        except (TypeError, ValueError):
            channel = 0
        try:
            raw = info.get("payload")
            if raw is not None:
                payload = bytes(raw)
            else:
                # Repli (jamais emprunté par l'UI, qui fournit toujours un payload) :
                # tout objet part désormais en RECORD2.
                payload = encode_object(
                    str(info.get("kind") or "waypoint"),
                    info.get("object_id"),
                    info.get("icon") or 0,
                    info.get("points") or [[0, 0]],
                    str(info.get("note") or ""),
                    str(info.get("author") or ""),
                    str(info.get("uuid") or "") or new_uuid(),
                    int(info.get("created_at") or 0),
                    int(info.get("updated_at") or 0),
                    bool(info.get("deleted")),
                )
            seen = None
            try:
                seen = inspect_payload(payload)
            except Exception:
                log.debug("Payload port 256 illisible", exc_info=True)
                seen = None
            why = str(info.get("reason") or "").strip()
            # Télémétrie périodique + ACK affichage : pas de wantAck mesh
            # (évite tempête d'ACK/NAK radio et MAX_RETRANSMIT sur EU_868).
            mesh_ack = not (
                why in ("node_status", "ack_reply")
                or (
                    isinstance(seen, dict)
                    and seen.get("frame") in ("node_status", "ack")
                )
                or (payload[:1] == bytes((MSG_NODE_STATUS,)))
                or (payload[:1] == bytes((MSG_ACK2,)))
            )
            self._relax_tx_queue(interface)
            sent = send_payload(
                interface,
                payload,
                channel=channel,
                on_response=self.onAckNak if mesh_ack else None,
                want_ack=mesh_ack,
            )
            packet_id = int(getattr(sent, "id", 0) or 0)
            tx_line = summarize_tactical(
                seen,
                direction="TX",
                channel=channel,
                bytes_len=len(payload),
                hop=TX_HOP_LIMIT,
                reason=why,
            )
            if packet_id and mesh_ack:
                # Diffusion canal : dest vide → tout ACK NONE finalise (comme texte ^all).
                self._awaiting[packet_id] = ""
                self._awaiting_tact[packet_id] = tx_line
                self._awaiting_since[packet_id] = time.monotonic()
            ack_label = "wantAck=1" if mesh_ack else "wantAck=0"
            log.info("%s mesh_id=%s %s", tx_line, packet_id or "?", ack_label)
            if log.isEnabledFor(logging.DEBUG):
                log.debug(
                    "%s mesh_id=%s %s",
                    summarize_tactical(
                        seen,
                        direction="TX",
                        channel=channel,
                        bytes_len=len(payload),
                        hop=TX_HOP_LIMIT,
                        reason=why,
                        verbose=True,
                    ),
                    packet_id or "?",
                    ack_label,
                )
        except Exception as exc:
            log.error("TX tactique échoué ch=%s : %s", channel, exc)
            self.send_failed.emit(t("error_send_tactical_failed", detail=exc))

    def onAckNak(self, packet) -> None:
        """Reçoit l'accusé ou le refus de la radio. Le nom de la méthode est exigé par la bibliothèque."""
        self._emit_delivery(packet if isinstance(packet, dict) else {})

    def _emit_delivery(self, packet: dict) -> None:
        decoded = packet.get("decoded") or {}
        routing = decoded.get("routing") or {}
        reason = routing.get("errorReason") or "NONE"
        try:
            request_id = int(decoded.get("requestId") or 0)
        except (TypeError, ValueError):
            request_id = 0
        if not request_id or request_id not in self._awaiting:
            return
        dest_id = self._awaiting.get(request_id, "")
        tact = self._awaiting_tact.get(request_id, "")
        # Direct : seul l'ACK du destinataire compte. Diffusion (^all / tactique) :
        # tout ACK NONE = entendu sur le canal.
        if dest_id:
            matched = reason == "NONE" and ack_matches_destination(packet, dest_id)
        else:
            matched = reason == "NONE"
        if matched or reason != "NONE" or not dest_id:
            self._awaiting.pop(request_id, None)
            self._awaiting_tact.pop(request_id, None)
            self._awaiting_since.pop(request_id, None)
        from_id = str(packet.get("fromId") or "") or "?"
        log.info(
            "RX routing id=%s matched=%s reason=%s dest=%s from=%s%s",
            request_id,
            matched,
            reason,
            dest_id or "^all",
            from_id,
            f" | {tact}" if tact else "",
        )
        self.delivery.emit(
            {
                "packet_id": request_id,
                "matched": matched,
                "reason": "" if reason == "NONE" else str(reason),
                "from_id": from_id,
                "dest_id": dest_id,
            }
        )

    @Slot()
    def shutdown(self) -> None:
        self.close_port()
        self.stopped.emit()

    def snapshot(self) -> list[dict]:
        interface = self._interface
        if interface is None:
            return []
        raw = getattr(interface, "nodes", None) or {}
        try:
            items = list(raw.items())
        except Exception:
            log.debug("interface.nodes illisible", exc_info=True)
            items = []
        nodes = []
        for node_id, node in items:
            if not isinstance(node, dict):
                continue
            try:
                nodes.append(normalize_node(str(node_id), node, self._local_num))
            except Exception:
                log.debug("Nœud %s ignoré (normalisation impossible)", node_id, exc_info=True)
                continue
        nodes.sort(key=lambda item: (not item["is_local"], item["short_name"].lower()))
        return nodes

    def _watch_channel_updates(self, interface) -> None:
        """Relit les canaux quand le nœud renvoie sa config (priorité / nom)."""
        if getattr(interface, "_tactique_channel_watch", False):
            return
        handle = getattr(interface, "_handleChannel", None)
        complete = getattr(interface, "_handleConfigComplete", None)

        def publish() -> None:
            if self._interface is not interface:
                return
            self.channels_changed.emit(list_channels(interface))

        if handle is not None:
            def wrapped_channel(channel, _handle=handle) -> None:
                _handle(channel)
                publish()

            interface._handleChannel = wrapped_channel
        if complete is not None:
            def wrapped_complete(*args, _complete=complete, **kwargs) -> None:
                _complete(*args, **kwargs)
                publish()

            interface._handleConfigComplete = wrapped_complete
        try:
            interface._tactique_channel_watch = True
        except Exception:
            log.debug("Marqueur _tactique_channel_watch impossible à poser", exc_info=True)
            return
        # Config déjà terminée avant le wrap (factory bloquante) : publier maintenant.
        if _field(getattr(interface, "localNode", None), "channels", None):
            publish()

    def _subscribe(self) -> None:
        if self._listening:
            return
        try:
            from pubsub import pub
        except ImportError:
            self._pub = None
            return
        self._pub = pub
        pub.subscribe(self._on_text, "meshtastic.receive.text")
        pub.subscribe(self._on_routing, "meshtastic.receive.routing")
        pub.subscribe(self._on_private, "meshtastic.receive.data.PRIVATE_APP")
        pub.subscribe(self._on_node, "meshtastic.node.updated")
        # Ports standard : la lib met à jour interface.nodes mais ne publie
        # pas meshtastic.node.updated pour ces paquets mesh.
        pub.subscribe(self._on_position, "meshtastic.receive.position")
        pub.subscribe(self._on_telemetry, "meshtastic.receive.telemetry")
        pub.subscribe(self._on_user, "meshtastic.receive.user")
        pub.subscribe(self._on_lost, "meshtastic.connection.lost")
        self._listening = True

    def _unsubscribe(self) -> None:
        if not self._listening or self._pub is None:
            self._listening = False
            return
        for method, topic in (
            (self._on_text, "meshtastic.receive.text"),
            (self._on_routing, "meshtastic.receive.routing"),
            (self._on_private, "meshtastic.receive.data.PRIVATE_APP"),
            (self._on_node, "meshtastic.node.updated"),
            (self._on_position, "meshtastic.receive.position"),
            (self._on_telemetry, "meshtastic.receive.telemetry"),
            (self._on_user, "meshtastic.receive.user"),
            (self._on_lost, "meshtastic.connection.lost"),
        ):
            try:
                self._pub.unsubscribe(method, topic)
            except Exception:
                log.debug("Désabonnement pubsub impossible : %s", topic, exc_info=True)
        self._listening = False

    def _on_routing(self, packet, interface=None) -> None:
        if interface is not self._interface or not isinstance(packet, dict):
            return
        self._note_rx()
        self._emit_delivery(packet)

    def _on_private(self, packet, interface=None) -> None:
        if interface is not self._interface or not isinstance(packet, dict):
            return
        self._note_rx()
        decoded = packet.get("decoded") or {}
        port = decoded.get("portnum")
        if port not in (TACTICAL_PORT_NUM, "PRIVATE_APP", str(TACTICAL_PORT_NUM)):
            return
        try:
            mesh_id = int(packet.get("id") or 0)
        except (TypeError, ValueError):
            mesh_id = 0
        if not self._remember_mesh_rx(mesh_id):
            log.debug("RX PRIVATE_APP doublon mesh_id=%s ignoré", mesh_id)
            return
        payload = decoded.get("payload")
        if isinstance(payload, str) or not isinstance(payload, (bytes, bytearray, memoryview)):
            return
        found = inspect_payload(bytes(payload))
        if found is None:
            return
        try:
            channel = int(packet.get("channel") or 0)
        except (TypeError, ValueError):
            channel = 0
        found["source_id"] = packet_source_id(packet)
        found["channel"] = channel
        found["packet_id"] = mesh_id
        hop, hop_start = packet_hop(packet)
        peer = found.get("source_id") or "?"
        log.info(
            "%s",
            summarize_tactical(
                found,
                direction="RX",
                channel=channel,
                peer=peer,
                hop=hop,
                hop_start=hop_start,
                bytes_len=len(payload),
            ),
        )
        if log.isEnabledFor(logging.DEBUG):
            log.debug(
                "%s",
                summarize_tactical(
                    found,
                    direction="RX",
                    channel=channel,
                    peer=peer,
                    hop=hop,
                    hop_start=hop_start,
                    bytes_len=len(payload),
                    verbose=True,
                ),
            )
        if found.get("frame") == "object":
            self.tactical_in.emit(found)
        else:
            self.tactical_sync.emit(found)

    def _on_text(self, packet, interface=None) -> None:
        if interface is not self._interface:
            return
        self._note_rx()
        if isinstance(packet, dict):
            try:
                mesh_id = int(packet.get("id") or 0)
            except (TypeError, ValueError):
                mesh_id = 0
            if not self._remember_mesh_rx(mesh_id):
                log.debug("RX texte doublon mesh_id=%s ignoré", mesh_id)
                return
        parsed = parse_text_packet(packet)
        if parsed is not None:
            log.info(
                "RX texte ch=%s from=%s len=%s «%s»",
                parsed.get("channel"),
                parsed.get("from_id") or "?",
                len(str(parsed.get("text") or "").encode("utf-8")),
                preview_text(parsed.get("text") or ""),
            )
            self.message_in.emit(parsed)

    def _on_node(self, node, interface=None) -> None:
        del node
        if interface is not self._interface:
            return
        self._note_rx()
        self.nodes_changed.emit(self.snapshot())
        self._emit_local()

    def _on_position(self, packet, interface=None) -> None:
        self._on_standard_node_packet(packet, interface)

    def _on_telemetry(self, packet, interface=None) -> None:
        self._on_standard_node_packet(packet, interface)

    def _on_user(self, packet, interface=None) -> None:
        self._on_standard_node_packet(packet, interface)

    def _on_standard_node_packet(self, packet, interface=None) -> None:
        """POSITION_APP / TELEMETRY_APP / NODEINFO_APP reçus du mesh.

        La lib met à jour ``interface.nodes`` avant de publier le topic, mais
        ne déclenche ``meshtastic.node.updated`` que pour le dump initial :
        on rafraîchit le snapshot ici pour que l'UI voie position/batterie.
        """
        if interface is not self._interface:
            return
        self._note_rx()
        if isinstance(packet, dict):
            try:
                mesh_id = int(packet.get("id") or 0)
            except (TypeError, ValueError):
                mesh_id = 0
            if not self._remember_mesh_rx(mesh_id):
                log.debug("RX standard doublon mesh_id=%s ignoré", mesh_id)
                return
        self.nodes_changed.emit(self.snapshot())
        self._emit_local()

    def _emit_local(self) -> None:
        interface = self._interface
        if interface is None:
            return
        try:
            self.local_changed.emit(describe_local_device(interface))
        except Exception:
            log.debug("describe_local_device impossible", exc_info=True)
            return

    def _on_lost(self, interface=None) -> None:
        if self._interface is None:
            return
        if interface is not None and interface is not self._interface:
            return
        self._interface = None
        self._local_num = None
        self._awaiting.clear()
        self._awaiting_tact.clear()
        self._awaiting_since.clear()
        self._seen_mesh.clear()
        self._mute_timer.stop()
        self._set_mute(False, 0.0)
        self._unsubscribe()
        self.disconnected.emit(t("status_connection_lost"))
