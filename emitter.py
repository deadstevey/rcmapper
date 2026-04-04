"""
emitter.py  (v2) — Xbox One + PS5 DualSense output via ViGEm

ControllerLayout defines the slot names for a layout (Xbox or PS5).
ControllerState is a generic holder that works for either layout.
XboxEmitter and PS5Emitter both accept a ControllerState and write
to their respective ViGEm virtual device.

Slot names by layout:

  Xbox:  Left Stick X/Y, Right Stick X/Y, Left Trigger, Right Trigger,
         Button A/B/X/Y, Left Bumper, Right Bumper, Start, Back,
         DPad Up/Down/Left/Right

  PS5:   Left Stick X/Y, Right Stick X/Y, L2, R2,
         Cross, Circle, Square, Triangle, L1, R1, Options, Create,
         DPad Up/Down/Left/Right
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional


# ── Layout definitions ────────────────────────────────────────────

@dataclass
class ControllerLayout:
    name:    str
    axes:    list[str]    # analogue slots (bipolar except triggers)
    triggers: list[str]   # unipolar [0,1] analogue slots
    buttons: list[str]    # digital slots


XBOX_LAYOUT = ControllerLayout(
    name="Xbox One",
    axes=[
        "Left Stick X", "Left Stick Y",
        "Right Stick X", "Right Stick Y",
    ],
    triggers=["Left Trigger", "Right Trigger"],
    buttons=[
        "Button A", "Button B", "Button X", "Button Y",
        "Left Bumper", "Right Bumper",
        "Start", "Back",
        "DPad Up", "DPad Down", "DPad Left", "DPad Right",
    ],
)

PS5_LAYOUT = ControllerLayout(
    name="PS5 DualSense",
    axes=[
        "Left Stick X", "Left Stick Y",
        "Right Stick X", "Right Stick Y",
    ],
    triggers=["L2", "R2"],
    buttons=[
        "Cross", "Circle", "Square", "Triangle",
        "L1", "R1",
        "Options", "Create",
        "DPad Up", "DPad Down", "DPad Left", "DPad Right",
    ],
)

LAYOUTS: dict[str, ControllerLayout] = {
    "xbox": XBOX_LAYOUT,
    "ps5":  PS5_LAYOUT,
}


def get_layout(key: str) -> ControllerLayout:
    return LAYOUTS.get(key, XBOX_LAYOUT)


# ── Generic controller state ──────────────────────────────────────

class ControllerState:
    """
    Holds the current output values for any layout.
    Axes and triggers stored as floats; buttons as bools.
    Slot names depend on the active layout.
    """

    def __init__(self, layout: ControllerLayout):
        self.layout  = layout
        self.axes:    dict[str, float] = {k: 0.0   for k in layout.axes + layout.triggers}
        self.buttons: dict[str, bool]  = {k: False for k in layout.buttons}

    def set(self, slot: str, value: float) -> None:
        if slot in self.axes:
            self.axes[slot] = max(-1.0, min(1.0, value))
        elif slot in self.buttons:
            self.buttons[slot] = abs(value) > 0.5

    def all_slots(self) -> list[str]:
        return list(self.axes) + list(self.buttons)

    def reset(self) -> None:
        for k in self.axes:    self.axes[k]    = 0.0
        for k in self.buttons: self.buttons[k] = False


# ── Shared install hint ───────────────────────────────────────────

_INSTALL_HINT = (
    "ViGEm backend not available.\n\n"
    "Please install:\n"
    "  1. ViGEm Bus driver:\n"
    "     https://github.com/nefarius/ViGEmBus/releases\n\n"
    "  2. Python wrapper:\n"
    "     pip install vgamepad"
)


# ── Xbox One emitter ──────────────────────────────────────────────

class XboxEmitter:
    """Virtual Xbox One controller via ViGEm."""

    def __init__(self) -> None:
        self._gp = self._vg = None

    def open(self) -> None:
        try:
            import vgamepad as vg
            self._vg = vg
            self._gp = vg.VX360Gamepad()
            print("[ViGEm] Xbox One controller ready")
        except ImportError:
            raise RuntimeError(_INSTALL_HINT)
        except Exception as e:
            raise RuntimeError(f"ViGEm error: {e}\n\n{_INSTALL_HINT}")

    def close(self) -> None:
        self._gp = None
        print("[ViGEm] Xbox released")

    def write(self, state: ControllerState) -> None:
        if not self._gp:
            return
        gp, vg, a, b = self._gp, self._vg, state.axes, state.buttons

        gp.left_joystick_float(
            x_value_float=a.get("Left Stick X", 0.0),
            y_value_float=a.get("Left Stick Y", 0.0),
        )
        gp.right_joystick_float(
            x_value_float=a.get("Right Stick X", 0.0),
            y_value_float=a.get("Right Stick Y", 0.0),
        )
        gp.left_trigger_float( value_float=max(0.0, min(1.0, a.get("Left Trigger", 0.0))))
        gp.right_trigger_float(value_float=max(0.0, min(1.0, a.get("Right Trigger", 0.0))))

        BTN = {
            "Button A":     vg.XUSB_BUTTON.XUSB_GAMEPAD_A,
            "Button B":     vg.XUSB_BUTTON.XUSB_GAMEPAD_B,
            "Button X":     vg.XUSB_BUTTON.XUSB_GAMEPAD_X,
            "Button Y":     vg.XUSB_BUTTON.XUSB_GAMEPAD_Y,
            "Left Bumper":  vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_SHOULDER,
            "Right Bumper": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_SHOULDER,
            "Start":        vg.XUSB_BUTTON.XUSB_GAMEPAD_START,
            "Back":         vg.XUSB_BUTTON.XUSB_GAMEPAD_BACK,
            "DPad Up":      vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_UP,
            "DPad Down":    vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_DOWN,
            "DPad Left":    vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_LEFT,
            "DPad Right":   vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_RIGHT,
        }
        for name, const in BTN.items():
            (gp.press_button if b.get(name) else gp.release_button)(const)

        gp.update()


# ── PS5 DualSense emitter ─────────────────────────────────────────

class PS5Emitter:
    """
    Virtual DualShock 4 via ViGEm (compatible with PS5 via Steam Input).
    Uses PS5 slot names: Cross, Circle, Square, Triangle, L1, R1, L2, R2.
    """

    def __init__(self) -> None:
        self._gp = self._vg = None

    def open(self) -> None:
        try:
            import vgamepad as vg
            self._vg = vg
            self._gp = vg.VDS4Gamepad()
            print("[ViGEm] PS5 / DS4 controller ready")
        except ImportError:
            raise RuntimeError(_INSTALL_HINT)
        except Exception as e:
            raise RuntimeError(f"ViGEm error: {e}\n\n{_INSTALL_HINT}")

    def close(self) -> None:
        self._gp = None
        print("[ViGEm] PS5 released")

    def write(self, state: ControllerState) -> None:
        if not self._gp:
            return
        gp, vg, a, b = self._gp, self._vg, state.axes, state.buttons

        gp.left_joystick_float(
            x_value_float=a.get("Left Stick X", 0.0),
            y_value_float=a.get("Left Stick Y", 0.0),
        )
        gp.right_joystick_float(
            x_value_float=a.get("Right Stick X", 0.0),
            y_value_float=a.get("Right Stick Y", 0.0),
        )
        gp.left_trigger_float( value_float=max(0.0, min(1.0, a.get("L2", 0.0))))
        gp.right_trigger_float(value_float=max(0.0, min(1.0, a.get("R2", 0.0))))

        BTN = {
            "Cross":    vg.DS4_BUTTONS.DS4_BUTTON_CROSS,
            "Circle":   vg.DS4_BUTTONS.DS4_BUTTON_CIRCLE,
            "Square":   vg.DS4_BUTTONS.DS4_BUTTON_SQUARE,
            "Triangle": vg.DS4_BUTTONS.DS4_BUTTON_TRIANGLE,
            "L1":       vg.DS4_BUTTONS.DS4_BUTTON_SHOULDER_LEFT,
            "R1":       vg.DS4_BUTTONS.DS4_BUTTON_SHOULDER_RIGHT,
            "Options":  vg.DS4_BUTTONS.DS4_BUTTON_OPTIONS,
            "Create":   vg.DS4_BUTTONS.DS4_BUTTON_SHARE,
        }
        for name, const in BTN.items():
            (gp.press_button if b.get(name) else gp.release_button)(const)

        DPAD = {
            "DPad Up":    vg.DS4_DPAD_DIRECTIONS.DS4_BUTTON_DPAD_NORTH,
            "DPad Down":  vg.DS4_DPAD_DIRECTIONS.DS4_BUTTON_DPAD_SOUTH,
            "DPad Left":  vg.DS4_DPAD_DIRECTIONS.DS4_BUTTON_DPAD_WEST,
            "DPad Right": vg.DS4_DPAD_DIRECTIONS.DS4_BUTTON_DPAD_EAST,
        }
        active = [d for slot, d in DPAD.items() if b.get(slot)]
        gp.directional_pad(
            direction=active[0] if active
            else vg.DS4_DPAD_DIRECTIONS.DS4_BUTTON_DPAD_NONE
        )

        gp.update()


# ── Null emitter ──────────────────────────────────────────────────

class NullEmitter:
    """Prints to terminal — no drivers needed. Use this to test first."""

    def open(self)  -> None: print("[Null] Emitter open")
    def close(self) -> None: print("\n[Null] Emitter closed")

    def write(self, state: ControllerState) -> None:
        axes = "  ".join(
            f"{k[:4]}={v:+.2f}" for k, v in state.axes.items() if abs(v) > 0.01
        )
        btns = " ".join(k for k, v in state.buttons.items() if v)
        print(f"\r{axes or '---'}   {btns}    ", end="", flush=True)


# ── Factory ───────────────────────────────────────────────────────

def build_emitter(layout_key: str, test_mode: bool = False):
    """Return the right emitter for the chosen layout."""
    if test_mode:
        return NullEmitter()
    if layout_key == "ps5":
        return PS5Emitter()
    return XboxEmitter()
