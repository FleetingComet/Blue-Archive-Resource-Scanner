# Blue Archive Resource Scanner

A game resource scanner: it drives the Blue Archive client through its UI,
reads screens with OCR, and turns them into structured resource data.

## Language

**Script space**:
The fixed 1280x720 design coordinate system that every **Region** and
**Location** is expressed in.
_Avoid_: virtual coordinates, 720p space, screen coordinates

**Device space**:
Physical pixels of the connected screen or game window.
_Avoid_: real coordinates, pixel space, screen space

**Script size**:
The 1280x720 reference size of **Script space**.

**Game area**:
The part of the device screen actually occupied by the game, excluding
pillarbox and letterbox bars.

**Script transform**:
The mapping between **Script space** and **Device space** for one connected
screen, derived from its **Game area** and scale.
_Avoid_: coordinate manager, scale manager

**Locations**:
The named Regions and Locations the scanner navigates and reads by (screens,
buttons, OCR search patterns), declared in **Script space**.

**Wide factor**:
A 0-to-1 measure of how much wider the **Game area** is than 16:9; **Locations**
interpolate between their 16:9 and widest variants by it.

**Anchored location**:
A Region or Location plus the screen edges it is measured from - left/top by
default, or center/right/bottom on either axis.
_Avoid_: offset wrapper, relative region

**Aspect target**:
A location declaration's 16:9 value plus its optional 18:9 and max-wide
variants; the **Script transform** interpolates between them by **Wide factor**.
_Avoid_: aspect region, aspect location, lazy location

**Screen graph**:
The one declaration per navigable screen that owns the screen's menu
location, **Scan action**, **Post-processing** entry and home/menu rules.
_Avoid_: screen map, screen config table

**Scan action**:
What reading a screen does - the scanner run for it - reported as success or
failure. Declared on the screen's **Screen graph** entry.

**Post-processing**:
The processor a successfully scanned screen feeds, run after scanning.
Declared on the screen's **Screen graph** entry.

**Deep Consultation level**:
An EX skill level above 5, reachable only by eligible students through
Deep Consultation.

**Change set**:
The subset of settings the wizard asked about, merged onto the previous
settings instead of rebuilding them; options outside it survive untouched.

**Hotkey**:
A key or key combo that controls a run from any window, even while the game
has focus (stop, pause/resume). Configured in Settings and stored in
`config/hotkeys.json`.
_Avoid_: shortcut, macro, keybind

**Pause**:
Holds a run at its next safe point - never mid-tap - keeping all progress in
memory.
_Avoid_: suspend, freeze, hold

**Resume**:
Lets a paused run continue from exactly where it stopped.
_Avoid_: unpause, restart
