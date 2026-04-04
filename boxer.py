"""
boxer.py  (v3) — generalised for any RC controller

Key changes vs v2:
- CONTROLLER_PROFILES: built-in channel name/type presets for known controllers
  (Boxer, Taranis, Jumper T-Pro, FrSky X-Lite, generic OpenTX/EdgeTX).
  Matched by VID/PID first, then name hints.
- make_default_channels() uses the profile library; falls back to clean
  generic names ("Axis 0", "Button 0") for any unknown device.
- AxisBehaviourSampler: watches an axis for ~1.5s and guesses its type
  (Stick Axis / Throttle / Switch / Pot) from how it moves.
- DeviceInfo now carries vid/pid and matched_profile fields.
- WiggleDetector and LatencyMonitor unchanged.
"""

from __future__ import annotations

import ctypes
import platform
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import pygame


# ── Windows high-res timer ────────────────────────────────────────

def _enable_high_res_timer() -> bool:
    if platform.system() != "Windows":
        return False
    try:
        return ctypes.WinDLL("winmm").timeBeginPeriod(1) == 0
    except Exception:
        return False

def _disable_high_res_timer() -> None:
    if platform.system() != "Windows":
        return
    try:
        ctypes.WinDLL("winmm").timeEndPeriod(1)
    except Exception:
        pass


# ── Channel types ─────────────────────────────────────────────────

CHANNEL_TYPES = [
    "Unset",
    "Stick Axis",
    "Throttle",
    "2-Pos Switch",
    "3-Pos Switch",
    "Pot / Dial",
    "Button",
    "Aux",
]

SWITCH_POSITIONS = {
    "2-Pos Switch": ["Up", "Down"],
    "3-Pos Switch": ["Up", "Mid", "Down"],
}

# Deadzone defaults per type
TYPE_DEADZONE = {
    "Stick Axis":    0.05,
    "Throttle":      0.02,
    "2-Pos Switch":  0.35,
    "3-Pos Switch":  0.25,
    "Pot / Dial":    0.02,
    "Button":        0.50,
    "Aux":           0.05,
    "Unset":         0.05,
}


# ── Controller profile library ────────────────────────────────────
#
# Each profile defines axis names and types in SDL2 axis order.
# "axes" list covers ax[0], ax[1], ax[2] … in order.
# "buttons" list covers btn[0], btn[1] … in order.
# Any axis/button beyond the list length gets generic names.
#
# VID/PID pairs: find yours with USBDeview (Windows) or lsusb (Linux).
# Name hints: any substring of the SDL2 device name (case-insensitive).

@dataclass
class ControllerProfile:
    display_name: str
    axes:    list[tuple[str, str]]    # (name, channel_type)
    buttons: list[tuple[str, str]]    # (name, channel_type)
    # Switch polarity: True = SDL2 positive means "Down" (Boxer convention)
    #                  False = SDL2 positive means "Up"
    switches_inverted: bool = True


# ── Known profiles ────────────────────────────────────────────────

_BOXER_AXES = [
    ("Roll",      "Stick Axis"),
    ("Pitch",     "Stick Axis"),
    ("Throttle",  "Throttle"),
    ("Yaw",       "Stick Axis"),
    ("SA",        "2-Pos Switch"),
    ("SB",        "3-Pos Switch"),
    ("SC",        "3-Pos Switch"),
    ("SD",        "2-Pos Switch"),
    ("SE",        "2-Pos Switch"),
    ("SF",        "2-Pos Switch"),
    ("S1",        "Pot / Dial"),
    ("S2",        "Pot / Dial"),
]
_BOXER_BUTTONS = [
    ("SE",        "Button"),
    ("SF",        "Button"),
    ("S1",        "Button"),
    ("S2",        "Button"),
]

