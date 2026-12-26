from flask import Flask, render_template, redirect, url_for, flash, session, request, send_file
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import database
import sqlite3
import os
from flask_wtf.csrf import CSRFProtect
from translations import translations
from urllib.parse import urljoin, urlsplit
from utils import racun_trajanja
from io import BytesIO
from datetime import date
from excel_export import generiraj_excel, dohvati_smjene_za_izvoz


app = Flask(__name__)
app.secret_key = os.environ['SECRET_KEY']

app.config['SESSION_COOKIE_SECURE'] = (
    os.environ.get('SECURE_COOKIES') == 'true'
)

csrf = CSRFProtect(app)

database.inicijaliziraj_bazu()

def t(key):
    language = session.get('language', 'en')
    return translations[language].get(key, key)

@app.context_processor
def inject_translations():
    return {'t': t}

def validiraj_lokalno_vrijeme(novo_vrijeme, originalno_vrijeme, zona_smjene):
    lokalno_vrijeme = originalno_vrijeme.astimezone(zona_smjene)
    lokalno_vrijeme_cp = lokalno_vrijeme.replace(second=0, microsecond=0, tzinfo=None)
    if lokalno_vrijeme_cp == novo_vrijeme:
        return originalno_vrijeme
    novo_lokalno = novo_vrijeme.replace(tzinfo=zona_smjene)
    novo_utc = novo_lokalno.astimezone(timezone.utc)
    provjera_lokalno = novo_utc.astimezone(zona_smjene)
    if provjera_lokalno.replace(tzinfo=None) != novo_vrijeme:
        raise ValueError('nonexistent_local_time')
    prvo_vrijeme = novo_vrijeme.replace(tzinfo=zona_smjene, fold=0)
    drugo_vrijeme = novo_vrijeme.replace(tzinfo=zona_smjene, fold=1)
    if prvo_vrijeme.utcoffset() != drugo_vrijeme.utcoffset():
        raise ValueError('ambiguous_local_time')
    return novo_utc

# Main page
@app.route('/')
def index():
    if 'user_id' not in session:
        return render_template('welcome.html')
    user_id = session['user_id']
    user = database.dohvati_korisnika_po_id(user_id)
    if user is None:
        session.clear()
        return redirect(url_for('login'))
    username = user[1]
    poc_ispis = ''
    kraj_ispis = ''
    sati = None
    minute = None
    zavrsena = session.pop('zavrsena_smjena', None)
    if zavrsena is not None:
        poc_ispis = zavrsena['pocetak']
        kraj_ispis = zavrsena['kraj']
        sati = zavrsena['sati']
        minute = zavrsena['minute']
    else:
        aktivna = database.dohvati_aktivnu_smjenu(user_id)
        if aktivna is not None:
            pocetak = datetime.fromisoformat(aktivna[1])
            pocetak_lokalno = pocetak.astimezone(ZoneInfo(aktivna[5]))
            poc_ispis = pocetak_lokalno.strftime('%H:%M')
    return render_template('index.html', pocetak=poc_ispis, kraj=kraj_ispis, sati=sati, minute=minute, user=username)

# Register the user
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']
        if username and password:
            password_hash = generate_password_hash(password)
            try:
                database.spremi_korisnika(username, password_hash)
            except sqlite3.IntegrityError:
                flash(t('username_exists'))
            else:
                return redirect(url_for('login'))
        else:
            flash(t('missing_credentials'))
    return render_template('register.html')

# Login into account
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']
        user = database.dohvati_korisnika(username)
        if user and check_password_hash(user[2], password):
            session['user_id'] = user[0]
            return redirect(url_for('index'))
        flash(t('wrong_credentials'))
    return render_template('login.html')

# Log out of the account
@app.route('/logout', methods=['POST'])
def logout():
    language = session.get('language', 'en')
    session.clear()
    session['language'] = language
    return redirect(url_for('login'))

# Register starting time
@app.route('/start', methods=['POST'])
def start_shift():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    timezone_name = request.form.get('timezone')
    if not timezone_name:
        flash(t('no_timezone'))
        return redirect(url_for('index'))
    try:
        ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        flash(t('wrong_timezone'))
        return redirect(url_for('index'))

    user_id = session['user_id']
    aktivna = database.dohvati_aktivnu_smjenu(user_id)
    if aktivna is None:
        pocetak = datetime.now(timezone.utc)
        database.spremi_pocetak_smjene(pocetak, user_id, timezone_name)
    else:
        flash(t('shift_started'))
    return redirect(url_for('index'))

