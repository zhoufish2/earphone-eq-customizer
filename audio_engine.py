"""
Dynamic Windows Bluetooth/USB earphone discovery & Equalizer APO real-time bridge.
Uses actual Windows Bluetooth device names for display and exact MMDevice endpoint
GUIDs (`Device: {guid}`) for reliable per-device isolation across any language/emoji.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import uuid
import winreg
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from presets import BANDS, BAND_QS, PresetStore, SPATIAL_MODES, compute_auto_preamp

EAPO_DIR = Path(r"C:\Program Files\EqualizerAPO")
EAPO_CONFIG = EAPO_DIR / "config" / "config.txt"
EAPO_MANAGED_EQ = EAPO_DIR / "config" / "earphone_eq_customizer.txt"
EAPO_DEVICE_SELECTOR = EAPO_DIR / "DeviceSelector.exe"
EAPO_CONFIGURATOR = EAPO_DIR / "Configurator.exe"

RENDER_KEY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render"
EAPO_CHILD_APOS_KEY = r"SOFTWARE\EqualizerAPO\Child APOs"
EAPO_CLSIDS = (
    "{EACD2258-FCAC-4FF4-B36D-419E924A6D79}",
    "{EC1CC9CE-FAED-4822-828A-82A81A6F018F}",
)


def is_eapo_installed() -> bool:
    return EAPO_DIR.exists() and (EAPO_DEVICE_SELECTOR.exists() or EAPO_CONFIGURATOR.exists())


def get_active_eq_path(app_dir: Path) -> Path:
    """Place live EQ config inside EqualizerAPO/config so file-watcher hot-reloads immediately."""
    if EAPO_CONFIG.parent.exists():
        return EAPO_MANAGED_EQ
    return app_dir / "active_eq.txt"


@dataclass
class EarphoneDevice:
    guid: str  # lowercase {xxxx-...}
    display_name: str  # actual Bluetooth/USB device name from Windows
    connector_name: str  # e.g. 耳机 / Headphones
    enumerator: str  # e.g. BTHENUM / USB
    connected: bool
    bound_to_eapo: bool
    is_default: bool


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _make_guid(guid_str: str) -> _GUID:
    return _GUID.from_buffer_copy(uuid.UUID(guid_str).bytes_le)


_CLSID_MMDEVICE_ENUMERATOR = _make_guid("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
_IID_IMMDEVICE_ENUMERATOR = _make_guid("{A95664D2-9614-4F35-A746-DE8DB63617E6}")


def get_default_render_guid() -> Optional[str]:
    """Query Windows' current default multimedia/console audio render endpoint GUID via pure ctypes COM."""
    ole32 = ctypes.windll.ole32
    enum_ptr = ctypes.c_void_p()
    dev_ptr = ctypes.c_void_p()
    co_hr = -1
    try:
        co_hr = ole32.CoInitializeEx(None, 2)  # COINIT_APARTMENTTHREADED
        hr = ole32.CoCreateInstance(
            ctypes.byref(_CLSID_MMDEVICE_ENUMERATOR),
            None,
            23,  # CLSCTX_ALL
            ctypes.byref(_IID_IMMDEVICE_ENUMERATOR),
            ctypes.byref(enum_ptr),
        )
        if hr != 0 or not enum_ptr.value:
            return None

        vtbl = ctypes.cast(enum_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        get_default = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)
        )(vtbl[4])

        for role in (1, 0):  # eMultimedia first, then eConsole
            hr2 = get_default(enum_ptr, 0, role, ctypes.byref(dev_ptr))
            if hr2 == 0 and dev_ptr.value:
                break
        if not dev_ptr.value:
            return None

        dvtbl = ctypes.cast(dev_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        get_id = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_wchar_p)
        )(dvtbl[5])
        id_ptr = ctypes.c_wchar_p()
        if get_id(dev_ptr, ctypes.byref(id_ptr)) != 0 or not id_ptr.value:
            return None

        endpoint_id = str(id_ptr.value)
        ole32.CoTaskMemFree(id_ptr)
        parts = endpoint_id.split(".")
        return parts[-1].lower() if parts else None
    except Exception:
        return None
    finally:
        for ptr in (dev_ptr, enum_ptr):
            if ptr.value:
                try:
                    vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
                    release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])
                    release(ptr)
                except Exception:
                    pass
        if co_hr in (0, 1):
            try:
                ole32.CoUninitialize()
            except Exception:
                pass


