# --- buzzer_app.py ---
# "Buzzer" app: set up and try out the buzzer (see buzzer.py) - a single
# beep, beeps at three speeds, a metal-detector style demo, fixed tones, a
# rising/falling tone sweep, and a wiring check that holds the pin low and
# high and reads it back. Leaving the app silences it.

import pygame

import buzzer
import config
import theme
from theme import BG, BLUE, CELL, CELL_PRESSED, FILL, LABEL, LABEL2, LABEL3, GREEN, ORANGE, RED, MARGIN, font
from icons import draw_glyph
from widgets import (Gesture, aa_rrect, draw_button, draw_nav_bar, draw_section_header, draw_segmented, draw_switch, nav_left_rect, switch_rect,
                     segmented_index, text, wrap_text)

W, H = config.SCREEN_SIZE
FULL = W - 2 * MARGIN
BUTTON_H = 46

TRIGGER_RECT = pygame.Rect(MARGIN + 110, 144, FULL - 110, 40)
TYPE_RECT = pygame.Rect(MARGIN + 110, 194, FULL - 110, 40)

TRACK_RECT = pygame.Rect(MARGIN, 240, FULL, 48)     # opens the tracking-sound page
SOUND_CARD = pygame.Rect(MARGIN, 80, FULL, 64)       # on that page: the on/off switch

def tone_rects():
    return {key: pygame.Rect(MARGIN, 190 + i * 64, FULL, 56) for i, (key, _, _) in enumerate(buzzer.TRACK_TONES)}

PIN_RECT = pygame.Rect(MARGIN, 72, FULL, 60)     # tap to change the pin
PICKER_ORDER = sorted(buzzer.PINS, key=buzzer.PINS.get)   # as they sit on the header

