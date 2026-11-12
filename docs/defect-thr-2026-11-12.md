# Vertical rule hints in hierarchical reading order

The OCR raster projection represents every dense column in a filled shape as a
rule hint. THR now considers only the edges of contiguous runs. A vertical cut
requires at least two boxes on each side, overlapping vertical extents, and no
crossing box in the overlap beyond the OCR tolerance. Other THR partitions remain
available when a candidate fails.

TEMPO p7 improved from 5/6 to 6/6 region pairs and 0.9598 to 1.0 word-pair
agreement before OCR noise filtering. Inspection of the comparison overlays
showed the Bank of England p48 lower diagram blocks staying together, the ECI
p5 figure preceding its label, and the NASA eclipse p12 caption staying in one
group. `reading_order_center_split` on ECI p5 identifies the existing fallback
when a raster edge no longer qualifies. On the rotated NIST p53 form, the
vertical-overlap guard prevents a disjoint cut through the form fields. The
label `PAGES` still has ambiguous placement in that raster form.

The TEMPO comparison overlays cover p1, p3, p7 and p10–12. On p7 the upper
map completes before the lower map, and the adjacent table stays atomic.
The map pages retain their labels and footers. The maps have no single
independent internal text order, so those overlays verify ownership and local
grouping rather than impose a document-wide label sequence.

The regression cases exercise a dense run crossing a text box and an actual
separator between two columns. The 21-reference re-audit and native/OCR corpus
comparisons are in the [integration record](reading-order-reaudit-2026-11-12.md).
