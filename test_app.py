from http.client import responses
from pydoc import html
from zoneinfo import ZoneInfo
from translations import translations

from werkzeug.security import check_password_hash, generate_password_hash
from app import app
import pytest
from app import racun_trajanja
from datetime import datetime, timezone
import database


def test_racun_trajanja():
    pocetak = datetime(2026, 9, 19, 12, 0)
    kraj = datetime(2026, 9, 19, 18, 0)
    sati, minute = racun_trajanja(pocetak, kraj)
    assert sati == 6
    assert minute == 0

def test_manje_od_sata():
    pocetak = datetime(2026, 9, 19, 3, 15)
    kraj = datetime(2026, 9, 19, 3, 22)
    sati, minute = racun_trajanja(pocetak, kraj)
    assert sati == 0
    assert minute == 7

def test_kraj_prije_pocetka():
    pocetak = datetime(2026, 9, 19, 3, 15)
    kraj = datetime(2026, 9, 19, 0, 22)
    with pytest.raises(ValueError):
        racun_trajanja(pocetak, kraj)

def test_smjena_preko_ponoci():
    pocetak = datetime(2026, 9, 25, 22, 0)
    kraj = datetime(2026, 9, 26, 8, 0)
    sati, minute = racun_trajanja(pocetak, kraj)
    assert sati == 10
    assert minute == 0

# Pripremanje ciste baze za testiranje
@pytest.fixture
def test_database(tmp_path, monkeypatch):
    test_database = tmp_path / "test.db"
    monkeypatch.setattr(database, 'DATABASE', str(test_database))
    database.inicijaliziraj_bazu()

def test_zivotni_ciklus_smjene(test_database):
    pocetak = datetime(2026, 9, 25, 9, 10, tzinfo=timezone.utc)
    kraj = datetime(2026, 9, 25, 15, 10, tzinfo=timezone.utc)
    ena_id = database.spremi_korisnika('Ena', 'passEna')
    database.spremi_pocetak_smjene(pocetak, ena_id, timezone_name='Atlantic/Reykjavik')
    aktivna = database.dohvati_aktivnu_smjenu(ena_id)
    assert aktivna is not None
    assert aktivna[1] == pocetak.isoformat()
    database.spremi_kraj_smjene(aktivna[0], kraj, ena_id)
    zavrsene = database.dohvati_zavrsene_smjene(ena_id)
    zadnja = zavrsene[0]
    aktivna = database.dohvati_aktivnu_smjenu(ena_id)
    assert aktivna is None
    assert len(zavrsene) == 1
    assert zadnja[1] == pocetak.isoformat()
    assert zadnja[2] == kraj.isoformat()

def test_dohvati_zavrsene_smjene(test_database):
    pocetak = datetime(2026, 9, 25, 9, 10, tzinfo=timezone.utc)
    kraj = datetime(2026, 9, 25, 15, 10, tzinfo=timezone.utc)
    ena_id = database.spremi_korisnika('Ena', 'passEna')
    database.spremi_pocetak_smjene(pocetak, ena_id, timezone_name='Atlantic/Reykjavik')
    aktivna = database.dohvati_aktivnu_smjenu(ena_id)
    database.spremi_kraj_smjene(aktivna[0], kraj, ena_id)
    pocetak2 = datetime(2026, 9, 23, 12, 0, tzinfo=timezone.utc)
    database.spremi_pocetak_smjene(pocetak2, ena_id, timezone_name='Atlantic/Reykjavik')
    aktivna = database.dohvati_aktivnu_smjenu(ena_id)
    kraj2 = datetime(2026, 9, 23, 13, 0, tzinfo=timezone.utc)
    database.spremi_kraj_smjene(aktivna[0], kraj2, ena_id)

    zavrsene = database.dohvati_zavrsene_smjene(ena_id)
    assert len(zavrsene) == 2
    assert zavrsene[0][1] == pocetak.isoformat()
    assert zavrsene[0][2] == kraj.isoformat()
    assert zavrsene[1][1] == pocetak2.isoformat()
    assert zavrsene[1][2] == kraj2.isoformat()

