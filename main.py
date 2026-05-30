"""
Celeste-Inspired Input Forgiveness Demo
=======================================

A small Pygame demo built to *visualize* the "input forgiveness" techniques used
in precision platformers such as Celeste. It is NOT a full game; every level is
a tiny challenge designed to make one forgiveness mechanic obvious.

Forgiveness mechanics demonstrated (toggle with F):

    1. Coyote Time          - you may still jump for a short window (0.12s)
                              AFTER walking off a ledge.
    2. Jump Buffering       - a jump pressed shortly BEFORE landing (0.12s) is
                              remembered and fires the instant you touch ground.
    3. Variable Jump Height - holding Space jumps higher than tapping it.
    4. Corner Correction    - if your head only clips the corner of a platform,
                              you are nudged sideways so you don't get stuck.

Two modes:
    * STRICT MODE       - no forgiveness at all (jump only while truly grounded).
    * FORGIVENESS MODE  - all four mechanics enabled.

Controls:
    A / D or Left / Right : move
    Space                 : jump (hold for a higher jump in Forgiveness mode)
    F                     : toggle Strict / Forgiveness
    R                     : reset current level
    N / P                 : next / previous level
    S                     : save a screenshot to ./screenshots
    Esc                   : quit

Run with:
    python main.py

Only pygame and the Python standard library are used.
"""

import os
import sys
import math
import random
from datetime import datetime

import pygame

# ---------------------------------------------------------------------------
# Configuration constants
# ---------------------------------------------------------------------------
SCREEN_W, SCREEN_H = 960, 540
FPS = 60
DT = 1.0 / FPS  # fixed time step in seconds (we run at a locked frame rate)

# Physics constants (tuned for a snappy, Celeste-ish feel)
GRAVITY = 2400.0           # pixels / second^2
MAX_FALL_SPEED = 1200.0    # terminal velocity
MOVE_SPEED = 320.0         # horizontal speed, pixels / second
JUMP_VELOCITY = -720.0     # initial upward velocity when jumping

# Forgiveness tuning (in seconds). Kept deliberately short so the demo is still
# a challenge - the point is "fairness", not "easy mode".
COYOTE_TIME = 0.12         # grace window after leaving a ledge
JUMP_BUFFER_TIME = 0.12    # how long an early jump press is remembered
# Variable jump height: if the player releases Space while still moving up,
# the upward velocity is cut by this factor (short hop instead of full jump).
JUMP_CUT_FACTOR = 0.45
# Corner correction: max horizontal pixels we may nudge the player when their
# head clips the corner of a platform.
CORNER_CORRECTION_PIXELS = 8

GOAL_BANNER_TIME = 1.1     # seconds the "goal" banner shows before auto-advance

# ----- Palette (Celeste-ish night mountain) --------------------------------
COL_SKY_TOP = (28, 22, 64)        # deep indigo
COL_SKY_BOTTOM = (74, 52, 110)    # purple-blue
COL_MOUNTAIN_FAR = (52, 44, 92)
COL_MOUNTAIN_NEAR = (38, 32, 70)
COL_STAR = (235, 235, 255)
COL_SNOW = (220, 225, 245)

COL_PLATFORM = (70, 84, 120)
COL_PLATFORM_TOP = (150, 200, 230)   # snowy highlight on top
COL_PLATFORM_SHADE = (48, 58, 88)

COL_PLAYER = (235, 96, 110)          # warm red, like Madeline
COL_PLAYER_AIR = (245, 130, 120)
COL_SCARF = (240, 180, 80)
COL_EYE = (28, 24, 38)

COL_FLAG_POLE = (225, 228, 240)
COL_FLAG = (90, 220, 150)
COL_FLAG_GOLD = (245, 205, 95)

COL_DANGER = (150, 40, 55)
COL_TEXT = (240, 242, 250)
COL_TEXT_DIM = (175, 180, 200)
COL_COYOTE = (250, 215, 90)          # yellow/green = coyote
COL_BUFFER = (130, 170, 255)         # blue/purple = buffer


# ===========================================================================
# Platform
# ===========================================================================
class Platform:
    """A solid, axis-aligned rectangle the player can stand on and collide with."""

    def __init__(self, x, y, w, h):
        self.rect = pygame.Rect(x, y, w, h)

    def draw(self, surface):
        r = self.rect
        # Body with a subtle vertical shade.
        pygame.draw.rect(surface, COL_PLATFORM, r, border_radius=5)
        pygame.draw.rect(surface, COL_PLATFORM_SHADE,
                         (r.x, r.y + r.h - 6, r.w, 6), border_radius=5)
        # Snowy top highlight so platforms read clearly against the sky.
        pygame.draw.rect(surface, COL_PLATFORM_TOP, (r.x + 2, r.y, r.w - 4, 5),
                         border_radius=3)


