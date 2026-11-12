# SPDX-License-Identifier: Apache-2.0
"""Build examples/report.pdf, the two-column page with a merged-header table used in README.md.

    python examples/make_report.py examples/report.pdf   (needs reportlab)
"""
import sys
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
out = sys.argv[1]
c = canvas.Canvas(out, pagesize=A4)
W, H = A4
c.setTitle("Quarterly Report")
c.setFont("Helvetica-Bold", 18); c.drawString(60, H-70, "Quarterly Sales Report")
left = ["Sales grew in every region this quarter.", "The north led with strong retail demand,", "while online orders doubled year on year.", "Inventory stayed within planned levels.", "Returns fell for the third quarter in a row.", "Shipping costs were flat against last year.", "Staffing matched the seasonal forecast."]
right = ["Next quarter focuses on the south region.", "Two new stores open in early spring.", "Marketing shifts toward mobile channels.", "The board approved the expansion budget.", "Supplier contracts renew in March.", "Hiring plans add twelve new roles.", "Guidance is unchanged for the year."]
c.setFont("Helvetica", 11)
for i, (a, b) in enumerate(zip(left, right)):
    y = H - 110 - i*16
    c.drawString(60, y, a); c.drawString(320, y, b)
# table with merged header
x0, y0 = 60, H-300; cw = [120, 90, 90, 90, 90]; rh = 22
xs = [x0]
for w in cw: xs.append(xs[-1]+w)
rows = 5
ys = [y0 - r*rh for r in range(rows+1)]
for y in ys: c.line(xs[0], y, xs[-1], y)
for i, x in enumerate(xs):
    if i in (2, 4):
        c.line(x, ys[1], x, ys[-1])
    else:
        c.line(x, ys[0], x, ys[-1])
c.setFont("Helvetica-Bold", 10)
c.drawString(xs[0]+6, ys[0]-15, "Region")
c.drawCentredString((xs[1]+xs[3])/2, ys[0]-15, "2025")
c.drawCentredString((xs[3]+xs[5])/2, ys[0]-15, "2026")
for j, t in enumerate(["Q1", "Q2", "Q1", "Q2"]):
    c.drawCentredString((xs[j+1]+xs[j+2])/2, ys[1]-15, t)
c.setFont("Helvetica", 10)
data = [["North", "120", "135", "150", "171"], ["South", "98", "101", "110", "118"], ["Online", "64", "80", "129", "160"]]
for r, row in enumerate(data):
    for j, t in enumerate(row):
        if j == 0: c.drawString(xs[0]+6, ys[r+2]-15, t)
        else: c.drawRightString(xs[j+1]-8, ys[r+2]-15, t)
c.showPage(); c.save()
