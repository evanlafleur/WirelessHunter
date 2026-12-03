# --- buzzer.py ---
# Drives a small 3-pin buzzer module (e.g. a YL-44) from one GPIO pin
# (config.BUZZER_PIN, BCM numbering). Modules differ in two ways, both
# selectable in the Buzzer app and saved to settings.json:
#   trigger  low  - sounds when the pin is pulled low (idle = pin high)
#            high - sounds when the pin is driven high
#   type     passive - needs a square wave, whose frequency sets the pitch
#            active  - has its own oscillator: just switched on and off
#
# A "pattern" is a list of (step, seconds), where step is a frequency in Hz,
# None for silence, or LOW / HIGH to hold the pin at that electrical level
# (used by the wiring check). It plays on a background thread so the touch
# UI never blocks.

import os
import re
import threading
import time

import config
import system

DEFAULT_TONE = 2000
LOW_TONE, MID_TONE, HIGH_TONE = 800, 2000, 3500
SPEEDS = {"slow": 0.6, "medium": 0.25, "fast": 0.07}   # gap between beeps, seconds
BEEP_LEN = 0.07
LOW, HIGH = "low", "high"      # raw pin levels, whatever the trigger setting

# Pins offered in the app: BCM number -> physical header pin. Left out are
# the ones with another job here: 0/1 (HAT ID), 2/3 (I2C), 7-11 (SPI) and
# 14/15 (serial console).
PINS = {4: 7, 17: 11, 18: 12, 27: 13, 22: 15, 23: 16, 24: 18, 25: 22, 5: 29,
        6: 31, 12: 32, 13: 33, 19: 35, 16: 36, 26: 37, 20: 38, 21: 40}

# Metal-detector beeping on the tracking screens: (saved key, label, description)
TRACK_TONES = [("rising", "Rising pitch", "higher as you get closer"),
               ("800", "Low", "800 Hz"), ("1500", "Medium low", "1500 Hz"),
               ("2000", "Medium", "2000 Hz"), ("2700", "High", "2700 Hz"),
               ("3500", "Very high", "3500 Hz")]
TRACK_STALE = 1.5     # stop if no screen has fed a reading for this long
LOST_GAP = 1.5        # slow tick while the target isn't being heard
SLICE = 0.03          # the gap is re-evaluated this often, so a stronger reading takes effect at once

def _saved_tone():
    tone = config.get_setting("track_tone", "rising")
    return tone if any(tone == key for key, _, _ in TRACK_TONES) else "rising"

def _saved_pin():
    pin = config.get_setting("buzzer_pin", config.BUZZER_PIN)
    return pin if isinstance(pin, int) and pin in PINS else config.BUZZER_PIN

# ---------------------------------------------------------------- patterns

def single_beep(freq=DEFAULT_TONE, length=0.2):
    return [(freq, length)]

def repeated(gap, total=3.0, freq=DEFAULT_TONE):
    """Evenly spaced beeps for about `total` seconds."""
    count = max(3, int(round(total / (BEEP_LEN + gap))))
    return [(freq, BEEP_LEN), (None, gap)] * count

def approach(steps=28):
    """Metal-detector demo: beeps get faster and higher, as if closing in."""
    out = []
    for i in range(steps):
        t = i / (steps - 1)
        out += [(int(700 + 2100 * t), BEEP_LEN), (None, round(0.75 * (1 - t) ** 2 + 0.03, 3))]
    return out + [(2800, 0.5)]

def tone_sweep(low=400, high=4000, steps=40):
    """One continuous tone rising from low to high and back down."""
    up = [(int(low * (high / low) ** (i / (steps - 1))), 0.035) for i in range(steps)]
    return up + up[::-1]

def wiring_check(cycles=3, hold=1.2):
    """Steady low, then steady high: no PWM and no trigger/type assumptions."""
    return [(LOW, hold), (HIGH, hold)] * cycles

def read_level(pin):
    """The pin's actual level as the system sees it: "low", "high" or None."""
    rc, out, _ = system.run(["pinctrl", "get", str(pin)], timeout=3)
    found = re.search(r"\|\s*(lo|hi)\b", out) if rc == 0 else None
    return None if not found else LOW if found.group(1) == "lo" else HIGH

def strength(rssi, floor, ceiling):
    """A signal reading as 0 (at or below floor) .. 1 (at or above ceiling)."""
    return max(0.0, min(1.0, (rssi - floor) / (ceiling - floor)))

def beep_gap(level):
    return 0.03 + 0.9 * (1 - level) ** 2

def beep_freq(tone, level):
    return int(700 + 2100 * level) if tone == "rising" else int(tone)

def tone_preview(tone, steps=10):
    """A short "getting closer" sample in the given tracking tone."""
    out = []
    for i in range(steps):
        level = 0.2 + 0.8 * i / (steps - 1)
        out += [(beep_freq(tone, level), BEEP_LEN), (None, round(beep_gap(level), 3))]
    return out

# ------------------------------------------------------------------ driver