def test_spremi_update_biljesku(test_database):
    pocetak = datetime(2026, 9, 25, 9, 10, tzinfo=timezone.utc)
    kraj = datetime(2026, 9, 25, 15, 10, tzinfo=timezone.utc)
    ena_id = database.spremi_korisnika('Ena', 'passEna')
    database.spremi_pocetak_smjene(pocetak, ena_id, timezone_name='Atlantic/Reykjavik')
    aktivna = database.dohvati_aktivnu_smjenu(ena_id)
    database.spremi_kraj_smjene(aktivna[0], kraj, ena_id)
    biljeska = 'Ovo je nova biljeska'
    database.spremi_biljesku(aktivna[0], biljeska, ena_id)
    zavrsene = database.dohvati_zavrsene_smjene(ena_id)
    zadnja = zavrsene[0]
    assert zadnja[3] == biljeska
    biljeska1 = 'Updateana biljeska'
    database.spremi_biljesku(aktivna[0], biljeska1, ena_id)
    zavrsene = database.dohvati_zavrsene_smjene(ena_id)
    zadnja = zavrsene[0]
    assert zadnja[3] == biljeska1

def test_multi_user(test_database):
    ena_id = database.spremi_korisnika('Ena', 'passEna')
    lu_id = database.spremi_korisnika('Lu', 'passLu')
    ena_pocetak = datetime(2026, 9, 25, 9, 0, tzinfo=timezone.utc)
    database.spremi_pocetak_smjene(ena_pocetak, ena_id, timezone_name='Atlantic/Reykjavik')
    aktivna = database.dohvati_aktivnu_smjenu(ena_id)
    kraj = datetime(2026, 9, 25, 15, 0, tzinfo=timezone.utc)
    with pytest.raises(ValueError):
        database.spremi_kraj_smjene(aktivna[0], kraj, lu_id)
    aktivna_nakon = database.dohvati_aktivnu_smjenu(ena_id)
    assert aktivna_nakon is not None

# priprema za testove
@pytest.fixture()
def client(test_database):
    app.config['TESTING'] = True
    app.config['WTF_CSRF_ENABLED'] = False

    with app.test_client() as client:
        yield client


def test_index_bez_logina(client):
    response = client.get('/')
    assert response.status_code == 302
    assert response.headers['Location'].endswith('/login')

def test_histoy_bez_logina(client):
    response = client.get('/history')
    assert response.status_code == 302
    assert response.headers['Location'].endswith('/login')

def test_registracije(client):
    response = client.post(
        '/register',
        data={
            'username': 'ec',
            'password': 'bla'
        }
    )
    user = database.dohvati_korisnika('ec')
    assert user is not None
    assert user[1] == 'ec'
    assert check_password_hash(user[2], 'bla')
    assert response.headers['Location'].endswith('/login')

def test_login(client):
    password_hash = generate_password_hash('bla')
    user_id = database.spremi_korisnika('ec', password_hash)
    response = client.post(
        '/login',
        data={
            'username': 'ec',
            'password': 'bla'
        }
    )
    assert response.headers['Location'].endswith('/')
    assert response.status_code == 302

    with client.session_transaction() as session:
        assert session['user_id'] == user_id

def test_krivi_password(client):
    response = client.post(
        '/login',
        data={
            'username': 'ec',
            'password': 'jaja'
        }
    )
    assert response.status_code == 200
    with client.session_transaction() as session:
        assert 'user_id' not in session
    html = response.get_data(as_text=True)
    assert 'Wrong username or password!' in html

def test_logout(client):
    password_hash = generate_password_hash('jaja')
    database.spremi_korisnika('ec', password_hash)
    client.post(
        '/login',
        data={
            'username': 'ec',
            'password': 'jaja'
        }
    )
    with client.session_transaction() as session:
        assert 'user_id' in session

    response = client.post('/logout')
    with client.session_transaction() as session:
        assert 'user_id' not in session
    assert response.status_code == 302
    assert response.headers['Location'].endswith('/login')

