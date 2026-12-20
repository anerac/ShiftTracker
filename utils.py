def racun_trajanja(pocetak, kraj):
    if kraj < pocetak:
        raise ValueError("Kraj smjene ne moze biti prije pocetka!")

    sekunde = (kraj - pocetak).total_seconds()
    minute = int((sekunde % 3600) // 60)
    sati = int(sekunde // 3600)
    return sati, minute
