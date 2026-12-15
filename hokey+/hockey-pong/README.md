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
| Slower / faster (observer) | `LEFT` / `RIGHT` |
| Freeze and unfreeze the play (observer) | `SPACE` |
| Settings (while paused, or from the menu) | `S` |
| Line change (while paused) | `C` |
| Player / observer mode (in the menu) | `UP` / `DOWN` or `O` |
| Back to the menu (while paused) | `M` |
| Grow another head | `ALT`+`F4` |

Shooting is semi-automatic: a shoot key swings the stick once, on the press.
If the puck is out of reach at that moment the swing misses — the swing is not
held until the puck arrives, so a further shot needs a release and another
press.

The menu picks a formation with `LEFT`/`RIGHT`, switches mode with `UP`/`DOWN`
(or `O`), starts with `ENTER` and quits with `ESC`. Formations run from goalies
only up to a full line each way — five skaters a side, you at centre with two
wingers and a pair of defencemen.

## The roster

A side is a squad, not the handful of skaters the formation happens to spawn.
Each one carries three forward lines and two defence pairs — thirteen players
at a full 5 v 5, five of them on the ice and eight on the bench — and every one
of them is somebody: a jersey number, a Finnish surname, five ratings out of
ten and a way of playing. They are rolled fresh for each match, so no two games
are played by the same squad.

* **Ratings** — `skating`, `shooting`, `passing`, `defence` and `stamina`.
  Skating spreads a player either side of the **AI Speed** base; shooting and
  passing decide how far off true each of those goes; passing and defence
  together decide how often the player talks themselves out of the best play;
  stamina decides how long they last. First lines really are first lines: each
  line down the chart is rolled around a lower mean.
* **Styles** — a `sniper` shoots from further out and from tighter angles and
  would rather shoot than pass; a `playmaker` is the other way about and will
  make a pass that gains less ground; a `grinder` gets to the puck first on a
  tie, pressures closer and puts it deep sooner; an `offensive_d` joins the
  rush, a `stay_home_d` never does. A style is a set of multipliers on the
  tuning constants every player shares, not a second brain.
* **Positions** now mean something. The brain still gives out its roles by who
  is where, but the distance that decides it is weighted by whose job it is: a
  winger standing a stride closer to the net than a defenceman is still not the
  one left as the last man back, and a stay-at-home defenceman is barely in the
  running to be the forward left high up ice. Weighting rather than filtering
  keeps the brain's two guarantees intact — exactly one skater goes for the
  puck, somebody is always back — even on a side with nobody suited to a job.
* **Jersey numbers** are worn: each is drawn on the body it belongs to, in
  white, sized to the square that fits inside the skater rather than to the
  window. A skater is about nine pixels across at the default size, so there
  the number is as small as a number can be and still be one; raise **Player
  Radius** in the settings, or the window, and it reads properly. The goalies
  wear theirs too. Turn them off with **Jersey Numbers**.

### Lines, pairs and the bench

The squad is divided up once, when the match starts, and those groupings do
not move:

* **Forward lines 1, 2 and 3** — a centre and two wings each, nine forwards.
* **Defence pairs 1 and 2** — two defencemen each, four in all.

**Five players are on the ice: one forward line and one defence pair.** The
other eight are on the bench. That is the whole model — a change is picking a
different line, a different pair, or a different player for one of the five
places.

The five places themselves never move. There is a centre, a left wing, a right
wing, a left defence and a right defence, and each is filled for the entire
match by the same body on the ice; a change puts a different player *in* one of
them. So a change is instant and nobody skates on from anywhere — the number on
the shirt simply becomes somebody else's. (Underneath, this is also why it
works at all: each side's brain keys every decision it is holding on skater
identity, and a side whose players were swapped out wholesale would throw all
of that away mid-play.)

### Shifts: why you would change

Energy runs from 1 to 0. It falls while a player is on the ice — faster the
harder they are actually skating, and faster still for a low-stamina player —
and comes back while they sit. A tired skater is slower, misses by more and
makes worse decisions, so a line left out too long stops being a line. Flat
out, a full shift takes a player to a little under half, and two shifts on the
bench put them back.

A computer side works its own bench. It changes at every stoppage, and on the
fly once the shift is up and the play allows it — with the puck out of its own
end, or anywhere at all once it is desperate. **Shift Length** in the settings
says how long it waits.