# Pins wired to the SoC's PWM generator: BCM pin -> (channel, pinctrl alt function)
HW_PINS = {12: (0, "a0"), 13: (1, "a0"), 18: (0, "a5"), 19: (1, "a5")}
PWM_CHIP = "/sys/class/pwm/pwmchip0"     # exists once `dtoverlay=pwm` is enabled

def _read_int(path):
    with open(path) as f:
        return int(f.read().strip() or 0)

def _write(path, value):
    with open(path, "w") as f:
        f.write(str(value))


class HardwarePWM:
    """The same small interface as gpiozero's PWMOutputDevice, driven by the
    hardware PWM through sysfs. The tone doesn't wobble when the Pi is busy,
    which software PWM does. value: 0 = quiet, 0.5 = tone, 1 = constantly on."""
    library = "Hardware PWM"

    def __init__(self, pin, active_low):
        channel, alt = HW_PINS[pin]
        self._dir = os.path.join(PWM_CHIP, f"pwm{channel}")
        if not os.path.isdir(self._dir):
            _write(os.path.join(PWM_CHIP, "export"), channel)
            deadline = time.monotonic() + 1
            while not os.path.isdir(self._dir) and time.monotonic() < deadline:
                time.sleep(0.02)
        self._active_low = active_low
        self._value = 0
        self._frequency = DEFAULT_TONE
        self._duty = _read_int(os.path.join(self._dir, "duty_cycle"))
        self._apply()
        _write(os.path.join(self._dir, "enable"), 1)
        # route the pin to the PWM only once it's already producing the quiet level
        if system.run(["pinctrl", "set", str(pin), alt], timeout=5)[0] != 0:
            raise OSError("couldn't route the pin to the PWM")

    def _apply(self):
        period = int(round(1e9 / self._frequency))          # nanoseconds
        level = 1 - self._value if self._active_low else self._value
        duty = int(round(period * level))
        writes = [("period", period), ("duty_cycle", duty)]
        if period < self._duty:                             # the kernel rejects duty > period at any moment
            writes.reverse()
        for name, number in writes:
            _write(os.path.join(self._dir, name), number)
        self._duty = duty

    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, value):
        self._value = value
        self._apply()

    @property
    def frequency(self):
        return self._frequency

    @frequency.setter
    def frequency(self, frequency):
        self._frequency = frequency
        self._apply()

    def off(self):
        self.value = 0

    def close(self):
        pass        # left running at the quiet level, so the buzzer stays silent


def _make_device(pin, active_low):
    if pin in HW_PINS and os.path.isdir(PWM_CHIP):
        try:
            return HardwarePWM(pin, active_low)
        except (OSError, ValueError):
            pass    # fall back to software PWM
    from gpiozero import PWMOutputDevice
    return PWMOutputDevice(pin, active_high=not active_low, initial_value=0, frequency=DEFAULT_TONE)