def test_multi_user_izolacija(client):
    password_hash_a = generate_password_hash('passA')
    user_a_id = database.spremi_korisnika('userA', password_hash_a)
    password_hash_b = generate_password_hash('passB')
    database.spremi_korisnika('userB', password_hash_b)
    database.spremi_pocetak_smjene(datetime(2026, 9, 30, 9, 0, tzinfo=timezone.utc), user_a_id, timezone_name='Atlantic/Reykjavik')
    aktivna = database.dohvati_aktivnu_smjenu(user_a_id)
    database.spremi_kraj_smjene(aktivna[0], datetime(2026, 9, 30, 15, 0, tzinfo=timezone.utc), user_a_id)
    client.post(
        '/login',
        data={
            'username': 'userB',
            'password': 'passB'
        }
    )
    response = client.get('/history')
    html = response.get_data(as_text=True)
    assert 'No completed shifts to show!' in html
    client.post(
        '/login',
        data={
            'username': 'userA',
            'password': 'passA'
        }
    )
    response = client.get('/history')
    html = response.get_data(as_text=True)
    assert '09:00' in html
    assert '15:00' in html

def test_stale_session(client):
    with client.session_transaction() as session:
        session['user_id'] = 999
    response = client.get('/')
    assert response.status_code == 302
    assert response.headers['Location'].endswith('/login')
    with client.session_transaction() as session:
        assert 'user_id' not in session

def test_history_prikazuje_lokalno_vrijeme(client):
    pocetak = datetime(2026, 9, 30, 9, 0, tzinfo=timezone.utc)
    kraj = datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc)
    password_hash = generate_password_hash('passA')
    user_id = database.spremi_korisnika('userA', password_hash)
    database.spremi_pocetak_smjene(pocetak, user_id, timezone_name='Europe/Zagreb')
    aktivna = database.dohvati_aktivnu_smjenu(user_id)
    database.spremi_kraj_smjene(aktivna[0], kraj, user_id)
    with client.session_transaction() as session:
        session['user_id'] = user_id

    response = client.get('/history')
    html = response.get_data(as_text=True)
    assert '11:00' in html
    assert '12:00' in html

def test_invalid_timezone_not_start_shift(client):
    password_hash = generate_password_hash('passA')
    user_id = database.spremi_korisnika('userA', password_hash)
    with client.session_transaction() as session:
        session['user_id'] = user_id

    client.post('/start', data={'timezone': 'banana'})
    aktivna = database.dohvati_aktivnu_smjenu(user_id)
    assert aktivna is None

def test_missing_timezone(client):
    password_hash = generate_password_hash('passA')
    user_id = database.spremi_korisnika('userA', password_hash)
    with client.session_transaction() as session:
        session['user_id'] = user_id

    client.post('/start')
    aktivna = database.dohvati_aktivnu_smjenu(user_id)
    assert aktivna is None

def test_valid_timezone(client):
    password_hash = generate_password_hash('passA')
    user_id = database.spremi_korisnika('userA', password_hash)
    with client.session_transaction() as session:
        session['user_id'] = user_id

    client.post('/start', data={'timezone': 'Europe/Zagreb'})
    aktivna = database.dohvati_aktivnu_smjenu(user_id)
    assert aktivna is not None
    assert aktivna[5] == 'Europe/Zagreb'

# Language testing
def test_default_language(client):
    response = client.get('/login')
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert '<html lang="en">' in html
    assert '<h2>Log in</h2>' in html

def test_change_language(client):
    response = client.post('/set_language', data={'language': 'hr'})
    assert response.status_code == 302
    with client.session_transaction() as session:
        assert session['language'] == 'hr'

def test_language_persistence(client):
    client.post('/set_language', data={'language': 'hr'})
    response = client.get('/login')
    html = response.get_data(as_text=True)
    assert '<html lang="hr">' in html
    response1 = client.get('/register')
    html1 = response1.get_data(as_text=True)
    assert '<html lang="hr">' in html1
    with client.session_transaction() as session:
        assert session['language'] == 'hr'

def test_invalid_language(client):
    client.post('/set_language', data={'language': 'hr'})
    response = client.post('/set_language', data={'language': 'de'})
    assert response.status_code == 302
    with client.session_transaction() as session:
        assert session['language'] == 'hr'

