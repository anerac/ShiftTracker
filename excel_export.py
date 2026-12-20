from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from openpyxl import Workbook
from translations import translations
import database
from utils import racun_trajanja
from openpyxl.styles import Font, PatternFill, Alignment

def dohvati_smjene_za_izvoz(user_id, datum_od=None, datum_do=None):
    zavrsene = database.dohvati_zavrsene_smjene(user_id)

    if datum_od is None and datum_do is None:
        return zavrsene[::-1]

    if datum_od is None or datum_do is None:
        raise ValueError('required_fields')
    if datum_od > datum_do:
        raise ValueError('invalid_date_range')

    filtrirane = []
    for smjena in zavrsene:
        pocetak = datetime.fromisoformat(smjena[1])
        pocetak_lokalno = pocetak.astimezone(ZoneInfo(smjena[5])).date()
        if datum_od <= pocetak_lokalno <= datum_do:
            filtrirane.append(smjena)

    return filtrirane[::-1]

def generiraj_excel(smjene, language='en'):
    prijevodi = translations[language]
    wb = Workbook()
    ws = wb.active
    ws.title = prijevodi['shifts']
    zaglavlje = [prijevodi['start_date'], prijevodi['show_start'], prijevodi['end_date'], prijevodi['show_end'],
                 prijevodi['duration'], prijevodi['decimal_hours'], prijevodi['note']]
    ws.append(zaglavlje)
    ukupno_minuta = 0
    for smjena in smjene:
        pocetak = datetime.fromisoformat(smjena[1])
        kraj = datetime.fromisoformat(smjena[2])
        sati, minute = racun_trajanja(pocetak, kraj)
        trajanje = timedelta(hours=sati, minutes=minute)
        decimalni_sati = sati + minute / 60
        ukupno_minuta += sati * 60 + minute
        pocetak_lokalno = pocetak.astimezone(ZoneInfo(smjena[5]))
        kraj_lokalno = kraj.astimezone(ZoneInfo(smjena[5]))
        datum_pocetak = pocetak_lokalno.date()
        datum_kraj = kraj_lokalno.date()
        vrijeme_pocetak = pocetak_lokalno.time()
        vrijeme_kraj = kraj_lokalno.time()
        ws.append([datum_pocetak, vrijeme_pocetak, datum_kraj, vrijeme_kraj, trajanje, decimalni_sati, smjena[3]])

    ukupno_sati = ukupno_minuta // 60
    preostale_minute = ukupno_minuta % 60
    ukupno_trajanje = timedelta(
        hours=ukupno_sati,
        minutes=preostale_minute
    )
    ukupno_decimalno = ukupno_minuta / 60
    ws.append([None, None, None, prijevodi['total'], ukupno_trajanje, ukupno_decimalno, None])
    formati = [
        "DD.MM.YYYY.",
        "HH:MM",
        "DD.MM.YYYY.",
        "HH:MM",
        "[h]:mm",
        "0.00"
    ]

    for redak in range(2, ws.max_row+1):
        for stupac, format_celije in enumerate(formati, start=1):
            ws.cell(row=redak, column=stupac).number_format = format_celije
        biljeska = ws.cell(row=redak, column=7)
        biljeska.number_format = "@"
        biljeska.data_type = "s"
    ws["E" + str(ws.max_row)].number_format = "[h]:mm"
    ws["F" + str(ws.max_row)].number_format = "0.00"
    for celija in ws[ws.max_row]:
        celija.font = Font(bold=True)

    sirine = [16, 12, 16, 12, 12, 16, 30]

    for stupac, sirina in enumerate(sirine, start=1):
        ws.column_dimensions[ws.cell(row=1, column=stupac).column_letter].width = sirina

    for celija in ws[1]:
        celija.font = Font(bold=True, color="FFFFFF")
        celija.fill = PatternFill(
            fill_type="solid",
            fgColor="4472C4"
        )
        celija.alignment = Alignment(
            horizontal="center",
            vertical="center"
        )
    ws.row_dimensions[1].height = 25
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:G{ws.max_row - 1}"
    return wb