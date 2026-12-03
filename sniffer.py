# --- sniffer.py ---
# Passive 802.11 beacon/probe-response sniffer. Requires the interface to
# already be in monitor mode (see README). Maintains a live dict of seen APs.

import os
import statistics
import time
import threading
from collections import deque

import beacon
import capture
import config
import system
from apgroup import inherit_vendors
from oui import OuiLookup

LOST_SEC = 3.0       # no beacon for this long = not currently heard (while tracking)
LIVE_WINDOW = 0.6    # the "live" reading is the median of beacons this recent
HISTORY_LEN = 40     # points on the tracking screen's trend graph
HISTORY_GAP = 0.25   # at most one graph point this often, so it spans ~10 s
REPARSE_SEC = 1.0    # a known network's details are re-read this often; other beacons only update signal
RETUNE_SEC = 10.0    # while locked, re-assert the channel this often

class Tracker:
    def __init__(self, iface, manuf_path):
        self.iface = iface
        self.oui = OuiLookup(manuf_path, background=True)   # 3 MB database: don't delay startup
        self.lock = threading.Lock()
        self.networks = {}   # bssid -> dict(ssid, vendor, band, channel, rssi, last_seen)
        self.history = {}    # bssid -> deque of rssi readings for the trend graph
        self._recent = {}    # bssid -> deque of (time, rssi), every beacon
        self._graphed = {}   # bssid -> when the last trend point was added
        self._parsed = {}    # bssid -> when its details were last parsed
        self._tune_lock = threading.Lock()
        self._stop = False
        self._locked_channel = None   # set to a channel number to stop hopping
        self.status = "starting..."   # shown on the list screen while it's empty
        self._sniffer = None          # capture.Capture, None when not capturing
        self._ctl_lock = threading.Lock()   # serializes start/switch of capture
        self._hop_paused = False

    def _tune(self, channel):
        os.system(f"iw dev {self.iface} set channel {channel} > /dev/null 2>&1")

    def lock_channel(self, channel):
        """Stop hopping and sit on one channel - use while tracking a target."""
        with self._tune_lock:
            self._locked_channel = channel
            self._tune(channel)

    def unlock_channel(self):
        """Resume normal channel hopping."""
        self._locked_channel = None

    # ---- channel hopping ----
    def _hop_channels(self):
        all_channels = [(c, "2.4G") for c in config.CHANNELS_24] + \
                       [(c, "5G") for c in config.CHANNELS_5]
        i = 0
        tuned_at = 0.0
        while not self._stop:
            if self._sniffer is None or self._hop_paused:
                time.sleep(0.2)
                continue
            with self._tune_lock:
                if self._locked_channel is not None:
                    # retuning interrupts reception on some drivers, so only
                    # re-assert the locked channel now and then
                    if time.monotonic() - tuned_at >= RETUNE_SEC:
                        self._tune(self._locked_channel)
                        tuned_at = time.monotonic()
                else:
                    self._tune(all_channels[i % len(all_channels)][0])
                    tuned_at = time.monotonic()
                    i += 1
            time.sleep(config.HOP_INTERVAL_SEC)

    # ---- packet handling ----
    def _handle(self, data):
        """One captured frame (radiotap header + 802.11). Runs for every
        beacon heard, so the common case does very little work."""
        radio = capture.parse_radiotap(data)
        if radio is None:
            return
        offset, rssi, freq, flags = radio
        if flags & 0x40:                        # failed checksum: contents can't be trusted
            return
        frame = data[offset:len(data) - 4] if flags & 0x10 else data[offset:]
        if len(frame) < 36 or frame[0] not in (capture.BEACON, capture.PROBE_RESPONSE):
            return
        bssid = "%02x:%02x:%02x:%02x:%02x:%02x" % tuple(frame[16:22])
        now = time.time()

        known = self.networks.get(bssid)
        info = None
        if (known is None or now - self._parsed.get(bssid, 0) >= REPARSE_SEC
                or (frame[0] == capture.PROBE_RESPONSE and not known.get("ssid"))):
            header = 28 if frame[1] & 0x80 else 24      # +4 when an HT control field is present
            info = beacon.parse(frame[header:], freq)
            vendor = self.oui.lookup(bssid)

        with self.lock:
            entry = self.networks.get(bssid)
            if entry is None:
                if info is None:
                    return                      # cleared (antenna switch) between the check and here
                entry = self.networks[bssid] = {"bssid": bssid, "ssid": None, "vendor": "", "rssi": None,
                                                "first_seen": now, "beacons": 0, "wps": False, "band": "5G",
                                                "channel": None}
            entry["last_seen"] = now
            entry["beacons"] += 1
            if info is not None:
                self._parsed[bssid] = now
                entry["vendor"] = vendor
                entry["ssid"] = info["ssid"] or entry["ssid"]   # a nameless beacon doesn't erase a name a probe revealed
                entry["wps"] = entry["wps"] or info["wps"]
                # keep what we already knew when this particular frame doesn't carry a field
                for key in ("channel", "band", "security", "standard", "country", "interval"):
                    value = info[key]
                    if value is None:
                        continue
                    if key == "security" and value in ("Open", "WEP") and entry.get("security") not in (None, "Open", "WEP"):
                        continue   # a frame that merely lacks the RSN element isn't evidence the AP dropped its encryption
                    entry[key] = value
            if rssi is not None:
                entry["rssi"] = rssi
                entry["rssi_max"] = max(entry.get("rssi_max", rssi), rssi)
                self._recent.setdefault(bssid, deque(maxlen=60)).append((now, rssi))
                if now - self._graphed.get(bssid, 0) >= HISTORY_GAP:
                    self._graphed[bssid] = now
                    self.history.setdefault(bssid, deque(maxlen=HISTORY_LEN)).append(rssi)

    def live(self, bssid, within=LOST_SEC):
        """The target's signal right now: the median of the last fraction of
        a second of beacons (or the latest one, if they're sparse). None if it
        hasn't been heard in the last `within` seconds."""
        now = time.time()
        with self.lock:
            entry = self.networks.get(bssid)
            if entry is None or now - entry["last_seen"] > within:
                return None
            window = [r for t, r in self._recent.get(bssid, ()) if now - t <= LIVE_WINDOW]
            latest = entry.get("rssi")
        return int(statistics.median(window)) if window else latest

    def readings_since(self, bssid, since):
        """[(time, rssi)] for every beacon heard from this network after `since`."""
        with self.lock:
            return [(t, r) for t, r in self._recent.get(bssid, ()) if t > since]

    def rate(self, bssid, over=2.0):
        """Beacons per second heard from this network lately."""
        now = time.time()
        with self.lock:
            return sum(1 for t, _ in self._recent.get(bssid, ()) if now - t <= over) / over

    def get_history(self, bssid):
        with self.lock:
            hist = self.history.get(bssid)
            return list(hist) if hist else []

    # ---- capture lifecycle ----
    def start(self):
        threading.Thread(target=self._hop_channels, daemon=True).start()
        threading.Thread(target=self._initial_capture, daemon=True).start()

    def _initial_capture(self):
        # Runs off the main thread so the UI comes up immediately even if
        # the adapter is slow to appear (or missing - Settings > Scan
        # Antenna can then pick a different one).
        with self._ctl_lock:
            iface = self.iface
            self.status = f"waiting for {iface}..."
            if not system.wait_for_interface(iface, 60):
                self.status = f"{iface} not found - pick another in Settings > Scan Antenna"
                return
            self.status = f"enabling monitor mode on {iface}..."
            ok, err = system.enable_monitor(iface)
            if not ok:
                self.status = f"monitor mode failed on {iface}: {err}"
                return
            self._begin_capture(iface)

    def _begin_capture(self, iface):
        """Starts sniffing on an interface that's already in monitor mode.
        Returns True on success; sets self.status either way."""
        sniffer = capture.Capture(iface, self._handle)
        sniffer.start()
        time.sleep(1.0)  # give it a moment to open the socket (or fail)
        exc = getattr(sniffer, "exception", None)
        if exc is not None or not getattr(sniffer, "running", True):
            self.status = f"capture failed on {iface}: {exc or 'sniffer did not start'}"
            return False
        self._sniffer = sniffer
        self.status = f"capturing on {iface} - waiting for beacons..."
        return True

    def _stop_capture(self):
        sniffer, self._sniffer = self._sniffer, None
        if sniffer is not None:
            try:
                if getattr(sniffer, "running", False):
                    sniffer.stop()
            except Exception:
                pass

    def switch_interface(self, new_iface):
        """Moves scanning to a different antenna. Blocking (several seconds) -
        run it from a BackgroundTask. Returns (ok, error_message). On
        failure the old antenna keeps scanning."""
        with self._ctl_lock:
            old = self.iface
            if new_iface == old and self._sniffer is not None:
                return True, ""
            self._hop_paused = True
            try:
                self._stop_capture()
                self._locked_channel = None
                ok, err = system.enable_monitor(new_iface)
                if not ok:
                    # old antenna is still in monitor mode - just resume it
                    self._begin_capture(old)
                    return False, err
                if old != new_iface:
                    system.restore_managed(old)
                with self.lock:
                    self.networks.clear()
                    self.history.clear()
                    self._recent.clear()
                    self._graphed.clear()
                    self._parsed.clear()
                self.iface = new_iface
                if not self._begin_capture(new_iface):
                    return False, self.status
                return True, ""
            finally:
                self._hop_paused = False

    def stop(self):
        self._stop = True
        self._stop_capture()

    def snapshot(self):
        """Returns a list of network dicts with a computed 'alive' flag."""
        now = time.time()
        with self.lock:
            out = []
            for entry in self.networks.values():
                e = dict(entry)
                e["alive"] = (now - e["last_seen"]) < config.GONE_AFTER_SEC
                out.append(e)
        inherit_vendors(out)   # nameless twins borrow their router's manufacturer
        # strongest / most recently seen first
        out.sort(key=lambda e: (not e["alive"], -(e["rssi"] or -999)))
        return out


if __name__ == "__main__":
    # quick manual test: run as root with the interface already in monitor mode
    t = Tracker(config.IFACE, config.MANUF_FILE)
    t.start()
    try:
        while True:
            time.sleep(2)
            os.system("clear")
            for n in t.snapshot()[:15]:
                name = n["ssid"] or "(hidden)"
                print(f"{name:24.24} {n['bssid']} {n['vendor']:20.20} "
                      f"{n['band']:5} ch{n['channel']} {n['rssi']}dBm "
                      f"{'live' if n['alive'] else 'gone'}")
    except KeyboardInterrupt:
        t.stop()