def pin_rects():
    """{bcm pin: rect} for the picker grid."""
    width = (FULL - 20) // 3
    return {pin: pygame.Rect(MARGIN + (i % 3) * (width + 10), 130 + (i // 3) * 80, width, 70)
            for i, pin in enumerate(PICKER_ORDER)}

def _row(y, count=1, height=BUTTON_H, gap=10):
    width = (FULL - gap * (count - 1)) // count
    return [pygame.Rect(MARGIN + i * (width + gap), y, width, height) for i in range(count)]

def buttons():
    """{id: (rect, label)} for every test button."""
    out = {"beep": (_row(322)[0], "Single Beep")}
    for rect, key in zip(_row(376, 3), ("slow", "medium", "fast")):
        out[key] = (rect, key.capitalize())
    out["approach"] = (_row(430)[0], "Metal Detector Demo")
    for rect, (key, label) in zip(_row(512, 3), (("low", "Low"), ("mid", "Mid"), ("high", "High"))):
        out[key] = (rect, label)
    out["sweep"] = (_row(566)[0], "Tone Shift")
    out["wiring"] = (_row(620)[0], "Wiring Check")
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
        self.picking = False        # showing the pin picker
        self.sound_page = False     # showing the tracking-sound settings

    @property
    def buzzer(self):
        return self._device or buzzer.shared()

    def on_enter(self):
        self._checked = False
        self.picking = False
        self.sound_page = False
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
        if self.picking:
            self._tap_picker(x, y)
            return
        if self.sound_page:
            self._tap_sound(x, y)
            return
        if nav_left_rect().collidepoint(x, y):
            self._leave()
            return
        if TRACK_RECT.collidepoint(x, y):
            self.buzzer.stop()
            self.sound_page = True
            return
        if PIN_RECT.collidepoint(x, y):
            self.buzzer.stop()
            self.picking = True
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

    def _tap_picker(self, x, y):
        if nav_left_rect().collidepoint(x, y):
            self.picking = False
            return
        for pin, rect in pin_rects().items():
            if rect.collidepoint(x, y):
                self.buzzer.set_pin(pin)
                self._checked = False
                self.picking = False
                return

    def _draw_picker(self, surface):
        b = self.buzzer
        pressed = self.gesture.pressed
        draw_nav_bar(surface, "Signal Pin", left="Buzzer", pressed=pressed)
        text(surface, "Pick the pin your buzzer's I/O wire is on.", font(theme.FOOTNOTE + 1), LABEL2,
             (W // 2, 88), "midtop")
        for pin, rect in pin_rects().items():
            selected = pin == b.pin
            held = bool(pressed and rect.collidepoint(pressed))
            aa_rrect(surface, rect, BLUE if selected else (CELL_PRESSED if held else CELL), 12)
            text(surface, f"Pin {buzzer.PINS[pin]}", font(theme.BODY, "semibold"), LABEL,
                 (rect.centerx, rect.y + 24), "center")
            text(surface, f"GPIO{pin}", font(theme.FOOTNOTE), LABEL if selected else LABEL2,
                 (rect.centerx, rect.y + 49), "center")
        notes = ("Cleanest tone: pins 12, 32, 33 or 35 (hardware PWM).",
                 "To stop a boot-time beep (low trigger), add to config.txt:",
                 f"gpio={b.pin}=op,dh")
        for i, line in enumerate(notes):
            text(surface, line, font(theme.FOOTNOTE), LABEL3 if i < 2 else LABEL2, (W // 2, 632 + i * 24), "midtop")

    def _tap_sound(self, x, y):
        b = self.buzzer
        if nav_left_rect().collidepoint(x, y):
            b.stop()
            self.sound_page = False
        elif SOUND_CARD.collidepoint(x, y):
            b.stop()
            b.set_tracking(enabled=not b.track_enabled)
        else:
            for key, rect in tone_rects().items():
                if rect.collidepoint(x, y):
                    b.set_tracking(tone=key)
                    b.play(buzzer.tone_preview(key), "preview")

    def _draw_sound(self, surface):
        b = self.buzzer
        pressed = self.gesture.pressed
        draw_nav_bar(surface, "Tracking Sound", left="Buzzer", pressed=pressed)
        aa_rrect(surface, SOUND_CARD, CELL, 12)
        text(surface, "Beep while tracking", font(theme.BODY), LABEL, (SOUND_CARD.x + 14, SOUND_CARD.centery), "midleft")
        draw_switch(surface, switch_rect(SOUND_CARD.centery).move(-12, 0), b.track_enabled)
        draw_section_header(surface, "Tone", 164)
        for key, label, detail in buzzer.TRACK_TONES:
            rect = tone_rects()[key]
            aa_rrect(surface, rect, CELL_PRESSED if pressed and rect.collidepoint(pressed) else CELL, 12)
            text(surface, label, font(theme.BODY), LABEL, (rect.x + 14, rect.centery), "midleft")
            text(surface, detail, font(theme.FOOTNOTE), LABEL2, (rect.right - 48, rect.centery), "midright")
            if key == b.track_tone:
                draw_glyph(surface, "check", (rect.right - 24, rect.centery), 22, BLUE)
        notes = ["Tap a tone to hear it. Beeps speed up as the signal", "gets stronger, and tick slowly if it's lost."]
        if not b.passive:
            notes += ["Type is set to Active: the pitch is fixed,", "so only the beep speed changes."]
        for i, line in enumerate(notes):
            text(surface, line, font(theme.FOOTNOTE), LABEL3 if i < 2 else ORANGE, (W // 2, 590 + i * 22), "midtop")
        if b.error:
            for i, line in enumerate(wrap_text(font(theme.CAPTION), b.error, FULL)[:2]):
                text(surface, line, font(theme.CAPTION), RED, (W // 2, 700 + i * 16), "midtop")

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
        if self.picking:
            self._draw_picker(surface)
            return
        if self.sound_page:
            self._draw_sound(surface)
            return
        draw_nav_bar(surface, "Buzzer", left="Home", pressed=pressed)

        # pin card: shows where the signal wire should be, tap to change it
        aa_rrect(surface, PIN_RECT, CELL_PRESSED if pressed and PIN_RECT.collidepoint(pressed) else CELL, 12)
        physical = f"  ·  physical pin {buzzer.PINS[b.pin]}" if b.pin in buzzer.PINS else ""
        text(surface, f"GPIO{b.pin}{physical}", font(theme.SUBHEAD, "semibold"), LABEL,
             (PIN_RECT.x + 14, PIN_RECT.y + 18), "midleft")
        if not b.error:
            status = ("Playing…" if b.playing else "Ready") + (f"  ·  {b.library}" if b.library else "")
            text(surface, status, font(theme.FOOTNOTE), GREEN if b.playing else LABEL2,
                 (PIN_RECT.x + 14, PIN_RECT.y + 42), "midleft")
        else:
            text(surface, "Can't use this pin - details below", font(theme.FOOTNOTE), RED,
                 (PIN_RECT.x + 14, PIN_RECT.y + 42), "midleft")
        text(surface, "Change", font(theme.FOOTNOTE + 1), BLUE, (PIN_RECT.right - 34, PIN_RECT.centery), "midright")
        draw_glyph(surface, "chevron_right", (PIN_RECT.right - 18, PIN_RECT.centery), 16, BLUE)

        text(surface, "Trigger", font(theme.SUBHEAD), LABEL, (MARGIN + 8, TRIGGER_RECT.centery), "midleft")
        draw_segmented(surface, TRIGGER_RECT, ["Low", "High"], 0 if b.active_low else 1)
        text(surface, "Type", font(theme.SUBHEAD), LABEL, (MARGIN + 8, TYPE_RECT.centery), "midleft")
        draw_segmented(surface, TYPE_RECT, ["Passive", "Active"], 0 if b.passive else 1)

        aa_rrect(surface, TRACK_RECT, CELL_PRESSED if pressed and TRACK_RECT.collidepoint(pressed) else CELL, 12)
        text(surface, "Tracking Sound", font(theme.SUBHEAD, "semibold"), LABEL, (TRACK_RECT.x + 14, TRACK_RECT.centery), "midleft")
        tone = next(label for key, label, _ in buzzer.TRACK_TONES if key == b.track_tone)
        text(surface, f"On  ·  {tone}" if b.track_enabled else "Off", font(theme.FOOTNOTE + 1), LABEL2,
             (TRACK_RECT.right - 34, TRACK_RECT.centery), "midright")
        draw_glyph(surface, "chevron_right", (TRACK_RECT.right - 18, TRACK_RECT.centery), 16, LABEL3)

        draw_section_header(surface, "Beeps", 300)
        draw_section_header(surface, "Tones", 490)
        for key, (rect, label) in buttons().items():
            held = bool(pressed and rect.collidepoint(pressed))
            if key == "stop":
                draw_button(surface, rect, label, RED, pressed=held, enabled=bool(b.playing))
            elif b.playing == key:
                draw_button(surface, rect, label, BLUE, pressed=held, size=theme.SUBHEAD + 1)
            else:
                draw_button(surface, rect, label, FILL, pressed=held,
                            text_color=ORANGE if key == "wiring" else BLUE, size=theme.SUBHEAD + 1)

        if b.error:     # takes the wiring line's place and the gap above Stop
            for i, line in enumerate(wrap_text(font(theme.CAPTION), b.error, FULL)[:2]):
                text(surface, line, font(theme.CAPTION), RED, (W // 2, 678 + i * 16), "midtop")
        else:
            message, color = self._wiring_line()
            text(surface, message, font(theme.CAPTION + 1), color, (W // 2, 682), "midtop")