# ===========================================================================
# Particle  (small squares that burst out, e.g. on a buffered jump)
# ===========================================================================
class Particle:
    def __init__(self, x, y, vx, vy, life, color, size):
        self.x, self.y = x, y
        self.vx, self.vy = vx, vy
        self.life = life
        self.max_life = life
        self.color = color
        self.size = size

    def update(self, dt):
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.vy += 900.0 * dt   # a little gravity on the sparks
        self.life -= dt

    @property
    def alive(self):
        return self.life > 0

    def draw(self, surface):
        t = max(0.0, self.life / self.max_life)
        size = max(1, int(self.size * t))
        s = pygame.Surface((size, size), pygame.SRCALPHA)
        s.fill((*self.color, int(255 * t)))
        surface.blit(s, (self.x - size / 2, self.y - size / 2))


# ===========================================================================
# Popup  (short floating text near the player, e.g. "Coyote jump!")
# ===========================================================================
class Popup:
    def __init__(self, text, x, y, color, font):
        self.text = text
        self.x, self.y = x, y
        self.color = color
        self.font = font
        self.life = 0.9
        self.max_life = 0.9

    def update(self, dt):
        self.y -= 34 * dt       # drift upward
        self.life -= dt

    @property
    def alive(self):
        return self.life > 0

    def draw(self, surface):
        t = max(0.0, self.life / self.max_life)
        surf = self.font.render(self.text, True, self.color)
        surf.set_alpha(int(255 * t))
        rect = surf.get_rect(center=(self.x, self.y))
        surface.blit(surf, rect)


