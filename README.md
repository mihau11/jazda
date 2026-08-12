# Hockey Pong

A top-down pygame hockey game: you skate against an AI team that plays
positional hockey, with goalies, face-offs and a configurable score limit — or
sit the game out and watch two computer lines play each other.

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
| Player / observer mode (in the menu) | `UP` / `DOWN` or `O` |
| Back to the menu (while paused) | `M` |

Shooting is semi-automatic: a shoot key swings the stick once, on the press.
If the puck is out of reach at that moment the swing misses — the swing is not
held until the puck arrives, so a further shot needs a release and another
press.

The menu picks a formation with `LEFT`/`RIGHT`, switches mode with `UP`/`DOWN`
(or `O`), starts with `ENTER` and quits with `ESC`. Formations run from goalies
only up to a full line each way — five skaters a side, you at centre with two
wingers and a pair of defencemen.

## Observer mode

`UP`/`DOWN` in the menu swaps between playing and watching. In **observer**
mode a computer skater takes the centre you would have played, so every
formation becomes an even bots-versus-bots match — 1 v 1 up to a full 5 v 5 —
with nothing on the ice to control. The two sides run the same brain against
each other, which is the honest way to watch what a change to the tactics or to
**AI Skill** actually does: pause with `P` or `ESC`, adjust in the settings
menu, and the match carries on with the new numbers.

There is no reaction contest to win with nobody on the sticks, so a face-off in
observer mode is settled by a coin toss the moment the puck would have turned
red. Letting it time out the usual way would hand every single draw to the same
side.

## Layout

| Path | Contents |
| --- | --- |
| `src/config.py` | Rink geometry, positions, tuning constants and `Settings` |
| `src/rink.py` | The shape of the ice: rounded boards and the two `Goal`s |
| `src/classes.py` | `Puck`, `UserPlayer`, `AIPlayer`, `Goalkeeper`, `FaceOff` |
| `src/tactics.py` | `TeamBrain`: one side's roles, positions and puck decisions |
| `src/main.py` | Menus, the `Match` state machine and the game loop |
| `tests/` | Headless unit tests for the simulation |

## The rink

The ice is a proper rink rather than a box. The boards run right around it with
the corners rounded off, and the puck comes off a curve the way it should —
turned along the boards instead of squarely back.

Each net stands on a goal line set in from the end boards, so there is ice
behind it to work in, and both ends carry their crease, face-off circles and a
blue line marking off the zone. A net is solid from its sides and its back and
open only across the mouth, which means the mouth is the one way the puck can
get in: a goal is simply the puck in the net, and nothing that comes around
from behind counts. Skaters are held out of both nets, and everything on the
ice — puck and skaters alike — is kept inside the one board shape, so nothing
can end up in a corner that is not really there.

The zone behind the goal is worth playing. Checked with nothing on, the AI puts
the puck deep past the net into the corner, where its forecheck can go and win
it back, rather than throwing it away up the middle.

## Team play

Positions — centre, two wings, two defencemen — decide only where a side lines
up for a face-off. Once play starts nobody holds a rectangle: each side has a
single `TeamBrain` that reads the play and hands every computer skater a
`Directive` — a spot to skate to, and for the one skater it puts on the puck,
what to do with it. Deciding for the side at once rather than per skater
is what holds the two properties a set of individuals cannot: exactly one
skater goes for the puck, and somebody is always back between the puck and
their own net.

* **Possession.** Whichever side last played the puck owns it for a moment, so
  a shot or a pass keeps its side attacking instead of dropping everyone to
  neutral the instant the puck leaves a stick. Only once nobody has touched it
  for a while does it come down to who is nearest. Changes need to hold for a
  moment to count, so a scramble is not a flicker.
* **Roles.** `chase` goes for the puck — at the point it can *intercept*, not
  where the puck is now — or pressures the carrier from the goal side while
  defending. `rear_guard` holds the line between the puck and the net, and on a
  side with bodies to spare a second defenceman takes the `partner` job and
  covers the side the first has left. `support` gives the carrier a short option
  on the open side and `trailer` backs the play up as the safety valve, fanning
  out either side of the middle when there is more than one.
* **Defending**, the deepest skater turns into `block` and stands in the
  shooting lane, the rest `mark` opponents from the goal side, and anyone caught
  further out than the puck `backcheck`s — gets between the puck and the net
  first and picks a man up once they are there, rather than following the play
  in from behind. One forward is deliberately left `high` up ice: five skaters
  collapsing around their own net can win the puck back and have nobody to give
  it to. The chase job is sticky — taking it over needs a clear margin as well
  as time, or two skaters a hair apart would trade it every decision.
* **Spacing.** Roles are worked out one at a time, and several of them are
  measured along the line from the puck back to the side's own goal, so a full
  side would queue up single file along it — a defence covering one lane and
  leaving the rest of the ice open. A last pass pushes the orders apart until no
  two send a skater to within a body's width of each other. The chaser is left
  where it is, since it has to go where the puck is; everybody else gives way.
* **With the puck.** In order of ambition: shoot at the gap the goalie is
  leaving, pass up ice through a clear lane (led to where the receiver will
  be), carry it, or — checked with nothing on — give it to a team-mate in more
  space, and failing that put it deep in the corner. A checker standing on the
  carrier does not block a pass, since the puck goes around them, but it does
  stop a shot.
* **Your own line.** Your team-mates run the same brain, and it reads you as
  part of the side: carry the puck and they support you rather than crowd it.
  If you are nearest but not going for the puck, one of them covers.
* **The goalies** predict where a shot will cross their line, bounces and
  friction included, and look for an open team-mate up ice to play the save out
  to before banking it off a wall.

Difficulty is a matter of how the AI thinks rather than how fast it skates.
**AI Skill** in the settings menu sets three things: how long it plays off a
stale read of the ice between decisions, how far off true its passes and shots
go, and how often the skater on the puck talks itself out of the best play and
settles for the next one down. A weak side is one that is a beat late, misses
its target and takes the second-best option — which is what being outplayed
actually looks like.

## Window size

Set `SCREEN_WIDTH` / `SCREEN_HEIGHT` at the top of `src/config.py`. Everything
scales from there, so the game looks and plays the same at any size:

* **Lengths** — skater and puck radii, goalie size, net depth, strike reach —
  are written for a reference window (`DESIGN_HEIGHT`) and scaled through
  `scale_px()` / `scale_int()`.
* **The rink** is proportional instead: the corner radius, goal lines, blue
  lines, circles and goal mouth are all fractions of the window, so the ice
  keeps its shape rather than its pixel count. The net depth is held back from
  the goal line so a tall narrow window cannot back a net into the boards.
* **Speeds** scale the same way, so the puck still takes the same time to cross
  the rink and a match runs to roughly the same length.
* **Menus** scale with the window height; any line too wide is shrunk until it
  fits, and text blocks are positioned by their centre and stacked by measured
  height, so nothing clips or overlaps at any aspect ratio.
* **Settings ranges** scale alongside their defaults, so the menu never clamps
  a scaled value back to an unscaled bound.

Verified at 400×200, 800×600, 1280×720, 1920×1080 and a portrait 400×800.

On a very small window the whole-pixel rounding compresses some ratios — at
400×200 both user and AI speed land on 2, so your only edge is the boost.

**AI Speed** covers every computer skater — both sides and both goalies — so no
line is quicker than the one it is playing against. **User Speed** is yours
alone, and its default is the higher of the two: at 800×600 that is 6 against 5,
an edge you keep on top of the boost. At 400×200 both round to 2 and the edge
disappears. Levelling or reversing them in the settings menu (`S`) is the way to
make the game harder.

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
