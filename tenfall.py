#!/usr/bin/env python3
"""
TENFALL — a minimal, jam‑ready Pygame arcade puzzler themed around Numbers.

Core idea:
- Single number blocks (1‑9) fall into a 10x18 grid.
- Adjacent pairs that sum to 10 clear (orthogonal neighbors).
- Cascades and combos increase score. Speed ramps up as you score more.
- Clean visuals, readable code, no external assets required.

Controls:
  Left/Right arrows  Move piece
  Down               Soft drop
  Space              Hard drop
  P or Esc           Pause
  N                  New game (from game over)
  M                  Toggle mute

Dependencies:
  Python 3.8+ and pygame (pip install pygame)

Author: Game Developer + Designer (AI)
License: MIT
"""
import math
import os
import random
import sys
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import pygame

# ------------- Config -------------
GRID_W, GRID_H = 10, 18
CELL = 36
SIDE_PANEL = 260
W, H = GRID_W * CELL + SIDE_PANEL, GRID_H * CELL
FPS_BASE = 60
DROP_TICK_BASE = 42  # lower is faster
GRAVITY_MIN_TICKS = 7
SPEEDUP_SCORE_STEP = 300  # every +300 score, speed up

# Colors (RGB). Distinct hues for 1-9; 0 used for background.
COLORS = {
    0: (20, 24, 28),
    1: (69, 123, 157),
    2: (230, 57, 70),
    3: (38, 70, 83),
    4: (42, 157, 143),
    5: (233, 196, 106),
    6: (244, 162, 97),
    7: (231, 111, 81),
    8: (144, 190, 109),
    9: (129, 178, 154),
    "ui": (235, 245, 255),
    "grid": (35, 42, 49),
    "ghost": (255, 255, 255),
    "accent": (151, 117, 250),
    "danger": (255, 99, 132),
    "ok": (102, 187, 106),
}

# ------------- Helpers -------------
def clamp(v, lo, hi):
    return max(lo, min(hi, v))

@dataclass
class Piece:
    x: int
    y: int
    n: int

@dataclass
class Effects:
    clears: List[Tuple[int, int]] = field(default_factory=list)  # cells being cleared (for flash)
    combo_text: Optional[Tuple[str, int]] = None  # (text, frames)
    shake_frames: int = 0