# ===========================================================================
# Player
# ===========================================================================
class Player:
    """
    The controllable character. Uses a pygame.Rect for collision and floats for
    sub-pixel position/velocity so movement stays smooth.

    All four forgiveness mechanics live here, in update(). The logic is
    identical regardless of which level is loaded - only the level geometry
    changes around it.
    """

    WIDTH = 26
    HEIGHT = 38

    def __init__(self, spawn_x, spawn_y):
        self.spawn = (spawn_x, spawn_y)
        self.rect = pygame.Rect(spawn_x, spawn_y, self.WIDTH, self.HEIGHT)
        self.fx = float(spawn_x)
        self.fy = float(spawn_y)
        self.vx = 0.0
        self.vy = 0.0
        self.on_ground = False
        self.facing = 1            # 1 = right, -1 = left (for drawing)

        # --- Forgiveness timers / flags (recomputed every frame) ---
        # coyote_timer counts DOWN; while > 0 a jump is still allowed after
        # leaving the ground.
        self.coyote_timer = 0.0
        # jump_buffer_timer counts DOWN; while > 0 a recent jump press is
        # remembered and will fire as soon as a jump becomes possible.
        self.jump_buffer_timer = 0.0

        # One-frame event flags consumed by the Game for popups / particles.
        self.just_jumped = False
        self.did_coyote_jump = False
        self.did_buffered_jump = False
        self.status = "Idle"

    def set_spawn(self, x, y):
        self.spawn = (x, y)
        self.reset()

    def reset(self):
        self.fx, self.fy = float(self.spawn[0]), float(self.spawn[1])
        self.rect.topleft = self.spawn
        self.vx = self.vy = 0.0
        self.on_ground = False
        self.coyote_timer = 0.0
        self.jump_buffer_timer = 0.0
        self.just_jumped = False
        self.did_coyote_jump = False
        self.did_buffered_jump = False
        self.status = "Idle"

    def _sync_rect(self):
        self.rect.x = round(self.fx)
        self.rect.y = round(self.fy)

    # -- horizontal movement + collision ------------------------------------
    def _move_horizontal(self, platforms):
        self.fx += self.vx * DT
        self._sync_rect()
        for p in platforms:
            if self.rect.colliderect(p.rect):
                if self.vx > 0:      # moving right -> hit left side of platform
                    self.rect.right = p.rect.left
                elif self.vx < 0:    # moving left -> hit right side of platform
                    self.rect.left = p.rect.right
                self.fx = float(self.rect.x)
                self.vx = 0.0

    # -- vertical movement + collision (with optional corner correction) ----
    def _move_vertical(self, platforms, corner_correction_enabled):
        self.fy += self.vy * DT
        self._sync_rect()
        self.on_ground = False

        for p in platforms:
            if not self.rect.colliderect(p.rect):
                continue

            if self.vy > 0:
                # Falling: land on top of the platform.
                self.rect.bottom = p.rect.top
                self.fy = float(self.rect.y)
                self.vy = 0.0
                self.on_ground = True

            elif self.vy < 0:
                # Moving up and we hit something with our head.
                #
                # CORNER CORRECTION:
                # It feels terrible to lose a jump because the very corner of
                # your head clipped a platform edge. If only a few pixels of
                # overlap exist near a corner, nudge the player horizontally so
                # they slip past and keep rising, instead of bonking dead.
                corrected = False
                if corner_correction_enabled:
                    overlap = self.rect.clip(p.rect)
                    if 0 < overlap.width <= CORNER_CORRECTION_PIXELS:
                        if overlap.left == p.rect.left:
                            self.rect.right = p.rect.left   # slip left
                            self.fx = float(self.rect.x)
                            corrected = True
                        elif overlap.right == p.rect.right:
                            self.rect.left = p.rect.right   # slip right
                            self.fx = float(self.rect.x)
                            corrected = True

                if not corrected:
                    self.rect.top = p.rect.bottom           # normal ceiling bonk
                    self.fy = float(self.rect.y)
                    self.vy = 0.0

    def update(self, left_held, right_held, jump_pressed, jump_released,
               platforms, forgiveness):
        """Advance the player one fixed physics step.

        Movement is driven by explicit left_held / right_held booleans (tracked
        from KEYDOWN/KEYUP events) rather than pygame.key.get_pressed(). This is
        robust even when an IME / input method is active, which can otherwise
        stop get_pressed() from reporting held letter keys like A and D.
        """
        self.just_jumped = False
        self.did_coyote_jump = False
        self.did_buffered_jump = False

        # --- horizontal input ---
        move = 0
        if left_held:
            move -= 1
        if right_held:
            move += 1
        self.vx = move * MOVE_SPEED
        if move != 0:
            self.facing = move

        # --- gravity ---
        self.vy += GRAVITY * DT
        if self.vy > MAX_FALL_SPEED:
            self.vy = MAX_FALL_SPEED

        # ===================================================================
        # JUMP BUFFERING
        # On a jump press we start a short timer instead of requiring the
        # player to be grounded at that exact instant. If a jump becomes
        # possible while the timer is still running, it fires automatically.
        # This forgives players who press jump a hair too early (e.g. just
        # before landing). In strict mode the press is only valid this frame.
        # ===================================================================
        if jump_pressed:
            self.jump_buffer_timer = JUMP_BUFFER_TIME if forgiveness else DT

        # Resolve horizontal first, then vertical (order matters for corners).
        self._move_horizontal(platforms)
        self._move_vertical(platforms, corner_correction_enabled=forgiveness)

        # ===================================================================
        # COYOTE TIME
        # Refresh the coyote timer to full while grounded; after leaving the
        # ground it counts down, leaving a tiny window in which a jump is still
        # allowed. This forgives players who press jump just after running off
        # a ledge.
        # ===================================================================
        if self.on_ground:
            self.coyote_timer = COYOTE_TIME if forgiveness else 0.0
        else:
            self.coyote_timer = max(0.0, self.coyote_timer - DT)

        self.jump_buffer_timer = max(0.0, self.jump_buffer_timer - DT)

        # --- Decide whether a jump should fire this frame ---
        if forgiveness:
            can_jump = self.on_ground or self.coyote_timer > 0.0
            wants_jump = self.jump_buffer_timer > 0.0
        else:
            # Strict mode: must be physically grounded AND have pressed this
            # very frame. No coyote, no buffer.
            can_jump = self.on_ground
            wants_jump = jump_pressed

        if can_jump and wants_jump:
            # Classify the jump for the on-screen feedback.
            if not self.on_ground:
                self.did_coyote_jump = True          # used the coyote window
            elif forgiveness and not jump_pressed:
                self.did_buffered_jump = True         # landed on a buffered press

            self.vy = JUMP_VELOCITY
            self.on_ground = False
            self.coyote_timer = 0.0
            self.jump_buffer_timer = 0.0
            self.just_jumped = True

        # ===================================================================
        # VARIABLE JUMP HEIGHT
        # If the player releases Space while still moving upward, cut the
        # remaining upward velocity. Holding Space -> tall jump; tapping it ->
        # short hop. Only active in forgiveness mode.
        # ===================================================================
        if forgiveness and jump_released and self.vy < 0:
            self.vy *= JUMP_CUT_FACTOR

        self._sync_rect()
        self._update_status(forgiveness)

    def _update_status(self, forgiveness):
        if self.did_buffered_jump:
            self.status = "Buffered jump!"
        elif self.did_coyote_jump:
            self.status = "Coyote jump!"
        elif self.just_jumped:
            self.status = "Jump fired!"
        elif not forgiveness:
            self.status = "Strict: grounded only"
        elif self.jump_buffer_timer > 0.0 and not self.on_ground:
            self.status = "Buffer ready"
        elif self.coyote_timer > 0.0 and not self.on_ground:
            self.status = "Coyote active"
        elif self.on_ground:
            self.status = "Grounded"
        else:
            self.status = "Airborne"

    # -- drawing ------------------------------------------------------------
    def draw(self, surface, forgiveness, time_s):
        r = self.rect

        # Coyote glow: a soft ring under the player while the coyote window is
        # open (forgiveness only). Makes the grace period visible.
        if forgiveness and self.coyote_timer > 0.0 and not self.on_ground:
            t = self.coyote_timer / COYOTE_TIME
            radius = int(22 + 8 * t)
            glow = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
            pygame.draw.circle(glow, (*COL_COYOTE, int(120 * t)),
                               (radius, radius), radius)
            pygame.draw.circle(glow, (*COL_COYOTE, int(200 * t)),
                               (radius, radius), radius, 3)
            surface.blit(glow, (r.centerx - radius, r.bottom - radius))

        # Little trailing scarf, offset opposite to facing direction.
        scarf_x = r.centerx - self.facing * 6
        sway = math.sin(time_s * 8) * 3 if not self.on_ground else 0
        pygame.draw.polygon(surface, COL_SCARF, [
            (r.centerx, r.y + 14),
            (scarf_x - self.facing * 12, r.y + 16 + sway),
            (scarf_x - self.facing * 8, r.y + 24 + sway),
            (r.centerx, r.y + 22),
        ])

        # Body.
        color = COL_PLAYER if self.on_ground else COL_PLAYER_AIR
        pygame.draw.rect(surface, color, r, border_radius=6)

        # Eyes, shifted toward facing direction.
        eye_y = r.y + 11
        ox = 2 * self.facing
        pygame.draw.rect(surface, COL_EYE, (r.x + 6 + ox, eye_y, 4, 6))
        pygame.draw.rect(surface, COL_EYE, (r.x + 15 + ox, eye_y, 4, 6))

        # Jump-buffer icon: a small chevron above the head while a press is
        # buffered in mid-air (forgiveness only).
        if forgiveness and self.jump_buffer_timer > 0.0 and not self.on_ground:
            cx, cy = r.centerx, r.y - 12
            pygame.draw.polygon(surface, COL_BUFFER, [
                (cx, cy - 6), (cx - 7, cy + 4), (cx + 7, cy + 4)])