def test_language_after_login(client):
    password_hash = generate_password_hash('test123')
    user_id = database.spremi_korisnika('testuser', password_hash)
    client.post('/set_language', data={'language': 'hr'})
    response = client.post('/login', data={'username': 'testuser', 'password': 'test123'})
    assert response.status_code == 302
    with client.session_transaction() as session:
        assert session['user_id'] == user_id
        assert session['language'] == 'hr'
    response = client.get('/')
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert '<html lang="hr">' in html

def test_language_after_logout(client):
    password_hash = generate_password_hash('test123')
    user_id = database.spremi_korisnika('testuser', password_hash)
    client.post('/set_language', data={'language': 'hr'})
    client.post('/login', data={'username': 'testuser', 'password': 'test123'})
    response = client.post('/logout')
    assert response.status_code == 302
    with client.session_transaction() as session:
        assert 'user_id' not in session
        assert session['language'] == 'hr'
    responese = client.get('/login')
    assert responese.status_code == 200
    html = responese.get_data(as_text=True)
    assert '<html lang="hr">' in html

def test_translation_keys():
    assert translations['en'].keys() == translations['hr'].keys()

def test_delete_shift(client):
    password_hash = generate_password_hash('test123')
    user_id = database.spremi_korisnika('testuser', password_hash)
    client.post('/login', data={'username': 'testuser', 'password': 'test123'})
    pocetak = datetime(2026, 9, 30, 9, 0, tzinfo=timezone.utc)
    kraj = datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc)
    database.spremi_pocetak_smjene(pocetak, user_id, timezone_name='Europe/Zagreb')
    aktivna = database.dohvati_aktivnu_smjenu(user_id)
    database.spremi_kraj_smjene(aktivna[0], kraj, user_id)
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    assert len(zavrsene) == 1
    zadnja = zavrsene[0]

    response = client.post(f'/delete_shift/{zadnja[0]}')
    assert response.status_code == 302
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    assert zavrsene == []

def test_delete_other_users_shift(client):
    password_hash = generate_password_hash('test123')
    user_id1 = database.spremi_korisnika('testuser1', password_hash)
    user_id2 = database.spremi_korisnika('testuser2', password_hash)
    pocetak = datetime(2026, 9, 30, 9, 0, tzinfo=timezone.utc)
    kraj = datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc)
    database.spremi_pocetak_smjene(pocetak, user_id1, timezone_name='Europe/Zagreb')
    aktivna = database.dohvati_aktivnu_smjenu(user_id1)
    database.spremi_kraj_smjene(aktivna[0], kraj, user_id1)
    client.post('/login', data={'username': 'testuser2', 'password': 'test123'})
    with client.session_transaction() as session:
        assert session['user_id'] == user_id2
    zavrsene = database.dohvati_zavrsene_smjene(user_id1)
    assert len(zavrsene) == 1
    zadnja = zavrsene[0]
    shift_id = zadnja[0]
    response = client.post(f'/delete_shift/{shift_id}')
    assert response.status_code == 302
    zavrsene = database.dohvati_zavrsene_smjene(user_id1)
    assert len(zavrsene) == 1
    assert zavrsene[0][0] == shift_id

def test_delete_active_shift(client):
    password_hash = generate_password_hash('test123')
    user_id1 = database.spremi_korisnika('testuser1', password_hash)
    client.post('/login', data={'username': 'testuser1', 'password': 'test123'})
    with client.session_transaction() as session:
        assert session['user_id'] == user_id1
    pocetak = datetime(2026, 9, 30, 9, 0, tzinfo=timezone.utc)
    database.spremi_pocetak_smjene(pocetak, user_id1, timezone_name='Europe/Zagreb')
    aktivna = database.dohvati_aktivnu_smjenu(user_id1)
    assert aktivna is not None
    shift_id = aktivna[0]
    response = client.post(f'/delete_shift/{shift_id}')
    assert response.status_code == 302
    aktivna = database.dohvati_aktivnu_smjenu(user_id1)
    assert aktivna is not None
    assert aktivna[0] == shift_id

