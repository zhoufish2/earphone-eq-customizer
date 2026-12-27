"""
Universal preset definitions, per-device dynamic state storage (keyed by Windows
audio endpoint GUID with real Bluetooth device names), and biquad DSP math.
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

BANDS: List[int] = [31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
BAND_LABELS: List[str] = ["31", "62", "125", "250", "500", "1K", "2K", "4K", "8K", "16K"]
# Sculpted per-band Q: wide 31Hz shelf-like lift for deep sub-bass, surgical Q on 125/250Hz mud
BAND_QS: List[float] = [1.05, 1.55, 1.65, 1.65, 1.45, 1.41, 1.41, 1.41, 1.41, 1.41]
DEFAULT_Q: float = 1.41
SAMPLE_RATE: float = 48000.0

SPATIAL_MODES: List[Tuple[str, str, Optional[dict]]] = [
    ("off", "关闭", None),
    ("natural", "自然立体", {"side_gain": 2.0, "hp_fc": 130, "presence_gain": 0.8, "dehiss_fc": 10500, "dehiss_gain": -1.0, "headroom": -0.5}),
    ("immersive", "全景立体", {"side_gain": 3.0, "hp_fc": 145, "presence_gain": 1.2, "dehiss_fc": 10500, "dehiss_gain": -1.5, "headroom": -1.0}),
    ("cinema", "IMAX超宽", {"side_gain": 4.2, "hp_fc": 160, "presence_gain": 1.5, "dehiss_fc": 10000, "dehiss_gain": -2.0, "headroom": -1.5}),
]


@dataclass
class EQPreset:
    id: str
    name: str
    short_desc: str
    detail_desc: str
    gains: List[float]
    builtin: bool = True


BUILTIN_PRESETS: List[EQPreset] = [
    EQPreset(
        id="balanced_clear",
        name="🏆 全能均衡通透版",
        short_desc="通透解析 × 深潜弹性",
        detail_desc="适合大多数蓝牙耳机日常杂食听歌：适度清理 125–500Hz 微浊，补足 31Hz 极低频下潜与 2–4kHz 人声解析、16kHz 空气感，清晰耐听。",
        gains=[2.5, 0.0, -2.0, -2.0, -1.0, 0.5, 2.0, 2.5, 0.5, 3.0],
        builtin=True,
    ),
    EQPreset(
        id="deep_vocal",
        name="🌙 深夜毒人声版",
        short_desc="清澈贴耳 · 久听不累",
        detail_desc="专为华语抒情、民谣与流行人声优化：抽去中低频浑浊、推近人声口型与呼吸细节，温和控齿音不刺耳。",
        gains=[1.5, -1.0, -2.5, -2.0, 0.0, 1.5, 3.0, 3.0, 0.0, 2.5],
        builtin=True,
    ),
    EQPreset(
        id="bass_edm",
        name="⚡ 燃向电音 / 重低音版",
        short_desc="澎湃深潜 · 干脆不闷",
        detail_desc="适合电音、摇滚、说唱与节奏律动曲目：31–62Hz 紧实深潜带来震撼冲击力，同时压住中低频浑浊、保留高频闪烁感。",
        gains=[5.0, 1.0, -2.5, -2.5, -1.5, 0.0, 2.0, 3.0, 1.0, 3.5],
        builtin=True,
    ),
    EQPreset(
        id="demud_overear",
        name="🎧 头戴降噪去闷版",
        short_desc="专治重低音轰头耳罩",
        detail_desc="适合默认低频偏厚、听感略闷的头戴式降噪耳机（如索尼 WH 系列等）：窄刀深挖 125–250Hz 轰头区，保留 31Hz 宽 Q 下潜与通透高频。",
        gains=[4.5, -1.5, -6.0, -6.5, -2.5, 0.5, 2.5, 3.5, 0.5, 2.5],
        builtin=True,
    ),
    EQPreset(
        id="bypass",
        name="🔇 原声直通 (AB对比)",
        short_desc="0 dB 无修饰 · 一键对比",
        detail_desc="关闭所有 EQ 与 3D 声场处理，还原耳机原生听感，方便随时切换进行 AB 对比。",
        gains=[0.0] * len(BANDS),
        builtin=True,
    ),
]


def _peaking_biquad_mag_db(
    freq: float,
    fc: float,
    gain_db: float,
    q: float = DEFAULT_Q,
    fs: float = SAMPLE_RATE,
) -> float:
    """Compute exact digital peaking EQ biquad magnitude response (dB) at frequency `freq`."""
    if abs(gain_db) < 1e-4:
        return 0.0
    a_amp = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * fc / fs
    alpha = math.sin(w0) / (2.0 * q)
    cos_w0 = math.cos(w0)

    b0 = 1.0 + alpha * a_amp
    b1 = -2.0 * cos_w0
    b2 = 1.0 - alpha * a_amp
    a0 = 1.0 + alpha / a_amp
    a1 = -2.0 * cos_w0
    a2 = 1.0 - alpha / a_amp

    b0 /= a0
    b1 /= a0
    b2 /= a0
    a1 /= a0
    a2 /= a0

    w = 2.0 * math.pi * freq / fs
    cos_w = math.cos(w)
    cos_2w = math.cos(2.0 * w)
    sin_w = math.sin(w)
    sin_2w = math.sin(2.0 * w)

    num_re = b0 + b1 * cos_w + b2 * cos_2w
    num_im = -(b1 * sin_w + b2 * sin_2w)
    den_re = 1.0 + a1 * cos_w + a2 * cos_2w
    den_im = -(a1 * sin_w + a2 * sin_2w)

    num_sq = num_re * num_re + num_im * num_im
    den_sq = den_re * den_re + den_im * den_im
    if den_sq <= 1e-18 or num_sq <= 1e-18:
        return 0.0
    return 10.0 * math.log10(num_sq / den_sq)


def compute_response_curve(
    gains: List[float],
    num_points: int = 180,
    f_min: float = 20.0,
    f_max: float = 20000.0,
    band_qs: Optional[List[float]] = None,
) -> List[Tuple[float, float]]:
    """Return list of (frequency_hz, total_db) across logarithmic spectrum."""
    qs = band_qs if band_qs and len(band_qs) == len(BANDS) else BAND_QS
    log_min = math.log10(f_min)
    log_max = math.log10(f_max)
    points: List[Tuple[float, float]] = []
    for i in range(num_points):
        t = i / (num_points - 1)
        freq = 10.0 ** (log_min + t * (log_max - log_min))
        total_db = 0.0
        for fc, g, q in zip(BANDS, gains, qs):
            if abs(g) >= 0.01:
                total_db += _peaking_biquad_mag_db(freq, fc, g, q=q)
        points.append((freq, total_db))
    return points


def compute_auto_preamp(gains: List[float], band_qs: Optional[List[float]] = None) -> float:
    """Compute loudness-matched anti-clipping preamp using real music spectral tilt."""
    curve = compute_response_curve(gains, num_points=140, band_qs=band_qs)
    eff_peak = 0.0
    for f, db in curve:
        if f < 45.0:
            tilt = -1.2
        elif f <= 1000.0:
            tilt = 0.0
        else:
            tilt = -4.2 * math.log2(f / 1000.0)
        eff_peak = max(eff_peak, db + tilt)
    # Cutting high-energy low-mids (125/250/500 Hz) frees substantial RMS headroom
    low_mid_cut = sum(min(0.0, g) for g in gains[2:5]) / 3.0
    needed = max(0.0, eff_peak + low_mid_cut * 0.35)
    if needed <= 0.2:
        return 0.0
    return -round(needed, 1)


@dataclass
class DeviceState:
    device_id: str  # lowercase Windows audio endpoint GUID: {xxxx-...}
    display_name: str  # actual Bluetooth/USB device name shown in Windows
    active_preset_id: str = "balanced_clear"
    active_gains: List[float] = field(default_factory=lambda: list(BUILTIN_PRESETS[0].gains))
    eq_enabled: bool = True
    auto_preamp: bool = True
    manual_preamp: float = 0.0
    spatial_mode: str = "natural"
    user_presets: List[EQPreset] = field(default_factory=list)


class PresetStore:
    """Persists per-endpoint EQ profiles keyed by Windows MMDevice endpoint GUID."""

    def __init__(self, app_dir: Path) -> None:
        self.app_dir = app_dir
        self.state_file = app_dir / "state.json"
        self.selected_device_id: str = ""
        self.auto_switch_device: bool = True
        self.include_usb: bool = False
        self.devices: Dict[str, DeviceState] = {}
        self.load()

    def _parse_device(self, device_id: str, raw: dict) -> DeviceState:
        valid_modes = {m[0] for m in SPATIAL_MODES}
        gains = raw.get("active_gains")
        if not (isinstance(gains, list) and len(gains) == len(BANDS)):
            gains = list(BUILTIN_PRESETS[0].gains)
        else:
            gains = [float(x) for x in gains]

        sm = str(raw.get("spatial_mode", "natural"))
        if sm not in valid_modes:
            sm = "natural"

        user_presets: List[EQPreset] = []
        for item in raw.get("user_presets", []):
            if isinstance(item, dict) and len(item.get("gains", [])) == len(BANDS):
                user_presets.append(
                    EQPreset(
                        id=str(item["id"]),
                        name=str(item["name"]),
                        short_desc=str(item.get("short_desc", "用户自定义调音")),
                        detail_desc=str(item.get("detail_desc", "自定义 10 段均衡预设")),
                        gains=[float(x) for x in item["gains"]],
                        builtin=False,
                    )
                )

        return DeviceState(
            device_id=device_id.lower(),
            display_name=str(raw.get("display_name", device_id)),
            active_preset_id=str(raw.get("active_preset_id", BUILTIN_PRESETS[0].id)),
            active_gains=gains,
            eq_enabled=bool(raw.get("eq_enabled", True)),
            auto_preamp=bool(raw.get("auto_preamp", True)),
            manual_preamp=float(raw.get("manual_preamp", 0.0)),
            spatial_mode=sm,
            user_presets=user_presets,
        )

    def load(self) -> None:
        if not self.state_file.exists():
            return
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            self.selected_device_id = str(data.get("selected_device_id", "")).lower()
            self.auto_switch_device = bool(data.get("auto_switch_device", True))
            self.include_usb = bool(data.get("include_usb", False))
            raw_devices = data.get("devices", {})
            if isinstance(raw_devices, dict):
                self.devices = {}
                for k, v in raw_devices.items():
                    if isinstance(v, dict):
                        did = str(k).lower()
                        self.devices[did] = self._parse_device(did, v)
        except Exception:
            pass

    def save(self) -> None:
        devices_payload: Dict[str, object] = {}
        for did, st in self.devices.items():
            devices_payload[did] = {
                "display_name": st.display_name,
                "active_preset_id": st.active_preset_id,
                "active_gains": [round(g, 1) for g in st.active_gains],
                "eq_enabled": st.eq_enabled,
                "auto_preamp": st.auto_preamp,
                "manual_preamp": round(st.manual_preamp, 1),
                "spatial_mode": st.spatial_mode,
                "user_presets": [asdict(p) for p in st.user_presets],
            }
        payload = {
            "selected_device_id": self.selected_device_id,
            "auto_switch_device": self.auto_switch_device,
            "include_usb": self.include_usb,
            "devices": devices_payload,
        }
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def ensure_device(self, device_id: str, display_name: str) -> DeviceState:
        """Return existing DeviceState for endpoint GUID, or create one using its Bluetooth name."""
        key = device_id.lower()
        st = self.devices.get(key)
        if st is None:
            st = DeviceState(
                device_id=key,
                display_name=display_name or key,
            )
            self.devices[key] = st
        elif display_name and st.display_name != display_name:
            st.display_name = display_name
        return st

    def all_presets(self, device_id: str) -> List[EQPreset]:
        st = self.devices.get(device_id.lower())
        user = list(st.user_presets) if st else []
        return list(BUILTIN_PRESETS) + user

    def get_by_id(self, preset_id: str, device_id: str) -> Optional[EQPreset]:
        for p in self.all_presets(device_id):
            if p.id == preset_id:
                return p
        return None

    def add_user_preset(
        self,
        name: str,
        gains: List[float],
        device_id: str,
        desc: str = "自定义 10 段均衡预设",
    ) -> EQPreset:
        st = self.devices[device_id.lower()]
        pid = f"user_{int(time.time() * 1000)}"
        preset = EQPreset(
            id=pid,
            name=name.strip(),
            short_desc="自定义调音",
            detail_desc=desc,
            gains=[round(g, 1) for g in gains],
            builtin=False,
        )
        st.user_presets.append(preset)
        st.active_preset_id = pid
        st.active_gains = list(preset.gains)
        self.save()
        return preset

    def delete_user_preset(self, preset_id: str, device_id: str) -> bool:
        st = self.devices[device_id.lower()]
        before = len(st.user_presets)
        st.user_presets = [p for p in st.user_presets if p.id != preset_id]
        changed = len(st.user_presets) != before
        if changed:
            if st.active_preset_id == preset_id:
                st.active_preset_id = BUILTIN_PRESETS[0].id
                st.active_gains = list(BUILTIN_PRESETS[0].gains)
            self.save()
        return changed
