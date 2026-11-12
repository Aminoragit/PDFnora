# Detached scripts on large type

The normal row tolerance separates a raised or lowered glyph from large type. The
new pass requires a nearby source index, matching size and baseline displacement,
and a unique geometric owner. It preserves original glyph objects and leaves stacked
math and ambiguous candidates to the existing path. The page is capped at 10,000
lines and 50,000 glyphs. No native extension change is required.

| Source | Render and extracted result |
|---|---|
| DINO p1 | Author numbers and affiliation marks attach to the expected names. The small `∗Univ.` note stays in place. |
| TEMPO p6, p9, p10, p20 | Chart/title subscripts read as `NO2` and `NOx`. |
| NASA GEOS p8 | `Surface NO2 is lower` retains its subscript. |
| IPCC p61 | `GtCO2-eq` keeps the `2` before the unit suffix. |
| KDI p141 | Chart title numbers follow their host phrases. |
| Samsung p26 | `2)` follows `폐기물`. The existing detached `1)` before the row remains unresolved. |
| NIST Handbook p51 | The form's `EXT` label is a separate field. The first draft's candidate was rejected by narrowing the marker grammar. |
| IPCC p59, KDI p134, TEMPO p17 and p22 | Rendered chart/table checks. Analysis-only grouping differences can occur because `analyze_pdf` consumes the original text layer and `extract` excludes table-owned glyphs before layout. |

The DINO p1 and TEMPO p9 word LCS scores rose from 0.9787 and 0.9811 to 1.0.
The integrated native comparison preserved all non-whitespace characters in words,
blocks and analysis paragraphs. See the [re-audit](reading-order-reaudit-2026-11-12.md)
for selected timing and regression results.