def test_delete_shift_without_login(client):
    password_hash = generate_password_hash('test123')
    user_id = database.spremi_korisnika('testuser', password_hash)
    pocetak = datetime(2026, 9, 30, 9, 0, tzinfo=timezone.utc)
    kraj = datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc)
    database.spremi_pocetak_smjene(pocetak, user_id, timezone_name='Europe/Zagreb')
    aktivna = database.dohvati_aktivnu_smjenu(user_id)
    database.spremi_kraj_smjene(aktivna[0], kraj, user_id)
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    zadnja = zavrsene[0]
    shift_id = zadnja[0]
    with client.session_transaction() as session:
        assert 'user_id' not in session
    assert len(zavrsene) == 1
    response = client.post(f'/delete_shift/{shift_id}')
    assert response.status_code == 302
    assert response.location == '/login'
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    assert len(zavrsene) == 1
    assert zavrsene[0][0] == shift_id

def test_edit_shift(client):
    password_hash = generate_password_hash('test123')
    user_id = database.spremi_korisnika('testuser', password_hash)
    client.post('/login', data={'username': 'testuser', 'password': 'test123'})
    pocetak = datetime(2026, 9, 30, 9, 0, tzinfo=timezone.utc)
    kraj = datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc)
    database.spremi_pocetak_smjene(pocetak, user_id, timezone_name='Europe/Zagreb')
    aktivna = database.dohvati_aktivnu_smjenu(user_id)
    database.spremi_kraj_smjene(aktivna[0], kraj, user_id)
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    assert len(zavrsene) == 1
    zadnja = zavrsene[0]

    response = client.post(f'/edit_shift/{zadnja[0]}', data={
        'datum_pocetka': '2026-09-30',
        'vrijeme_pocetka': '10:00',
        'datum_kraja': '2026-09-30',
        'vrijeme_kraja': '14:30'
    })
    assert response.status_code == 302
    assert response.location == '/history'
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    assert len(zavrsene) == 1
    azurirana = zavrsene[0]
    assert azurirana[0] == zadnja[0]
    assert azurirana[4] == user_id

    novi_pocetak = datetime.fromisoformat(azurirana[1])
    novi_kraj = datetime.fromisoformat(azurirana[2])

    assert novi_pocetak == datetime(2026, 9, 30, 8, 0, tzinfo=timezone.utc)
    assert novi_kraj == datetime(2026, 9, 30, 12, 30, tzinfo=timezone.utc)
    assert azurirana[5] == 'Europe/Zagreb'
    assert racun_trajanja(novi_pocetak, novi_kraj) == (4, 30)
    response = client.get('/history')
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert '10:00' in html
    assert '14:30' in html
    assert '30.09.2026.' in html

def test_edit_shift_without_changes(client):
    password_hash = generate_password_hash('test123')
    user_id = database.spremi_korisnika('testuser', password_hash)
    client.post('/login', data={'username': 'testuser', 'password': 'test123'})
    pocetak = datetime(2026, 9, 30, 9, 0, 35, 123456, tzinfo=timezone.utc)
    kraj = datetime(2026, 9, 30, 10, 0, 48, 654321, tzinfo=timezone.utc)
    database.spremi_pocetak_smjene(pocetak, user_id, timezone_name='Europe/Zagreb')
    aktivna = database.dohvati_aktivnu_smjenu(user_id)
    database.spremi_kraj_smjene(aktivna[0], kraj, user_id)
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    assert len(zavrsene) == 1
    zadnja = zavrsene[0]
    response = client.post(f'/edit_shift/{zadnja[0]}', data={
        'datum_pocetka': '2026-09-30',
        'vrijeme_pocetka': '11:00',
        'datum_kraja': '2026-09-30',
        'vrijeme_kraja': '12:00'
    })

    assert response.status_code == 302
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    assert len(zavrsene) == 1
    azurirana = zavrsene[0]
    assert azurirana == zadnja
    assert response.location == '/history'

