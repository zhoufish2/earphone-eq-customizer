"""
Earphone EQ Customizer — Universal System-wide Equalizer & 3D Soundstage Console.
Automatically discovers connected/paired Bluetooth earphones by their real Windows
device names and applies independent Equalizer APO profiles per endpoint GUID.
"""

from __future__ import annotations

import ctypes
import math
import os
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, simpledialog
from typing import Callable, Dict, List, Optional

from audio_engine import (
    EAPO_CONFIG,
    EarphoneDevice,
    detect_active_device_guid,
    discover_earphones,
    get_active_eq_path,
    is_config_linked,
    is_eapo_installed,
    launch_device_selector,
    restart_audio_service,
    write_all_devices_eq,
    write_verify_pulse,
)
from presets import (
    BANDS,
    BAND_LABELS,
    BAND_QS,
    BUILTIN_PRESETS,
    DeviceState,
    PresetStore,
    SPATIAL_MODES,
    compute_response_curve,
)

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass

BG_ROOT = "#0E1015"
BG_PANEL = "#151922"
BG_CARD = "#1C212D"
BG_CARD_HOVER = "#242A39"
BG_CARD_ACTIVE = "#28231A"
BORDER_SUBTLE = "#262C3B"
BORDER_GOLD = "#D4AF6A"

ACCENT_GOLD = "#D8B36A"
ACCENT_GOLD_BRIGHT = "#F0CF89"
ACCENT_BLUE = "#5D9CEC"
ACCENT_GREEN = "#39D99B"
ACCENT_AMBER = "#F5B041"
ACCENT_RED = "#E75B5B"

TEXT_PRIMARY = "#ECEFF5"
TEXT_SECONDARY = "#98A2B8"
TEXT_MUTED = "#656E82"

FONT_UI = "Microsoft YaHei UI"
FONT_MONO = "Consolas"

MIN_DB = -12.0
MAX_DB = 12.0


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def shorten_label(name: str, limit: int = 22) -> str:
    return name if len(name) <= limit else name[: limit - 1] + "…"


def _resource_dir() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def _data_dir() -> Path:
    if getattr(sys, "frozen", False):
        d = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "EarphoneEQCustomizer"
        d.mkdir(parents=True, exist_ok=True)
        return d
    return Path(__file__).resolve().parent


