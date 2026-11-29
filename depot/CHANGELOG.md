## 0.5.1
- Korrekturkäufe für schon verkaufte Positionen werden mit dem ersten bekannten Kurs statt mit 0 € angelegt. „Korrekturen bereinigen“ repariert bestehende 0-€-Korrekturen.
- Nasdaq-100-Vergleich über den Xtrackers-ETF.

## 0.5.0
- Neue Karte „Echte Rendite“ in der Übersicht: Rendite pro Jahr nach dem internen Zinsfuß, berücksichtigt alle Käufe, Verkäufe und Dividenden mit Datum.
- Vergleich mit einem Index (MSCI World, ACWI, S&P 500, DAX, Nasdaq-100 oder FTSE All-World): Die App legt jede Zahlung am selben Tag in einen Index-ETF an und zeigt, was daraus geworden wäre, mit Verlaufsdiagramm.
- Neuer Endpunkt /api/bench liefert den langen Kursverlauf des Vergleichs-ETFs (Lang & Schwarz, täglich zwischengespeichert).

## 0.4.1
- Bestandsabgleich erkennt überflüssige und doppelte Korrekturbuchungen und fasst sie per Knopf „Korrekturen bereinigen“ zu höchstens einer Korrektur pro Position zusammen.
- Die Korrekturknöpfe ersetzen jetzt bestehende Korrekturen der Position, statt neue dazuzulegen.

## 0.4.0
- Neuer Bestandsabgleich unter ING-Import: vergleicht die Stückzahlen aus dem ING-Depotbestand (CSV) mit allen gebuchten Käufen und Verkäufen und zeigt jede Abweichung.
- Erkennt Aktiensplits an Kurssprüngen (z. B. NVIDIA und Broadcom 1:10) und rechnet ältere Buchungen auf Knopfdruck um.
- Fehlende Stücke lassen sich als Anfangsbestand zum ING-Einstandskurs buchen, überzählige ohne Gewinn ausbuchen.

## 0.3.1
- PDF-Import an echte ING-Abrechnungen angepasst: Dividenden in Fremdwährung werden jetzt mit dem Bruttobetrag in Euro übernommen (vorher netto nach Quellensteuer), die Quellensteuer kommt direkt aus dem Euro-Wert der Abrechnung und als Datum zählt der Zahltag statt des Ex-Tags.

## 0.3.0
- Import von ING-Abrechnungen als PDF: Wertpapierabrechnung Kauf, Verkauf und Sparplan sowie Dividenden- und Ertragsgutschriften. Viele Dateien auf einmal, mit Vorschau, Prüfung des Endbetrags und Dubletten-Erkennung.
- Sammelkäufe aus dem Depotbestand-Import werden durch die echten Abrechnungen ersetzt oder entsprechend verringert, damit nichts doppelt zählt.
- Quellensteuer aus Dividendengutschriften wird mitgespeichert.

## 0.2.5
- Kursverlauf für die Trendanalyse kommt jetzt von Lang & Schwarz (12 Monate, Euro, einmal täglich). Yahoo Finance hatte Home Assistant dauerhaft gesperrt, deshalb blieb die Analyse ohne Trendaussage. Yahoo dient nur noch als Ersatz.
- Fehlversuche werden höchstens alle 30 Minuten wiederholt und mit Grund im Add-on-Protokoll vermerkt.

## 0.2.1
- Live-Kurse kommen jetzt von Tradegate (Euro, ohne Anmeldung). Yahoo Finance wird nur noch einmal täglich für den Kursverlauf gefragt und pausiert automatisch, wenn Yahoo zu viele Anfragen meldet.

## 0.2.0
- Live-Kurse werden beim Öffnen und alle 15 Minuten automatisch aktualisiert, inklusive Tagesveränderung pro Position und fürs ganze Depot.
- Neuer Bereich „Empfehlungen“ in der Analyse, getrennt nach Aktien und ETFs, mit konkreter Handlung pro Position und Hinweisen auf ETF-Überschneidungen.
- Optionale KI-Depotanalyse mit Claude und aktueller Internet-Recherche (eigener API-Schlüssel in der Add-on-Konfiguration).

## 0.1.0
- Erste Version: Übersicht, Positionen (Aktien und ETFs getrennt), Transaktionen, Dividenden, Steuern, Analyse, ING-Import, Live-Kurse.