def test_edit_shift_invalid_duration(client):
    password_hash = generate_password_hash('test123')
    user_id = database.spremi_korisnika('testuser', password_hash)
    client.post('/login', data={'username': 'testuser', 'password': 'test123'})
    pocetak = datetime(2026, 9, 30, 9, 0, tzinfo=timezone.utc)
    kraj = datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc)
    database.spremi_pocetak_smjene(pocetak, user_id, timezone_name='Europe/Zagreb')
    aktivna = database.dohvati_aktivnu_smjenu(user_id)
    database.spremi_kraj_smjene(aktivna[0], kraj, user_id)
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    assert len(zavrsene) == 1
    zadnja = zavrsene[0]
    response = client.post(f'/edit_shift/{zadnja[0]}', data={
        'datum_pocetka': '2026-09-30',
        'vrijeme_pocetka': '14:00',
        'datum_kraja': '2026-09-30',
        'vrijeme_kraja': '12:00'
    })
    assert response.status_code == 302
    assert response.location == f'/edit_shift/{zadnja[0]}'
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    assert len(zavrsene) == 1
    azurirana = zavrsene[0]
    assert azurirana == zadnja

    response = client.post(f'/edit_shift/{zadnja[0]}', data={
        'datum_pocetka': '2026-09-30',
        'vrijeme_pocetka': '13:00',
        'datum_kraja': '2026-09-30',
        'vrijeme_kraja': '13:00'
    })
    assert response.status_code == 302
    assert response.location == f'/edit_shift/{zadnja[0]}'
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    assert len(zavrsene) == 1
    azurirana = zavrsene[0]
    assert azurirana == zadnja

def test_edit_shift_missing_fields(client):
    password_hash = generate_password_hash('test123')
    user_id = database.spremi_korisnika('testuser', password_hash)
    client.post('/login', data={'username': 'testuser', 'password': 'test123'})
    pocetak = datetime(2026, 9, 30, 9, 0, tzinfo=timezone.utc)
    kraj = datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc)
    database.spremi_pocetak_smjene(pocetak, user_id, timezone_name='Europe/Zagreb')
    aktivna = database.dohvati_aktivnu_smjenu(user_id)
    database.spremi_kraj_smjene(aktivna[0], kraj, user_id)
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    assert len(zavrsene) == 1
    zadnja = zavrsene[0]
    response = client.post(f'/edit_shift/{zadnja[0]}', data={
        'datum_pocetka': '2026-09-30',
        'vrijeme_pocetka': '10:00',
        'datum_kraja': '2026-09-30'
    })
    assert response.status_code == 302
    assert response.location == f'/edit_shift/{zadnja[0]}'
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    assert len(zavrsene) == 1
    azurirana = zavrsene[0]
    assert azurirana == zadnja

def test_edit_shift_invalid_datetime(client):
    password_hash = generate_password_hash('test123')
    user_id = database.spremi_korisnika('testuser', password_hash)
    client.post('/login', data={'username': 'testuser', 'password': 'test123'})
    pocetak = datetime(2026, 9, 30, 9, 0, tzinfo=timezone.utc)
    kraj = datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc)
    database.spremi_pocetak_smjene(pocetak, user_id, timezone_name='Europe/Zagreb')
    aktivna = database.dohvati_aktivnu_smjenu(user_id)
    database.spremi_kraj_smjene(aktivna[0], kraj, user_id)
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    assert len(zavrsene) == 1
    zadnja = zavrsene[0]
    response = client.post(f'/edit_shift/{zadnja[0]}', data={
        'datum_pocetka': '2026-09-31',
        'vrijeme_pocetka': '10:00',
        'datum_kraja': '2026-09-30',
        'vrijeme_kraja': '14:00'
    })
    assert response.status_code == 302
    assert response.location == f'/edit_shift/{zadnja[0]}'
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    assert len(zavrsene) == 1
    azurirana = zavrsene[0]
    assert azurirana == zadnja

    response = client.post(f'/edit_shift/{zadnja[0]}', data={
        'datum_pocetka': '2026-09-30',
        'vrijeme_pocetka': '25:00',
        'datum_kraja': '2026-09-30',
        'vrijeme_kraja': '14:00'
    })
    assert response.status_code == 302
    assert response.location == f'/edit_shift/{zadnja[0]}'
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    assert len(zavrsene) == 1
    azurirana = zavrsene[0]
    assert azurirana == zadnja

