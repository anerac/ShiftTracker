from datetime import datetime, timezone
from excel_export import generiraj_excel

smjene = []

wb = generiraj_excel(smjene, language='hr')
wb.save("test_export.xlsx")