# ===========================================================================
# Level / LevelManager
# ===========================================================================
class Level:
    """
    A single self-contained challenge. Stores geometry only; the physics and
    forgiveness logic live entirely in Player, so every level shares the exact
    same mechanics and only the layout differs.
    """

    def __init__(self, name, hint, spawn, platforms, goal_x, goal_top):
        self.name = name
        self.hint = hint
        self.spawn = spawn
        self.platforms = [Platform(*p) for p in platforms]
        # Goal flag: a pole with a flag on top, plus a generous touch zone.
        pole_h = 60
        self.goal_pole = pygame.Rect(goal_x, goal_top - pole_h, 7, pole_h)
        self.goal_zone = pygame.Rect(goal_x - 18, goal_top - pole_h, 50, pole_h + 10)

    def draw_goal(self, surface, time_s):
        pole = self.goal_pole
        pygame.draw.rect(surface, COL_FLAG_POLE, pole, border_radius=2)
        # A waving flag (top green, gold trim) animated with a sine wave.
        fx, fy = pole.right, pole.top + 2
        wave = math.sin(time_s * 4) * 4
        pygame.draw.polygon(surface, COL_FLAG, [
            (fx, fy), (fx + 30 + wave, fy + 10), (fx, fy + 20)])
        pygame.draw.polygon(surface, COL_FLAG_GOLD, [
            (fx, fy + 20), (fx + 24 + wave, fy + 26), (fx, fy + 32)])


class LevelManager:
    """Holds all levels and tracks which one is active."""

    def __init__(self):
        self.levels = self._build_levels()
        self.index = 0

    @property
    def current(self):
        return self.levels[self.index]

    @property
    def count(self):
        return len(self.levels)

    @property
    def is_last(self):
        return self.index == len(self.levels) - 1

    def next(self):
        if self.index < len(self.levels) - 1:
            self.index += 1
            return True
        return False

    def prev(self):
        if self.index > 0:
            self.index -= 1
            return True
        return False

    def _build_levels(self):
        # Each platform tuple is (x, y, w, h). Floor pieces leave gaps (pits);
        # falling below the screen costs an attempt and respawns the player.
        levels = []

        # -------------------------------------------------------------------
        # Level 1: Basic Gap - learn the controls, easy flag.
        # -------------------------------------------------------------------
        levels.append(Level(
            name="Basic Gap",
            hint="Warm up: cross the gap and reach the flag.",
            spawn=(60, 458),
            platforms=[
                (0, 500, 340, 40),       # left ground
                (390, 442, 130, 18),     # stepping stone over the pit
                (560, 500, 400, 40),     # right ground (holds the flag)
            ],
            goal_x=880, goal_top=500,
        ))

        # -------------------------------------------------------------------
        # Level 2: Coyote Time Test - the jump must start AT the ledge.
        # In Strict mode a slightly-late press (after leaving the edge) fails;
        # in Forgiveness mode coyote time still lets you jump for ~0.12s.
        # -------------------------------------------------------------------
        levels.append(Level(
            name="Coyote Time Test",
            hint="Run off the edge and jump LATE. Strict drops you; coyote saves you.",
            spawn=(60, 378),
            platforms=[
                (0, 420, 300, 120),      # raised start; right edge is the test
                (500, 460, 460, 80),     # landing ground across a wide pit
            ],
            goal_x=860, goal_top=460,
        ))

        # -------------------------------------------------------------------
        # Level 3: Jump Buffer Test - drop onto a narrow ledge, then jump
        # immediately. In Strict mode pressing Space during the fall is wasted;
        # in Forgiveness mode the buffered press fires the moment you land.
        # -------------------------------------------------------------------
        levels.append(Level(
            name="Jump Buffer Test",
            hint="Press Space WHILE falling. Buffer jumps the instant you land.",
            spawn=(60, 240),
            platforms=[
                (0, 282, 260, 18),       # high start platform
                (300, 440, 95, 18),      # narrow landing ledge (don't dawdle!)
                (470, 440, 490, 100),    # goal ground after a small gap
            ],
            goal_x=880, goal_top=440,
        ))

        # -------------------------------------------------------------------
        # Level 4: Combined Challenge - a coyote edge jump, normal hops, then a
        # buffered drop-jump. Final showcase level.
        # -------------------------------------------------------------------
        levels.append(Level(
            name="Combined Challenge",
            hint="Edge jump, climb, then buffer the landing. Use everything!",
            spawn=(50, 388),
            platforms=[
                (0, 430, 220, 110),      # start ground (coyote edge jump)
                (380, 452, 140, 18),     # B: across the gap
                (560, 372, 120, 18),     # C: hop up
                (700, 300, 110, 18),     # D: hop up again
                (820, 470, 140, 70),     # goal ground (drop + buffered jump)
            ],
            goal_x=905, goal_top=470,
        ))

        return levels