# Register ending time
@app.route('/end', methods=['POST'])
def end_shift():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    user_id = session['user_id']
    aktivna = database.dohvati_aktivnu_smjenu(user_id)
    if aktivna is None:
        flash(t('no_active_shift'))
    else:
        id_smjene = aktivna[0]
        kraj = datetime.now(timezone.utc)
        database.spremi_kraj_smjene(id_smjene, kraj, user_id)
        pocetak = datetime.fromisoformat(aktivna[1])
        sati, minute = racun_trajanja(pocetak, kraj)
        pocetak_lokalno = pocetak.astimezone(ZoneInfo(aktivna[5]))
        kraj_lokalno = kraj.astimezone(ZoneInfo(aktivna[5]))
        session['zavrsena_smjena'] = {
            'pocetak': pocetak_lokalno.strftime('%H:%M'),
            'kraj': kraj_lokalno.strftime('%H:%M'),
            'sati': sati,
            'minute': minute
        }
    return redirect(url_for('index'))

# Creating history
@app.route('/history')
def history():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    user_id = session['user_id']
    zavrsene_smjene = database.dohvati_zavrsene_smjene(user_id)
    smjene_za_prikaz = []
    dani = [
        t('monday'),
        t('tuesday'),
        t('wednesday'),
        t('thursday'),
        t('friday'),
        t('saturday'),
        t('sunday')
    ]
    for smjena in zavrsene_smjene:
        pocetak = datetime.fromisoformat(smjena[1])
        kraj = datetime.fromisoformat(smjena[2])
        sati, minute = racun_trajanja(pocetak, kraj)
        pocetak_lokalno = pocetak.astimezone(ZoneInfo(smjena[5]))
        dan = dani[pocetak_lokalno.weekday()]
        kraj_lokalno = kraj.astimezone(ZoneInfo(smjena[5]))
        dan_kraja = dani[kraj_lokalno.weekday()]
        jedna_za_prikaz = {
            'id': smjena[0],
            'dan': dan,
            'datum': pocetak_lokalno.strftime('%d.%m.%Y.'),
            'pocetak': pocetak_lokalno.strftime('%H:%M'),
            'kraj': kraj_lokalno.strftime('%H:%M'),
            'isti_dan': pocetak_lokalno.date() == kraj_lokalno.date(),
            'datum_kraja': kraj_lokalno.strftime('%d.%m.%Y.'),
            'dan_kraja': dan_kraja,
            'sati': sati,
            'minute': minute,
            'biljeska': smjena[3]
        }
        smjene_za_prikaz.append(jedna_za_prikaz)
    return render_template('history.html', smjene=smjene_za_prikaz)

# Exporting xlsx file
@app.route('/export', methods=['GET', 'POST'])
def export():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    if request.method == 'GET':
        return render_template('export.html')
    user_id = session['user_id']
    language = session.get('language', 'en')
    export_type = request.form.get('export_type')

    if export_type == 'all':
        smjene = dohvati_smjene_za_izvoz(user_id)

    elif export_type == 'range':
        datum_od = request.form.get('datum_od')
        datum_do = request.form.get('datum_do')
        if not datum_od or not datum_do:
            flash(t('select_date'))
            return redirect(url_for('export'))
        try:
            datum_od = date.fromisoformat(datum_od)
            datum_do = date.fromisoformat(datum_do)
            smjene = dohvati_smjene_za_izvoz(
                user_id, datum_od, datum_do
            )
        except ValueError:
            flash(t('invalid_date_range'))
            return redirect(url_for('export'))

    else:
        return redirect(url_for('history'))

    wb = generiraj_excel(smjene, language)
    output = BytesIO()
    wb.save(output)
    output.seek(0)

    return send_file(
        output,
        as_attachment=True,
        download_name='ShiftTracker.xlsx',
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )

# Zapis biljeske u bazu
@app.route('/history/<int:id_smjene>/note', methods=['POST'])
def spremi_note(id_smjene):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    user_id = session['user_id']
    biljeska = request.form.get('biljeska', '').strip()
    try:
        database.spremi_biljesku(id_smjene, biljeska, user_id)
    except ValueError:
        flash(t('nonexistent_shift'))
    else:
        flash(t('saved_note'))
    return redirect(url_for('history'))