def test_edit_other_users_shift(client):
    password_hash = generate_password_hash('test123')
    user1_id = database.spremi_korisnika('user1', password_hash)
    user2_id = database.spremi_korisnika('user2', password_hash)
    pocetak = datetime(2026, 9, 30, 9, 0, tzinfo=timezone.utc)
    kraj = datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc)
    database.spremi_pocetak_smjene(pocetak, user1_id, timezone_name='Europe/Zagreb')
    aktivna = database.dohvati_aktivnu_smjenu(user1_id)
    database.spremi_kraj_smjene(aktivna[0], kraj, user1_id)
    zavrsene = database.dohvati_zavrsene_smjene(user1_id)
    zadnja = zavrsene[0]

    client.post('/login', data={'username': 'user2', 'password': 'test123'})
    with client.session_transaction() as sess:
        assert sess['user_id'] == user2_id
    response = client.get(f'/edit_shift/{zadnja[0]}')
    assert response.status_code == 302
    assert response.location == '/history'
    response = client.post(f'/edit_shift/{zadnja[0]}', data={
        'datum_pocetka': '2026-09-30',
        'vrijeme_pocetka': '10:00',
        'datum_kraja': '2026-09-30',
        'vrijeme_kraja': '14:30'
    })

    assert response.status_code == 302
    assert response.location == '/history'
    zavrsene = database.dohvati_zavrsene_smjene(user1_id)
    assert len(zavrsene) == 1
    assert zavrsene[0] == zadnja
    assert database.dohvati_zavrsene_smjene(user2_id) == []

def test_edit_active_shift(client):
    password_hash = generate_password_hash('test123')
    user_id = database.spremi_korisnika('testuser', password_hash)
    client.post('/login', data={
        'username': 'testuser',
        'password': 'test123'
    })
    pocetak = datetime(2026, 9, 30, 9, 0, tzinfo=timezone.utc)
    database.spremi_pocetak_smjene(pocetak, user_id, timezone_name='Europe/Zagreb')
    aktivna = database.dohvati_aktivnu_smjenu(user_id)
    assert aktivna is not None
    response = client.get(f'/edit_shift/{aktivna[0]}')
    assert response.status_code == 302
    assert response.location == '/history'
    response = client.post(f'/edit_shift/{aktivna[0]}', data={
        'datum_pocetka': '2026-09-30',
        'vrijeme_pocetka': '10:00',
        'datum_kraja': '2026-09-30',
        'vrijeme_kraja': '14:30'
    })
    assert response.status_code == 302
    assert response.location == '/history'
    aktivna_nakon = database.dohvati_aktivnu_smjenu(user_id)
    assert aktivna_nakon is not None
    assert aktivna_nakon == aktivna
    assert database.dohvati_zavrsene_smjene(user_id) == []

def test_edit_shift_without_login(client):
    password_hash = generate_password_hash('test123')
    user_id = database.spremi_korisnika('testuser', password_hash)
    pocetak = datetime(2026, 9, 30, 9, 0, tzinfo=timezone.utc)
    kraj = datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc)
    database.spremi_pocetak_smjene(pocetak, user_id, timezone_name='Europe/Zagreb')
    aktivna = database.dohvati_aktivnu_smjenu(user_id)
    database.spremi_kraj_smjene(aktivna[0], kraj, user_id)
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    assert len(zavrsene) == 1
    zadnja = zavrsene[0]
    response = client.get(f'/edit_shift/{zadnja[0]}')
    assert response.location == '/login'
    assert response.status_code == 302
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    assert len(zavrsene) == 1
    assert zavrsene[0] == zadnja

    response = client.post(f'/edit_shift/{zadnja[0]}', data={
        'datum_pocetka': '2026-09-30',
        'vrijeme_pocetka': '10:00',
        'datum_kraja': '2026-09-30',
        'vrijeme_kraja': '14:30'
    })
    assert response.location == '/login'
    assert response.status_code == 302
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    assert len(zavrsene) == 1
    assert zavrsene[0] == zadnja