def _read_reg_str(key, value_name: str) -> str:
    try:
        val, _ = winreg.QueryValueEx(key, value_name)
        return str(val) if val is not None else ""
    except OSError:
        return ""


def _endpoint_has_eapo(endpoint_guid: str, fx_key_path: str) -> bool:
    """Check whether Equalizer APO is installed on a given audio render endpoint."""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, f"{EAPO_CHILD_APOS_KEY}\\{endpoint_guid}"):
            return True
    except OSError:
        pass

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, fx_key_path) as fx_key:
            idx = 0
            while True:
                try:
                    _, val, _ = winreg.EnumValue(fx_key, idx)
                    vals = val if isinstance(val, list) else [val]
                    for item in vals:
                        s = str(item).lower()
                        if any(c.lower() in s for c in EAPO_CLSIDS):
                            return True
                    idx += 1
                except OSError:
                    break
    except OSError:
        pass

    return False


def is_config_linked(active_eq_path: Path) -> bool:
    if not (EAPO_DIR.exists() and EAPO_CONFIG.exists()):
        return False
    try:
        content = EAPO_CONFIG.read_text(encoding="utf-8", errors="ignore").lower()
        return active_eq_path.name.lower() in content or str(active_eq_path).lower() in content
    except OSError:
        return False


def discover_earphones(include_usb: bool = False) -> List[EarphoneDevice]:
    """Discover all paired/connected Bluetooth (and optionally USB) audio render earphones."""
    default_guid = get_default_render_guid()
    allowed_enums = {"BTHENUM", "USB"} if include_usb else {"BTHENUM"}
    devices: List[EarphoneDevice] = []

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, RENDER_KEY) as render_root:
            idx = 0
            while True:
                try:
                    guid = winreg.EnumKey(render_root, idx)
                    idx += 1
                except OSError:
                    break

                ep_path = f"{RENDER_KEY}\\{guid}"
                try:
                    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, ep_path) as ep_key:
                        state, _ = winreg.QueryValueEx(ep_key, "DeviceState")
                except OSError:
                    continue

                if state not in (1, 4, 8):  # active, disabled, or unplugged (paired)
                    continue

                props_path = f"{ep_path}\\Properties"
                try:
                    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, props_path) as props_key:
                        connector = _read_reg_str(props_key, "{a45c254e-df1c-4efd-8020-67d146a850e0},2")
                        desc = _read_reg_str(props_key, "{b3f8fa53-0004-438e-9003-51a46e139bfc},6")
                        enum = _read_reg_str(props_key, "{a45c254e-df1c-4efd-8020-67d146a850e0},24")
                except OSError:
                    continue

                enum_up = enum.upper()
                if enum_up not in allowed_enums:
                    continue

                combined = f"{connector} {desc}".lower()
                if "hands-free" in combined or "ag audio" in combined:
                    continue

                display_name = desc.strip() or connector.strip() or guid
                guid_low = guid.lower()
                bound = _endpoint_has_eapo(guid, f"{ep_path}\\FxProperties")
                devices.append(
                    EarphoneDevice(
                        guid=guid_low,
                        display_name=display_name,
                        connector_name=connector.strip(),
                        enumerator=enum_up,
                        connected=(state == 1),
                        bound_to_eapo=bound,
                        is_default=(default_guid is not None and guid_low == default_guid),
                    )
                )
    except OSError:
        pass

    devices.sort(key=lambda d: (not d.is_default, not d.connected, d.display_name.lower()))
    return devices


