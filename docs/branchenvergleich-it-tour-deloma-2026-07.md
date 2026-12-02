# Branchenvergleich: Primeur IT-tour, Deloma Shop-System, GESOFT (Juli 2026)

Analyse vom 2026-07-28. Ziel: Den aktuellen Stand des Winklmeier-Buerowerkzeugs an
branchenueblichen Ablaeufen im Getraenkehandel/Lieferdienst messen und daraus eine
Pipeline ableiten. Quellen: primeur.de/it-tour, primeur.de/produkte,
deloma.de/wp/Shop-System, dicom.de/gesoft-handel/touren.

## Die Referenzsysteme

- **Primeur IT-tour**: Verkaufsfahrer-Loesung einer Getraenkehandels-Suite
  (IT-drink Warenwirtschaft, IT-cash Kasse, IT-tour mobile Tour). Bestellungen
  werden im Buero erfasst, an das Fahrer-Tablet uebergeben und nach der Tour mit
  "fehlerfreier Abrechnung am Ende der Tour" zurueckgespielt.
- **Deloma Shop-System**: Cloud-Shop fuer Getraenkelieferdienste. Nachbestell-/
  Abo-Funktionen, Lieferkalender je PLZ, Tourenplanung, Kommissionier-/Packliste,
  digitaler Lieferschein, Leergutrechner inkl. Pfandsystem, individuelle
  Kundenkonditionen, Mindermengen-/Etagenzuschlag, Forderungsmanagement.
- **GESOFT Handel/Touren**: Standardablauf der Branche am klarsten:
  Planen -> Laden (Ladeliste) -> Ausliefern -> Leergut zuruecknehmen -> Zahlung ->
  automatische Abrechnung/Rechnung.

## Kernbefund

Alle drei Systeme denken nicht in Einzelbelegen, sondern in **Tagen und Touren**.
Das Winklmeier-Werkzeug ist beim Einzelvorgang (Kunde -> Bestellung -> Beleg ->
Ruecklauf -> Rechnung) inzwischen stark; was fehlt, ist die **Tagesklammer**
darum herum.

## Abgleich

| Branchen-Baustein | Typisch | Stand Winklmeier |
| --- | --- | --- |
| Bestellaufnahme aus Historie | Nachbestellung aus letzter Bestellung/Sortiment | Stark umgesetzt |
| Beleg-Kette Bestellung->LS->Rechnung | Durchgaengig, statusgetrieben | Umgesetzt inkl. Ruecklauf-Werkstatt |
| Pfand/Leergut | Feste Pfandstufen, Leergutkonto je Kunde | Pfandstufen ja; kein Kundenpfandsaldo |
| Tourenplanung/Tagesliste | Herzstueck: Stopps je Tag, Reihenfolge, Ladeliste | Nur Datenmodell (`tour_area`, `delivery_slot`) |
| Kommissionier-/Packliste | Artikel summiert ueber alle Stopps des Tages | Fehlt |
| Tagesabschluss/Tourabrechnung | Tagessicht: zurueck? abgerechnet? bezahlt? | Nur Einzel-Ruecklauf |
| Forderungsmanagement | Faellig/ueberfaellig, SEPA-Lauf | Filter ja; kein Banklauf-Export |
| Kundenkonditionen | Sonderpreis als dokumentierte Ausnahme | Offene Preis-Snapshot-Entscheidung |
| Abo/Rhythmus -> Anrufliste | Wiedervorlage | `next_contact_date` importiert, keine Liste |
| Zuschlagslogik | Mindermengenzuschlag automatisch | Lieferpauschale manuell |

## Pipeline (beschlossen, noch nicht umgesetzt)

1. **Druckbare Tagesliste + Ladeliste**: Pro Lieferdatum Stopps mit Adresse,
   Zeitfenster, Lieferhinweisen (sortierbar nach Tour/Zeitfenster) plus Ladeliste
   mit ueber alle Bestellungen summierten Artikeln. Druck/PDF fuer den Fahrer.
2. **Tagesabschluss-Ansicht**: Alle Lieferscheine eines Tages mit Status
   Ruecklauf/Rechnung/Bezahlt; Fehlendes sichtbar hervorgehoben.
3. **SEPA-/Ueberweisungs-Banklauf-Export**: Faellige SEPA-Posten als CSV,
   Ueberweiser getrennt zum Nachfassen.
4. **Lieferpauschale-Automatik**: Ab 6 Traegern automatisch 0, sonst 3,90 EUR —
   als sichtbarer, ueberschreibbarer Vorschlag.
5. **Anrufliste/Wiedervorlage auf Start**: Kunden mit faelligem Kontaktdatum,
   ohne Kunden, die sich selbst melden.

## Bewusst nicht uebernehmen

Online-Shop, SEO, GPS-Tracking, Kartenzahlung, Cloud-Betrieb. Widerspricht dem
Zielbild (schlankes lokales Buerowerkzeug, kein ERP). **Leergutkonto je Kunde**
ist Kandidat fuer spaeter (branchenueblich, aber neue Datenhaltung).
