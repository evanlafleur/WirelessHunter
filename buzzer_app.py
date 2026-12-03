# --- buzzer_app.py ---
# "Buzzer" app: set up and try out the buzzer (see buzzer.py) - a single
# beep, beeps at three speeds, a metal-detector style demo, fixed tones, a
# rising/falling tone sweep, and a wiring check that holds the pin low and
# high and reads it back. Leaving the app silences it.

import pygame

import buzzer
import config
import theme
from theme import BG, BLUE, FILL, LABEL, LABEL2, LABEL3, GREEN, ORANGE, RED, MARGIN, font
from widgets import (Gesture, draw_button, draw_nav_bar, draw_section_header, draw_segmented, nav_left_rect,
                     segmented_index, text, wrap_text)

W, H = config.SCREEN_SIZE
FULL = W - 2 * MARGIN
BUTTON_H = 54

TRIGGER_RECT = pygame.Rect(MARGIN + 110, 144, FULL - 110, 40)
TYPE_RECT = pygame.Rect(MARGIN + 110, 194, FULL - 110, 40)

def _row(y, count=1, height=BUTTON_H, gap=10):
    width = (FULL - gap * (count - 1)) // count
    return [pygame.Rect(MARGIN + i * (width + gap), y, width, height) for i in range(count)]

def buttons():
    """{id: (rect, label)} for every test button."""
    out = {"beep": (_row(278)[0], "Single Beep")}
    for rect, key in zip(_row(342, 3), ("slow", "medium", "fast")):
        out[key] = (rect, key.capitalize())
    out["approach"] = (_row(406)[0], "Metal Detector Demo")
    for rect, (key, label) in zip(_row(500, 3), (("low", "Low"), ("mid", "Mid"), ("high", "High"))):
        out[key] = (rect, label)
    out["sweep"] = (_row(564)[0], "Tone Shift")
    out["wiring"] = (_row(628)[0], "Wiring Check")
    out["stop"] = (pygame.Rect(MARGIN, H - 60 - 20, FULL, 60), "Stop")
    return out


class BuzzerApp:
    def __init__(self, on_home=None, device=None):
        pygame.init()
        self.screen = pygame.Surface(config.SCREEN_SIZE)
        self.on_home = on_home
        self.gesture = Gesture()
        self._device = device
        self._checked = False       # a wiring check has been run, so its verdict can be shown

    @property
    def buzzer(self):
        return self._device or buzzer.shared()

    def on_enter(self):
        self._checked = False
        self.buzzer.open()

    def _leave(self):
        self.buzzer.stop()
        if self.on_home:
            self.on_home()

    # --- touch handling ---
    def touch_down(self, x, y):
        self.gesture.down(x, y)

    def touch_drag(self, x, y):
        self.gesture.move(x, y)

    def touch_up(self, x, y):
        kind, _ = self.gesture.up(x, y)
        if kind == "tap":
            self._tap(x, y)

    def _run(self, key):
        b = self.buzzer
        if key == "stop":
            b.stop()
        elif key == "beep":
            b.play(buzzer.single_beep(), key)
        elif key in buzzer.SPEEDS:
            b.play(buzzer.repeated(buzzer.SPEEDS[key]), key)
        elif key == "approach":
            b.play(buzzer.approach(), key)
        elif key == "sweep":
            b.play(buzzer.tone_sweep(), key, sweep=True)
        elif key == "wiring":
            self._checked = b.play(buzzer.wiring_check(), key)
        else:
            freq = {"low": buzzer.LOW_TONE, "mid": buzzer.MID_TONE, "high": buzzer.HIGH_TONE}[key]
            b.play(buzzer.single_beep(freq, 0.7), key, sweep=True)

    def _tap(self, x, y):
        if nav_left_rect().collidepoint(x, y):
            self._leave()
            return
        idx = segmented_index(TRIGGER_RECT, 2, x, y)
        if idx is not None:
            self.buzzer.configure(active_low=(idx == 0))
            return
        idx = segmented_index(TYPE_RECT, 2, x, y)
        if idx is not None:
            self.buzzer.configure(passive=(idx == 0))
            return
        for key, (rect, _) in buttons().items():
            if rect.collidepoint(x, y):
                self._run(key)
                return

    def _wiring_line(self):
        """(message, color) shown under the Wiring Check button."""
        b = self.buzzer
        if b.playing == "wiring" and b.driving:
            read = f"pin reads {b.reading.upper()}" if b.reading else "can't read it back"
            return f"Driving {b.driving.upper()}  ·  {read}", ORANGE
        if self._checked and not b.playing and b.readings:
            if b.mismatches:
                return "The pin didn't follow: something is holding or shorting it.", RED
            return "The pin switched correctly. No sound? Check the module and wires.", GREEN
        return "Silent? Run Wiring Check: it should sound on LOW or HIGH.", LABEL3

    # --- drawing ---
    def draw(self):
        surface = self.screen
        surface.fill(BG)
        b = self.buzzer
        pressed = self.gesture.pressed
        draw_nav_bar(surface, "Buzzer", left="Home", pressed=pressed)

        if b.error:
            lines, color = wrap_text(font(theme.FOOTNOTE), b.error, FULL - 16)[:3], RED
        else:
            status = "Playing…" if b.playing else "Ready"
            where = f"GPIO{b.pin}" + (" (physical pin 12)" if b.pin == 18 else "")
            lines, color = [f"{status}  ·  {where}"], GREEN if b.playing else LABEL2
            if b.library:
                lines.append(f"GPIO library: {b.library}")
        for i, line in enumerate(lines):
            text(surface, line, font(theme.FOOTNOTE), color, (MARGIN + 8, 76 + i * 19), "topleft")

        text(surface, "Trigger", font(theme.SUBHEAD), LABEL, (MARGIN + 8, TRIGGER_RECT.centery), "midleft")
        draw_segmented(surface, TRIGGER_RECT, ["Low", "High"], 0 if b.active_low else 1)
        text(surface, "Type", font(theme.SUBHEAD), LABEL, (MARGIN + 8, TYPE_RECT.centery), "midleft")
        draw_segmented(surface, TYPE_RECT, ["Passive", "Active"], 0 if b.passive else 1)

        draw_section_header(surface, "Beeps", 252)
        draw_section_header(surface, "Tones", 474)
        for key, (rect, label) in buttons().items():
            held = bool(pressed and rect.collidepoint(pressed))
            if key == "stop":
                draw_button(surface, rect, label, RED, pressed=held, enabled=bool(b.playing))
            elif b.playing == key:
                draw_button(surface, rect, label, BLUE, pressed=held, size=theme.SUBHEAD + 1)
            else:
                draw_button(surface, rect, label, FILL, pressed=held,
                            text_color=ORANGE if key == "wiring" else BLUE, size=theme.SUBHEAD + 1)

        message, color = self._wiring_line()
        text(surface, message, font(theme.CAPTION + 1), color, (W // 2, 692), "midtop")