def detect_active_device_guid(devices: List[EarphoneDevice]) -> Optional[str]:
    """Return the GUID of the currently active default or solely connected earphone."""
    for d in devices:
        if d.is_default and d.connected:
            return d.guid
    connected = [d for d in devices if d.connected]
    if len(connected) == 1:
        return connected[0].guid
    return None


def ensure_eapo_config_linked(active_eq_path: Path) -> tuple[bool, Optional[str]]:
    """Ensure Equalizer APO's config.txt includes our managed EQ file cleanly."""
    if not EAPO_DIR.exists():
        return False, "未检测到 Equalizer APO 安装目录"

    config_dir = EAPO_CONFIG.parent
    config_dir.mkdir(parents=True, exist_ok=True)

    try:
        in_eapo_config_dir = active_eq_path.parent.resolve() == config_dir.resolve()
    except OSError:
        in_eapo_config_dir = False

    include_line = f"Include: {active_eq_path.name}" if in_eapo_config_dir else f"Include: {active_eq_path}"

    try:
        existing = ""
        if EAPO_CONFIG.exists():
            existing = EAPO_CONFIG.read_text(encoding="utf-8", errors="ignore")

        lines = [ln for ln in existing.splitlines() if ln.strip()]
        filtered = [
            ln for ln in lines
            if not ln.strip().startswith(("Preamp: -6 dB", "Include: example.txt", "GraphicEQ:"))
            and active_eq_path.name.lower() not in ln.lower()
        ]
        filtered.append(include_line)
        new_text = "\n".join(filtered) + "\n"
        if existing.strip() != new_text.strip():
            EAPO_CONFIG.write_text(new_text, encoding="utf-8")
        return True, None
    except PermissionError:
        return False, "写入 Equalizer APO config.txt 权限不足，请以管理员身份运行一次绑定"
    except OSError as exc:
        return False, f"写入 config.txt 失败: {exc}"


def _build_device_section(
    device_guid: str,
    display_name: str,
    preset_name: str,
    gains: List[float],
    eq_enabled: bool,
    auto_preamp: bool,
    manual_preamp: float,
    spatial_mode: str,
) -> tuple[List[str], float]:
    all_zero = all(abs(g) < 0.05 for g in gains)

    lines: List[str] = [
        f"# ── {display_name} ({preset_name}) ─────────────────────────────",
        f"Device: {device_guid}",
        "Channel: all",
    ]

    if not eq_enabled or all_zero:
        lines.append("# Status: BYPASS (Flat 0 dB)")
        lines.append("Preamp: 0.0 dB")
        return lines, 0.0

    spatial_params = next((cfg for mid, _, cfg in SPATIAL_MODES if mid == spatial_mode), None)
    base_preamp = compute_auto_preamp(gains, band_qs=BAND_QS) if auto_preamp else 0.0
    spatial_headroom = spatial_params["headroom"] if (auto_preamp and spatial_params) else 0.0
    applied_preamp = round(base_preamp + spatial_headroom + manual_preamp, 1)
    lines.append(f"Preamp: {applied_preamp:.1f} dB")

    for idx, (fc, gain, q) in enumerate(zip(BANDS, gains, BAND_QS), start=1):
        if abs(gain) >= 0.05:
            lines.append(f"Filter {idx}: ON PK Fc {fc} Hz Gain {gain:.1f} dB Q {q:.2f}")

    if spatial_params:
        lines.extend(
            [
                "# 3D Stereo Soundstage (Mid/Side Matrix, Mono-Safe Bass & De-Hiss)",
                "Copy: L=0.5*L+0.5*R R=0.5*L+-0.5*R",
                "Channel: R",
                f"Preamp: +{spatial_params['side_gain']:.1f} dB",
                f"Filter: ON HPQ Fc {spatial_params['hp_fc']} Hz Q 0.71",
                f"Filter: ON PK Fc 1800 Hz Gain {spatial_params['presence_gain']:.1f} dB Q 0.90",
                f"Filter: ON HSC Fc {spatial_params['dehiss_fc']} Hz Gain {spatial_params['dehiss_gain']:.1f} dB Q 0.71",
                "Channel: all",
                "Copy: L=L+R R=L+-1.0*R",
            ]
        )

    return lines, applied_preamp


