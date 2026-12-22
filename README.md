# RC Controller Mapper

Use your RC transmitter as an Xbox or PS5 controller in any game — no per-game setup needed.

Supports Radiomaster Boxer, FrSky Taranis, Jumper T-Pro, X-Lite, and any OpenTX / EdgeTX radio.

---

## Setup

**1. Install the ViGEm Bus driver** (one-time, no reboot needed)
https://github.com/nefarius/ViGEmBus/releases/latest
→ Download and run `ViGEmBus_1.22.0_x64_x86_arm64.exe`

**2. Plug in your controller**
Connect it by USB as a joystick before you open the app.

**3. Download and run `RCMapper.exe`**
Get it from the [latest release](https://github.com/deadstevey/rcmapper/releases/latest).
If Windows shows a SmartScreen warning, click More info → Run anyway.
The app detects known radios automatically. If yours isn't found, click ↺ Scan.

**4. Set up, map, and go**
- **Setup tab** — confirm channel types and deadzones (pre-filled for known radios)
- **Map tab** — click a gamepad input, then click the channel to assign it
- **Run tab** — press ▶ Start. Launch your game after starting.

Save your profile (💾 top right) — it reloads automatically next time.

---

## Troubleshooting

**Controller not detected** — try a different USB port. On some radios, set USB mode to Joystick in the System menu.

**ViGEm error on Start** — make sure the driver from step 1 is installed.

**Game not responding** — launch the game *after* pressing Start, then press any mapped button once to wake the virtual controller.

**Sticks reversed** — tick Inv on that channel in the Setup tab.

**Sticks on wrong axis** — move one control at a time and watch which bar moves in Setup, then remap accordingly.
