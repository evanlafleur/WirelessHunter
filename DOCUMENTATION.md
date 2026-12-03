# WiFi Hunter — Complete Documentation

Describes version **1.9.0**. For a shorter overview see `README.md`.

## Contents

1. [What it is](#1-what-it-is)
2. [Hardware](#2-hardware)
3. [Installation](#3-installation)
4. [The apps](#4-the-apps)
5. [Configuration](#5-configuration)
6. [How it works](#6-how-it-works)
7. [Source file map](#7-source-file-map)
8. [Updating and releasing](#8-updating-and-releasing)
9. [Troubleshooting](#9-troubleshooting)
10. [Limitations and unfinished items](#10-limitations-and-unfinished-items)
11. [Privacy, security and legal use](#11-privacy-security-and-legal-use)

---

## 1. What it is

WiFi Hunter is a handheld wireless survey and direction-finding tool built
on a Raspberry Pi with a 7" touchscreen. It boots into a phone-style home
screen and can:

- list nearby Wi-Fi access points, including hidden ones, with
  manufacturer, channel, security and signal strength;
- help you walk toward one access point using a live signal readout;
- save access points of interest, with notes;
- show how crowded each Wi-Fi channel is;
- find nearby Bluetooth Low Energy devices and flag tracker tags;
- connect the Pi to Wi-Fi and update itself from GitHub;
- test a GPIO buzzer.

Wi-Fi capture is **passive**: it listens for the beacon and probe-response
frames that access points broadcast. It doesn't connect to the networks it
lists, and it doesn't inject or deauthenticate anything.

## 2. Hardware

| Part | Used for | Notes |
|---|---|---|
| Raspberry Pi 3 Model B | Computer | Raspberry Pi OS Lite, Bookworm, 32-bit |
| Alfa AWUS036ACH USB adapter | Wi-Fi scanning (2.4 and 5 GHz) | Usually `wlan1`. Chipset varies by unit; check with `lsusb` |
| Hosyond 7" DSI capacitive touchscreen | Display and all input | 800x480 panel, used in portrait (480x800) |
| Onboard Wi-Fi (`wlan0`) | Internet, for updates | Separate radio from the scanning antenna |
| Onboard Bluetooth | Bluetooth app | Short range, roughly 10 m |
| 3-pin buzzer module (YL-44), optional | Buzzer app | Passive type on the current unit |

Use a good power supply (5.1 V, at least 2.5 A; 3 A is better) and a short,
thick cable: the Pi, screen and USB adapter together draw a lot. Check with
`vcgencmd get_throttled`: anything but `throttled=0x0` means the Pi has been
under-powered, and while it is, it runs at half speed.

### Buzzer wiring

| Buzzer pin | Pi physical pin |
|---|---|
| VCC | 1 or 17 (3.3 V — not 5 V) |
| I/O | 12 (GPIO18) by default |
| GND | 14 (or any ground) |

Physical pin numbers are not the same as GPIO numbers. WiringPi diagrams
use a third numbering again. Run `pinout` on the Pi to check.

## 3. Installation

### 3.1 Operating system

Flash Raspberry Pi OS Lite (32-bit, Bookworm) and enable SSH in Raspberry
Pi Imager.

### 3.2 Display

The panel needs the standard graphics driver. In `/boot/firmware/config.txt`
this line must be enabled:

```
dtoverlay=vc4-kms-v3d
```

### 3.3 Alfa adapter driver

Run `lsusb`.

- Realtek (`0bda:...`): install the `rtl8812au` driver:
  ```bash
  sudo apt install -y dkms build-essential
  git clone https://github.com/aircrack-ng/rtl8812au.git
  cd rtl8812au && sudo make dkms-install
  ```
- MediaTek (`0e8d:...`): the in-kernel `mt76` driver normally covers it.

### 3.4 System packages

```bash
sudo apt install -y git python3-venv iw rfkill network-manager bluez python3-gpiozero python3-lgpio
```

### 3.5 The app

```bash
git clone https://github.com/evanlafleur/WirelessHunter.git
cd WirelessHunter
python3 -m venv venv --system-site-packages
venv/bin/pip install -r requirements.txt
```

The repository is private, so the user who clones it needs git credentials
(SSH key or credential helper). `--system-site-packages` is required: it
lets the app use the system's SDL and GPIO libraries.

Python dependencies: `pygame` (drawing and touch), `bleak` (Bluetooth).
Wi-Fi capture uses a raw Linux socket and needs no library.

### 3.6 Run by hand

```bash
sudo ./start.sh
```

Root is needed for monitor mode, channel changes and GPIO.

### 3.7 Start on boot

`wifi-hunter.service` assumes the repository is at
`/home/ncdc/WirelessHunter`; edit its paths if yours differs.

```bash
sudo cp wifi-hunter.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now wifi-hunter
```

| Task | Command |
|---|---|
| Status | `systemctl status wifi-hunter` |
| Live log | `journalctl -u wifi-hunter -f` |
| Restart | `sudo systemctl restart wifi-hunter` |
| Stop | `sudo systemctl stop wifi-hunter` |
| Disable autostart | `sudo systemctl disable wifi-hunter` |

Stop the service before running `start.sh` by hand.

### 3.8 Optional: hide the boot messages

```bash
sudo sh scripts/quiet-boot.sh
sudo reboot
```

The screen stays black until the app appears. It edits `cmdline.txt` and
`config.txt` in `/boot/firmware`, keeping copies; restore them with
`sudo sh scripts/quiet-boot.sh --undo`. Boot messages remain available with
`journalctl -b`.

### 3.9 Recommended: keep NetworkManager off the scanning adapter

The app marks the adapter unmanaged itself. To also prevent NetworkManager
grabbing it during boot:

```bash
sudo tee /etc/NetworkManager/conf.d/99-wlan1-unmanaged.conf <<'EOF'
[keyfile]
unmanaged-devices=interface-name:wlan1
EOF
sudo systemctl restart NetworkManager
```

## 4. The apps

The home screen shows the clock, the scanning interface (green dot when
capturing) and one icon per app. Lists scroll by dragging and coast when
flicked.

### 4.1 WiFi Scanner

**Network list.** One row per BSSID (access point radio): name or "Hidden
Network", manufacturer and MAC address, signal in dBm and band. Live
networks come first, strongest at the top. A network not heard for 3
minutes is dimmed. While the list is empty it shows the capture status.
The list refreshes every 7 seconds.

**Hide switch** (top right). Hides every whitelisted network. It also hides
other BSSIDs of the same router, including nameless twins: addresses that
match in the first five bytes or the last five bytes.

**Detail screen.** Manufacturer, band, channel, security, signal, status,
and three buttons:

| Button | Effect |
|---|---|
| Whitelist | Adds the name to the hide list; tap again to remove. Unavailable for nameless networks |
| Save Device | Asks for an optional note and saves the record |
| Track Signal | Opens tracking (needs a known channel) |

**Tracking screen.** Channel hopping stops and the adapter stays on the
target's channel. Shows current signal, beacons heard per second, a gauge
with a peak marker, and a trend graph of about the last 10 seconds. The
readings are live: the median of the last 0.6 seconds of beacons.

How to read signal strength: values are negative, and closer to zero is
stronger.

| Signal | Rough meaning | Colour |
|---|---|---|
| -55 dBm or better | Very strong | Green |
| -56 to -67 | Good | Yellow |
| -68 to -80 | Weak | Orange |
| below -80 | Barely there | Red |

**Beeping** (off by default). With the **Beep** switch (top right) on and a
buzzer fitted,
the buzzer works like a metal detector: beeps speed up as the signal gets
stronger (full rate at -35 dBm, slowest at -90) and tick every 1.5 seconds if
the target hasn't been heard for 3 seconds. It follows each new beacon, not
the screen refresh. The switch setting is remembered; leaving the screen
stops the sound. Choose the tone in the Buzzer app.

To hunt a signal with a directional antenna, turn and walk slowly and
follow the rising number. Reflections cause jumps, so trust the trend.

### 4.2 Channels

A graph of live networks on 2.4 GHz or 5 GHz. 2.4 GHz networks appear as
overlapping curves because their channels overlap. Below the graph is each
occupied channel with its network count, strongest signal and an
interference bar. Tap a channel to list its networks.

The **Quietest** recommendation is chosen from channels 1, 6 and 11 on
2.4 GHz, and from non-DFS channels on 5 GHz. Interference is an estimate
(received power weighted by channel overlap) and can't detect bonded
40/80 MHz channels. This app follows hide mode.

### 4.3 Bluetooth

Scans Bluetooth Low Energy only while the app is open.

- **List:** name, device type, manufacturer, signal, strongest first. The
  **All / Trackers** switch filters it. Devices dim after 30 seconds of
  silence and are dropped after 5 minutes.
- **Detail:** type, manufacturer, address type, signal, strongest seen,
  transmit power, services, first heard.
- **Track:** a hot/cold screen with a smoothed reading and a word: Very
  close (-55 or better), Close (-67), Nearby (-80), Far.

The tracking screen has the same **Beep** switch (scaled -100 to -40 dBm;
slow tick after 5 seconds unheard).

Tracker tags flagged: Apple Find My accessories (including AirTags), Tile,
Samsung SmartTag. Identification is a best effort from what the device
advertises. Many phones change their address periodically, and classic
(non-LE) Bluetooth devices are generally not seen.

### 4.4 Saved Devices

Devices saved from the scanner, newest first. A device page shows:

- **Device:** manufacturer, band, channel, security, Wi-Fi standard,
  country, beacon interval, WPS
- **Signal:** when saved, and strongest seen
- **Timeline:** first seen, last seen, saved, updated, beacons heard,
  scanning interface
- **Same router:** its other BSSIDs
- **Note**

Buttons: **Track** (opens scanner tracking on the saved channel; shows
"Searching for this device…" until it is heard), **Edit Note**, **Delete**
(asks first).

### 4.5 Direction

Finds roughly which way an access point lies, with no extra hardware. Your
body shields the antennas from signals behind you, so readings are stronger
when you face the target.

1. Pick a network.
2. Hold the device flat against your chest and tap **Start**. The way you
   face is "ahead".
3. After the 3-second countdown, turn once to your right on the spot, keeping
   pace with the needle (20, 30 or 45 seconds; 1, 2 and 3 pips mark the
   quarters if **Pace beeps** is on).
4. The result says which way to turn from your starting direction, with a
   confidence rating, and plots the readings around the circle (further out
   means stronger).

It fits one smooth hump to the whole turn instead of trusting the strongest
reading. "Good" needs at least 8 dB between sides; "Fair" 4 dB; otherwise it
reports no clear direction. Expect a rough heading only. Reflections indoors
can mislead it, and an uneven turn skews the angle: sweep from two or three
spots and walk toward where they agree. (This replaced the earlier
drag-the-needle Radar app.)

### 4.6 Update System

Opening it checks GitHub and shows the installed version, build and date.
If newer commits exist, their subject lines are listed as change notes.
**Update & Restart** asks for confirmation, fast-forwards the checkout,
reinstalls Python requirements if `requirements.txt` changed, and restarts
the service. It never discards local changes: conflicts or local commits
produce an error. Needs an internet connection.

### 4.7 Buzzer

| Control | Effect |
|---|---|
| Pin card | Choose which GPIO the I/O wire is on |
| Tracking Sound | Turn tracking beeps on or off and pick their tone: Rising pitch (higher as you get closer) or a fixed 800 / 1500 / 2000 / 2700 / 3500 Hz. Tapping a tone plays a sample |
| Trigger: Low / High | Which pin level makes the module sound |
| Type: Passive / Active | Passive can change pitch; active has one fixed tone |
| Single Beep, Slow, Medium, Fast | Beep patterns |
| Metal Detector Demo | Beeps get faster and higher |
| Low, Mid, High | Fixed tones (800, 2000, 3500 Hz) |
| Tone Shift | Sweeps up and down; if pitch changes, the buzzer is passive |
| Wiring Check | Holds the pin low then high and reads it back |
| Stop | Silences it; leaving the app does too |

**Hardware PWM (clean tone).** Software-generated tones can sound warbly. To
use the Pi's PWM hardware, put the I/O wire on physical pin 12, 32, 33 or
35, then in `/boot/firmware/config.txt` set:

```
dtparam=audio=off
dtoverlay=pwm,pin=18,func=2
```

and reboot. The headphone jack stops working, because it uses the same
hardware. The pin card shows "Hardware PWM" when active, otherwise a
"(software)" library name.

### 4.8 Settings

| Item | What it does |
|---|---|
| Wi-Fi | Scan, join and disconnect networks on `wlan0`. Passwords use the on-screen keyboard. Unavailable if `wlan0` is the scanning antenna |
| SSID Whitelist | Add by typing, add from networks in range, or delete |
| Scan Antenna | Pick the scanning interface. Sets monitor mode, restarts capture, and returns to the previous antenna if it fails |
| Shut Down / Reboot | Each asks for confirmation |

## 5. Configuration

There are four places settings live.

### 5.1 `.env` — the SSID whitelist

```
HIDDEN_SSIDS=MyHomeNetwork,MyOtherNetwork
```

Comma-separated, exact and case-sensitive. Names containing commas aren't
supported. Created from the touchscreen, or copy `.env.example`. Edits made
by hand take effect after a restart; edits made in the app apply at once.

### 5.2 `settings.json` — choices made on screen

| Key | Set in | Default |
|---|---|---|
| `scan_iface` | Settings > Scan Antenna | `"wlan1"` |
| `buzzer_pin` | Buzzer (GPIO number) | `18` |
| `buzzer_active_low` | Buzzer > Trigger | `true` |
| `buzzer_passive` | Buzzer > Type | `true` |
| `turn_seconds` | Direction | `30` |
| `pace_beep` | Direction > Pace beeps | `true` |
| `tracking_beep` | Beep switch on tracking screens, or Buzzer > Tracking Sound | `false` |
| `track_tone` | Buzzer > Tracking Sound | `"rising"` |

### 5.3 `config.py` — defaults and tuning

| Name | Default | Meaning |
|---|---|---|
| `NET_IFACE` | `"wlan0"` | Interface used for internet |
| `MANUF_FILE` | `"manuf.raw"` | Manufacturer database |
| `BUZZER_PIN` | `18` | Default buzzer GPIO |
| `SERVICE_NAME` | `"wifi-hunter"` | Service restarted after updates |
| `GONE_AFTER_SEC` | `180` | When a network counts as gone |
| `CHANNELS_24` | `1, 6, 11` | 2.4 GHz channels scanned |
| `CHANNELS_5` | `36, 40, 44, 48, 149, 153, 157, 161` | 5 GHz channels scanned |
| `HOP_INTERVAL_SEC` | `0.5` | Time per channel |
| `LIST_REFRESH_SEC` | `7.0` | List refresh |
| `DETAIL_REFRESH_SEC` | `2.5` | Detail and tracking refresh |
| `PHYSICAL_SIZE` | `(800, 480)` | Panel resolution |
| `SCREEN_SIZE` | `(480, 800)` | Portrait drawing surface |
| `SCREEN_ROTATE` | `270` | Use `90` if the picture is upside down |

Editing `config.py` on the Pi creates a local change that can block updates.
Prefer making permanent changes in the repository.

### 5.4 `/boot/firmware/config.txt` — Raspberry Pi hardware

| Line | Needed for |
|---|---|
| `dtoverlay=vc4-kms-v3d` | Display (required) |
| `dtoverlay=pwm,pin=18,func=2` | Hardware buzzer tone (optional) |
| `dtparam=audio=off` | Required with the line above |
| `gpio=18=op,dh` | Optional: keeps a low-trigger buzzer quiet during boot. Don't combine with the PWM overlay |

Reboot after changes.

### 5.5 Files created at run time

All are excluded from git: `.env`, `settings.json`, `saved_devices/`.
Because the app runs as root, it hands these files back to the repository's
owner so you can edit them.

## 6. How it works

```
 Alfa adapter (monitor mode) --> sniffer.py --> network table --+
 onboard Bluetooth ------------> bluetooth_scan.py -------------+--> main.py --> active app --> display.py --> screen
 touchscreen --------------------------------------------------+
```

- **Startup.** `main.py` starts the capture in the background, creates every
  app once, and shows the home screen. Apps keep their state while you
  switch between them.
- **Monitor mode.** The app unblocks the radio, tells NetworkManager to
  leave the interface alone, switches it with `ip` and `iw`, and starts
  capturing. It waits up to 60 seconds for the adapter to appear.
- **Channel hopping.** The adapter steps through the configured channels.
  Tracking locks it to one. There is one radio, so only one lock at a time.
- **Capture.** A kernel packet filter passes only beacons and probe
  responses to the app, so a busy channel doesn't back up.
- **Beacon parsing.** Name, channel, security (Open, WEP, WPA variants,
  WPA3, Enterprise, OWE), Wi-Fi generation, country, beacon interval and
  WPS are read from each frame.
- **Manufacturer lookup.** The first bytes of the MAC address are matched
  against `manuf.raw`. Nameless router twins borrow their sibling's result.
- **Drawing.** Screens are drawn in portrait and rotated onto the panel.
  Touch positions are rotated back. Alpha blending is very slow on this Pi,
  so text, icons and cards are flattened onto their background and cached,
  and an unchanged picture isn't pushed to the panel again.
- **System commands** (`nmcli`, `iw`, `ip`, `git`, `pinctrl`) are run as
  argument lists, not through a shell, so typed text can't inject commands.

## 7. Source file map

| File | Role |
|---|---|
| `main.py` | Entry point, app switching, event loop |
| `config.py` | Configuration and saved settings |
| `display.py` | Window, rotation, touch mapping |
| `theme.py`, `widgets.py`, `icons.py`, `keyboard.py` | Look, controls, icons, on-screen keyboard |
| `launcher.py` | Home screen |
| `capture.py`, `sniffer.py`, `beacon.py` | Raw capture, network table, frame parsing |
| `oui.py`, `apgroup.py` | Manufacturer lookup, grouping a router's addresses |
| `hiding.py`, `whitelist.py` | Hide mode and the whitelist |
| `ui.py` | WiFi Scanner |
| `channels.py`, `channel_app.py` | Channel maths and screen |
| `bluetooth_scan.py`, `btid.py`, `bluetooth_app.py` | Bluetooth scan, identification, screen |
| `devicestore.py`, `saved_app.py` | Saved devices |
| `direction.py`, `direction_app.py` | Direction finding |
| `scripts/quiet-boot.sh` | Hides boot messages |
| `updater.py`, `update_app.py`, `VERSION` | Self-update |
| `buzzer.py`, `buzzer_app.py` | Buzzer driver and screen |
| `settings_app.py`, `settings_base.py`, `settings_wifi.py`, `settings_whitelist.py`, `settings_antenna.py` | Settings |
| `system.py` | Wrappers for system tools and background tasks |
| `start.sh`, `wifi-hunter.service`, `test_display.py` | Launch, autostart, display test |
| `manuf.raw`, `btdata/`, `fonts/` | Databases and the Inter font |

**Adding an app:** write a class with `touch_down`, `touch_drag`,
`touch_up` and `draw`, add an entry to `APPS` in `launcher.py`, an icon in
`icons.py`, and wire it into `main.py`.

## 8. Updating and releasing

1. Make changes on your computer.
2. Increase the number in `VERSION`.
3. Commit with a clear subject line (it becomes the change note) and push.
4. On the device, open **Update System**.

Manual alternative:

```bash
cd ~/WirelessHunter
git pull
venv/bin/pip install -r requirements.txt
sudo systemctl restart wifi-hunter
```

Refresh the manufacturer database occasionally:

```bash
curl -o manuf.raw https://www.wireshark.org/download/automated/data/manuf
```

Do this in the repository on your computer and commit it, so the device
doesn't end up with local changes.

## 9. Troubleshooting

| Symptom | Check |
|---|---|
| Sluggish, laggy | `vcgencmd get_throttled` should print `throttled=0x0`; if not, fix the power supply or cable |
| No networks | `iw dev wlan1 info` should say `type monitor`. Read the status line on the empty list. See 3.9 |
| "wlan1 not found" | `lsusb`, `iw dev`, driver (3.3); pick another antenna in Settings |
| App not starting | `journalctl -u wifi-hunter -n 40 --no-pager` |
| `XDG_RUNTIME_DIR` warning | Harmless |
| Blank screen | `vc4-kms-v3d` enabled? Run `sudo venv/bin/python3 test_display.py` |
| Picture upside down | `SCREEN_ROTATE` |
| Bluetooth won't scan | `sudo rfkill unblock bluetooth`, `sudo systemctl start bluetooth`, `pip install -r requirements.txt` |
| Update: "GitHub refused access" | Set up git credentials for the repository's owner; test with `git fetch` |
| Update: "Can't reach GitHub" | Connect Wi-Fi in Settings |
| Buzzer silent | Run Wiring Check; try both Trigger settings; check pin and wires |
| Buzzer distorted | Passive: use hardware PWM. Active: set Type to Active |
| Buzzer pin busy | Check `config.txt` for overlays using that GPIO |

## 10. Limitations and unfinished items

- Signal strength shows closeness only roughly; walls and reflections
  distort it. There is no compass or GPS, so no true bearing.
- Channel hopping means each access point is heard only part of the time.
- The 5 GHz channel list doesn't cover every channel or region.
- The onboard `wlan0` generally can't do monitor mode.
- Wi-Fi passwords are briefly visible in the process list while connecting.
- Direction finding gives a rough heading only; its accuracy hasn't been
  measured.
- Ideas not implemented: deauthentication-attack detection, packet capture
  export, watch-list alerts, location stamps with GPS.

## 11. Privacy, security and legal use

- Saved devices and scan data include other people's network names and
  hardware addresses. Keep them private; don't publish them.
- Passive reception and monitoring rules vary by country. Use this only
  where you are permitted to, and don't access networks that aren't yours or
  that you lack permission to test.
- The app runs as root. Keep the device and its SSH login secured.
