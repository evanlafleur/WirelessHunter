# --- settings_buzzer.py ---
# Settings > Buzzer Test: set up and try out the buzzer (see buzzer.py) -
# a single beep, beeps at three speeds, a metal-detector style demo, fixed
# tones and a rising/falling tone sweep. Leaving the screen silences it.

import pygame

import buzzer
import config
import theme
from theme import BLUE, FILL, LABEL, LABEL2, LABEL3, GREEN, RED, MARGIN, font
from widgets import (draw_button, draw_nav_bar, draw_section_header, draw_segmented, nav_left_rect,
                     segmented_index, text, wrap_text)
from settings_base import SettingsScreen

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
    out["stop"] = (pygame.Rect(MARGIN, H - 60 - 20, FULL, 60), "Stop")
    return out


class BuzzerScreen(SettingsScreen):
    def __init__(self, app, device=None):
        super().__init__(app)
        self.buzzer = device or buzzer.shared()

    def on_enter(self):
        self.buzzer.open()

    def on_exit(self):
        self.buzzer.stop()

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
        else:
            freq = {"low": buzzer.LOW_TONE, "mid": buzzer.MID_TONE, "high": buzzer.HIGH_TONE}[key]
            b.play(buzzer.single_beep(freq, 0.7), key, sweep=True)

    def tap(self, x, y):
        if nav_left_rect().collidepoint(x, y):
            self.app.pop()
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

    def draw(self, surface):
        b = self.buzzer
        pressed = self.app.pressed
        draw_nav_bar(surface, "Buzzer Test", left="Settings", pressed=pressed)

        if b.error:
            lines, color = wrap_text(font(theme.FOOTNOTE), b.error, FULL - 16)[:3], RED
        else:
            status = "Playing…" if b.playing else "Ready"
            lines, color = [f"{status}  ·  signal on GPIO{b.pin} (physical pin 12)"], GREEN if b.playing else LABEL2
            if b.pin != 18:
                lines = [f"{status}  ·  signal on GPIO{b.pin}"]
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
                draw_button(surface, rect, label, FILL, pressed=held, text_color=BLUE, size=theme.SUBHEAD + 1)

        help_lines = ("If the tone changes pitch, it's passive; if it stays the same, active.",
                      "Beeping while idle, or silent? Switch Trigger.")
        y = 628
        for sentence in help_lines:
            for line in wrap_text(font(theme.CAPTION + 1), sentence, FULL - 16)[:2]:
                text(surface, line, font(theme.CAPTION + 1), LABEL3, (W // 2, y), "midtop")
                y += 18
            y += 3
