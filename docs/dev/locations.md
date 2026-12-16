# Locations

- The tables in `src/locations/` are just data. Each entry is a plain
  `Region`/`Location`, an `Anchored` value (a Region or Location plus the screen
  edges it is measured from), or an `AspectTarget` (a 16:9 value, an optional
  18:9 value, and a max-wide value). `AspectRegion` in the tables is the same
  type as `AspectTarget`.
- `ScriptSpace.for_screen(size)` turns every entry into a plain
  `Region`/`Location` once, through `ScriptTransform.resolve`: an `AspectTarget`
  resolves each of its variants (offset from center/right/bottom) and then
  blends the results by wide factor.
- Code that needs a location reads `space.locations.<Path>`. Do not resolve the
  raw declarations anywhere else - they are only input.
