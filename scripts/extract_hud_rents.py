"""Pull Salt Lake rows out of HUD's Small Area Fair Market Rents workbook.

Download it from https://www.huduser.gov/portal/datasets/fmr/smallarea/index.html
then run: python scripts/extract_hud_rents.py FY27_safmrs.xlsx
Needs openpyxl. Run it again each fall, when HUD publishes new rents.
"""

import csv
import sys
from pathlib import Path

import openpyxl

AREA = "Salt Lake City, UT HUD Metro FMR Area"
OUTPUT = Path(__file__).parent.parent / "src/deal_analyzer/data/hud_rents_salt_lake_fy2027.csv"

sheet = openpyxl.load_workbook(sys.argv[1], read_only=True, data_only=True).worksheets[0]
rows = sheet.iter_rows(values_only=True)
header = [" ".join(str(name).split()) for name in next(rows)]
wanted = ["ZIP Code", *(f"SAFMR {beds}BR" for beds in range(5))]
columns = [header.index(name) for name in wanted]
area = header.index("HUD Fair Market Rent Area Name")
found = sorted([row[i] for i in columns] for row in rows if row[area] == AREA)
if not found:
    raise SystemExit(f"No rows for {AREA}. Has HUD renamed the area?")
with OUTPUT.open("w", newline="") as file:
    writer = csv.writer(file, lineterminator="\n")
    writer.writerow(["zip_code", "studio", "1_bed", "2_bed", "3_bed", "4_bed"])
    writer.writerows(found)
print(f"Wrote {len(found)} ZIP codes to {OUTPUT.name}")