# ------------- Game Class -------------
class Tenfall:
    def __init__(self, seed=None, mute=False):
        self.rng = random.Random(seed)
        self.grid = [[0 for _ in range(GRID_W)] for _ in range(GRID_H)]
        self.score = 0
        self.best = self._load_best()
        self.level = 1
        self.lines_cleared = 0
        self.drop_ticks = DROP_TICK_BASE
        self.piece = self._spawn_piece()
        self.next_queue = [self._rand_piece() for _ in range(3)]
        self.held = None  # reserved for future (not used)
        self.combo = 0
        self.effects = Effects()
        self.game_over = False
        self.paused = False
        self.mute = mute
        self.snd = {}
        pygame.mixer.set_num_channels(8)
        self._ensure_sounds()

    # ----- Persistence -----
    def _best_path(self):
        home = os.path.expanduser("~")
        folder = os.path.join(home, ".tenfall")
        os.makedirs(folder, exist_ok=True)
        return os.path.join(folder, "best.json")

    def _load_best(self) -> int:
        try:
            with open(self._best_path(), "r", encoding="utf-8") as f:
                return int((json.load(f) or {}).get("best", 0))
        except Exception:
            return 0

    def _save_best(self):
        try:
            with open(self._best_path(), "w", encoding="utf-8") as f:
                json.dump({"best": int(self.best)}, f)
        except Exception:
            pass

    # ----- Audio (procedural tones, no assets) -----
    def _ensure_sounds(self):
        # We keep it super-light: construct tiny tone buffers when first used.
        # To avoid external libs, use pygame.sndarray with built-in array.
        try:
            import numpy as np  # optional; fallback if missing
            self._make_tone = lambda f, ms, vol=0.3: self._tone_numpy(f, ms, vol)
        except Exception:
            self._make_tone = None

        self.snd["lock"] = None
        self.snd["clear"] = None
        self.snd["combo"] = None
        self.snd["drop"] = None

    def _tone_numpy(self, freq, ms, vol):
        import numpy as np
        rate = 44100
        t = np.linspace(0, ms/1000.0, int(rate*ms/1000.0), False)
        wave = 0.5*np.sin(2*np.pi*freq*t) * vol
        # fade out
        fade = np.linspace(1, 0, wave.size)
        wave = wave * fade
        arr = (wave * 32767).astype(np.int16)
        snd = pygame.sndarray.make_sound(np.stack([arr, arr], axis=-1))
        return snd

    def play(self, key):
        if self.mute:
            return
        if self._make_tone is None:
            return
        try:
            if key == "lock":
                (self.snd["lock"] or self._make_tone(220, 60)).play()
            elif key == "clear":
                (self.snd["clear"] or self._make_tone(660, 90)).play()
            elif key == "combo":
                (self.snd["combo"] or self._make_tone(880, 100)).play()
            elif key == "drop":
                (self.snd["drop"] or self._make_tone(330, 30)).play()
        except Exception:
            pass

    # ----- Pieces -----
    def _rand_piece(self) -> Piece:
        n = self.rng.randint(1, 9)
        return Piece(GRID_W // 2, 0, n)

    def _spawn_piece(self) -> Piece:
        p = self._rand_piece()
        if self._collides(p.x, p.y, p.n):
            self.game_over = True
        return p

    def _collides(self, x, y, n) -> bool:
        if x < 0 or x >= GRID_W or y < 0 or y >= GRID_H:
            return True
        return self.grid[y][x] != 0

    def _lock_piece(self):
        if self.game_over:
            return
        self.grid[self.piece.y][self.piece.x] = self.piece.n
        self.play("lock")
        self._after_lock()

    def _after_lock(self):
        # Check and resolve clears; handle cascades/combos.
        total_cleared = 0
        self.combo = 0
        while True:
            to_clear = set()
            for y in range(GRID_H):
                for x in range(GRID_W):
                    n = self.grid[y][x]
                    if n == 0:
                        continue
                    # right neighbor
                    if x+1 < GRID_W and n + self.grid[y][x+1] == 10:
                        to_clear.add((x, y))
                        to_clear.add((x+1, y))
                    # down neighbor
                    if y+1 < GRID_H and n + self.grid[y+1][x] == 10:
                        to_clear.add((x, y))
                        to_clear.add((x, y+1))

            if not to_clear:
                break

            self.combo += 1
            cleared = len(to_clear)
            total_cleared += cleared
            self.effects.clears = list(to_clear)
            self.effects.combo_text = (f"Combo x{self.combo}", 40)
            self.effects.shake_frames = 8 + 2 * self.combo
            # scoring: each cell 10 pts, combo multiplier bonus
            gain = cleared * 10 * self.combo
            self.score += gain
            self.lines_cleared += cleared // 2  # pairs count
            self.play("clear" if self.combo == 1 else "combo")

            # clear
            for (x, y) in to_clear:
                self.grid[y][x] = 0

            # gravity
            for x in range(GRID_W):
                stack = [self.grid[y][x] for y in range(GRID_H) if self.grid[y][x] != 0]
                for y in range(GRID_H-1, -1, -1):
                    self.grid[y][x] = stack.pop() if stack else 0

        # speed up by score
        self.level = 1 + self.score // SPEEDUP_SCORE_STEP
        self.drop_ticks = max(GRAVITY_MIN_TICKS, DROP_TICK_BASE - (self.level-1)*4)

        # spawn next
        self.piece = self.next_queue.pop(0)
        self.piece.x, self.piece.y = GRID_W // 2, 0
        self.next_queue.append(self._rand_piece())
        if self._collides(self.piece.x, self.piece.y, self.piece.n):
            self.game_over = True
            self.best = max(self.best, self.score)
            self._save_best()

    # ----- Input & Movement -----
    def move(self, dx: int):
        if self.game_over or self.paused:
            return
        nx = clamp(self.piece.x + dx, 0, GRID_W-1)
        if not self._collides(nx, self.piece.y, self.piece.n):
            self.piece.x = nx

    def soft_drop(self):
        if self.game_over or self.paused:
            return
        ny = self.piece.y + 1
        if ny >= GRID_H or self._collides(self.piece.x, ny, self.piece.n):
            self._lock_piece()
        else:
            self.piece.y = ny
            self.play("drop")

    def hard_drop(self):
        if self.game_over or self.paused:
            return
        while True:
            ny = self.piece.y + 1
            if ny >= GRID_H or self._collides(self.piece.x, ny, self.piece.n):
                self._lock_piece()
                break
            self.piece.y = ny

    # ----- Update -----
    def update(self, tick_counter):
        if self.game_over or self.paused:
            return
        if tick_counter % self.drop_ticks == 0:
            ny = self.piece.y + 1
            if ny >= GRID_H or self._collides(self.piece.x, ny, self.piece.n):
                self._lock_piece()
            else:
                self.piece.y = ny

        # effects lifetime
        if self.effects.combo_text:
            txt, frames = self.effects.combo_text
            frames -= 1
            self.effects.combo_text = (txt, frames) if frames > 0 else None
        if self.effects.shake_frames > 0:
            self.effects.shake_frames -= 1

# ------------- Rendering -------------
def draw_cell(surf, x, y, n, ghost=False):
    rect = pygame.Rect(x*CELL, y*CELL, CELL, CELL)
    base = COLORS["ghost"] if ghost else COLORS.get(n, (200, 200, 200))
    # cell background
    pygame.draw.rect(surf, base, rect, border_radius=8)
    # inner shadow
    pygame.draw.rect(surf, (0,0,0), rect, width=2, border_radius=8)
    if n != 0:
        # number
        label = fnt_big.render(str(n), True, (10, 10, 16))
        lr = label.get_rect(center=rect.center)
        surf.blit(label, lr)

def compute_ghost_y(game: Tenfall) -> int:
    x, y = game.piece.x, game.piece.y
    while True:
        ny = y + 1
        if ny >= GRID_H or game.grid[ny][x] != 0:
            return y
        y = ny

def render(game: Tenfall, screen, tick_counter):
    screen.fill(COLORS[0])
    shake = (game.effects.shake_frames > 0)
    ox = oy = 0
    if shake:
        ox = random.randint(-3, 3)
        oy = random.randint(-3, 3)

    # grid backdrop
    grid_surf = pygame.Surface((GRID_W * CELL, GRID_H * CELL))
    grid_surf.fill(COLORS[0])
    for y in range(GRID_H):
        for x in range(GRID_W):
            # subtle grid lines
            pygame.draw.rect(grid_surf, COLORS["grid"], (x*CELL, y*CELL, CELL, CELL), 1)

    # draw stacked cells
    for y in range(GRID_H):
        for x in range(GRID_W):
            n = game.grid[y][x]
            if n:
                draw_cell(grid_surf, x, y, n)

    # ghost
    gy = compute_ghost_y(game)
    draw_cell(grid_surf, game.piece.x, gy, game.piece.n, ghost=True)

    # active piece
    draw_cell(grid_surf, game.piece.x, game.piece.y, game.piece.n)

    screen.blit(grid_surf, (ox, oy))

    # side panel
    panel = pygame.Surface((SIDE_PANEL, H))
    panel.fill((15, 18, 22))

    # Title
    title = fnt_huge.render("TENFALL", True, COLORS["accent"])
    panel.blit(title, (24, 20))
    sub = fnt_small.render("Pairs that sum to 10 clear.", True, COLORS["ui"])
    panel.blit(sub, (24, 74))

    # Score area
    y0 = 110
    for label, value in [
        ("Score", f"{game.score}"),
        ("Best", f"{game.best}"),
        ("Level", f"{game.level}"),
        ("Cleared", f"{game.lines_cleared}"),
    ]:
        txt = fnt_label.render(label, True, COLORS["ui"])
        val = fnt_big.render(str(value), True, COLORS["ui"])
        panel.blit(txt, (24, y0))
        panel.blit(val, (24, y0 + 22))
        y0 += 74

    # Next queue
    nxt = fnt_label.render("Next", True, COLORS["ui"])
    panel.blit(nxt, (24, y0)); y0 += 8
    for i, p in enumerate(game.next_queue[:3]):
        bx = 24 + (i % 1) * 60
        by = y0 + i * 56
        pygame.draw.rect(panel, COLORS["grid"], (bx-4, by-4, CELL+8, CELL+8), border_radius=10, width=2)
        cellsurf = pygame.Surface((CELL, CELL), pygame.SRCALPHA)
        draw_cell(cellsurf, 0, 0, p.n)
        panel.blit(cellsurf, (bx, by))
    y0 += 3 * 56 + 12

    # Controls
    lines = [
        "←/→  Move",
        "↓     Soft drop",
        "Space Hard drop",
        "P/Esc Pause",
        "M     Mute",
        "N     New game"
    ]
    panel.blit(fnt_label.render("Controls", True, COLORS["ui"]), (24, y0)); y0 += 10
    for s in lines:
        panel.blit(fnt_small.render(s, True, COLORS["ui"]), (24, y0)); y0 += 20

    # Combo text
    if game.effects.combo_text:
        txt, frames = game.effects.combo_text
        alpha = max(0, min(255, 255 * frames / 40))
        surf = fnt_big.render(txt, True, COLORS["ok"])
        surf.set_alpha(alpha)
        panel.blit(surf, (24, H - 80))

    screen.blit(panel, (GRID_W * CELL, 0))

    # overlays
    if game.paused:
        overlay_text(screen, "Paused", "Press P/Esc to resume")
    if game.game_over:
        overlay_text(screen, "Game Over", "Press N for New Game")

def overlay_text(screen, title, subtitle):
    overlay = pygame.Surface((W, H), pygame.SRCALPHA)
    overlay.fill((10,10,14, 170))
    screen.blit(overlay, (0, 0))
    ts = fnt_huge.render(title, True, COLORS["ui"])
    ss = fnt_big.render(subtitle, True, COLORS["ui"])
    screen.blit(ts, ts.get_rect(center=(W//2, H//2 - 20)))
    screen.blit(ss, ss.get_rect(center=(W//2, H//2 + 20)))

# ------------- Main Loop -------------
def main():
    global fnt_big, fnt_small, fnt_label, fnt_huge
    pygame.init()
    pygame.mixer.init(frequency=44100, channels=2, buffer=512)
    pygame.display.set_caption("TENFALL — Numbers Game Jam")
    screen = pygame.display.set_mode((W, H))
    clock = pygame.time.Clock()

    # Fonts
    def load_font(name, size):
        try:
            return pygame.font.Font(pygame.font.match_font(name), size)
        except Exception:
            return pygame.font.SysFont(None, size)
    fnt_small = load_font("consolas", 16)
    fnt_label = load_font("consolas", 18)
    fnt_big = load_font("consolas", 32)
    fnt_huge = load_font("consolas", 48)

    tick = 0
    game = Tenfall(seed=None, mute=False)

    running = True
    das = 0  # delayed auto shift for holding left/right
    move_dir = 0
    KEY_LEFT, KEY_RIGHT = False, False

    while running:
        dt = clock.tick(FPS_BASE)
        tick += 1

        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                running = False
            elif e.type == pygame.KEYDOWN:
                if e.key in (pygame.K_ESCAPE, pygame.K_p):
                    game.paused = not game.paused
                elif e.key == pygame.K_m:
                    game.mute = not game.mute
                elif e.key == pygame.K_n and game.game_over:
                    game = Tenfall(seed=None, mute=game.mute)
                elif e.key == pygame.K_SPACE:
                    game.hard_drop()
                elif e.key == pygame.K_DOWN:
                    game.soft_drop()
                elif e.key == pygame.K_LEFT:
                    KEY_LEFT = True; move_dir = -1; das = 0; game.move(-1)
                elif e.key == pygame.K_RIGHT:
                    KEY_RIGHT = True; move_dir = +1; das = 0; game.move(+1)
            elif e.type == pygame.KEYUP:
                if e.key == pygame.K_LEFT:
                    KEY_LEFT = False
                    if KEY_RIGHT:
                        move_dir = +1; das = 0
                elif e.key == pygame.K_RIGHT:
                    KEY_RIGHT = False
                    if KEY_LEFT:
                        move_dir = -1; das = 0

        # Auto-shift for held movement keys
        if move_dir != 0 and not game.paused and not game.game_over:
            das += 1
            if das > 8 and das % 2 == 0:
                game.move(move_dir)

        game.update(tick)
        render(game, screen, tick)
        pygame.display.flip()

    pygame.quit()

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Fatal error:", exc)
        pygame.quit()
        sys.exit(1)