class StudioFader(tk.Canvas):
    """Custom studio-style vertical EQ fader with center-zero fill, wheel & double-click reset."""

    def __init__(
        self,
        parent: tk.Widget,
        label: str,
        initial_value: float,
        on_change: Callable[[float, bool], None],
        width: int = 58,
        height: int = 216,
    ) -> None:
        super().__init__(
            parent,
            width=width,
            height=height,
            bg=BG_PANEL,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.label = label
        self.value = initial_value
        self.on_change = on_change
        self.w = width
        self.h = height
        self.pad_top = 28
        self.pad_bottom = 32
        self.dragging = False
        self.hovering = False

        self.bind("<Button-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Double-Button-1>", self._on_double_click)
        self.bind("<MouseWheel>", self._on_wheel)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.redraw()

    def set_value(self, val: float) -> None:
        self.value = round(clamp(val, MIN_DB, MAX_DB), 1)
        self.redraw()

    def _val_to_y(self, val: float) -> float:
        track_h = self.h - self.pad_top - self.pad_bottom
        ratio = (MAX_DB - val) / (MAX_DB - MIN_DB)
        return self.pad_top + ratio * track_h

    def _y_to_val(self, y: float) -> float:
        track_h = self.h - self.pad_top - self.pad_bottom
        ratio = clamp((y - self.pad_top) / track_h, 0.0, 1.0)
        raw = MAX_DB - ratio * (MAX_DB - MIN_DB)
        return clamp(round(raw * 2.0) / 2.0, MIN_DB, MAX_DB)

    def redraw(self) -> None:
        self.delete("all")
        cx = self.w / 2.0
        y_top = self.pad_top
        y_bot = self.h - self.pad_bottom
        y_zero = self._val_to_y(0.0)
        y_val = self._val_to_y(self.value)

        if self.value > 0.05:
            val_str, val_color = f"+{self.value:.1f}", ACCENT_GOLD_BRIGHT
        elif self.value < -0.05:
            val_str, val_color = f"{self.value:.1f}", ACCENT_BLUE
        else:
            val_str, val_color = "0.0", TEXT_MUTED

        self.create_text(cx, 12, text=val_str, fill=val_color, font=(FONT_MONO, 9, "bold"))

        for tick_db in (6.0, 0.0, -6.0):
            ty = self._val_to_y(tick_db)
            tl = 11 if tick_db == 0.0 else 7
            tc = "#464F66" if tick_db == 0.0 else "#282F40"
            self.create_line(cx - tl, ty, cx + tl, ty, fill=tc, width=1)

        self.create_line(cx, y_top, cx, y_bot, fill="#232836", width=5, capstyle=tk.ROUND)

        if abs(self.value) >= 0.05:
            bc = ACCENT_GOLD if self.value > 0 else ACCENT_BLUE
            self.create_line(cx, y_zero, cx, y_val, fill=bc, width=5, capstyle=tk.ROUND)

        if self.hovering or self.dragging:
            gc = "#3D3321" if self.value >= 0 else "#1E304A"
            self.create_oval(cx - 12, y_val - 12, cx + 12, y_val + 12, fill=gc, outline="")

        kr = 7.5
        if self.dragging or self.hovering:
            fc = ACCENT_GOLD_BRIGHT if self.value >= 0 else "#7FB6FF"
            oc = "#FFFFFF"
        else:
            fc = "#E4E8F0" if abs(self.value) < 0.05 else (ACCENT_GOLD if self.value > 0 else ACCENT_BLUE)
            oc = "#0E1015"
        self.create_oval(cx - kr, y_val - kr, cx + kr, y_val + kr, fill=fc, outline=oc, width=2)

        self.create_text(
            cx,
            self.h - 13,
            text=self.label,
            fill=TEXT_PRIMARY if (self.hovering or self.dragging) else TEXT_SECONDARY,
            font=(FONT_MONO, 9, "bold"),
        )

    def _on_press(self, event) -> None:
        self.dragging = True
        self._update_from_y(event.y, final=False)

    def _on_drag(self, event) -> None:
        if self.dragging:
            self._update_from_y(event.y, final=False)

    def _on_release(self, event) -> None:
        if self.dragging:
            self.dragging = False
            self._update_from_y(event.y, final=True)

    def _on_double_click(self, _event) -> None:
        self.value = 0.0
        self.redraw()
        self.on_change(0.0, True)

    def _on_wheel(self, event) -> None:
        delta = 0.5 if event.delta > 0 else -0.5
        nv = round(clamp(self.value + delta, MIN_DB, MAX_DB), 1)
        if nv != self.value:
            self.value = nv
            self.redraw()
            self.on_change(self.value, True)

    def _on_enter(self, _event) -> None:
        self.hovering = True
        self.redraw()

    def _on_leave(self, _event) -> None:
        self.hovering = False
        self.redraw()

    def _update_from_y(self, y: float, final: bool) -> None:
        nv = self._y_to_val(y)
        if nv != self.value or final:
            self.value = nv
            self.redraw()
            self.on_change(self.value, final)


class FrequencyCurveCanvas(tk.Canvas):
    """Smooth real-time logarithmic 20Hz-20kHz frequency response visualizer."""

    def __init__(self, parent: tk.Widget, height: int = 185) -> None:
        super().__init__(
            parent,
            height=height,
            bg="#11141C",
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
            bd=0,
        )
        self.gains: List[float] = [0.0] * len(BANDS)
        self.eq_enabled: bool = True
        self.bind("<Configure>", lambda _e: self.redraw())

    def update_curve(self, gains: List[float], eq_enabled: bool) -> None:
        self.gains = list(gains)
        self.eq_enabled = eq_enabled
        self.redraw()

    def redraw(self) -> None:
        self.delete("all")
        w = max(self.winfo_width(), 400)
        h = max(self.winfo_height(), 160)
        pad_l, pad_r, pad_t, pad_b = 42, 18, 18, 26
        plot_w = w - pad_l - pad_r
        plot_h = h - pad_t - pad_b
        f_min, f_max = 20.0, 20000.0
        log_min, log_max = math.log10(f_min), math.log10(f_max)

        def freq_to_x(f: float) -> float:
            return pad_l + ((math.log10(f) - log_min) / (log_max - log_min)) * plot_w

        def db_to_y(db: float) -> float:
            return pad_t + ((MAX_DB - clamp(db, MIN_DB, MAX_DB)) / (MAX_DB - MIN_DB)) * plot_h

        for db in (12, 6, 0, -6, -12):
            y = db_to_y(db)
            is_zero = db == 0
            self.create_line(
                pad_l, y, w - pad_r, y,
                fill="#353D52" if is_zero else "#1C212E",
                width=1,
                dash=() if is_zero else (2, 4),
            )
            self.create_text(
                pad_l - 8, y,
                text=f"+{db}" if db > 0 else f"{db}",
                anchor="e",
                fill=TEXT_SECONDARY if is_zero else TEXT_MUTED,
                font=(FONT_MONO, 8),
            )

        for fc, lbl in zip(BANDS, BAND_LABELS):
            x = freq_to_x(fc)
            self.create_line(x, pad_t, x, h - pad_b, fill="#191E2A", width=1)
            self.create_text(x, h - 10, text=lbl, fill=TEXT_MUTED, font=(FONT_MONO, 8))

        for zf, ztxt in [(45, "极低频深潜"), (200, "中低频控制"), (2500, "人声张力"), (10500, "空气 / 去毛刺")]:
            self.create_text(freq_to_x(zf), pad_t + 9, text=ztxt, fill="#3F485E", font=(FONT_UI, 7))

        effective = self.gains if self.eq_enabled else [0.0] * len(BANDS)
        curve = compute_response_curve(effective, num_points=160, f_min=f_min, f_max=f_max, band_qs=BAND_QS)
        y_zero = db_to_y(0.0)
        coords: List[float] = []
        for f, db in curve:
            coords.extend([freq_to_x(f), db_to_y(db)])

        if self.eq_enabled:
            poly = [freq_to_x(f_min), y_zero] + coords + [freq_to_x(f_max), y_zero]
            self.create_polygon(poly, fill="#241F17", outline="", stipple="gray25")
            self.create_line(*coords, fill="#524326", width=5, smooth=True, capstyle=tk.ROUND, joinstyle=tk.ROUND)

        self.create_line(
            *coords,
            fill=ACCENT_GOLD_BRIGHT if self.eq_enabled else TEXT_MUTED,
            width=2.5,
            smooth=True,
            capstyle=tk.ROUND,
            joinstyle=tk.ROUND,
        )

        for fc, g in zip(BANDS, effective):
            x, y = freq_to_x(fc), db_to_y(g)
            dc = (
                TEXT_MUTED
                if not self.eq_enabled
                else (ACCENT_GOLD_BRIGHT if g > 0.05 else (ACCENT_BLUE if g < -0.05 else "#758099"))
            )
            self.create_oval(x - 3.5, y - 3.5, x + 3.5, y + 3.5, fill=dc, outline="#11141C", width=1.5)


class EarphoneEQApp:
    """Universal desktop equalizer dynamically discovering Bluetooth/USB earphones."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.app_dir = _data_dir()
        self.resource_dir = _resource_dir()
        self.active_eq_path = get_active_eq_path(self.app_dir)
        self.store = PresetStore(self.app_dir)

        self.devices: List[EarphoneDevice] = []
        self._device_tab_sig: List[tuple[str, str]] = []
        self._device_tabs: Dict[str, tk.Button] = {}
        self._preset_cards: Dict[str, tuple[tk.Frame, tk.Frame, tk.Label, tk.Label]] = {}
        self._faders: List[StudioFader] = []
        self._debounce_job: Optional[str] = None
        self._last_live_guid: Optional[str] = None
        self.selected_guid: str = ""

        self._refresh_discovered_devices(initial=True)
        self._configure_window()
        self._build_ui()
        self._rebuild_device_tabs()
        self._render_preset_list()
        self._sync_ui_from_state()
        self._apply_eq_now(save_state=False)
        self.root.bind("<FocusIn>", lambda _e: self._poll_device_status(schedule_next=False))
        self._poll_device_status()

    def _get_selected_device_obj(self) -> Optional[EarphoneDevice]:
        for d in self.devices:
            if d.guid == self.selected_guid:
                return d
        return None

    @property
    def cur(self) -> Optional[DeviceState]:
        if not self.selected_guid:
            return None
        return self.store.devices.get(self.selected_guid)

    def _refresh_discovered_devices(self, initial: bool = False) -> None:
        self.devices = discover_earphones(include_usb=self.store.include_usb)
        for d in self.devices:
            self.store.ensure_device(d.guid, d.display_name)

        valid_guids = {d.guid for d in self.devices}
        live_guid = detect_active_device_guid(self.devices)

        if initial:
            if self.store.auto_switch_device and live_guid:
                self.selected_guid = live_guid
                self._last_live_guid = live_guid
            elif self.store.selected_device_id in valid_guids:
                self.selected_guid = self.store.selected_device_id
            elif self.devices:
                self.selected_guid = self.devices[0].guid
            else:
                self.selected_guid = ""
            if self.selected_guid:
                self.store.selected_device_id = self.selected_guid
                self.store.save()
        else:
            if self.selected_guid not in valid_guids:
                self.selected_guid = live_guid or (self.devices[0].guid if self.devices else "")

    def _configure_window(self) -> None:
        self.root.title("Earphone EQ Customizer · 通用蓝牙耳机调音台")
        self.root.configure(bg=BG_ROOT)
        self.root.minsize(1020, 660)

        win_w, win_h = 1100, 700
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        self.root.geometry(f"{win_w}x{win_h}+{max(0, (sw - win_w) // 2)}+{max(0, (sh - win_h) // 2 - 20)}")

        icon_path = self.resource_dir / "app_icon.ico"
        if icon_path.exists():
            try:
                self.root.iconbitmap(str(icon_path))
            except Exception:
                pass

    def _build_ui(self) -> None:
        # ── Top Header Bar ─────────────────────────────────────────────
        header = tk.Frame(self.root, bg=BG_PANEL, height=74)
        header.pack(fill="x", side="top")
        header.pack_propagate(False)
        tk.Frame(self.root, bg=BORDER_SUBTLE, height=1).pack(fill="x", side="top")

        left_hdr = tk.Frame(header, bg=BG_PANEL)
        left_hdr.pack(side="left", padx=18, pady=10)

        brand_box = tk.Frame(left_hdr, bg=BG_PANEL)
        brand_box.pack(side="left", padx=(0, 14))
        trow = tk.Frame(brand_box, bg=BG_PANEL)
        trow.pack(anchor="w")
        tk.Label(trow, text="EARPHONE", bg=BG_PANEL, fg=ACCENT_GOLD_BRIGHT, font=(FONT_UI, 13, "bold")).pack(side="left")
        tk.Label(trow, text=" EQ", bg=BG_PANEL, fg=TEXT_PRIMARY, font=(FONT_UI, 13)).pack(side="left")
        tk.Label(brand_box, text="自动读取蓝牙设备名 · 按设备独立调音", bg=BG_PANEL, fg=TEXT_MUTED, font=(FONT_UI, 8)).pack(anchor="w", pady=(1, 0))

        self.tab_strip = tk.Frame(
            left_hdr,
            bg="#0F1219",
            highlightbackground=BORDER_SUBTLE,
            highlightthickness=1,
            padx=3,
            pady=3,
        )
        self.tab_strip.pack(side="left")

        right_hdr = tk.Frame(header, bg=BG_PANEL)
        right_hdr.pack(side="right", padx=16)

        self.status_pill = tk.Frame(right_hdr, bg="#1A222E", highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        self.status_pill.pack(side="left", padx=(0, 8), ipady=5, ipadx=9)
        self.status_dot = tk.Label(self.status_pill, text="●", bg="#1A222E", fg=TEXT_MUTED, font=(FONT_UI, 9))
        self.status_dot.pack(side="left", padx=(0, 5))
        self.status_label = tk.Label(self.status_pill, text="检测中...", bg="#1A222E", fg=TEXT_SECONDARY, font=(FONT_UI, 8))
        self.status_label.pack(side="left")

        self.bind_btn = tk.Button(
            right_hdr,
            text="绑定耳机",
            command=self._on_open_device_selector,
            bg="#2E2618",
            fg=ACCENT_GOLD_BRIGHT,
            activebackground="#3F331E",
            activeforeground=ACCENT_GOLD_BRIGHT,
            font=(FONT_UI, 8, "bold"),
            bd=0,
            padx=10,
            pady=6,
            cursor="hand2",
        )

        self.spatial_btn = tk.Button(
            right_hdr,
            text="✦ 3D声场: 自然立体",
            command=self._cycle_spatial_mode,
            bg="#1D2E42",
            fg="#7CE0FF",
            activebackground="#28405C",
            activeforeground="#FFFFFF",
            font=(FONT_UI, 8, "bold"),
            bd=0,
            padx=10,
            pady=7,
            cursor="hand2",
        )
        self.spatial_btn.pack(side="left", padx=(0, 8))

        self.master_btn = tk.Button(
            right_hdr,
            text="● EQ 已开启",
            command=self._toggle_master_eq,
            bg=ACCENT_GOLD,
            fg="#111318",
            activebackground=ACCENT_GOLD_BRIGHT,
            activeforeground="#111318",
            font=(FONT_UI, 8, "bold"),
            bd=0,
            padx=14,
            pady=7,
            cursor="hand2",
        )
        self.master_btn.pack(side="left")

        # ── Main Content Split ─────────────────────────────────────────
        body = tk.Frame(self.root, bg=BG_ROOT)
        body.pack(fill="both", expand=True, padx=18, pady=16)

        sidebar = tk.Frame(body, bg=BG_PANEL, width=268, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        sidebar.pack(side="left", fill="y", padx=(0, 16))
        sidebar.pack_propagate(False)

        side_hdr = tk.Frame(sidebar, bg=BG_PANEL)
        side_hdr.pack(fill="x", padx=14, pady=(14, 8))
        self.side_title_lbl = tk.Label(side_hdr, text="音效预设", bg=BG_PANEL, fg=TEXT_PRIMARY, font=(FONT_UI, 9, "bold"))
        self.side_title_lbl.pack(side="left")
        tk.Button(
            side_hdr,
            text="+ 保存当前",
            command=self._on_save_preset,
            bg=BG_CARD,
            fg=ACCENT_GOLD,
            activebackground=BG_CARD_HOVER,
            activeforeground=ACCENT_GOLD_BRIGHT,
            font=(FONT_UI, 8, "bold"),
            bd=0,
            padx=9,
            pady=4,
            cursor="hand2",
        ).pack(side="right")

        self.preset_canvas = tk.Canvas(sidebar, bg=BG_PANEL, highlightthickness=0, bd=0)
        self.preset_list_frame = tk.Frame(self.preset_canvas, bg=BG_PANEL)
        self.preset_list_frame.bind(
            "<Configure>",
            lambda _e: self.preset_canvas.configure(scrollregion=self.preset_canvas.bbox("all")),
        )
        self._preset_win_id = self.preset_canvas.create_window((0, 0), window=self.preset_list_frame, anchor="nw")
        self.preset_canvas.bind("<Configure>", lambda e: self.preset_canvas.itemconfig(self._preset_win_id, width=e.width))
        self.preset_canvas.pack(side="left", fill="both", expand=True, padx=10, pady=(0, 10))

        studio = tk.Frame(body, bg=BG_ROOT)
        studio.pack(side="left", fill="both", expand=True)

        curve_card = tk.Frame(studio, bg=BG_PANEL, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        curve_card.pack(fill="x", pady=(0, 12))
        curve_hdr = tk.Frame(curve_card, bg=BG_PANEL)
        curve_hdr.pack(fill="x", padx=16, pady=(10, 6))
        self.active_title_lbl = tk.Label(curve_hdr, text="", bg=BG_PANEL, fg=ACCENT_GOLD_BRIGHT, font=(FONT_UI, 10, "bold"))
        self.active_title_lbl.pack(side="left")
        self.preamp_badge = tk.Label(curve_hdr, text="输出增益: 0.0 dB", bg="#1E2433", fg=TEXT_SECONDARY, font=(FONT_MONO, 8), padx=8, pady=2)
        self.preamp_badge.pack(side="right")
        self.curve_canvas = FrequencyCurveCanvas(curve_card, height=185)
        self.curve_canvas.pack(fill="x", padx=14, pady=(0, 10))
        self.active_desc_lbl = tk.Label(curve_card, text="", bg=BG_PANEL, fg=TEXT_SECONDARY, font=(FONT_UI, 8), anchor="w", justify="left", wraplength=700)
        self.active_desc_lbl.pack(fill="x", padx=16, pady=(0, 10))

        console_card = tk.Frame(studio, bg=BG_PANEL, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        console_card.pack(fill="both", expand=True)
        macro_bar = tk.Frame(console_card, bg=BG_PANEL)
        macro_bar.pack(fill="x", padx=16, pady=(12, 6))

        tk.Label(macro_bar, text="低音下潜:", bg=BG_PANEL, fg=TEXT_SECONDARY, font=(FONT_UI, 8)).pack(side="left")
        self._make_chip_btn(macro_bar, "－", lambda: self._nudge_bass(-1.0)).pack(side="left", padx=(4, 2))
        self._make_chip_btn(macro_bar, "＋", lambda: self._nudge_bass(1.0)).pack(side="left", padx=(0, 12))

        tk.Label(macro_bar, text="人声贴耳:", bg=BG_PANEL, fg=TEXT_SECONDARY, font=(FONT_UI, 8)).pack(side="left")
        self._make_chip_btn(macro_bar, "－", lambda: self._nudge_vocal(-0.5)).pack(side="left", padx=(4, 2))
        self._make_chip_btn(macro_bar, "＋", lambda: self._nudge_vocal(0.5)).pack(side="left", padx=(0, 12))

        tk.Label(macro_bar, text="音量补偿:", bg=BG_PANEL, fg=TEXT_SECONDARY, font=(FONT_UI, 8)).pack(side="left")
        self._make_chip_btn(macro_bar, "－", lambda: self._nudge_preamp(-1.0)).pack(side="left", padx=(4, 2))
        self._make_chip_btn(macro_bar, "＋", lambda: self._nudge_preamp(1.0)).pack(side="left", padx=(0, 12))

        self.auto_preamp_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            macro_bar,
            text="智能响度防爆音",
            variable=self.auto_preamp_var,
            command=self._on_toggle_auto_preamp,
            bg=BG_PANEL,
            fg=TEXT_SECONDARY,
            selectcolor=BG_CARD,
            activebackground=BG_PANEL,
            activeforeground=TEXT_PRIMARY,
            font=(FONT_UI, 8),
            cursor="hand2",
        ).pack(side="left")

        tk.Button(
            macro_bar,
            text="重置预设",
            command=self._on_reset_current,
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            activebackground=BG_CARD_HOVER,
            activeforeground=TEXT_PRIMARY,
            font=(FONT_UI, 8),
            bd=0,
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side="right")

        fader_row = tk.Frame(console_card, bg=BG_PANEL)
        fader_row.pack(fill="both", expand=True, padx=12, pady=(4, 6))
        for idx, lbl in enumerate(BAND_LABELS):
            fader_row.columnconfigure(idx, weight=1)
            fader = StudioFader(
                fader_row,
                label=lbl,
                initial_value=0.0,
                on_change=lambda val, final, i=idx: self._on_fader_change(i, val, final),
                width=58,
                height=215,
            )
            fader.grid(row=0, column=idx, sticky="n", pady=2)
            self._faders.append(fader)

        opt_row = tk.Frame(console_card, bg=BG_PANEL)
        opt_row.pack(fill="x", padx=16, pady=(0, 8))
        tk.Label(
            opt_row,
            text="拖动滑块实时生效 · 滚轮微调 ±0.5 dB · 双击归零",
            bg=BG_PANEL,
            fg=TEXT_MUTED,
            font=(FONT_UI, 8),
        ).pack(side="left")

        self.include_usb_var = tk.BooleanVar(value=self.store.include_usb)
        tk.Checkbutton(
            opt_row,
            text="含 USB 耳机",
            variable=self.include_usb_var,
            command=self._on_toggle_include_usb,
            bg=BG_PANEL,
            fg=TEXT_SECONDARY,
            selectcolor=BG_CARD,
            activebackground=BG_PANEL,
            activeforeground=TEXT_PRIMARY,
            font=(FONT_UI, 8),
            cursor="hand2",
        ).pack(side="right", padx=(10, 0))

        self.auto_switch_var = tk.BooleanVar(value=self.store.auto_switch_device)
        tk.Checkbutton(
            opt_row,
            text="自动跟随当前连接耳机",
            variable=self.auto_switch_var,
            command=self._on_toggle_auto_switch,
            bg=BG_PANEL,
            fg=TEXT_SECONDARY,
            selectcolor=BG_CARD,
            activebackground=BG_PANEL,
            activeforeground=TEXT_PRIMARY,
            font=(FONT_UI, 8),
            cursor="hand2",
        ).pack(side="right")

        # ── Bottom Footer Bar ──────────────────────────────────────────
        tk.Frame(self.root, bg=BORDER_SUBTLE, height=1).pack(fill="x", side="bottom")
        footer = tk.Frame(self.root, bg=BG_PANEL, height=34)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)

        self.footer_msg = tk.Label(footer, text="就绪", bg=BG_PANEL, fg=TEXT_MUTED, font=(FONT_UI, 8))
        self.footer_msg.pack(side="left", padx=18)

        tk.Button(footer, text="查看 EQ 配置", command=self._on_open_eq_file, bg=BG_PANEL, fg=TEXT_SECONDARY, activebackground=BG_CARD, activeforeground=TEXT_PRIMARY, font=(FONT_UI, 8), bd=0, padx=8, cursor="hand2").pack(side="right", padx=(0, 14))
        tk.Button(footer, text="音效验真 (-22dB)", command=self._on_verify_pulse, bg=BG_PANEL, fg=ACCENT_GREEN, activebackground=BG_CARD, activeforeground=ACCENT_GREEN, font=(FONT_UI, 8, "bold"), bd=0, padx=8, cursor="hand2").pack(side="right", padx=(0, 6))
        tk.Button(footer, text="重启音频服务", command=self._on_restart_audio, bg=BG_PANEL, fg=ACCENT_BLUE, activebackground=BG_CARD, activeforeground=ACCENT_BLUE, font=(FONT_UI, 8), bd=0, padx=8, cursor="hand2").pack(side="right", padx=(0, 6))
        tk.Button(footer, text="打开耳机绑定器", command=self._on_open_device_selector, bg=BG_PANEL, fg=ACCENT_GOLD, activebackground=BG_CARD, activeforeground=ACCENT_GOLD_BRIGHT, font=(FONT_UI, 8), bd=0, padx=8, cursor="hand2").pack(side="right", padx=(0, 6))

    def _make_chip_btn(self, parent: tk.Widget, text: str, cmd: Callable[[], None]) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=cmd,
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            activebackground=BG_CARD_HOVER,
            activeforeground=ACCENT_GOLD_BRIGHT,
            font=(FONT_UI, 8, "bold"),
            bd=0,
            width=3,
            pady=2,
            cursor="hand2",
        )

    def _rebuild_device_tabs(self) -> None:
        sig = [(d.guid, d.display_name) for d in self.devices]
        if sig == self._device_tab_sig and self._device_tabs:
            self._update_tab_styles()
            return
        self._device_tab_sig = sig

        for child in self.tab_strip.winfo_children():
            child.destroy()
        self._device_tabs.clear()

        if not self.devices:
            tk.Label(
                self.tab_strip,
                text="未检测到蓝牙耳机",
                bg="#0F1219",
                fg=TEXT_MUTED,
                font=(FONT_UI, 8),
                padx=10,
                pady=6,
            ).pack(side="left")
            return

        for d in self.devices[:4]:  # Show up to 4 tabs neatly in header
            btn = tk.Button(
                self.tab_strip,
                text=f"○ {shorten_label(d.display_name, 20)}",
                command=lambda g=d.guid: self._switch_device(g),
                bg="#0F1219",
                fg=TEXT_SECONDARY,
                activebackground=BG_CARD_HOVER,
                activeforeground=TEXT_PRIMARY,
                font=(FONT_UI, 8, "bold"),
                bd=0,
                padx=10,
                pady=6,
                cursor="hand2",
            )
            btn.pack(side="left", padx=2)
            self._device_tabs[d.guid] = btn
        self._update_tab_styles()

    def _update_tab_styles(self) -> None:
        for d in self.devices:
            btn = self._device_tabs.get(d.guid)
            if not btn:
                continue
            is_sel = d.guid == self.selected_guid
            prefix = "●" if d.connected else "○"
            btn.configure(
                text=f"{prefix} {shorten_label(d.display_name, 20)}",
                bg=BG_CARD_ACTIVE if is_sel else "#0F1219",
                fg=ACCENT_GOLD_BRIGHT if is_sel else (ACCENT_GREEN if d.connected else TEXT_SECONDARY),
            )

    def _switch_device(self, guid: str, auto: bool = False) -> None:
        if not guid or guid == self.selected_guid:
            return
        dev = next((d for d in self.devices if d.guid == guid), None)
        if not dev:
            return
        self.selected_guid = guid
        self.store.selected_device_id = guid
        self.store.ensure_device(dev.guid, dev.display_name)
        self.store.save()
        self._render_preset_list()
        self._sync_ui_from_state()
        self._apply_eq_now(save_state=False)
        if auto:
            self.footer_msg.configure(text=f"⚡ 已自动切换至当前连接耳机：{dev.display_name}", fg=ACCENT_GREEN)
        self._poll_device_status(schedule_next=False)

    def _on_toggle_auto_switch(self) -> None:
        enabled = bool(self.auto_switch_var.get())
        self.store.auto_switch_device = enabled
        self.store.save()
        if enabled:
            self._refresh_discovered_devices(initial=False)
            live = detect_active_device_guid(self.devices)
            self._last_live_guid = live
            if live and live != self.selected_guid:
                self._switch_device(live, auto=True)
                return
            self.footer_msg.configure(text="已开启：连接或切换耳机时自动跟随切换", fg=ACCENT_GREEN)
        else:
            self.footer_msg.configure(text="已关闭界面自动跟随（底层仍按设备 ID 自动分流音效）", fg=TEXT_MUTED)

    def _on_toggle_include_usb(self) -> None:
        self.store.include_usb = bool(self.include_usb_var.get())
        self.store.save()
        self._refresh_discovered_devices(initial=False)
        self._rebuild_device_tabs()
        self._render_preset_list()
        self._sync_ui_from_state()
        self._poll_device_status(schedule_next=False)

    def _render_preset_list(self) -> None:
        for child in self.preset_list_frame.winfo_children():
            child.destroy()
        self._preset_cards.clear()

        dev = self._get_selected_device_obj()
        self.side_title_lbl.configure(text=f"{shorten_label(dev.display_name, 14) if dev else '通用'} 预设")
        presets = self.store.all_presets(self.selected_guid) if self.selected_guid else list(BUILTIN_PRESETS)
        user_header_shown = False

        for preset in presets:
            if not preset.builtin and not user_header_shown:
                user_header_shown = True
                tk.Label(
                    self.preset_list_frame,
                    text="我的自定义预设",
                    bg=BG_PANEL,
                    fg=TEXT_MUTED,
                    font=(FONT_UI, 8, "bold"),
                    anchor="w",
                ).pack(fill="x", padx=4, pady=(10, 4))

            outer = tk.Frame(self.preset_list_frame, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, cursor="hand2")
            outer.pack(fill="x", pady=4, padx=2)
            bar = tk.Frame(outer, bg=BG_CARD, width=4)
            bar.pack(side="left", fill="y")
            inner = tk.Frame(outer, bg=BG_CARD)
            inner.pack(side="left", fill="both", expand=True, padx=10, pady=8)
            top_row = tk.Frame(inner, bg=BG_CARD)
            top_row.pack(fill="x")
            name_lbl = tk.Label(top_row, text=preset.name, bg=BG_CARD, fg=TEXT_PRIMARY, font=(FONT_UI, 9, "bold"), anchor="w")
            name_lbl.pack(side="left", fill="x", expand=True)

            if not preset.builtin:
                tk.Button(
                    top_row,
                    text="×",
                    command=lambda pid=preset.id: self._on_delete_preset(pid),
                    bg=BG_CARD,
                    fg=TEXT_MUTED,
                    activebackground=BG_CARD_HOVER,
                    activeforeground=ACCENT_RED,
                    font=(FONT_UI, 9, "bold"),
                    bd=0,
                    padx=4,
                    cursor="hand2",
                ).pack(side="right")

            desc_lbl = tk.Label(inner, text=preset.short_desc, bg=BG_CARD, fg=TEXT_MUTED, font=(FONT_UI, 8), anchor="w")
            desc_lbl.pack(fill="x", pady=(2, 0))
            for w in (outer, bar, inner, top_row, name_lbl, desc_lbl):
                w.bind("<Button-1>", lambda _e, pid=preset.id: self._select_preset(pid))
            self._preset_cards[preset.id] = (outer, bar, name_lbl, desc_lbl)

        self._highlight_active_card()

    def _highlight_active_card(self) -> None:
        st = self.cur
        active_pid = st.active_preset_id if st else ""
        for pid, (outer, bar, name_lbl, desc_lbl) in self._preset_cards.items():
            is_active = pid == active_pid
            bg = BG_CARD_ACTIVE if is_active else BG_CARD
            border = BORDER_GOLD if is_active else BORDER_SUBTLE
            outer.configure(bg=bg, highlightbackground=border)
            bar.configure(bg=ACCENT_GOLD if is_active else BG_CARD)
            for child in outer.winfo_children():
                if child is not bar:
                    child.configure(bg=bg)
                    for sub in child.winfo_children():
                        sub.configure(bg=bg)
                        for sub2 in sub.winfo_children():
                            if isinstance(sub2, (tk.Label, tk.Button)):
                                sub2.configure(bg=bg)
            name_lbl.configure(fg=ACCENT_GOLD_BRIGHT if is_active else TEXT_PRIMARY, bg=bg)
            desc_lbl.configure(fg=TEXT_SECONDARY if is_active else TEXT_MUTED, bg=bg)

    def _select_preset(self, preset_id: str) -> None:
        if not self.cur:
            return
        preset = self.store.get_by_id(preset_id, self.selected_guid)
        if not preset:
            return
        self.cur.active_preset_id = preset.id
        self.cur.active_gains = list(preset.gains)
        if not preset.id.endswith("bypass"):
            self.cur.eq_enabled = True
        self._sync_ui_from_state()
        self._apply_eq_now(save_state=True)

    def _sync_ui_from_state(self) -> None:
        st = self.cur
        if not st:
            for fader in self._faders:
                fader.set_value(0.0)
            self.active_title_lbl.configure(text="未检测到已配对的蓝牙耳机")
            self.active_desc_lbl.configure(text="请先在 Windows 蓝牙设置中配对并连接你的耳机（如索尼、AirPods、Bose 等），程序会自动以你的蓝牙设备名称识别并创建专属调音。")
            self.curve_canvas.update_curve([0.0] * len(BANDS), False)
            self.preamp_badge.configure(text="待机中")
            self._update_tab_styles()
            self._highlight_active_card()
            return

        for fader, g in zip(self._faders, st.active_gains):
            fader.set_value(g)
        self.auto_preamp_var.set(st.auto_preamp)

        preset = self.store.get_by_id(st.active_preset_id, self.selected_guid)
        if preset:
            modified = any(abs(a - b) >= 0.05 for a, b in zip(st.active_gains, preset.gains))
            title = f"{st.display_name} · {preset.name}" + ("（已微调）" if modified else "")
            desc = preset.detail_desc
        else:
            title = f"{st.display_name} · 自定义调音"
            desc = "当前为手动调整的 10 段均衡参数，可点击左侧「+ 保存当前」收藏为预设。"

        self.active_title_lbl.configure(text=title)
        self.active_desc_lbl.configure(text=desc)
        self.curve_canvas.update_curve(st.active_gains, st.eq_enabled)

        if st.eq_enabled:
            self.master_btn.configure(text="● EQ 已开启", bg=ACCENT_GOLD, fg="#111318", activebackground=ACCENT_GOLD_BRIGHT)
        else:
            self.master_btn.configure(text="○ 原声直通中", bg="#282E3D", fg=TEXT_SECONDARY, activebackground="#353D52")
        self._update_spatial_btn()
        self._update_tab_styles()
        self._highlight_active_card()

    def _update_spatial_btn(self) -> None:
        st = self.cur
        if not st:
            return
        label = next((lbl for mid, lbl, _ in SPATIAL_MODES if mid == st.spatial_mode), "自然立体")
        active = st.eq_enabled and any(abs(g) >= 0.05 for g in st.active_gains) and st.spatial_mode != "off"
        if active:
            self.spatial_btn.configure(text=f"✦ 3D声场: {label}", bg="#1D2E42", fg="#7CE0FF", activebackground="#28405C")
        else:
            self.spatial_btn.configure(text=f"✧ 3D声场: {label}", bg="#232836", fg=TEXT_MUTED, activebackground="#2F3647")

    def _cycle_spatial_mode(self) -> None:
        if not self.cur:
            return
        ids = [m[0] for m in SPATIAL_MODES]
        ci = ids.index(self.cur.spatial_mode) if self.cur.spatial_mode in ids else 0
        self.cur.spatial_mode = ids[(ci + 1) % len(ids)]
        if self.cur.spatial_mode != "off":
            self.cur.eq_enabled = True
        self._sync_ui_from_state()
        self._apply_eq_now(save_state=True)

    def _on_fader_change(self, index: int, val: float, final: bool) -> None:
        if not self.cur:
            return
        self.cur.active_gains[index] = round(val, 1)
        if not self.cur.eq_enabled and abs(val) >= 0.1:
            self.cur.eq_enabled = True
        self.curve_canvas.update_curve(self.cur.active_gains, self.cur.eq_enabled)
        preset = self.store.get_by_id(self.cur.active_preset_id, self.selected_guid)
        if preset:
            mod = any(abs(a - b) >= 0.05 for a, b in zip(self.cur.active_gains, preset.gains))
            self.active_title_lbl.configure(text=f"{self.cur.display_name} · {preset.name}" + ("（已微调）" if mod else ""))
        if self._debounce_job is not None:
            self.root.after_cancel(self._debounce_job)
            self._debounce_job = None
        if final:
            self._apply_eq_now(save_state=True)
        else:
            self._debounce_job = self.root.after(35, lambda: self._apply_eq_now(save_state=False))

    def _nudge_bass(self, delta: float) -> None:
        if not self.cur:
            return
        self.cur.active_gains[0] = round(clamp(self.cur.active_gains[0] + delta, MIN_DB, MAX_DB), 1)
        self.cur.active_gains[1] = round(clamp(self.cur.active_gains[1] + delta * 0.7, MIN_DB, MAX_DB), 1)
        self.cur.eq_enabled = True
        self._sync_ui_from_state()
        self._apply_eq_now(save_state=True)

    def _nudge_vocal(self, delta: float) -> None:
        if not self.cur:
            return
        self.cur.active_gains[6] = round(clamp(self.cur.active_gains[6] + delta, MIN_DB, MAX_DB), 1)
        self.cur.active_gains[7] = round(clamp(self.cur.active_gains[7] + delta, MIN_DB, MAX_DB), 1)
        self.cur.eq_enabled = True
        self._sync_ui_from_state()
        self._apply_eq_now(save_state=True)

    def _nudge_preamp(self, delta: float) -> None:
        if not self.cur:
            return
        self.cur.manual_preamp = round(clamp(self.cur.manual_preamp + delta, -6.0, 6.0), 1)
        self.cur.eq_enabled = True
        self._sync_ui_from_state()
        self._apply_eq_now(save_state=True)

    def _toggle_master_eq(self) -> None:
        if not self.cur:
            return
        self.cur.eq_enabled = not self.cur.eq_enabled
        self._sync_ui_from_state()
        self._apply_eq_now(save_state=True)

    def _on_toggle_auto_preamp(self) -> None:
        if not self.cur:
            return
        self.cur.auto_preamp = bool(self.auto_preamp_var.get())
        self._apply_eq_now(save_state=True)

    def _on_reset_current(self) -> None:
        if not self.cur:
            return
        preset = self.store.get_by_id(self.cur.active_preset_id, self.selected_guid)
        self.cur.active_gains = list(preset.gains) if preset else [0.0] * len(BANDS)
        self.cur.manual_preamp = 0.0
        self._sync_ui_from_state()
        self._apply_eq_now(save_state=True)

    def _on_save_preset(self) -> None:
        if not self.cur:
            return
        name = simpledialog.askstring("保存为新预设", f"给「{self.cur.display_name}」的调音起个名字：", parent=self.root)
        if not name or not name.strip():
            return
        self.store.add_user_preset(name.strip(), self.cur.active_gains, self.selected_guid)
        self._render_preset_list()
        self._sync_ui_from_state()
        self._apply_eq_now(save_state=True)

    def _on_delete_preset(self, preset_id: str) -> None:
        if not self.cur:
            return
        preset = self.store.get_by_id(preset_id, self.selected_guid)
        if not preset or preset.builtin:
            return
        if messagebox.askyesno("删除预设", f"确定删除自定义预设「{preset.name}」吗？", parent=self.root):
            self.store.delete_user_preset(preset_id, self.selected_guid)
            self._render_preset_list()
            self._sync_ui_from_state()
            self._apply_eq_now(save_state=True)

    def _apply_eq_now(self, save_state: bool = True) -> None:
        if not self.store.devices:
            return
        ok, preamps, err = write_all_devices_eq(self.active_eq_path, self.store)
        st = self.cur
        if st:
            applied = preamps.get(st.device_id, 0.0)
            if st.eq_enabled and any(abs(g) >= 0.05 for g in st.active_gains):
                pt = f"输出增益: {applied:+.1f} dB"
                if abs(st.manual_preamp) >= 0.05:
                    pt += f" (补偿 {st.manual_preamp:+.1f})"
            else:
                pt = "直通模式 · 0.0 dB"
            self.preamp_badge.configure(text=pt)

            if ok:
                preset = self.store.get_by_id(st.active_preset_id, st.device_id)
                pname = preset.name if preset else "自定义调音"
                slabel = next((lbl for mid, lbl, _ in SPATIAL_MODES if mid == st.spatial_mode), "自然立体")
                if st.eq_enabled and any(abs(g) >= 0.05 for g in st.active_gains):
                    extra = f" · 3D声场[{slabel}]" if st.spatial_mode != "off" else ""
                    self.footer_msg.configure(text=f"已实时写入「{st.display_name} · {pname}{extra}」", fg=TEXT_MUTED)
                else:
                    self.footer_msg.configure(text=f"{st.display_name} 当前为原声直通模式（Bypass）", fg=TEXT_MUTED)
            elif err:
                self.footer_msg.configure(text=f"提示：{err}", fg=ACCENT_AMBER)

        if save_state:
            self.store.selected_device_id = self.selected_guid
            self.store.save()

    def _poll_device_status(self, schedule_next: bool = True) -> None:
        try:
            self._refresh_discovered_devices(initial=False)
            self._rebuild_device_tabs()
            live = detect_active_device_guid(self.devices)

            if self.store.auto_switch_device:
                if live is not None and live != self._last_live_guid:
                    self._last_live_guid = live
                    if live != self.selected_guid:
                        self._switch_device(live, auto=True)
                        return
                elif live is None:
                    self._last_live_guid = None

            eapo_ok = is_eapo_installed()
            linked = is_config_linked(self.active_eq_path)
            dev = self._get_selected_device_obj()

            if not eapo_ok:
                self.status_dot.configure(fg=ACCENT_RED)
                self.status_label.configure(text="未安装 Equalizer APO", fg=ACCENT_RED)
                self.bind_btn.pack_forget()
            elif not dev:
                self.status_dot.configure(fg=TEXT_MUTED)
                self.status_label.configure(text="未检测到蓝牙耳机", fg=TEXT_SECONDARY)
                self.bind_btn.pack_forget()
            elif dev.connected and dev.bound_to_eapo and linked:
                self.status_dot.configure(fg=ACCENT_GREEN)
                self.status_label.configure(text="已连接 · 全局音效生效中", fg=ACCENT_GREEN)
                self.bind_btn.pack_forget()
            elif dev.connected and not dev.bound_to_eapo:
                self.status_dot.configure(fg=ACCENT_AMBER)
                self.status_label.configure(text="已连接 · 需绑定音频引擎", fg=ACCENT_AMBER)
                if not self.bind_btn.winfo_ismapped():
                    self.bind_btn.pack(side="left", padx=(0, 8), before=self.spatial_btn)
            elif not dev.connected and dev.bound_to_eapo and linked:
                self.status_dot.configure(fg=ACCENT_BLUE)
                self.status_label.configure(text="未连接 · 已绑定，连接即生效", fg=ACCENT_BLUE)
                self.bind_btn.pack_forget()
            else:
                self.status_dot.configure(fg=ACCENT_AMBER)
                self.status_label.configure(text="已配对未连接 · 待绑定", fg=ACCENT_AMBER)
                if not self.bind_btn.winfo_ismapped():
                    self.bind_btn.pack(side="left", padx=(0, 8), before=self.spatial_btn)
        except Exception:
            pass
        finally:
            if schedule_next:
                self.root.after(1200, self._poll_device_status)

    def _on_open_device_selector(self) -> None:
        ok, msg = launch_device_selector()
        self.footer_msg.configure(text=msg, fg=ACCENT_GOLD if ok else ACCENT_RED)

    def _on_restart_audio(self) -> None:
        ok, msg = restart_audio_service()
        self.footer_msg.configure(text=msg, fg=ACCENT_BLUE if ok else ACCENT_RED)

    def _on_verify_pulse(self) -> None:
        dev = self._get_selected_device_obj()
        if not dev or not dev.connected:
            messagebox.showinfo("请先连接耳机", "当前未检测到所选耳机处于在线播放状态，请先连接耳机后再点击验真。", parent=self.root)
            return
        if not dev.bound_to_eapo:
            if messagebox.askyesno("尚未绑定耳机", f"检测到 Windows 尚未将 Equalizer APO 挂载到「{dev.display_name}」。\n是否立即打开耳机绑定器？", parent=self.root):
                self._on_open_device_selector()
            return
        ok, err = write_verify_pulse(self.active_eq_path, dev.guid, -22.0)
        if not ok:
            self.footer_msg.configure(text=f"验真写入失败: {err}", fg=ACCENT_RED)
            return
        self.footer_msg.configure(text=f"🔊 正在验真 [{dev.display_name}]：音量应瞬间大幅变小（-22 dB）并在 1.8 秒后恢复...", fg=ACCENT_GREEN)
        self.root.after(1800, lambda: self._apply_eq_now(save_state=False))

    def _on_open_eq_file(self) -> None:
        target = self.active_eq_path if self.active_eq_path.exists() else EAPO_CONFIG
        try:
            os.startfile(str(target))
        except Exception as exc:
            messagebox.showerror("无法打开", str(exc), parent=self.root)


def main() -> None:
    root = tk.Tk()
    EarphoneEQApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
