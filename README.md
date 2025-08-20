# TENFALL — Numbers Game Jam Entry

A clean, fast, and fully self‑contained Python/Pygame puzzler built for the theme **"Numbers"**.

## Core Mechanic

- Single number blocks (1–9) fall into a **10×18** grid.
- **Any adjacent orthogonal pair summing to 10 clears** (e.g., 1+9, 2+8, 3+7, 4+6, 5+5).
- Cascades create **combos** that grant higher score.
- The game speeds up as your score increases.

## Controls

- **← / →** — Move piece
- **↓** — Soft drop
- **Space** — Hard drop
- **P / Esc** — Pause / Resume
- **M** — Toggle mute
- **N** — New game (from Game Over)

## Scoring

- Each cleared cell: **10 points**.
- Each cascade step multiplies the gain (Combo x2, x3, …).

## Requirements

- Python 3.8 or newer
- `pygame` (`pip install pygame`)

## Run

```bash
python tenfall.py
```

## Notes

- No external assets required; simple tones are generated procedurally (muted by default on some systems).
- Best score is saved to `~/.tenfall/best.json`.
- The code is a single file, organized and commented for easy reading and jam submission.
- License: MIT.