_TARANIS_AXES = [
    ("Roll",      "Stick Axis"),
    ("Pitch",     "Stick Axis"),
    ("Throttle",  "Throttle"),
    ("Yaw",       "Stick Axis"),
    ("SA",        "2-Pos Switch"),
    ("SB",        "3-Pos Switch"),
    ("SC",        "2-Pos Switch"),
    ("SD",        "3-Pos Switch"),
    ("SE",        "2-Pos Switch"),
    ("SF",        "2-Pos Switch"),
    ("S1",        "Pot / Dial"),
    ("S2",        "Pot / Dial"),
    ("LS",        "2-Pos Switch"),
    ("RS",        "2-Pos Switch"),
]
_TARANIS_BUTTONS = [("BTN1", "Button"), ("BTN2", "Button")]

_JUMPER_TPRO_AXES = [
    ("Roll",      "Stick Axis"),
    ("Pitch",     "Stick Axis"),
    ("Throttle",  "Throttle"),
    ("Yaw",       "Stick Axis"),
    ("SA",        "2-Pos Switch"),
    ("SB",        "3-Pos Switch"),
    ("SC",        "2-Pos Switch"),
    ("SD",        "2-Pos Switch"),
]
_JUMPER_TPRO_BUTTONS = [
    ("BTN1", "Button"), ("BTN2", "Button"),
    ("BTN3", "Button"), ("BTN4", "Button"),
]

_XLITE_AXES = [
    ("Roll",      "Stick Axis"),
    ("Pitch",     "Stick Axis"),
    ("Throttle",  "Throttle"),
    ("Yaw",       "Stick Axis"),
    ("S1",        "Pot / Dial"),
    ("S2",        "Pot / Dial"),
    ("SA",        "2-Pos Switch"),
    ("SB",        "2-Pos Switch"),
]
_XLITE_BUTTONS = [("BTN1","Button"), ("BTN2","Button")]


CONTROLLER_PROFILES: dict[str, ControllerProfile] = {

    # ── Radiomaster Boxer ──────────────────────────────────────────
    "boxer": ControllerProfile(
        display_name="Radiomaster Boxer",
        axes=_BOXER_AXES,
        buttons=_BOXER_BUTTONS,
        switches_inverted=True,
    ),

    # ── FrSky Taranis / QX7 / X9D ─────────────────────────────────
    "taranis": ControllerProfile(
        display_name="FrSky Taranis",
        axes=_TARANIS_AXES,
        buttons=_TARANIS_BUTTONS,
        switches_inverted=True,
    ),

    # ── Jumper T-Pro ───────────────────────────────────────────────
    "jumper_tpro": ControllerProfile(
        display_name="Jumper T-Pro",
        axes=_JUMPER_TPRO_AXES,
        buttons=_JUMPER_TPRO_BUTTONS,
        switches_inverted=True,
    ),

    # ── FrSky X-Lite ───────────────────────────────────────────────
    "xlite": ControllerProfile(
        display_name="FrSky X-Lite",
        axes=_XLITE_AXES,
        buttons=_XLITE_BUTTONS,
        switches_inverted=True,
    ),

    # ── Generic OpenTX / EdgeTX ────────────────────────────────────
    # Covers any OpenTX/EdgeTX device not matched above.
    # Standard AETR + switches order.
    "opentx_generic": ControllerProfile(
        display_name="Generic OpenTX / EdgeTX",
        axes=[
            ("Aileron",  "Stick Axis"),
            ("Elevator", "Stick Axis"),
            ("Throttle", "Throttle"),
            ("Rudder",   "Stick Axis"),
            ("CH5",      "3-Pos Switch"),
            ("CH6",      "3-Pos Switch"),
            ("CH7",      "2-Pos Switch"),
            ("CH8",      "2-Pos Switch"),
        ],
        buttons=[("BTN1","Button"), ("BTN2","Button")],
        switches_inverted=True,
    ),
}

# VID/PID → profile key
_VID_PID_MAP: dict[tuple[int,int], str] = {
    (0x0483, 0x5740): "boxer",       # Radiomaster Boxer (STM32)
    (0x04b4, 0x0001): "boxer",       # Boxer alt VID
    (0x0483, 0x5710): "taranis",     # Taranis X9D+
    (0x0483, 0x5711): "taranis",     # Taranis QX7
    (0x0483, 0x5743): "taranis",     # Taranis X-Lite
    (0x0483, 0x5741): "jumper_tpro", # Jumper T-Pro
    (0x0483, 0x5744): "xlite",       # FrSky X-Lite
}