@app.route('/set_language', methods=['POST'])
def set_language():
    language = request.form.get('language')

    if language in translations:
        session['language']  = language

    previous_page = request.referrer

    if previous_page:
        previous_url = urlsplit(urljoin(request.host_url, previous_page))
        current_url = urlsplit(request.host_url)

        if (
                previous_url.scheme in ('http', 'https')
                and previous_url.netloc == current_url.netloc
        ):
            return redirect(previous_url.geturl())

    return redirect(url_for('index'))

@app.route('/delete_shift/<int:shift_id>', methods=['POST'])
def delete_shift(shift_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    user_id = session['user_id']
    deleted = database.obrisi_smjenu(shift_id, user_id)
    if deleted:
        flash(t('shift_deleted'))
    else:
        flash(t('shift_delete_failed'))
    return redirect(url_for('history'))

@app.route('/edit_shift/<int:shift_id>', methods=['GET', 'POST'])
def edit_shift(shift_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    user_id = session['user_id']
    zavrsena = database.dohvati_zavrsenu_smjenu(shift_id, user_id)
    if zavrsena is None:
        flash(t('shift_edit_failed'))
        return redirect(url_for('history'))

    if request.method == 'POST':
        datum_pocetka = request.form.get('datum_pocetka')
        datum_kraja = request.form.get('datum_kraja')
        vrijeme_pocetka = request.form.get('vrijeme_pocetka')
        vrijeme_kraja = request.form.get('vrijeme_kraja')
        if not all([datum_kraja, datum_pocetka, vrijeme_pocetka, vrijeme_kraja]):
            flash(t('required_fields'))
            return redirect(url_for('edit_shift', shift_id=shift_id))
        try:
            pocetak = f'{datum_pocetka} {vrijeme_pocetka}'
            novi_pocetak = datetime.strptime(pocetak, '%Y-%m-%d %H:%M')
            kraj = f'{datum_kraja} {vrijeme_kraja}'
            novi_kraj = datetime.strptime(kraj, '%Y-%m-%d %H:%M')
        except ValueError:
            flash(t('invalid_datetime'))
            return redirect(url_for('edit_shift', shift_id=shift_id))
        zona_smjene = ZoneInfo(zavrsena[5])
        originalni_pocetak = datetime.fromisoformat(zavrsena[1])
        originalni_kraj = datetime.fromisoformat(zavrsena[2])
        try:
            novi_pocetak_utc = validiraj_lokalno_vrijeme(novi_pocetak, originalni_pocetak, zona_smjene)
            novi_kraj_utc = validiraj_lokalno_vrijeme(novi_kraj, originalni_kraj, zona_smjene)
        except ValueError as e:
            flash(t(str(e)))
            return redirect(url_for('edit_shift', shift_id=shift_id))
        if novi_kraj_utc <= novi_pocetak_utc:
            flash(t('invalid_shift_duration'))
            return redirect(url_for('edit_shift', shift_id=shift_id))
        updated = database.uredi_smjenu(shift_id, user_id, novi_pocetak_utc, novi_kraj_utc)
        if updated:
            flash(t('shift_updated'))
        else:
            flash(t('shift_edit_failed'))
        return redirect(url_for('history'))

    pocetak = datetime.fromisoformat(zavrsena[1])
    kraj = datetime.fromisoformat(zavrsena[2])
    pocetak_lokalno = pocetak.astimezone(ZoneInfo(zavrsena[5]))
    kraj_lokalno = kraj.astimezone(ZoneInfo(zavrsena[5]))
    smjena_za_uredivanje = {
        'id': zavrsena[0],
        'datum_pocetka': pocetak_lokalno.strftime('%Y-%m-%d'),
        'datum_kraja': kraj_lokalno.strftime('%Y-%m-%d'),
        'vrijeme_pocetka': pocetak_lokalno.strftime('%H:%M'),
        'vrijeme_kraja': kraj_lokalno.strftime('%H:%M')
    }

    return render_template('edit_shift.html', smjena=smjena_za_uredivanje)


if __name__ == '__main__':
    app.run(debug=os.environ.get('DEBUG') == 'true',
            host='0.0.0.0',
            port=5000)

