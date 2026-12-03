# --- direction_app.py ---
# "Direction" app: a guided turn-on-the-spot direction finder needing no
# extra hardware (see direction.py for the idea and the maths).
#   pick       choose a network
#   ready      instructions, turn time, pace beeps, Start
#   countdown  face the way you want to call "ahead"
#   turning    a pacing needle goes round once; every beacon is recorded
#   result     arrow, confidence, and the readings around the circle

import math
import time

import pygame

import buzzer
import config
import direction
import theme
from theme import (BG, CELL, FILL, LABEL, LABEL2, LABEL3, BLUE, GREEN, ORANGE, RED, MARGIN, CARD_RADIUS, font)
from icons import draw_glyph
from ui import row_detail
from widgets import (Gesture, ListView, aa_circle, aa_rrect, draw_button, draw_cell, draw_nav_bar,
                     draw_segmented, draw_switch, fit_text, nav_height, nav_left_rect, segmented_index,
                     signal_level, switch_rect, text, wrap_text)

W, H = config.SCREEN_SIZE
ROW_H = 80
DURATIONS = (20, 30, 45)      # seconds for one full turn
COUNTDOWN = 3
DIAL_R = 160
CENTER = (W // 2, 392)

DURATION_RECT = pygame.Rect(MARGIN, 548, W - 2 * MARGIN, 44)
PACE_CARD = pygame.Rect(MARGIN, 608, W - 2 * MARGIN, 60)

def button_rect():
    return pygame.Rect(MARGIN, H - 60 - 28, W - 2 * MARGIN, 60)

def _saved_duration():
    value = config.get_setting("turn_seconds", 30)
    return value if value in DURATIONS else 30

def _marks(count):
    return [(2000, 0.06), (None, 0.1)] * count

def _point(angle, radius):
    rad = math.radians(angle)
    return (CENTER[0] + radius * math.sin(rad), CENTER[1] - radius * math.cos(rad))


class DirectionApp:
    def __init__(self, on_home=None, on_lock_channel=None, on_unlock_channel=None):
        pygame.init()
        self.screen = pygame.Surface(config.SCREEN_SIZE)
        self.on_home = on_home
        self.on_lock_channel = on_lock_channel
        self.on_unlock_channel = on_unlock_channel
        self.readings_since = None     # fn(bssid, t) -> [(time, rssi)] newer than t
        self.live_signal = None        # fn(bssid) -> rssi now or None
        self.clock = time.time         # same clock the beacon timestamps use
        self.gesture = Gesture()
        self.list = ListView(ROW_H, top=nav_height(large=True))
        self.networks = []
        self.state = "pick"
        self.target = None
        self.duration = _saved_duration()
        self.pace = bool(config.get_setting("pace_beep", True))
        self.samples = []              # [(angle, rssi)] from the current turn
        self.result = None
        self._start = 0.0
        self._seen = 0.0
        self._quarter = 0
        self._dial = None

    # --- lifecycle ---
    def on_enter(self):
        self._release()
        self.list.scroll = 0.0

    def set_networks(self, networks):
        self.networks = [n for n in networks if n.get("channel") and n.get("alive")]

    def _release(self):
        """Back to picking a target: channel hopping resumes."""
        if self.target is not None and self.on_unlock_channel:
            self.on_unlock_channel()
        self.target = None
        self.state = "pick"
        buzzer.shared().stop()

    def _choose(self, network):
        self.target = network
        self.state = "ready"
        if self.on_lock_channel:
            self.on_lock_channel(network["channel"])

    def _beep(self, pattern):
        if self.pace:
            buzzer.shared().play(pattern, "pace")

    def _begin(self):
        self.state = "countdown"
        self.samples = []
        self.result = None
        self._start = self.clock() + COUNTDOWN       # when the turn itself starts
        self._quarter = 0
        self._beep(_marks(1))

    def update(self):
        now = self.clock()
        if self.state == "countdown" and now >= self._start:
            self.state = "turning"
            self._seen = self._start
            self._beep([(2600, 0.25)])
        if self.state != "turning":
            return
        end = self._start + self.duration
        if self.readings_since:
            for t, rssi in self.readings_since(self.target["bssid"], self._seen):
                self._seen = max(self._seen, t)
                if t <= end:
                    self.samples.append(((t - self._start) / self.duration * 360, rssi))
        quarter = int((now - self._start) / (self.duration / 4))
        if quarter > self._quarter and quarter < 4:
            self._quarter = quarter
            self._beep(_marks(quarter))              # 1, 2, 3 pips at each quarter turn
        if now >= end:
            self.result = direction.estimate(self.samples)
            self.state = "result"
            self._beep([(1500, 0.12), (None, 0.06), (2700, 0.4)])

    # --- touch handling ---
    def touch_down(self, x, y):
        self.gesture.down(x, y)

    def touch_drag(self, x, y):
        _, dy = self.gesture.move(x, y)
        if dy and self.state == "pick":
            self.list.drag(dy, len(self.networks))

    def touch_up(self, x, y):
        kind, velocity = self.gesture.up(x, y)
        if kind == "drag" and self.state == "pick":
            self.list.fling(velocity[1])
        elif kind == "tap":
            self._tap(x, y)

    def _tap(self, x, y):
        back = nav_left_rect().collidepoint(x, y)
        if self.state == "pick":
            if back:
                self._release()
                if self.on_home:
                    self.on_home()
                return
            idx = self.list.index_at(x, y, len(self.networks))
            if idx is not None:
                self._choose(self.networks[idx])
        elif self.state == "ready":
            if back:
                self._release()
            elif button_rect().collidepoint(x, y):
                self._begin()
            elif PACE_CARD.collidepoint(x, y):
                self.pace = not self.pace
                config.save_setting("pace_beep", self.pace)
                if not self.pace:
                    buzzer.shared().stop()
            else:
                idx = segmented_index(DURATION_RECT, len(DURATIONS), x, y)
                if idx is not None:
                    self.duration = DURATIONS[idx]
                    config.save_setting("turn_seconds", self.duration)
        elif self.state in ("countdown", "turning"):
            if back or button_rect().collidepoint(x, y):
                buzzer.shared().stop()
                self.state = "ready"
        elif self.state == "result":
            if back:
                self._release()
            elif button_rect().collidepoint(x, y):
                self.state = "ready"

    # --- drawing ---
    def draw(self):
        self.update()
        s = self.screen
        s.fill(BG)
        getattr(self, "_draw_" + self.state)(s, self.gesture.pressed)

    def _draw_pick(self, s, pressed):
        self.list.update(len(self.networks))
        self.list.begin_clip(s)
        for i in self.list.visible_range(len(self.networks)):
            n = self.networks[i]
            rect = self.list.row_rect(i)
            draw_cell(s, rect, pressed=bool(pressed and rect.collidepoint(pressed) and self.list.contains(pressed)),
                      sep_x=68, color=BG)
            level, color = signal_level(n["rssi"])
            draw_glyph(s, "wifi", (MARGIN + 18, rect.centery), 34, color, level)
            name = n["ssid"] or "Hidden Network"
            text(s, fit_text(font(theme.BODY, "medium"), name, W - 68 - 120), font(theme.BODY, "medium"),
                 LABEL if n["ssid"] else LABEL3, (68, rect.centery - 12), "midleft")
            text(s, row_detail(n, 300), font(theme.FOOTNOTE), LABEL2, (68, rect.centery + 15), "midleft")
            text(s, f"{n['rssi']} dBm", font(theme.SUBHEAD, "medium"), LABEL, (W - MARGIN, rect.centery - 12), "midright")
        if not self.networks:
            text(s, "Waiting for networks…", font(theme.SUBHEAD), LABEL2, (W // 2, self.list.top + 70), "midtop")
        self.list.end_clip(s)
        self.list.draw_scrollbar(s, len(self.networks))
        draw_nav_bar(s, "Direction", left="Home", large=True, pressed=pressed)
        text(s, "Pick a target", font(theme.FOOTNOTE), LABEL2,
             (W - MARGIN, theme.NAV_H + theme.LARGE_TITLE_H - 14), "midright")

    def _title(self, s, back, pressed):
        draw_nav_bar(s, "Direction", left=back, pressed=pressed)
        name = self.target["ssid"] or "Hidden Network"
        text(s, fit_text(font(theme.BODY, "semibold"), name, W - 2 * MARGIN), font(theme.BODY, "semibold"), LABEL,
             (W // 2, 84), "midtop")
        rssi = self.live_signal(self.target["bssid"]) if self.live_signal else None
        line = f"Channel {self.target['channel']}  ·  " + (f"{rssi} dBm now" if rssi is not None else "no signal right now")
        text(s, line, font(theme.FOOTNOTE), LABEL2, (W // 2, 118), "midtop")

    def _draw_ready(self, s, pressed):
        self._title(s, "Targets", pressed)
        card = pygame.Rect(MARGIN, 156, W - 2 * MARGIN, 366)
        aa_rrect(s, card, CELL, CARD_RADIUS)
        steps = ("Hold the device flat against your chest, antennas close to you.",
                 "Face any direction and tap Start. That direction is \"ahead\".",
                 "Turn to your right, one full circle on the spot, keeping pace with the needle.",
                 "Finish facing the way you started. The arrow shows where to look.")
        y = card.y + 18
        for number, step in enumerate(steps, 1):
            aa_circle(s, (card.x + 28, y + 12), 13, BLUE)
            text(s, str(number), font(theme.FOOTNOTE, "semibold"), LABEL, (card.x + 28, y + 12), "center")
            lines = wrap_text(font(theme.SUBHEAD), step, card.w - 72)
            for i, line in enumerate(lines):
                text(s, line, font(theme.SUBHEAD), LABEL, (card.x + 54, y + i * 24), "topleft")
            y += len(lines) * 24 + 18
        text(s, "TIME FOR ONE TURN", font(theme.CAPTION, "medium"), LABEL2, (MARGIN + 8, 528), "topleft")
        draw_segmented(s, DURATION_RECT, [f"{d} s" for d in DURATIONS], DURATIONS.index(self.duration))
        aa_rrect(s, PACE_CARD, CELL, CARD_RADIUS)
        text(s, "Pace beeps", font(theme.BODY), LABEL, (PACE_CARD.x + 14, PACE_CARD.centery), "midleft")
        draw_switch(s, switch_rect(PACE_CARD.centery).move(-12, 0), self.pace)
        rect = button_rect()
        draw_button(s, rect, "Start", BLUE, pressed=bool(pressed and rect.collidepoint(pressed)))

    def _dial_base(self):
        """The empty compass face, composed once (large smooth circles are slow to blend on the Pi)."""
        if self._dial is None:
            size = DIAL_R * 2 + 4
            face = pygame.Surface((size, size), 0, 32)
            face.fill(BG)
            mid = (size // 2, size // 2)
            aa_circle(face, mid, DIAL_R, CELL)
            for r in (DIAL_R * 2 // 3, DIAL_R // 3):
                pygame.draw.circle(face, FILL, mid, r, 1)
            pygame.draw.line(face, FILL, (mid[0] - DIAL_R, mid[1]), (mid[0] + DIAL_R, mid[1]))
            pygame.draw.line(face, FILL, (mid[0], mid[1] - DIAL_R), (mid[0], mid[1] + DIAL_R))
            self._dial = face
        return self._dial

    def _draw_dial(self, s, points):
        face = self._dial_base()
        s.blit(face, face.get_rect(center=CENTER))
        text(s, "start", font(theme.CAPTION, "medium"), LABEL2, (CENTER[0], CENTER[1] - DIAL_R - 14), "center")
        if points:
            low = min(v for _, v in points)
            span = max(6.0, max(v for _, v in points) - low)
            for angle, value in points:                       # further out = stronger
                p = _point(angle, DIAL_R * (0.2 + 0.72 * (value - low) / span))
                pygame.draw.circle(s, GREEN, (int(p[0]), int(p[1])), 5)

    def _draw_countdown(self, s, pressed):
        self._title(s, "Cancel", pressed)
        left = max(1, int(math.ceil(self._start - self.clock())))
        self._draw_dial(s, [])
        text(s, str(left), font(104, "bold"), LABEL, CENTER, "center")
        text(s, "Face your starting direction", font(theme.SUBHEAD), LABEL2, (W // 2, 600), "midtop")
        rect = button_rect()
        draw_button(s, rect, "Cancel", FILL, pressed=bool(pressed and rect.collidepoint(pressed)), text_color=RED)

    def _draw_turning(self, s, pressed):
        self._title(s, "Cancel", pressed)
        elapsed = max(0.0, min(self.duration, self.clock() - self._start))
        angle = 360 * elapsed / self.duration
        self._draw_dial(s, direction.bins(self.samples))
        tip = _point(angle, DIAL_R - 6)
        pygame.draw.line(s, BLUE, CENTER, tip, 6)
        pygame.draw.circle(s, BLUE, (int(tip[0]), int(tip[1])), 11)
        pygame.draw.circle(s, BLUE, CENTER, 9)
        text(s, "Turn right, keeping pace", font(theme.BODY, "semibold"), LABEL, (W // 2, 582), "midtop")
        text(s, f"{math.ceil(self.duration - elapsed)} s left  ·  {len(self.samples)} readings", font(theme.SUBHEAD), LABEL2,
             (W // 2, 618), "midtop")
        rect = button_rect()
        draw_button(s, rect, "Cancel", FILL, pressed=bool(pressed and rect.collidepoint(pressed)), text_color=RED)

    def _draw_result(self, s, pressed):
        self._title(s, "Targets", pressed)
        r = self.result
        found = r["quality"] is not None
        self._draw_dial(s, r["bins"])
        if found:
            color = GREEN if r["quality"] == "good" else ORANGE
            b = r["bearing"]
            head, left, right = _point(b, DIAL_R - 8), _point(b - 24, DIAL_R - 62), _point(b + 24, DIAL_R - 62)
            pygame.draw.line(s, color, CENTER, _point(b, DIAL_R - 50), 12)
            pygame.draw.polygon(s, color, [head, left, right])
            pygame.draw.circle(s, color, CENTER, 10)
            headline = direction.describe(b)
            detail = f"{r['quality'].capitalize()} confidence  ·  {r['swing']:.0f} dB difference  ·  {r['readings']} readings"
            advice = "Face that way, walk 10 to 20 steps, then sweep again."
        else:
            color, headline = LABEL2, "No clear direction"
            detail = r["reason"]
            advice = "Move a few steps, or get a clearer line to it, and retry."
        text(s, headline, font(30, "bold"), color if found else LABEL, (W // 2, 576), "midtop")
        y = 618
        for line in wrap_text(font(theme.FOOTNOTE), detail, W - 2 * MARGIN)[:2]:
            text(s, line, font(theme.FOOTNOTE), LABEL2, (W // 2, y), "midtop")
            y += 20
        for line in wrap_text(font(theme.FOOTNOTE), advice, W - 2 * MARGIN)[:2]:
            text(s, line, font(theme.FOOTNOTE), LABEL3, (W // 2, y + 4), "midtop")
            y += 20
        rect = button_rect()
        draw_button(s, rect, "Sweep Again", BLUE, pressed=bool(pressed and rect.collidepoint(pressed)))