def test_edit_shift_nonexistent_local_time(client):
    password_hash = generate_password_hash('test123')
    user_id = database.spremi_korisnika('testuser', password_hash)
    client.post('/login', data={
        'username': 'testuser',
        'password': 'test123'
    })
    pocetak = datetime(2026, 3, 29, 0, 0, tzinfo=timezone.utc)
    kraj = datetime(2026, 3, 29, 3, 0, tzinfo=timezone.utc)
    database.spremi_pocetak_smjene(pocetak, user_id, timezone_name='Europe/Zagreb')
    aktivna = database.dohvati_aktivnu_smjenu(user_id)
    database.spremi_kraj_smjene(aktivna[0], kraj, user_id)
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    assert len(zavrsene) == 1
    zadnja = zavrsene[0]
    response = client.post(f'/edit_shift/{zadnja[0]}', data={
        'datum_pocetka': '2026-03-29',
        'vrijeme_pocetka': '02:30',
        'datum_kraja': '2026-03-29',
        'vrijeme_kraja': '05:00'
    })
    assert response.status_code == 302
    assert response.location == f'/edit_shift/{zadnja[0]}'
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    assert len(zavrsene) == 1
    assert zavrsene[0] == zadnja

def test_edit_shift_ambiguous_local_time(client):
    password_hash = generate_password_hash('test123')
    user_id = database.spremi_korisnika('testuser', password_hash)
    client.post('/login', data={
        'username': 'testuser',
        'password': 'test123'
    })
    pocetak = datetime(2026, 10, 24, 23, 0, tzinfo=timezone.utc)
    kraj = datetime(2026, 10, 25, 4, 0, tzinfo=timezone.utc)
    database.spremi_pocetak_smjene(pocetak, user_id, timezone_name='Europe/Zagreb')
    aktivna = database.dohvati_aktivnu_smjenu(user_id)
    database.spremi_kraj_smjene(aktivna[0], kraj, user_id)
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    assert len(zavrsene) == 1
    zadnja = zavrsene[0]
    response = client.post(f'/edit_shift/{zadnja[0]}', data={
        'datum_pocetka': '2026-10-25',
        'vrijeme_pocetka': '02:30',
        'datum_kraja': '2026-10-25',
        'vrijeme_kraja': '05:00'
    })
    assert response.status_code == 302
    assert response.location == f'/edit_shift/{zadnja[0]}'
    zavrsene = database.dohvati_zavrsene_smjene(user_id)
    assert len(zavrsene) == 1
    assert zavrsene[0] == zadnja

def test_shift_duration_spring_dst():
    pocetak = datetime(2026, 3, 29, 0, 0, tzinfo=timezone.utc)
    kraj = datetime(2026, 3, 29, 3, 0, tzinfo=timezone.utc)
    zona = ZoneInfo('Europe/Zagreb')
    pocetak_lokalno = pocetak.astimezone(zona)
    kraj_lokalno = kraj.astimezone(zona)
    assert pocetak_lokalno.strftime('%H:%M') == '01:00'
    assert kraj_lokalno.strftime('%H:%M') == '05:00'
    assert racun_trajanja(pocetak, kraj) == (3, 0)

def test_shift_duration_autumn_dst():
    pocetak = datetime(2026, 10, 24, 23, 0, tzinfo=timezone.utc)
    kraj = datetime(2026, 10, 25, 4, 0, tzinfo=timezone.utc)
    zona = ZoneInfo('Europe/Zagreb')
    pocetak_lokalno = pocetak.astimezone(zona)
    kraj_lokalno = kraj.astimezone(zona)
    assert pocetak_lokalno.strftime('%H:%M') == '01:00'
    assert kraj_lokalno.strftime('%H:%M') == '05:00'
    assert racun_trajanja(pocetak, kraj) == (5, 0)


# export SECRET_KEY="test-secret-key"
# export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1