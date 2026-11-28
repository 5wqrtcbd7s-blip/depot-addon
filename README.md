# Mein Depot – Home-Assistant-Add-on

Depotverwaltung für dein Aktiendepot: Positionen, Käufe und Verkäufe, Gewinn/Verlust, Dividenden,
Steuerschätzung (Abgeltungsteuer, Sparerpauschbetrag, Teilfreistellung), Analyse mit Trendsignalen
und Import der CSV-Exporte der ING. Aktien und ETFs werden getrennt dargestellt.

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

Mit **Kurse live abrufen** (unter Positionen) holt das Add-on aktuelle Kurse und den Kursverlauf der
letzten 12 Monate von Yahoo Finance, bevorzugt in Euro von Xetra oder deutschen Börsenplätzen.
Einmal am Tag passiert das beim Öffnen automatisch. Die Yahoo-Schnittstelle ist inoffiziell und kann sich ändern.

## Hinweis

Steuerwerte sind Schätzungen, Signale sind eine Entscheidungshilfe. Beides ist keine Steuer- oder Anlageberatung.
