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

Shooting is semi-automatic: a shoot key swings the stick once, on the press.
If the puck is out of reach at that moment the swing misses — the swing is not
held until the puck arrives, so a further shot needs a release and another
press.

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

Set `SCREEN_WIDTH` / `SCREEN_HEIGHT` at the top of `src/config.py`. Everything
scales from there, so the game looks and plays the same at any size:

* **Lengths** — skater and puck radii, goalie size, goal depth, strike reach —
  are written for a reference window (`DESIGN_HEIGHT`) and scaled through
  `scale_px()` / `scale_int()`.
* **Speeds** scale the same way, so the puck still takes the same time to cross
  the rink and a match runs to roughly the same length.
* **Menus** scale with the window height; any line too wide is shrunk until it
  fits, and text blocks are positioned by their centre and stacked by measured
  height, so nothing clips or overlaps at any aspect ratio.
* **Settings ranges** scale alongside their defaults, so the menu never clamps
  a scaled value back to an unscaled bound.

Verified from 400×200 through 1920×1080.

On a very small window the whole-pixel rounding compresses some ratios — at
400×200 both user and AI speed land on 2, so your only edge is the boost. The
settings menu (`S`) is there to fine-tune.

## Notes on the simulation

* Speeds and distances are in **pixels per reference frame** (1/60 s, set by
  `REFERENCE_FPS`). The loop runs one fixed step per reference frame of elapsed
  real time, so the game plays at the same speed at any frame rate and no step
  is ever large enough to tunnel the puck through a player. Drawing is capped
  separately by `RENDER_FPS_CAP` (0 for uncapped), and the current frame rate is
  shown in the corner.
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
