# Umrah Enterprises: sucht Berlin -> Jeddah (direkt) und Medina -> Berlin (max. 1 kurzer Umstieg)
import json, math, os, datetime as dt, urllib.parse, urllib.request

KEY = os.environ["SERPAPI_KEY"]      # geheimer Schlüssel (GitHub Secret)
TOPIC = os.environ["NTFY_TOPIC"]     # ntfy-Kanalname (GitHub Secret)

BUDGET = 500                 # beide Flüge zusammen, 1 Person, in Euro
TAGE = range(14, 22)         # 14 bis 21 Tage
MAX_UMSTIEG_MIN = 240        # Umstieg beim Rückflug höchstens 4 Stunden
ERNEUERUNGSTAG = 24          # Notlösung, falls SerpApi kein Datum nennt
# Reisezeiträume: (frühester Hinflug, letzter Hinflug). Vor Hajj 2027: Einreise bis 23.03.
# Der zweite Zeitraum ist geschätzt, bitte prüfen, sobald die Termine feststehen.
SAISONS = [(dt.date(2027, 1, 1), dt.date(2027, 3, 23)),
           (dt.date(2027, 6, 15), dt.date(2028, 2, 15))]

def holen(url):
    with urllib.request.urlopen(url, timeout=90) as antwort:
        return json.load(antwort)

def push(titel, text, link=None):
    daten = {"topic": TOPIC, "title": titel, "message": text}
    if link:
        daten["click"] = link
    urllib.request.urlopen(urllib.request.Request(
        "https://ntfy.sh/", data=json.dumps(daten).encode()), timeout=30)

def darf_suchen(stand):
    """Teilt die Gratis-Suchen: die Hälfte gehört dem Sonnen-Agenten."""
    info = holen("https://serpapi.com/account.json?" + urllib.parse.urlencode({"api_key": KEY}))
    rest = info["total_searches_left"]
    jetzt = dt.datetime.now(dt.timezone.utc)
    heute = jetzt.date()
    try:
        neu_am = dt.date.fromisoformat(str(info.get("plan_renewal_date"))[:10])
    except ValueError:
        neu_am = heute.replace(day=ERNEUERUNGSTAG)
        if neu_am <= heute:
            neu_am = (heute.replace(day=1) + dt.timedelta(days=32)).replace(day=ERNEUERUNGSTAG)
    t = stand.get("heute", {})
    if t.get("datum") != str(heute):
        tage = max(1, (neu_am - heute).days)
        t = {"datum": str(heute), "suchen": 0, "limit": max(2, rest // (2 * tage))}
    stand["heute"] = t
    print("Übrig:", rest, "Heute:", t["suchen"], "von", t["limit"])
    # 4 Zeitfenster am Tag
    return rest >= 2 and t["suchen"] < math.ceil(t["limit"] * (jetzt.hour // 6 + 1) / 4)

def fluege(stand, von, nach, datum, stops):
    """Ein One-Way-Flug bei Google Flights. stops=1: nur direkt, 2: höchstens 1 Umstieg."""
    stand["heute"]["suchen"] += 1
    d = holen("https://serpapi.com/search.json?" + urllib.parse.urlencode({
        "engine": "google_flights", "type": 2, "departure_id": von, "arrival_id": nach,
        "outbound_date": datum, "stops": stops, "currency": "EUR", "hl": "de", "gl": "de",
        "api_key": KEY}))
    liste = [f for f in d.get("best_flights", []) + d.get("other_flights", [])
             if f.get("price")
             and all(u.get("duration", 0) <= MAX_UMSTIEG_MIN for u in f.get("layovers", []))]
    return liste, d.get("search_metadata", {}).get("google_flights_url")

def info_zu(flug):
    """Kurzbeschreibung eines Fluges."""
    teile = flug["flights"]
    text = f'{teile[0]["airline"]}, Abflug {teile[0]["departure_airport"].get("time", "")[-5:]} Uhr'
    for u in flug.get("layovers", []):
        text += f', Umstieg {u.get("name", "")} ({u.get("duration", 0)} Min.)'
    return text if flug.get("layovers") else text + ", direkt"

def termin(nr, heute):
    """Wählt reihum Hinflug-Datum und Reisedauer."""
    for start, ende in SAISONS:
        start = max(start, heute + dt.timedelta(days=7))
        if start <= ende:
            hin = start + dt.timedelta(days=(nr * 11) % ((ende - start).days + 1))
            return hin, TAGE[(nr * 3) % len(TAGE)]
    return None, None

def main():
    if os.environ.get("TEST") == "true":
        push("Umrah Enterprises", "Test erfolgreich. Push funktioniert!")
        return
    try:
        with open("deals.json", encoding="utf-8") as f:
            stand = json.load(f)
    except FileNotFoundError:
        stand = {"deals": []}
    heute = dt.date.today()

    if darf_suchen(stand):
        nr = stand.get("nr", 0)
        stand["nr"] = nr + 1
        hin, tage = termin(nr, heute)
        if not hin:
            print("Kein Zeitraum mehr. Bitte SAISONS in agent.py ergänzen.")
            return
        zurueck = hin + dt.timedelta(days=tage)
        hinfluege, hin_link = fluege(stand, "BER", "JED", hin, 1)
        a = min(hinfluege, key=lambda f: f["price"], default=None)
        print("Hin", hin, a and a["price"])
        # Rückflug nur suchen, wenn noch Budget übrig ist (spart Suchen)
        if a and a["price"] < BUDGET - 60:
            rueck, rueck_link = fluege(stand, "MED", "BER", zurueck, 2)
            b = min(rueck, key=lambda f: f["price"], default=None)
            direkt = min((f for f in rueck if not f.get("layovers")),
                         key=lambda f: f["price"], default=None)
            if direkt and direkt["price"] <= b["price"] + 50:   # direkt bevorzugen
                b = direkt
            print("Zurück", zurueck, b and b["price"])
            if b:
                fund = {"id": f"{hin}-{zurueck}", "hin": str(hin), "zurueck": str(zurueck),
                        "tage": tage, "preis": a["price"] + b["price"],
                        "hin_info": info_zu(a), "rueck_info": info_zu(b),
                        "hin_link": hin_link, "rueck_link": rueck_link, "gefunden": str(heute)}
                best = stand.get("bester")
                if (not best or fund["preis"] < best["preis"] or best["id"] == fund["id"]
                        or best["gefunden"] < str(heute - dt.timedelta(days=14))):
                    stand["bester"] = fund
                if fund["preis"] <= BUDGET:
                    alt = next((x for x in stand["deals"] if x["id"] == fund["id"]), None)
                    if not alt or fund["preis"] < alt["preis"]:
                        stand["deals"] = [x for x in stand["deals"] if x["id"] != fund["id"]] + [fund]
                        push(f'Umrah-Flüge für {fund["preis"]} €',
                             f"{hin:%d.%m.} bis {zurueck:%d.%m.%Y}, {tage} Tage", hin_link)
        stand["geprueft"] = dt.datetime.now(dt.timezone.utc).isoformat()

    stand["deals"] = [x for x in stand["deals"] if x["hin"] > str(heute)]
    if stand.get("bester") and stand["bester"]["hin"] <= str(heute):
        del stand["bester"]
    with open("deals.json", "w", encoding="utf-8") as f:
        json.dump(stand, f, ensure_ascii=False, indent=1)

if __name__ == "__main__":
    main()