**Your side is yours, and nobody changes it for you.** If you never look at the
bench, your line will skate itself into the ice — which is, after all, what
would happen.

### The change screen

Pause with `P` or `ESC`, then press `C`. Three keys: `UP`/`DOWN`, `ENTER`,
`ESC`.

Everything on it is ordered the way a line-up is read — centre, left wing,
right wing, left defence, right defence — so a position is always in the same
place, and the players waiting are grouped by position with the better of them
on top. The formations fill their places in a different order, to keep the
small ones balanced; the screen puts that right.

The top half is **who is on the ice** — position, number, name, style, energy,
how long they have been out, and the job their team brain is giving them this
very moment (`chase`, `support`, `rear_guard`, `block`, `mark`…, or `you` for
the one you are playing). It is the only place in the game that read is
visible.

The bottom half is **one list of every change you could make**, and the cursor
runs down all of it:

* the five units — `LINE 1`, `LINE 2`, `LINE 3`, `PAIR 1`, `PAIR 2` — each
  showing its numbers, how fresh it is, and whether it is `on ice`, `rested`,
  or part out (`2 out`) because a swap has broken it up;
* then every player on the bench.

`ENTER` does whichever one the cursor is on. A unit sends its whole line or
pair out together. A player goes on in the position they play and takes over
from whoever was there, so there is nothing to aim: pick the player, and where
they go is already decided.

The line underneath spells out what `ENTER` is about to do before you press it
— *"ENTER sends LINE 2 out: #51 Räsänen, #37 Ahonen, #63 Korhonen"*, or
*"ENTER sends #43 Mäkinen out at right wing, for #30 Kallio"*. Anything
already on the ice is drawn dim and does nothing, since it is on the list to
tell you so rather than to be picked.

Under that is the trade itself, as two rows of ratings — who would come **on**,
and under them whoever would go **off**:

```
            SKA  SHO  PAS  DEF  STA
 on  LINE 2  5.0  7.0  4.0  5.3  4.0
 off LINE 1  6.0  5.0  6.0  6.7  8.7
```

The incoming row is coloured against the outgoing one: green for a rating the
change gains, red for one it gives up. A player shows their own figures out of
ten; a line or a pair shows the average of the players in it, to a decimal
place, so the two are never confused. Who goes off is read off the ice rather
than off the depth chart, so after a swap has broken a line up the comparison
is still against whoever is actually out there — and says so, naming them
*"on ice now"* when they are no longer one line.

A swap can break a line up: send one of line 2's wingers out on their own and
neither line 1 nor line 2 is wholly out any more, so both read as rested. The
units still exist, and sending one out puts it back together.

## Observer mode

`UP`/`DOWN` in the menu swaps between playing and watching. In **observer**
mode a computer skater takes the centre you would have played, so every
formation becomes an even bots-versus-bots match — 1 v 1 up to a full 5 v 5 —
with nothing on the ice to control. The two sides run the same brain against
each other, which is the honest way to watch what a change to the tactics or to
**AI Skill** actually does: pause with `P` or `ESC`, adjust in the settings
menu, and the match carries on with the new numbers. Both benches look after
themselves here, since there is nobody to work either of them, and `C` shows
the blue one.

The one thing an observed match is no longer is repeatable: the two squads are
rolled fresh each time, so the same settings play out differently because the
players are different. Comparing a change to the tactics means watching more
than one match of it.

With nobody to play, the keys that would play the match run it instead.
`LEFT`/`RIGHT` step the speed and `SPACE` freezes the play and lets it go
again; the speed, and whether it is frozen, reads out in the top-right corner
opposite the frame rate. The speed can be set while frozen, so a scramble can
be stopped, wound down to a hundredth speed and let go again to see how it came
apart. This is playback speed, not a change to any number in the game: the
match clock (see below) carries every delay in the simulation with it, so a
slowed-down game is the same game slowed down rather than one whose sides have
suddenly grown quick-witted. The same match played at 0.01x and at 50x is the
same match, step for step.

The ladder is logarithmic, a 1-2-5 decade from `0.01` to `2137`, because speed
is perceived as a ratio: 0.01 to 0.02 is the same change to the eye as 1000 to
2000. Nothing in the simulation objects to the top of it — the step is always
the same size, so the physics at 2137x is the physics at 1x run more often —
but no machine can step through it. What limits the speed is simply how many
steps a second this one can run, and that is dominated by the goalies, which
each simulate the puck `PREDICTION_STEPS` frames ahead on every step, and by
the two team brains re-reading the play every reaction delay. On the machine
this was written on, flat out means roughly 9x real time at full strength and
about 22x with goalies alone.

