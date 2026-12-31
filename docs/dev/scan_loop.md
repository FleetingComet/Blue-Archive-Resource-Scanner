# Scan loop

`ScreenState` (`src/core/state.py`) repeats navigate -> scan -> process over
the **screen graph** (`src/core/screen_graph.py`).

```mermaid
stateDiagram-v2
    [*] --> INIT
    INIT --> NAVIGATING: already on a screen we scan
    INIT --> CHECKING_CONTEXT
    CHECKING_CONTEXT --> NAVIGATING: next screen
    NAVIGATING --> PROCESSING: reached it
    PROCESSING --> CHECKING_CONTEXT: scanned
    CHECKING_CONTEXT --> [*]: none left
```

A failed navigation is retried; if it keeps failing, that screen is skipped and the loop moves on. A list screen (e.g. Students) sends the loop into its detail screen first.

`config/screen_config.json` only says which screens are turned on. Each
`ScreenSpec` owns its own scan action, processor and home/menu rules.
`main.run_post_processing` runs a processor only when its screen was scanned
successfully.

## Pause and resume

A running scan can be paused at a safe point - never mid-tap:

- `src/core/run_control.py` holds the gate every action checks before it
  acts: taps, screenshots and swipes (`src/utils/device`), waits
  (`src/utils/wait_utils.py`) and each scan-loop step (`src/core/state.py`).
- Pausing closes the gate, so the next check blocks and the run holds its
  place in memory. Resuming opens it and the run continues from that spot.
- The command arrives on stdin as `pause` / `resume`. The GUI writes it
  through `ProcessManager.send` (`gui/process.py`) and the terminal
  launcher writes it to the scanner it starts (`launch.py`). Only when you
  run `main.py` directly does your own terminal input reach it.
- The pause and stop hotkeys are configurable in Settings (defaults: F5
  toggles pause/resume while a run is active, F2 stops).

```mermaid
flowchart LR
    A[tap / screenshot / wait] --> B{Paused?}
    B -->|no| C[do it]
    B -->|yes| D[wait] --> B
```
