# Celeste-Inspired Input Forgiveness Demo

A small, single-file Pygame demo built for an international-course final
proposal. It is **not** a full game — it exists to *demonstrate and visualize*
the **input forgiveness algorithm** used in precision platformers such as
*Celeste*.

Four short levels each spotlight a different forgiveness mechanic, and you can
toggle all forgiveness on/off at runtime (Strict vs. Forgiveness mode) while
watching live timers, glows, particles and pop-ups in the HUD. This makes it
easy to *feel* and *explain* why these techniques make a game fairer.

---

## Demo Purpose

Tight platformers feel "responsive" not because their physics are realistic,
but because they quietly **forgive small human timing errors**. This demo
isolates four classic forgiveness techniques so you can compare a strict
implementation against a forgiving one:

1. **Coyote Time** — you may still jump for a brief window (`0.12 s`) *after*
   walking off a ledge.
2. **Jump Buffering** — if you press jump slightly *before* landing (`0.12 s`),
   the game remembers it and jumps the instant you touch the ground.
3. **Variable Jump Height** — holding `Space` produces a tall jump; tapping it
   produces a short hop.
4. **Corner Correction** — if your head only clips the *corner* of a platform
   while jumping, you are nudged a few pixels sideways so you slip past instead
   of getting stuck.

---

## Controls

| Key | Action |
| --- | --- |
| `A` / `D` or `←` / `→` | Move left / right |
| `Space` | Jump (hold for a higher jump in Forgiveness mode) |
| `F` | Toggle **Strict Mode** ↔ **Forgiveness Mode** |
| `R` | Reset the current level (and its attempts counter) |
| `N` / `P` | Jump to next / previous level |
| `S` | Save a screenshot to `./screenshots` |
| `Esc` | Quit |

The compact top-left HUD shows: current **Level (x / 4 + name)**, **Mode**,
**Attempts**, a **Coyote-time bar**, a **Jump-buffer bar**, and a live
**algorithm status** such as `Coyote active`, `Buffer ready`, `Coyote jump!`
or `Buffered jump!`.

---

## The Four Levels

| # | Level | What it demonstrates |
| - | ----- | -------------------- |
| 1 | **Basic Gap** | Warm-up. Simple platforming to get used to the controls; the flag is easy to reach. |
| 2 | **Coyote Time Test** | A jump that must start right at a ledge. In **Strict** mode a slightly-late press (after you leave the edge) drops you into the pit; in **Forgiveness** mode coyote time still lets you jump for ~0.12 s. |
| 3 | **Jump Buffer Test** | Drop onto a narrow ledge and immediately jump again. In **Strict** mode pressing `Space` during the fall is wasted; in **Forgiveness** mode the buffered press fires the moment you land. |
| 4 | **Combined Challenge** | Final showcase: a coyote edge jump, normal hops, and a buffered landing combined. Reaching the flag shows **"Demo Complete!"**. |

Reaching a flag auto-advances to the next level after a short banner. You can
also move freely between levels with `N` / `P`.

---

## Strict Mode vs. Forgiveness Mode

### Strict Mode
- Jump only fires while the player is **physically standing** on a platform on
  the exact frame `Space` is pressed.
- **No** coyote time, **no** jump buffering, **no** variable jump height,
  **no** corner correction.
- No glows, pop-ups, or particles appear — input is unforgiving.

This mode feels stiff and "unfair": jumps near ledges and just before landing
are frequently dropped.

### Forgiveness Mode
- Coyote time, jump buffering, variable jump height, and corner correction are
  all enabled.
- A yellow **glow ring** appears under the player while the coyote window is
  open; a blue **chevron** appears above the player while a jump is buffered.
- When a coyote or buffered jump actually fires, a **pop-up** (`Coyote jump!` /
  `Buffered jump!`) and a small **particle burst** play near the character.

Switching with `F` while attempting the same jump makes the difference obvious.
The grace windows are intentionally short (`0.12 s`) so the game stays a
challenge — it is *fair*, not *easy*.

---

## Short Explanation for a Proposal

> **Input forgiveness algorithms** are a set of small timing- and
> collision-tolerance rules that compensate for the gap between a player's
> *intent* and their *exact frame-perfect input*. Instead of treating input as
> instantaneous and unforgiving, the game introduces short grace windows and
> minor positional corrections. **Coyote time** keeps the "can jump" state valid
> for a few frames after the character leaves a platform. **Jump buffering**
> stores a jump request for a few frames so it can fire the moment the character
> lands. **Variable jump height** maps how long the jump button is held to jump
> strength, giving fine-grained control. **Corner correction** resolves
> near-miss head collisions by nudging the character past the platform corner.
> Individually each rule changes behaviour by only ~0.1 seconds or a few pixels,
> but together they dramatically improve perceived responsiveness and fairness
> without altering the underlying physics — a key reason games like *Celeste*
> feel so precise.

---

## How to Run

```bash
pip install -r requirements.txt
python main.py
```

Requirements:
- Python 3.8+ (developed/tested on 3.13)
- `pygame` (see `requirements.txt`)

The window is **960 × 540** and runs at **60 FPS**. Reach the green flag at the
end of each level; fall into a pit and you respawn at the start with the
attempts counter increased. Screenshots are saved to a `screenshots/` folder
next to `main.py` (handy for the proposal).

---

## Code Structure

Everything lives in `main.py`, organized into small classes:

- **`Platform`** — a solid `pygame.Rect` that can be drawn and collided with.
- **`Player`** — movement, gravity, collision, and all four forgiveness
  mechanics. The coyote-time, jump-buffer, variable-height and corner-correction
  logic is documented with inline comments right where it is implemented, and is
  shared unchanged across every level.
- **`Level`** — pure geometry (platforms, spawn, goal flag) for one challenge.
- **`LevelManager`** — holds the four levels and tracks the active one.
- **`Particle`** / **`Popup`** — lightweight visual feedback for jump events.
- **`HUD`** — the compact rounded panel, animated timer bars, and control bar.
- **`Background`** — gradient sky, stars, mountain silhouettes, and snow.
- **`Game`** — window, main loop, input handling, world events, and effects.

Tuning constants (timings, speeds, correction pixels, palette) are grouped at
the top of `main.py` so they are easy to experiment with during a demo.