So the speed is a request. A frame gives the simulation `MAX_FRAME_WORK` of
real time and drops whatever is still owed when that runs out, which keeps the
window answering a key press however fast the game has been told to run, and
the readout says what it is actually managing — `2137x (running 9.2x)`.

There is no reaction contest to win with nobody on the sticks, so a face-off in
observer mode is settled by a coin toss the moment the puck would have turned
red. Letting it time out the usual way would hand every single draw to the same
side.

## Layout

| Path | Contents |
| --- | --- |
| `src/config.py` | Rink geometry, positions, tuning constants and `Settings` |
| `src/gameclock.py` | The match clock: the time the simulation itself keeps |
| `src/rink.py` | The shape of the ice: rounded boards and the two `Goal`s |
| `src/classes.py` | `Puck`, `UserPlayer`, `AIPlayer`, `Goalkeeper`, `FaceOff` |
| `src/roster.py` | `Profile` and `Roster`: the squad, the lines and the bench |
| `src/tactics.py` | `TeamBrain`: one side's roles, positions and puck decisions |
| `src/text.py` | Fonts and text, scaled and shrunk to fit the window |
| `src/main.py` | Menus, the `Match` state machine and the game loop |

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

Positions — centre, two wings, two defencemen — decide where a side lines up
for a face-off, and which jobs each skater is the natural fit for once the
play starts (see [the roster](#the-roster)). What they do not do is hand
anybody a rectangle to stand in: each side has a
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

**AI Speed** is the base every computer skater reads — both sides and both
goalies — with each skater's own skating rating and tiredness spreading them a
little either side of it. The spread is the same on both sides, so no line is
quicker than the one it is playing against; individual players are. **User
Speed** is yours
alone, and its default is the higher of the two: at 800×600 that is 6 against 5,
an edge you keep on top of the boost. At 400×200 both round to 2 and the edge
disappears. Levelling or reversing them in the settings menu (`S`) is the way to
make the game harder.

## Alt+F4

Alt+F4 does not close Hockey Pong. It splits it: the window stays where it is
and a second game opens beside it, cascaded down and to the right so you can
see it arrive. The new window says which head it is in its title bar.

SDL closes a window on Alt+F4 itself, before a key ever reaches the game, so
`src/hydra.py` turns that off (`SDL_WINDOWS_NO_CLOSE_ON_ALT_F4`) and reads the
bare `F4` press out of the event queue instead. Every honest way out is left
alone — the window's close button, `ESC` in the menu, `Q` on the final whistle,
and the process is an ordinary one that an ordinary kill ends.

The heads are capped: one game starts at most `SPLITS_PER_HEAD` of them and the
line stops at `MAX_DEPTH`, so a leant-on Alt+F4 leaves a handful of rinks on the
desktop and then simply stops, with `(out of heads)` in the title. To play it
straight, set `HOCKEY_PONG_NO_HYDRA=1`:

```bash
HOCKEY_PONG_NO_HYDRA=1 python src/main.py
```

## Notes on the simulation

* Speeds and distances are in **pixels per reference frame** (1/60 s, set by
  `REFERENCE_FPS`). The loop runs one fixed step per reference frame of elapsed
  real time, so the game plays at the same speed at any frame rate and no step
  is ever large enough to tunnel the puck through a player. Drawing is capped
  separately by `RENDER_FPS_CAP` (0 for uncapped), and the current frame rate is
  shown in the corner.
* A frame will spend at most `MAX_FRAME_WORK` of real time stepping the
  simulation and drops the rest of what it owes. A window drag, a breakpoint
  and a speed past what the machine can run are then one problem with one
  answer: the loop keeps answering, and the game runs as fast as it can be run.
* Every delay in the simulation — strike cooldowns, the AI's reaction between
  decisions, how long a touch counts as possession, the wait before a face-off
  arms, the stall count — is measured against `gameclock`, which the loop
  advances one fixed step at a time. The game's clock therefore runs at the
  speed the game is being run at and stops dead when it is paused or frozen,
  instead of the wall running on behind a still rink.
* Runtime settings live in a single `Settings` instance that every object reads
  through, so a change in the settings menu applies immediately.
* If friction ever kills the puck, a stall timer starts a fresh face-off rather
  than leaving the match deadlocked.
