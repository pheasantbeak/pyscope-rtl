# pyscope-rtl — agent instructions

- Before any UI work (GUI layout, colors, typography, spacing,
  components), read `DESIGN.md` in this directory and follow it.
  Design tokens there are normative; if the UI and DESIGN.md disagree,
  fix one of them in the same change, never leave them drifting.
- After changing DESIGN.md, validate it:
  `npx @google/design.md lint DESIGN.md` (errors and warnings: 0).
- The GUI default theme is Primer-style light; dark is switchable from
  the View menu. Chrome and canvas always share one theme.
- Run the test suite before reporting done:
  `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q`