# ===========================================================================
# HUD
# ===========================================================================
class HUD:
    """Compact, semi-transparent rounded panel with animated timer bars."""

    PANEL_W = 286
    PANEL_H = 150

    def __init__(self, fonts):
        self.f = fonts["body"]
        self.f_small = fonts["small"]
        self.f_label = fonts["label"]

    def _panel(self, w, h, alpha=140):
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.rect(s, (10, 12, 26, alpha), (0, 0, w, h), border_radius=12)
        pygame.draw.rect(s, (120, 130, 180, 90), (0, 0, w, h), width=1,
                         border_radius=12)
        return s

    def _bar(self, surface, x, y, w, h, frac, color, label, value_txt):
        # Label above the bar.
        lbl = self.f_small.render(label, True, COL_TEXT_DIM)
        surface.blit(lbl, (x, y - 15))
        # Track.
        pygame.draw.rect(surface, (40, 44, 66), (x, y, w, h), border_radius=h // 2)
        # Fill.
        fw = int(w * max(0.0, min(1.0, frac)))
        if fw > 0:
            pygame.draw.rect(surface, color, (x, y, fw, h), border_radius=h // 2)
        # Value text on the right.
        val = self.f_small.render(value_txt, True, COL_TEXT)
        surface.blit(val, (x + w + 8, y - 2))

    def draw(self, surface, *, mode_forgiveness, level_index, level_count,
             level_name, attempts, coyote_timer, jump_buffer_timer, status,
             status_highlight):
        panel = self._panel(self.PANEL_W, self.PANEL_H)
        ox, oy = 14, 14
        surface.blit(panel, (ox, oy))

        x = ox + 16
        y = oy + 12

        # Line 1: Level x / N: Name
        lvl_txt = f"Level {level_index + 1} / {level_count}: {level_name}"
        surface.blit(self.f_label.render(lvl_txt, True, COL_TEXT), (x, y))
        y += 24

        # Line 2: Mode + Attempts
        mode_name = "Forgiveness" if mode_forgiveness else "Strict"
        mode_col = COL_FLAG if mode_forgiveness else (245, 180, 90)
        surface.blit(self.f.render("Mode: ", True, COL_TEXT_DIM), (x, y))
        surface.blit(self.f.render(mode_name, True, mode_col), (x + 52, y))
        att = self.f.render(f"Attempts: {attempts}", True, COL_TEXT)
        surface.blit(att, (ox + self.PANEL_W - att.get_width() - 16, y))
        y += 28

        # Timer bars (only meaningful in forgiveness mode, but always shown).
        coyote_active = coyote_timer > 0.0
        buffer_active = jump_buffer_timer > 0.0
        self._bar(surface, x, y, 150, 9,
                  coyote_timer / COYOTE_TIME,
                  COL_COYOTE if coyote_active else (90, 95, 120),
                  "Coyote", f"{coyote_timer:0.02f}s")
        y += 30
        self._bar(surface, x, y, 150, 9,
                  jump_buffer_timer / JUMP_BUFFER_TIME,
                  COL_BUFFER if buffer_active else (90, 95, 120),
                  "Jump buffer", f"{jump_buffer_timer:0.02f}s")
        y += 26

        # Status line, highlighted on important events.
        scol = COL_COYOTE if status_highlight == "coyote" else \
            COL_BUFFER if status_highlight == "buffer" else \
            COL_FLAG if status_highlight == "jump" else COL_TEXT_DIM
        surface.blit(self.f.render(f"Status: {status}", True, scol), (x, y))

    def draw_controls_bar(self, surface):
        """High-contrast control hints docked at the bottom."""
        h = 30
        bar = pygame.Surface((SCREEN_W, h), pygame.SRCALPHA)
        bar.fill((8, 10, 22, 205))
        surface.blit(bar, (0, SCREEN_H - h))
        pygame.draw.line(surface, (120, 130, 180, 120),
                         (0, SCREEN_H - h), (SCREEN_W, SCREEN_H - h), 1)

        items = [
            ("A/D", "Move"), ("Space", "Jump"), ("F", "Strict/Forgive"),
            ("R", "Reset"), ("N/P", "Level"), ("S", "Screenshot"),
        ]
        x = 14
        cy = SCREEN_H - h // 2
        for key, label in items:
            ks = self.f_small.render(key, True, (255, 225, 130))
            ls = self.f_small.render(label, True, COL_TEXT)
            kw = ks.get_width()
            surface.blit(ks, (x, cy - ks.get_height() // 2))
            surface.blit(ls, (x + kw + 6, cy - ls.get_height() // 2))
            x += kw + 6 + ls.get_width() + 22


# ===========================================================================
# Background  (gradient sky, stars, mountains, snow)
# ===========================================================================
class Background:
    def __init__(self):
        rng = random.Random(7)
        # Pre-render the static parts (gradient + stars + mountains) once.
        self.static = pygame.Surface((SCREEN_W, SCREEN_H)).convert()
        self._render_static(rng)
        # Twinkle data for a few stars.
        self.twinkle = [(rng.randint(0, SCREEN_W), rng.randint(0, 300),
                         rng.uniform(0, math.tau)) for _ in range(40)]
        # Falling snow.
        self.snow = [[rng.uniform(0, SCREEN_W), rng.uniform(0, SCREEN_H),
                      rng.uniform(12, 40), rng.uniform(1.5, 3.0)]
                     for _ in range(90)]

    def _render_static(self, rng):
        # Vertical gradient sky.
        for y in range(SCREEN_H):
            t = y / SCREEN_H
            r = int(COL_SKY_TOP[0] * (1 - t) + COL_SKY_BOTTOM[0] * t)
            g = int(COL_SKY_TOP[1] * (1 - t) + COL_SKY_BOTTOM[1] * t)
            b = int(COL_SKY_TOP[2] * (1 - t) + COL_SKY_BOTTOM[2] * t)
            pygame.draw.line(self.static, (r, g, b), (0, y), (SCREEN_W, y))

        # Stars (static dots in the upper sky).
        for _ in range(110):
            sx = rng.randint(0, SCREEN_W)
            sy = rng.randint(0, 320)
            br = rng.randint(120, 230)
            pygame.draw.circle(self.static, (br, br, min(255, br + 25)),
                               (sx, sy), rng.choice([1, 1, 2]))

        # Far mountain range.
        self._mountain(self.static, COL_MOUNTAIN_FAR, base_y=430, peaks=6,
                       height=170, rng=rng)
        # Near mountain range (taller, darker).
        self._mountain(self.static, COL_MOUNTAIN_NEAR, base_y=470, peaks=4,
                       height=240, rng=rng)

    def _mountain(self, surface, color, base_y, peaks, height, rng):
        pts = [(0, SCREEN_H)]
        step = SCREEN_W / peaks
        for i in range(peaks + 1):
            px = int(i * step)
            py = base_y - rng.randint(int(height * 0.4), height)
            pts.append((px, py))
            # Add a small snow cap highlight at the peak.
        pts.append((SCREEN_W, SCREEN_H))
        pygame.draw.polygon(surface, color, pts)

    def update(self, dt):
        for s in self.snow:
            s[1] += s[3] * 18 * dt           # fall speed
            s[0] += math.sin(s[1] * 0.02) * 8 * dt  # gentle drift
            if s[1] > SCREEN_H:
                s[1] = -4
                s[0] = random.uniform(0, SCREEN_W)

    def draw(self, surface, time_s):
        surface.blit(self.static, (0, 0))
        # Twinkling stars on top of the static ones.
        for (sx, sy, phase) in self.twinkle:
            a = 0.5 + 0.5 * math.sin(time_s * 3 + phase)
            br = int(150 + 90 * a)
            pygame.draw.circle(surface, (br, br, 255), (sx, sy), 1)
        # Snow.
        for s in self.snow:
            pygame.draw.circle(surface, COL_SNOW, (int(s[0]), int(s[1])),
                               1 if s[3] < 2.2 else 2)


# ===========================================================================
# Game
# ===========================================================================
class Game:
    """Owns the window, level manager, player, particles/popups, HUD and loop."""

    def __init__(self):
        pygame.init()
        pygame.display.set_caption("Celeste-Inspired Input Forgiveness Demo")
        self.screen = pygame.display.set_mode((SCREEN_W, SCREEN_H))
        self.clock = pygame.time.Clock()
        # Disable SDL text input so a CJK / IME input method does not swallow
        # held letter keys (A/D). Without this, movement can silently break on
        # systems where a Chinese input method is active.
        try:
            pygame.key.stop_text_input()
        except Exception:
            pass

        # Movement keys we track manually via KEYDOWN/KEYUP (see run loop).
        self.held_keys = set()

        fonts = {
            "body": pygame.font.SysFont("consolas", 17),
            "small": pygame.font.SysFont("consolas", 13),
            "label": pygame.font.SysFont("consolas", 17, bold=True),
            "big": pygame.font.SysFont("consolas", 50, bold=True),
            "mid": pygame.font.SysFont("consolas", 20),
            "popup": pygame.font.SysFont("consolas", 17, bold=True),
        }
        self.fonts = fonts
        self.hud = HUD(fonts)
        self.background = Background()

        self.forgiveness = True
        self.attempts = 0
        self.goal_reached = False
        self.goal_timer = 0.0
        self.demo_complete = False
        self.time_s = 0.0

        self.particles = []
        self.popups = []

        self.fall_limit = SCREEN_H + 40
        self.levels = LevelManager()
        self.player = Player(*self.levels.current.spawn)
        self._load_level(reset_attempts=True)

        self.screenshot_dir = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "screenshots")

    # -- level management ---------------------------------------------------
    def _load_level(self, reset_attempts=True):
        lvl = self.levels.current
        self.player.set_spawn(*lvl.spawn)
        self.goal_reached = False
        self.goal_timer = 0.0
        self.demo_complete = False
        self.particles.clear()
        self.popups.clear()
        if reset_attempts:
            self.attempts = 0

    def _goto_next(self):
        if self.levels.next():
            self._load_level(reset_attempts=True)

    def _goto_prev(self):
        if self.levels.prev():
            self._load_level(reset_attempts=True)

    def reset_level(self, count_attempt=True):
        if count_attempt:
            self.attempts += 1
        self.player.reset()
        self.goal_reached = False
        self.goal_timer = 0.0

    # -- effects ------------------------------------------------------------
    def _spawn_burst(self, x, y, color, n=16):
        for _ in range(n):
            ang = random.uniform(0, math.tau)
            spd = random.uniform(80, 260)
            self.particles.append(Particle(
                x, y, math.cos(ang) * spd, math.sin(ang) * spd - 60,
                life=random.uniform(0.35, 0.7), color=color,
                size=random.randint(3, 6)))

    def _popup(self, text, color):
        p = self.player.rect
        self.popups.append(Popup(text, p.centerx, p.top - 18, color,
                                 self.fonts["popup"]))

    def _save_screenshot(self):
        os.makedirs(self.screenshot_dir, exist_ok=True)
        mode = "forgiveness" if self.forgiveness else "strict"
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        fname = f"screenshot_level_{self.levels.index + 1}_{mode}_{stamp}.png"
        path = os.path.join(self.screenshot_dir, fname)
        pygame.image.save(self.screen, path)
        self._popup("Screenshot saved", COL_TEXT)

    # -- main loop ----------------------------------------------------------
    def run(self):
        running = True
        while running:
            self.time_s += DT
            jump_pressed = False
            jump_released = False

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    self.held_keys.add(event.key)
                    if event.key == pygame.K_ESCAPE:
                        running = False
                    elif event.key == pygame.K_SPACE:
                        jump_pressed = True
                    elif event.key == pygame.K_f:
                        self.forgiveness = not self.forgiveness
                    elif event.key == pygame.K_r:
                        self.reset_level(count_attempt=False)
                        self.attempts = 0
                    elif event.key == pygame.K_n:
                        self._goto_next()
                    elif event.key == pygame.K_p:
                        self._goto_prev()
                    elif event.key == pygame.K_s:
                        self._save_screenshot()
                elif event.type == pygame.KEYUP:
                    self.held_keys.discard(event.key)
                    if event.key == pygame.K_SPACE:
                        jump_released = True
                elif event.type in (pygame.WINDOWFOCUSLOST, pygame.ACTIVEEVENT):
                    # Avoid "stuck" keys if focus is lost while a key is held.
                    self.held_keys.clear()

            # Combine our event-tracked held set with get_pressed() as a
            # fallback, so movement works regardless of IME quirks.
            keys = pygame.key.get_pressed()
            left = (pygame.K_a in self.held_keys or
                    pygame.K_LEFT in self.held_keys or
                    keys[pygame.K_a] or keys[pygame.K_LEFT])
            right = (pygame.K_d in self.held_keys or
                     pygame.K_RIGHT in self.held_keys or
                     keys[pygame.K_d] or keys[pygame.K_RIGHT])

            self._update(left, right, jump_pressed, jump_released)
            self._draw()
            self.clock.tick(FPS)

        pygame.quit()
        sys.exit()

    def _update(self, left_held, right_held, jump_pressed, jump_released):
        self.background.update(DT)

        for p in self.particles:
            p.update(DT)
        self.particles = [p for p in self.particles if p.alive]
        for p in self.popups:
            p.update(DT)
        self.popups = [p for p in self.popups if p.alive]

        if self.goal_reached:
            # Hold the banner briefly, then auto-advance (unless it's the last
            # level, where we celebrate "Demo Complete!" and wait for input).
            self.goal_timer += DT
            if not self.demo_complete and self.goal_timer >= GOAL_BANNER_TIME:
                self._goto_next()
            return

        lvl = self.levels.current
        self.player.update(left_held, right_held, jump_pressed, jump_released,
                           lvl.platforms, self.forgiveness)

        # React to forgiveness events with particles + popups (forgiveness only).
        if self.player.did_buffered_jump:
            self._spawn_burst(self.player.rect.centerx,
                              self.player.rect.bottom, COL_BUFFER)
            self._popup("Buffered jump!", COL_BUFFER)
        elif self.player.did_coyote_jump:
            self._spawn_burst(self.player.rect.centerx,
                              self.player.rect.bottom, COL_COYOTE, n=12)
            self._popup("Coyote jump!", COL_COYOTE)

        # World events: pit (respawn) and goal.
        if self.player.rect.top > self.fall_limit:
            self.reset_level(count_attempt=True)
            return
        if self.player.rect.colliderect(lvl.goal_zone):
            self.goal_reached = True
            self.goal_timer = 0.0
            self.demo_complete = self.levels.is_last
            self._spawn_burst(lvl.goal_pole.centerx, lvl.goal_pole.top,
                              COL_FLAG_GOLD, n=26)

    # -- drawing ------------------------------------------------------------
    def _draw(self):
        self.background.draw(self.screen, self.time_s)
        self._draw_danger_zone()

        lvl = self.levels.current
        for p in lvl.platforms:
            p.draw(self.screen)
        lvl.draw_goal(self.screen, self.time_s)

        for part in self.particles:
            part.draw(self.screen)

        self.player.draw(self.screen, self.forgiveness, self.time_s)

        for pop in self.popups:
            pop.draw(self.screen)

        self._draw_level_hint(lvl)
        self._draw_hud()
        self.hud.draw_controls_bar(self.screen)

        if self.goal_reached:
            self._draw_goal_banner()

        pygame.display.flip()

    def _draw_danger_zone(self):
        # A faint red void glow near the bottom warns that falling = death.
        band = pygame.Surface((SCREEN_W, 60), pygame.SRCALPHA)
        for i in range(60):
            a = int(70 * (i / 60))
            pygame.draw.line(band, (*COL_DANGER, a), (0, i), (SCREEN_W, i))
        self.screen.blit(band, (0, SCREEN_H - 60))

    def _draw_level_hint(self, lvl):
        # Hint near the top so players know each level's purpose. Centered, but
        # clamped so it never slides under the top-left HUD panel.
        surf = self.fonts["small"].render(lvl.hint, True, COL_TEXT)
        bg = pygame.Surface((surf.get_width() + 20, surf.get_height() + 10),
                            pygame.SRCALPHA)
        pygame.draw.rect(bg, (10, 12, 26, 170), bg.get_rect(), border_radius=8)
        rect = bg.get_rect(center=(SCREEN_W // 2, 26))
        hud_right = 14 + HUD.PANEL_W + 8
        if rect.left < hud_right:
            rect.left = hud_right
        self.screen.blit(bg, rect)
        self.screen.blit(surf, surf.get_rect(center=rect.center))

    def _draw_hud(self):
        p = self.player
        if p.did_buffered_jump or p.status == "Buffered jump!":
            hl = "buffer"
        elif p.did_coyote_jump or p.status == "Coyote jump!":
            hl = "coyote"
        elif p.just_jumped:
            hl = "jump"
        elif "ready" in p.status.lower():
            hl = "buffer"
        elif "active" in p.status.lower():
            hl = "coyote"
        else:
            hl = None

        self.hud.draw(
            self.screen,
            mode_forgiveness=self.forgiveness,
            level_index=self.levels.index,
            level_count=self.levels.count,
            level_name=self.levels.current.name,
            attempts=self.attempts,
            coyote_timer=p.coyote_timer,
            jump_buffer_timer=p.jump_buffer_timer,
            status=p.status,
            status_highlight=hl,
        )

    def _draw_goal_banner(self):
        overlay = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        overlay.fill((6, 8, 20, 150))
        self.screen.blit(overlay, (0, 0))

        if self.demo_complete:
            title, color, sub = ("Demo Complete!", COL_FLAG_GOLD,
                                  "Press R to replay  |  P for previous level")
        else:
            title, color, sub = ("Goal reached!", COL_FLAG,
                                  "Loading next level...")

        msg = self.fonts["big"].render(title, True, color)
        self.screen.blit(msg, msg.get_rect(
            center=(SCREEN_W // 2, SCREEN_H // 2 - 18)))
        s = self.fonts["mid"].render(sub, True, COL_TEXT)
        self.screen.blit(s, s.get_rect(
            center=(SCREEN_W // 2, SCREEN_H // 2 + 34)))


def main():
    Game().run()


if __name__ == "__main__":
    main()
