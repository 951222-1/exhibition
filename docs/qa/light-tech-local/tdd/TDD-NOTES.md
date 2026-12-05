# Light technology UI — TDD evidence and expectation rationale

Scope: only index.html, assets/app.js, assets/style.css, tests/frontend.test.mjs edited by this implementation agent. No stage/commit/push, no dependency install, no network fetch. README.md, root exhibition-link Markdown, and docs/qa baseline artifacts belong to the parent agent and were not edited here.

## Verified sequence

- 00-baseline.log: original 40 tests pass.
- 01-two-radios-RED/GREEN.log: static HTML now has exactly taiwan/overseas native radios outside the sidebar, individually form-associated, initially disabled; Taiwan checked and hidden canonical value taiwan. RED caught the former all-region radio.
- 02-canonical-default-RED/GREEN.log: invalid/empty canonical values normalize before loading and before region-scoped menus; no mixed results/facets. RED caught empty canonical initialization. The RED pending-fetch fixture naturally left its normal 15-second load timeout alive; the test failed on the intended assertion, not a timeout error.
- 03-preserving-reset-RED/GREEN.log: clearFilters, canceled native form reset and empty-state clear each clear all non-region criteria, preserve Taiwan or overseas, restore not-ended/date-asc, clear invalid dates/applied hint, and retain focus behavior. RED caught overseas being reset to Taiwan.
- 03-behavior-regression.log: all 42 tests passed after precisely replacing superseded all-region expectations.
- 04-blue-palette-RED/GREEN.log: cold white/ice-blue surfaces, dark-blue ink, blue controls/focus/hover, warm date and cool location facts, cyan status accent; all legacy green/cream interaction values removed. RED caught old paper color.
- 05-rounding-RED/GREEN.log: two equal region columns, capsule controls, consistent 10/12px corners, lightly outlined white rows with dense 6px gaps. Both tests RED first (old 3-column layout and missing radius tokens).
- 06-canonical-direct-events-RED/GREEN.log: canonical hidden input also handles default non-bubbling programmatic input/change events. Bubbling events continue through the existing form handler exactly once. RED caught checked radios/results not following a direct hidden-input event.
- 07-release-token-RED/GREEN.log: HTML CSS/module entry plus app core import and test import use light-tech-1. No core contents changed.
- 08-complete-suite.log: 45 tests passed before the final darker cyan refinement.
- 09-dark-cyan-RED/GREEN.log: cyan text token darkened to #086b78 for the parent's small-text contrast acceptance gate; no contrast claim is made here. Strengthened canonical regression now independently selects overseas + DE + Düsseldorf before EVERY invalid value, including '', 'all', 'unknown', 'TW', 'invalid', 'TAIWAN', for BOTH input/change.
- final-npm.log: npm test, 45/45 pass, zero failures/skips/cancellations.
- final-static.log: balanced HTML and unique IDs, exact native radio contract, balanced CSS delimiters and resolved custom properties, JavaScript syntax, real build_site function exercised on scratch-only mirror and copied public-file bytes verified. core.mjs and formal events.json verified byte-identical to HEAD.
- final-gitdiff.log: git diff --check passes. final-frontend-diff.log preserves the complete four-file diff. final-index-check.log confirms no staged files. final-git-status.log records parent-owned parallel docs/baseline edits separately.

## Why existing expectations changed

1. The approved UI contract removes all-region navigation. Only frontend directory defaults changed from 3 shown fixtures / 4 total to 2 Taiwan fixtures / 4 total. The denominator still intentionally counts all data. Pure core.filterEvents({}) and all-status API tests are unchanged.
2. Country/city facets now represent only the active directory: default country option count is 2 (unlimited + Taiwan) instead of 3. Tests choosing DE explicitly switch overseas first; cross-directory transitions still assert stale city/country removal, and the month facet remains global as before.
3. Native-radio fixtures now mirror the actual two-radio HTML, with value-based lookups where old positional indices referred to the removed all option. Initial/loading/error/retry/disabled, topic isolation, external direct events, mobile-collapse behavior and keyboard/native markup assertions remain covered.
4. Reset no longer navigates to all regions. Old reset expectations were changed to preserve the selected region (including after failed loading). Search/topic/date/status/sort clearing assertions remain intact and are reinforced by a two-regions × three-clear-paths test.
5. CSS expectations replace green with semantic primary blue and three columns with two. Existing compact sizing, original Chinese fonts, 16px content, 44px targets, visible links/warnings, no zoom/scale/truncation and mobile layout assertions remain intact.
6. Release token assertions intentionally follow the approved light-tech-1 cache release.

## Final tokens

- paper #f4f8ff; surface #ffffff; ink #18324f; primary #1664d9; primary-hover #104eb2; focus #0969da.
- muted #52677f; line #cbd9eb; control-line #829ab8; wash #eaf2ff.
- accent #086b78; accent-wash #e3f6f8.
- date ink/bg #8c350b / #fff0e3; place ink/bg #145581 / #e6f3ff.
- warning ink/bg #87420e / #fff3e8; warning-line #dfbd9e; danger ink/bg #b4233d / #fff1f4.
- radius-control 12px; radius-row 12px; radius-small 10px; radius-pill 999px.
- Directory width min(1440px, 100% - 48px), desktop sidebar 230px, 24px layout gap, rows 8px block + 10px inline padding and 6px inter-row gap; mobile geometry remains the existing responsive layout.

## Remaining acceptance boundary

No browser was launched. Real Chrome six-size layout/density/native-keyboard interaction, visible-text contrast >=4.5 and independent review are intentionally delegated to the parent agent. No currently failing automated test or static check. No backend suite rerun by this agent (parent already verified 128); backend/core/data files remain untouched.