class Buzzer:
    def __init__(self, pin=None, device_factory=_make_device):
        self.pin = _saved_pin() if pin is None else pin
        self._factory = device_factory
        self.active_low = bool(config.get_setting("buzzer_active_low", True))
        self.passive = bool(config.get_setting("buzzer_passive", True))
        self.track_enabled = bool(config.get_setting("tracking_beep", False))
        self.track_tone = _saved_tone()
        self._feed = (None, 0.0)     # (signal level or None, when) from the tracking screen
        self._retry_at = 0.0
        self.error = ""
        self.playing = None          # name of the pattern being played, or None
        self.driving = None          # LOW / HIGH while a raw level is being held
        self.reading = None          # what the pin actually read back during it
        self.mismatches = 0          # raw-level steps where the pin didn't follow
        self.readings = 0
        self._device = None
        self._thread = None
        self._cancel = threading.Event()
        self._lock = threading.RLock()

    # --- device ---
    def open(self):
        """Claims the pin and drives it silent. Returns True if usable;
        otherwise self.error says why. Safe to call repeatedly."""
        with self._lock:
            if self._device is not None:
                return True
            try:
                self._device = self._factory(self.pin, self.active_low)
                self.error = ""
                return True
            except ImportError:
                self.error = "GPIO library missing. Run: sudo apt install python3-gpiozero python3-lgpio"
            except Exception as e:
                self.error = f"Can't use GPIO{self.pin}: {str(e) or e.__class__.__name__}"
            return False

    def _release(self):
        if self._device is not None:
            try:
                self._device.off()
                self._device.close()
            except Exception:
                pass
            self._device = None

    @property
    def library(self):
        """"Hardware PWM", or which software backend gpiozero picked, e.g. "LGPIO"."""
        if isinstance(self._device, HardwarePWM):
            return self._device.library
        factory = getattr(self._device, "pin_factory", None)
        return type(factory).__name__.replace("Factory", "") + " (software)" if factory else ""

    def configure(self, active_low=None, passive=None):
        """Changes trigger level / type, saves the choice, and re-opens the pin."""
        self.stop()
        with self._lock:
            if passive is not None:
                self.passive = bool(passive)
            if active_low is not None and bool(active_low) != self.active_low:
                self.active_low = bool(active_low)
                self._release()
            try:
                config.save_setting("buzzer_active_low", self.active_low)
                config.save_setting("buzzer_passive", self.passive)
            except OSError as e:
                self.error = f"Couldn't save the choice: {e}"
                return False
            return self.open()

    def set_pin(self, pin):
        """Moves the buzzer signal to another GPIO (BCM number), saves the
        choice and opens it. The old pin is left at the quiet level, so a
        buzzer whose wire hasn't been moved yet stays silent."""
        if pin not in PINS:
            return False
        if pin == self.pin:
            return self.open()
        self.close()
        with self._lock:
            self.pin = pin
            self.driving = self.reading = None
            self.mismatches = self.readings = 0
            try:
                config.save_setting("buzzer_pin", pin)
            except OSError as e:
                self.error = f"Couldn't save the choice: {e}"
                return False
            return self.open()

    def _sound(self, freq, sweep):
        dev = self._device
        if freq in (LOW, HIGH):
            # value 1 means "sounding", which is electrically low on a low-trigger setup
            dev.value = 1 if (freq == LOW) == self.active_low else 0
            return
        dev.value = 0
        if freq is None:
            return
        if self.passive or sweep:     # the tone test always sends a square wave: that's how you tell the types apart
            dev.frequency = freq
            dev.value = 0.5
        else:
            dev.value = 1

    # --- playback ---
    def play(self, pattern, name="beep", sweep=False):
        """Starts a pattern, replacing whatever is playing. Returns False if the pin can't be used."""
        self.stop()
        if not self.open():
            return False
        self._cancel = threading.Event()
        self.driving = self.reading = None
        self.mismatches = self.readings = 0
        self.playing = name
        self._thread = threading.Thread(target=self._run, args=(pattern, self._cancel, sweep), daemon=True)
        self._thread.start()
        return True

    def _run(self, pattern, cancel, sweep):
        try:
            last = 0
            for freq, seconds in pattern:
                if cancel.is_set():
                    break
                if freq is not None or last is not None:   # don't rewrite the pin all through a silence
                    self._sound(freq, sweep)
                last = freq
                if freq in (LOW, HIGH):
                    self.driving = freq
                    self.reading = read_level(self.pin)
                    if self.reading:
                        self.readings += 1
                        self.mismatches += self.reading != freq
                if cancel.wait(seconds):
                    break
        except Exception as e:
            self.error = f"Buzzer error: {e}"
        finally:
            try:
                self._device.value = 0
            except Exception:
                pass
            if self._cancel is cancel:
                self.playing = self.driving = None

    # --- tracking beeps ---
    def set_tracking(self, enabled=None, tone=None):
        """Turns tracking beeps on/off and/or picks their tone; saved."""
        if enabled is not None:
            self.track_enabled = bool(enabled)
            self._retry_at = 0.0
            if not self.track_enabled:
                self.stop_tracking()
        if tone is not None and any(tone == key for key, _, _ in TRACK_TONES):
            self.track_tone = tone
        try:
            config.save_setting("tracking_beep", self.track_enabled)
            config.save_setting("track_tone", self.track_tone)
        except OSError as e:
            self.error = f"Couldn't save the choice: {e}"

    def track(self, rssi, floor, ceiling):
        """Call every frame while a tracking screen is showing: rssi is the
        latest reading, or None if the target isn't being heard. Beeps get
        faster (and, on "rising", higher) as it nears `ceiling`. Stops by
        itself shortly after the calls stop."""
        if not self.track_enabled:
            self.stop_tracking()
            return False
        now = time.monotonic()
        self._feed = (None if rssi is None else strength(rssi, floor, ceiling), now)
        if self.playing != "track":
            if now < self._retry_at:
                return False
            if not self.play(self._track_steps(), "track"):
                self._retry_at = now + 5     # no buzzer: don't hammer the pin every frame
                return False
        return True

    def stop_tracking(self):
        if self.playing == "track":
            self.stop()

    def _track_steps(self):
        fresh = lambda: time.monotonic() - self._feed[1] < TRACK_STALE
        while fresh():
            level = self._feed[0]
            yield beep_freq(self.track_tone, level or 0), BEEP_LEN
            started = time.monotonic()
            while fresh():
                level = self._feed[0]
                if time.monotonic() - started >= (LOST_GAP if level is None else beep_gap(level)):
                    break
                yield None, SLICE

    def stop(self):
        self._cancel.set()
        thread, self._thread = self._thread, None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=5)
        self.playing = self.driving = None

    def close(self):
        """Call on exit. Releasing the pin returns it to an input, which a
        low-trigger module hears as "on" - so leave it driven to its idle level."""
        self.stop()
        with self._lock:
            used = self._device is not None
            self._release()
            if used:
                system.run(["pinctrl", "set", str(self.pin), "op", "dh" if self.active_low else "dl"], timeout=5)


_shared = None

def shared():
    """The app-wide buzzer instance."""
    global _shared
    if _shared is None:
        _shared = Buzzer()
    return _shared