def write_all_devices_eq(
    active_eq_path: Path,
    store: PresetStore,
    link_config: bool = True,
) -> tuple[bool, Dict[str, float], Optional[str]]:
    """Write real-time Equalizer APO config for every configured earphone GUID."""
    all_lines: List[str] = [
        "# ========================================================",
        "# Earphone EQ Customizer (Auto-generated, real-time reload)",
        "# Per-endpoint GUID isolation for all configured earphones",
        "# ========================================================",
        "",
    ]
    preamps: Dict[str, float] = {}

    for did, st in store.devices.items():
        preset = store.get_by_id(st.active_preset_id, device_id=did)
        pname = preset.name if preset else "自定义调音"
        section, applied_preamp = _build_device_section(
            device_guid=st.device_id,
            display_name=st.display_name,
            preset_name=pname,
            gains=st.active_gains,
            eq_enabled=st.eq_enabled,
            auto_preamp=st.auto_preamp,
            manual_preamp=st.manual_preamp,
            spatial_mode=st.spatial_mode,
        )
        preamps[did] = applied_preamp
        all_lines.extend(section)
        all_lines.append("")

    content = "\n".join(all_lines)
    try:
        active_eq_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = active_eq_path.with_suffix(".tmp")
        tmp_path.write_text(content, encoding="utf-8")
        os.replace(tmp_path, active_eq_path)
    except OSError as exc:
        return False, preamps, str(exc)

    if link_config:
        ok, err = ensure_eapo_config_linked(active_eq_path)
        if not ok and EAPO_DIR.exists():
            return False, preamps, err
    return True, preamps, None


def launch_device_selector() -> tuple[bool, str]:
    """Open Equalizer APO's Device Selector (elevated, correct working dir, no console flash)."""
    target = EAPO_DEVICE_SELECTOR if EAPO_DEVICE_SELECTOR.exists() else EAPO_CONFIGURATOR
    if not target.exists():
        return False, "未找到 Equalizer APO 设备选择器，请先安装 Equalizer APO。"
    try:
        subprocess.Popen(
            [
                "powershell",
                "-NoProfile",
                "-WindowStyle",
                "Hidden",
                "-Command",
                f'Start-Process -FilePath "{target}" -WorkingDirectory "{EAPO_DIR}" -Verb RunAs',
            ],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return True, "已打开 Equalizer APO 设备选择器（请勾选对应耳机并点确定）。"
    except Exception as exc:
        return False, f"启动失败: {exc}"


def restart_audio_service() -> tuple[bool, str]:
    """Restart Windows Audio service (elevated, no console flash)."""
    try:
        subprocess.Popen(
            [
                "powershell",
                "-NoProfile",
                "-WindowStyle",
                "Hidden",
                "-Command",
                'Start-Process powershell -Verb RunAs -WindowStyle Hidden -ArgumentList \'-NoProfile -Command "Restart-Service Audiosrv -Force"\'',
            ],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return True, "正在重启 Windows 音频服务（声音会短暂中断 1~2 秒，无需重启电脑）..."
    except Exception as exc:
        return False, f"重启音频服务失败: {exc}"


def write_verify_pulse(
    active_eq_path: Path,
    device_guid: str,
    preamp_db: float = -22.0,
) -> tuple[bool, Optional[str]]:
    """Temporarily apply a dramatic preamp drop (-22 dB) on one endpoint GUID to verify APO."""
    content = (
        "# Earphone EQ Customizer - Verification Pulse\n"
        f"Device: {device_guid}\n"
        f"Preamp: {preamp_db:.1f} dB\n"
    )
    try:
        tmp_path = active_eq_path.with_suffix(".tmp")
        tmp_path.write_text(content, encoding="utf-8")
        os.replace(tmp_path, active_eq_path)
        return True, None
    except OSError as exc:
        return False, str(exc)
