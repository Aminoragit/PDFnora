# Decorative marks misread as OCR words

The filter looks for regular runs of narrow vertical stripes, implausibly flat
alphanumeric boxes, a low-confidence ellipsis whose shape is too tall, and
overlap with several native glyph masks. The mask check measures the union
of the overlap so repeated glyph boxes cannot inflate the covered area.
Language and low confidence alone do not remove words. Adjacent words such as
the TEMPO p10 `ra` candidate survive unless they independently qualify.

The first integrated OCR run covered 102 pages in 13 PDFs against the existing
baseline. Crop review exposed punctuation ambiguity on rotated typewritten
tables. The final geometry check keeps standalone punctuation other than the
shape-confirmed ellipsis. An additional mask case prevents texture from being
appended to the native title on TEMPO p7. Existing word boxes selected 19 pages
for rerun after these corrections. The merged comparison shows 148 fewer OCR
tokens across 36 changed pages and no added OCR tokens. Of the 59 removed
TEMPO tokens, none matched a word in a PPTX text shape containing its centre.
The pinned PPTX SHA-256 is `8a74ea4d88a38a57671441adb28c1ac44f45d9d39a2e38276ee234f0aca7845e`.

| TEMPO page | OCR blocks centred above 112 pt | Before first native/hybrid block |
|---|---:|---:|
| 3 | 7 → 7 | 4 → 4 |
| 4 | 1 → 1 | 1 → 1 |
| 6 | 3 → 2 | 3 → 2 |
| 7 | 10 → 10 | 4 → 3 |
| 15 | 2 → 2 | 2 → 2 |
| 16 | 2 → 2 | 2 → 2 |

This counting method gives 25 → 24 banner blocks and 16 → 14 preceding the
first native or hybrid block. Short uncertain readings including `^` and
`TEMPO avaP ok ol` remain. No language-wide rejection was applied. The selected
Samsung report crop removals cover fragments of masked letters, and the KDI
auto-mode control shows no removed tokens. In forced OCR with refinement
disabled, NIST Handbook p41 retained all 314 words. KRIHS p7 retained 550 of
551 tokens. The excluded `이` box was a 23.53 × 1.50 pt sliver between text
rows, with no corresponding Korean glyph in its rendered crop. Installed English and Korean OCR
probes are recorded in the [installation report](install-validation-2026-11-12.md).