# Name substrings → profile key (checked if VID/PID not matched)
_NAME_HINTS: list[tuple[str, str]] = [
    ("boxer",       "boxer"),
    ("radiomaster", "boxer"),
    ("taranis",     "taranis"),
    ("qx7",         "taranis"),
    ("x9d",         "taranis"),
    ("x-lite",      "xlite"),
    ("xlite",       "xlite"),
    ("t-pro",       "jumper_tpro"),
    ("jumper",      "jumper_tpro"),
    ("opentx",      "opentx_generic"),
    ("edgetx",      "opentx_generic"),
    ("expresslrs",  "opentx_generic"),
    ("frsky",       "taranis"),
]


def _match_profile(name: str, vid: Optional[int],
                   pid: Optional[int]) -> Optional[str]:
    """Return a profile key for the device, or None for unknown."""
    if vid and pid:
        key = _VID_PID_MAP.get((vid, pid))
        if key:
            return key
    name_l = name.lower()
    for hint, key in _NAME_HINTS:
        if hint in name_l:
            return key
    return None


# ── Data structures ───────────────────────────────────────────────

@dataclass
class ChannelConfig:
    name: str
    source_type: str        # "axis" | "button"
    source_index: int
    channel_type: str = "Unset"
    invert: bool = False
    deadzone: float = 0.05

    def to_dict(self) -> dict:
        return {
            "name": self.name, "source_type": self.source_type,
            "source_index": self.source_index, "channel_type": self.channel_type,
            "invert": self.invert, "deadzone": self.deadzone,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "ChannelConfig":
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class DeviceInfo:
    index: int
    name: str
    num_axes: int
    num_buttons: int
    vid: Optional[int] = None
    pid: Optional[int] = None
    profile_key: Optional[str] = None      # matched profile, if any

    @property
    def is_known(self) -> bool:
        return self.profile_key is not None

    @property
    def display_name(self) -> str:
        if self.profile_key and self.profile_key in CONTROLLER_PROFILES:
            return CONTROLLER_PROFILES[self.profile_key].display_name
        return self.name

    @property
    def switches_inverted(self) -> bool:
        """True if SDL2 positive = switch Down (standard RC convention)."""
        if self.profile_key and self.profile_key in CONTROLLER_PROFILES:
            return CONTROLLER_PROFILES[self.profile_key].switches_inverted
        return True     # safe default for RC controllers


class Frame:
    """Mutable frame — updated in-place, no allocation per poll."""
    __slots__ = ("axes", "buttons", "timestamp_ns")

    def __init__(self, num_axes: int = 0, num_buttons: int = 0):
        self.axes:         list[float] = [0.0] * num_axes
        self.buttons:      list[bool]  = [False] * num_buttons
        self.timestamp_ns: int         = 0

    def update(self, js: pygame.joystick.Joystick) -> None:
        n_ax  = js.get_numaxes()
        n_btn = js.get_numbuttons()
        if len(self.axes)    != n_ax:  self.axes    = [0.0]   * n_ax
        if len(self.buttons) != n_btn: self.buttons = [False]  * n_btn
        for i in range(n_ax):
            self.axes[i] = max(-1.0, min(1.0, js.get_axis(i)))
        for i in range(n_btn):
            self.buttons[i] = bool(js.get_button(i))
        self.timestamp_ns = time.perf_counter_ns()


# ── Device scanning ───────────────────────────────────────────────

def scan_devices() -> list[DeviceInfo]:
    """
    Enumerate connected joystick devices.
    Deliberately avoids pygame.joystick.quit() — calling quit() invalidates
    any Joystick objects held by a running BoxerReader, causing the poll
    thread to crash. We just re-init (safe to call multiple times).
    """
    if not pygame.get_init():
        pygame.init()
    pygame.joystick.init()   # no-op if already initialised, safe to repeat
    devices = []
    for i in range(pygame.joystick.get_count()):
        try:
            js = pygame.joystick.Joystick(i)
            js.init()
            name = js.get_name()
            vid, pid = _extract_vid_pid(js)
            profile_key = _match_profile(name, vid, pid)
            devices.append(DeviceInfo(
                index=i, name=name,
                num_axes=js.get_numaxes(),
                num_buttons=js.get_numbuttons(),
                vid=vid, pid=pid,
                profile_key=profile_key,
            ))
        except Exception:
            pass   # skip any device that fails to initialise
    return devices


def _extract_vid_pid(js) -> tuple[Optional[int], Optional[int]]:
    try:
        guid = js.get_guid()
        if len(guid) == 32:
            return int(guid[10:12] + guid[8:10], 16), int(guid[14:16] + guid[12:14], 16)
    except Exception:
        pass
    return None, None


# ── Channel creation ──────────────────────────────────────────────

def make_default_channels(device: DeviceInfo) -> list[ChannelConfig]:
    """
    Build a channel list for any device.
    - Known devices get names/types from CONTROLLER_PROFILES.
    - Unknown devices get clean generic names and type Unset.
    """
    channels: list[ChannelConfig] = []
    profile = CONTROLLER_PROFILES.get(device.profile_key or "")

    for i in range(device.num_axes):
        if profile and i < len(profile.axes):
            name, ch_type = profile.axes[i]
        else:
            name    = f"Axis {i}"
            ch_type = "Unset"
        channels.append(ChannelConfig(
            name=name, source_type="axis", source_index=i,
            channel_type=ch_type,
            deadzone=TYPE_DEADZONE.get(ch_type, 0.05),
        ))

    for i in range(device.num_buttons):
        if profile and i < len(profile.buttons):
            name, ch_type = profile.buttons[i]
        else:
            name    = f"Button {i}"
            ch_type = "Button"
        channels.append(ChannelConfig(
            name=name, source_type="button", source_index=i,
            channel_type=ch_type,
            deadzone=TYPE_DEADZONE.get(ch_type, 0.5),
        ))

    return channels


def import_channel_names_from_file(path: str | Path,
                                   channels: list[ChannelConfig]) -> int:
    path = Path(path)
    names: list[str] = []
    try:
        if path.suffix.lower() in (".yml", ".yaml"):
            import yaml
            with open(path) as f:
                data = yaml.safe_load(f)
            raw = data.get("inputs") or data.get("channels") or []
            names = [str(i.get("name") or i.get("label") or "").strip()
                     for i in raw if isinstance(i, dict)]
        elif path.suffix.lower() == ".json":
            import json
            with open(path) as f:
                data = json.load(f)
            raw = data.get("inputs") or data.get("channels") or []
            names = [str(i.get("name") or "").strip()
                     for i in raw if isinstance(i, dict)]
    except Exception:
        return 0
    axis_chs = [ch for ch in channels if ch.source_type == "axis"]
    imported = 0
    for i, name in enumerate(names):
        if i >= len(axis_chs) or not name:
            break
        axis_chs[i].name = name
        imported += 1
    return imported


# ── Axis behaviour sampler ────────────────────────────────────────

class AxisBehaviourSampler:
    """
    Watches one axis for `duration` seconds while the user moves it,
    then guesses what type of control it is.

    Heuristics:
      - Stays near ±1.0 at rest, moves to opposite extreme → Switch
      - Stays near one extreme (0.7+) at rest → Throttle (self-centring off)
      - Moves freely through full range, returns to near-zero → Stick Axis
      - Moves slowly across a range without springing back → Pot / Dial

    Call start(callback), then let it run. Callback receives the guess string.
    """

    def __init__(self, frame: Frame, axis_index: int, duration: float = 1.5):
        self._frame   = frame
        self._axis    = axis_index
        self._dur     = duration
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def start(self, callback: Callable[[str], None]) -> None:
        self._running = True
        self._thread = threading.Thread(
            target=self._sample, args=(callback,),
            daemon=True, name="AxisSampler",
        )
        self._thread.start()

    def cancel(self) -> None:
        self._running = False

    def _sample(self, callback: Callable[[str], None]) -> None:
        samples: list[float] = []
        t_end = time.perf_counter() + self._dur

        while self._running and time.perf_counter() < t_end:
            idx = self._axis
            if idx < len(self._frame.axes):
                samples.append(self._frame.axes[idx])
            time.sleep(0.02)   # 50Hz sampling

        if not self._running or not samples:
            return

        mn   = min(samples)
        mx   = max(samples)
        rng  = mx - mn
        avg  = sum(samples) / len(samples)
        last = samples[-1]

        guess = self._classify(mn, mx, rng, avg, last)
        callback(guess)

    @staticmethod
    def _classify(mn: float, mx: float, rng: float,
                  avg: float, last: float) -> str:
        # Very small movement — probably not moved at all
        if rng < 0.1:
            # Sitting near an extreme → likely a switch or throttle
            if abs(last) > 0.6:
                return "2-Pos Switch"
            return "Unset"

        # Jumps between two clear extremes with little mid-range time
        if rng > 1.5 and mn < -0.5 and mx > 0.5:
            return "3-Pos Switch" if rng > 1.8 else "2-Pos Switch"

        # Sits near one end at rest, moves toward other end
        if abs(avg) > 0.4 and rng > 0.8:
            return "Throttle"

        # Returns to near-zero after movement — spring-centred stick
        if abs(last) < 0.15 and rng > 0.5:
            return "Stick Axis"

        # Slow sweep, doesn't spring back
        if rng > 0.3:
            return "Pot / Dial"

        return "Aux"


# ── BoxerReader (unchanged from v2) ──────────────────────────────

class BoxerReader:
    """
    High-frequency input reader.
    Works for any joystick device, not just the Boxer.
    """

    def __init__(self, device_index: int = 0, poll_hz: int = 250):
        self._index    = device_index
        self._interval = 1.0 / poll_hz
        self._js: Optional[pygame.joystick.Joystick] = None
        self.frame     = Frame()
        self._running  = False
        self._thread:  Optional[threading.Thread] = None
        self._on_new_frame: Optional[Callable[[], None]] = None
        self._high_res_ok  = False

    def set_frame_callback(self, cb: Callable[[], None]) -> None:
        self._on_new_frame = cb

    def start(self) -> None:
        if not pygame.get_init():
            pygame.init()
        pygame.joystick.init()
        self._js = self._open_joystick()
        self.frame = Frame(self._js.get_numaxes(), self._js.get_numbuttons())
        self._high_res_ok = _enable_high_res_timer()
        self._running = True
        self._thread = threading.Thread(target=self._poll_loop, daemon=True,
                                        name="BoxerReader")
        self._thread.start()

    def _open_joystick(self) -> pygame.joystick.Joystick:
        """Create and initialise a fresh Joystick object for self._index."""
        js = pygame.joystick.Joystick(self._index)
        js.init()
        return js

    def stop(self) -> None:
        self._running = False
        if self._thread:
            self._thread.join(timeout=1.0)
        if self._js:
            try: self._js.quit()
            except Exception: pass
        if self._high_res_ok:
            _disable_high_res_timer()

    def _poll_loop(self) -> None:
        interval = self._interval
        while self._running:
            t0 = time.perf_counter()
            try:
                pygame.event.pump()
                self.frame.update(self._js)
                if self._on_new_frame:
                    self._on_new_frame()
            except pygame.error:
                # Joystick handle went stale (e.g. after a rescan).
                # Re-initialise and carry on — don't crash the thread.
                try:
                    self._js = self._open_joystick()
                except Exception:
                    time.sleep(0.5)   # device not ready yet, wait and retry
            elapsed = time.perf_counter() - t0
            rem = interval - elapsed
            if rem > 0.0005:
                time.sleep(rem)


# ── Latency monitor ───────────────────────────────────────────────

class LatencyMonitor:
    def __init__(self, window: int = 500):
        self._window  = window
        self._samples: list[float] = []
        self._t_input = 0
        self.last_us  = 0.0
        self.avg_us   = 0.0
        self.max_us   = 0.0

    def mark_input(self) -> None:
        self._t_input = time.perf_counter_ns()

    def mark_output(self) -> None:
        if not self._t_input: return
        dt = (time.perf_counter_ns() - self._t_input) / 1000.0
        self.last_us = dt
        self._samples.append(dt)
        if len(self._samples) > self._window:
            self._samples.pop(0)
        self.avg_us = sum(self._samples) / len(self._samples)
        self.max_us = max(self._samples)

    @property
    def summary(self) -> str:
        return (f"last={self.last_us:.0f}µs  "
                f"avg={self.avg_us:.0f}µs  "
                f"max={self.max_us:.0f}µs")


# ── Wiggle detector ───────────────────────────────────────────────

class WiggleDetector:
    """
    Finds which axis moved the most over `duration` seconds.
    Used for wiggle-to-bind on the Map page.
    """

    def __init__(self, frame: Frame, channels: list[ChannelConfig],
                 threshold: float = 0.25, duration: float = 3.0):
        self._frame     = frame
        self._channels  = [ch for ch in channels if ch.source_type == "axis"]
        self._threshold = threshold
        self._duration  = duration
        self._running   = False
        self._thread: Optional[threading.Thread] = None
        self.progress   = 0.0
        self.best_ch: Optional[ChannelConfig] = None
        self.best_delta = 0.0

    def start(self, on_result: Callable[[Optional[ChannelConfig]], None]) -> None:
        self._running   = True
        self.progress   = 0.0
        self.best_ch    = None
        self.best_delta = 0.0
        baseline = list(self._frame.axes)
        self._thread = threading.Thread(
            target=self._watch, args=(baseline, on_result),
            daemon=True, name="WiggleDetector",
        )
        self._thread.start()

    def cancel(self) -> None:
        self._running = False

    def _watch(self, baseline: list[float],
               on_result: Callable[[Optional[ChannelConfig]], None]) -> None:
        t_start = time.perf_counter()
        max_delta: dict[int, float] = {}

        while self._running:
            elapsed = time.perf_counter() - t_start
            self.progress = min(elapsed / self._duration, 1.0)
            axes = self._frame.axes
            for ch in self._channels:
                i = ch.source_index
                if i < len(axes) and i < len(baseline):
                    d = abs(axes[i] - baseline[i])
                    if d > max_delta.get(i, 0.0):
                        max_delta[i] = d
            if max_delta:
                best_i = max(max_delta, key=lambda k: max_delta[k])
                self.best_delta = max_delta[best_i]
                self.best_ch = next(
                    (ch for ch in self._channels if ch.source_index == best_i), None)
            if elapsed >= self._duration:
                break
            time.sleep(0.016)

        if not self._running:
            return
        if self.best_ch and self.best_delta >= self._threshold:
            on_result(self.best_ch)
        else:
            on_result(None)
        self._running = False


# ── Value helpers ─────────────────────────────────────────────────

def apply_deadzone(value: float, deadzone: float) -> float:
    if deadzone <= 0:
        return value
    if abs(value) < deadzone:
        return 0.0
    sign = 1.0 if value > 0 else -1.0
    return sign * (abs(value) - deadzone) / (1.0 - deadzone)


def get_switch_position(value: float, ch_type: str,
                        inverted: bool = True) -> str:
    """
    Map a raw SDL2 axis value to a named switch position.

    inverted=True  (RC USB convention): SDL2 -1.0 = switch Up,  +1.0 = switch Down
    inverted=False (normal joystick):   SDL2 +1.0 = switch Up,  -1.0 = switch Down
    """
    if inverted:
        # Flip so that "Up" = negative raw value
        value = -value

    if ch_type == "2-Pos Switch":
        return "Up" if value >= 0.0 else "Down"
    if value >  0.25: return "Up"
    if value < -0.25: return "Down"
    return "Mid"
