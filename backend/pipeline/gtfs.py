import csv
import os


def read_csv(folder, name, required=True):
    # generateur : stop_times.txt fait 675 Mo, pas question de tout charger d'un coup
    path = os.path.join(folder, name)
    if not os.path.exists(path):
        if required:
            raise FileNotFoundError("fichier GTFS manquant : " + path)
        return
    # utf-8-sig pour virer le BOM qu'il y a au debut de certains fichiers
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            yield row


def time_to_seconds(text):
    # attention les horaires peuvent depasser 24h, ex 25:06:00 = 1h06 du matin le lendemain
    h, m, s = text.strip().split(":")
    return int(h) * 3600 + int(m) * 60 + int(s)
