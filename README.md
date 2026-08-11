# Hockey Pong

A top-down pygame hockey game: you skate against a zone-playing AI team, with
goalies, face-offs and a configurable score limit.

## Install and run

```bash
pip install -r requirements.txt
```

```bash
python src/main.py
```

## Controls

| Action | Keys |
| --- | --- |
| Move | `W` `A` `S` `D` |
| Boost (move and shoot harder) | hold `SPACE` |
| Shoot up / down / left / right | `I` / `,` / `J` / `L` |
| Shoot diagonally | `U` `O` `M` `.` |
| Shoot at the goal | `K` |
| Win the face-off | `SPACE` while the puck is red |
| Pause | `P` or `ESC` |
| Settings (while paused, or from the menu) | `S` |
| Back to the menu (while paused) | `M` |

The menu picks one of four formations with `LEFT`/`RIGHT`, starts with `ENTER`
and quits with `ESC`.

## Layout

| Path | Contents |
| --- | --- |
| `src/config.py` | Field geometry, tuning constants and the `Settings` object |
| `src/classes.py` | `Puck`, `UserPlayer`, `AIPlayer`, `Goalkeeper`, `FaceOff` |
| `src/main.py` | Menus, the `Match` state machine and the game loop |
| `tests/` | Headless unit tests for the simulation |

## Window size

Set `SCREEN_WIDTH` / `SCREEN_HEIGHT` at the top of `src/config.py`. The menus
scale with the window height, any line too wide for the window is shrunk to
fit, and text blocks are positioned by their centre and stacked by measured
height — so nothing clips or overlaps at any size or aspect ratio (verified
from 480×800 through 1200×800).

Skater, puck and goalie sizes stay in absolute pixels, so a much smaller window
makes for a more crowded rink. Those are all in the settings menu (`S`) if you
want to scale them down to match.

## Notes on the simulation

* Speeds and distances are in **pixels per reference frame** (1/60 s). Every
  update is scaled by the real frame time, so the game plays the same at any
  frame rate, and a stalled frame is capped to avoid tunnelling.
* Runtime settings live in a single `Settings` instance that every object reads
  through, so a change in the settings menu applies immediately.
* If friction ever kills the puck, a stall timer starts a fresh face-off rather
  than leaving the match deadlocked.

## Tests

```bash
python -m unittest discover -s tests
```

The tests drive the simulation headlessly (SDL dummy video driver) and need no
display.
