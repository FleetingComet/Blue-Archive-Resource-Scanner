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

**Server**:
The game server the connected client belongs to (global, jp, ...), independent
of the client's UI language.
_Avoid_: region (a **Region** is a rectangle), locale

**Template**:
A **Script space** image cropped from a client screen, matched against a
screenshot to recognise a UI element.
_Avoid_: icon (reserved for item/equipment artwork)

**Common template**:
A **Template** whose art is the same on every **Server**, stored once outside
the per-server folders.
_Avoid_: universal template

**Dialog**:
A modal panel shown over a dimmed screen, dismissed through its own controls
rather than by reaching the screen behind it.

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

**Student**:
A unit you pull, own, and raise in the game. The same girl can be more
than one **Student**: Azusa in her normal outfit and Azusa in a swimsuit
outfit are two **Students**.
_Avoid_: character

**Form**:
One of the two linked rows for the same **Student**, as in the dual-form
case Hoshino (Armed) (ids 10098 and 10099). Both rows are one owned
**Student**, shown in one slot in the game like a costume - never two
**Scanned characters**.
_Avoid_: style, alternate form

**Variant**:
A second **Student** of the same girl with a new outfit and new skills,
like Azusa (Swimsuit) or Azusa (Racing) next to Azusa. A **Variant** has
its own name, stats, and skills, and you pull and raise it apart from the
base **Student**. Players often call a **Variant** an **Alt**.
_Avoid_: alternate style, form

**Scanned character**:
One **Student** as read by this scanner in one scan. It may have a name
and no id yet.
_Avoid_: scanned student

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
