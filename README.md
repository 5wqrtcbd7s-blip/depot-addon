# Mein Depot – Home-Assistant-Add-on

Depotverwaltung für dein Aktiendepot: Positionen, Käufe und Verkäufe, Gewinn/Verlust, Dividenden,
Steuerschätzung (Abgeltungsteuer, Sparerpauschbetrag, Teilfreistellung), Analyse mit Trendsignalen
und Import der ING-Exporte (Depotbestand als CSV, Abrechnungen und Dividendengutschriften als PDF). Aktien und ETFs werden getrennt dargestellt.

## Installation

1. In Home Assistant **Einstellungen → Add-ons → Add-on-Store** öffnen.
2. Oben rechts im Menü (⋮) **Repositories** wählen und die Adresse `https://github.com/5wqrtcbd7s-blip/depot-addon` eintragen.
3. Im Store erscheint **Mein Depot**. Öffnen, **Installieren** und danach **Starten**.
4. **In Seitenleiste anzeigen** einschalten. Die App heißt dort „Depot“.

## Daten

- Alles wird in `/data/depot.json` des Add-ons gespeichert und ist in deinen Home-Assistant-Backups enthalten.
- Unter **Einstellungen → Sicherung** in der App kannst du zusätzlich eine JSON-Sicherung herunterladen.
- Die App ist nur über die Home-Assistant-Anmeldung erreichbar (Ingress), es wird kein Port nach außen geöffnet.

## Kurse

Aktuelle Kurse in Euro kommen von Tradegate, beim Öffnen und danach alle 15 Minuten automatisch
(oder per **Kurse live abrufen** unter Positionen). Den Kursverlauf der letzten 12 Monate für die Trendsignale
holt das Add-on einmal täglich von Lang & Schwarz (Yahoo Finance als Ersatz). Beide Schnittstellen sind inoffiziell und können sich ändern.

## KI-Depotanalyse (optional)

Unter **Analyse** kann Claude dein Depot mit aktuellen Nachrichten aus dem Internet bewerten und für jede Aktie
und jeden ETF eine Empfehlung geben. Dafür brauchst du einen API-Schlüssel von https://console.anthropic.com/.
Trag ihn in Home Assistant unter **Einstellungen → Add-ons → Mein Depot → Konfiguration** bei `anthropic_api_key`
ein und starte das Add-on neu. Eine Analyse kostet je nach Depotgröße und Recherche etwa 0,20 bis 1 €.
Ohne Schlüssel funktioniert alles andere wie gewohnt.

## Hinweis

Steuerwerte sind Schätzungen, Signale sind eine Entscheidungshilfe. Beides ist keine Steuer- oder Anlageberatung.
