# Ayra – bestehende Funktionen mit neuem Design

Diese Ausgabe basiert auf dem ursprünglichen Flask-Projekt: `app.py` und `engine.py` bilden weiterhin das Backend. Sie ersetzt nicht automatisch eine native Android-/iPhone-App.

## Starten

1. Python 3 installieren. Tesseract OCR mit Deutsch und Englisch sowie Poppler installieren (unter Debian/Ubuntu: `sudo apt install tesseract-ocr tesseract-ocr-deu tesseract-ocr-eng poppler-utils`).
2. `python -m pip install -r requirements.txt`
3. `python app.py` und im Browser die angezeigte Adresse öffnen.
4. Für den Kamera-Zugriff vom Handy ist HTTPS oder localhost erforderlich. Eine Veröffentlichung ins Internet erfordert sicheren Betrieb, HTTPS, Authentifizierung und Datenschutzmaßnahmen; der Flask-Entwicklungsserver ist dafür nicht geeignet.

## Daten aus der alten Version

Dieses Paket enthält bewusst **keine alten persönlichen Daten**. Beim Aktualisieren einer bestehenden Installation `data/`, `archive/`, `inbox/`, `uploads/`, `bank/` und `packages/` nicht überschreiben oder löschen. Vorher eine vollständige Sicherung anlegen. Einige gespeicherte Pfade sind absolut; nach einem Umzug müssen sie geprüft und ggf. migriert werden. Die separate Handy-Prototyp-Version speichert anders und wird nicht automatisch importiert.

## Funktionen und Grenzen

Belegerkennung mit Tesseract, manuelle Prüfung/Korrektur, Händlerregeln, CSV-/Excel-Bankimport, PDF-Bankimport mit OCR, Bankabgleich, Ordner, Assistent, Steuerberaterpaket und DATEV-Export stammen aus dem vorhandenen Projekt. Alle automatischen Ergebnisse und DATEV-Exporte sind vor der Verwendung zu prüfen. Eine erste manuelle, lesende IMAP-Suche für Gmail, GMX und WEB.DE ist ausschließlich direkt am Rechner verfügbar. Keine Speicherung von Passwörtern; Konten werden für jede Suche neu angemeldet. Google/Gmail und weitere Anbieter können App-Passwörter oder gesonderte Freischaltung verlangen. Outlook/OAuth, dauerhafte Verbindungen und automatischer Abruf sind nicht implementiert. Keine Verbindung im Internet oder per Fernzugriff ohne sichere Anmeldung, HTTPS und Sicherheitsprüfung bereitstellen. ChatGPT-Anbindung ist nicht implementiert. Der Senden-Knopf erzeugt einen Download, er sendet keine E-Mail.

Die Oberfläche passt sich an Handy und Desktop an und kann bei geeigneter HTTPS-Bereitstellung als Web-App hinzugefügt werden. Sie benötigt aber eine Verbindung zum Ayra-Rechner; ohne sie sind OCR, Daten und die Funktionen nicht verfügbar. Das ist noch keine vollständig offline auf dem Handy laufende native App. Die Offline-Seite zeigt nur einen Hinweis und speichert keine Belege.

**Sicherheit:** Die bestehende App hat keine Anmeldung und ist nicht für eine öffentliche Bereitstellung geeignet. Echte Belege nicht in einer ungesicherten öffentlichen Vorschau hochladen. Technische Sicherheitsprüfung und gesicherte Bereitstellung sind vor einem Praxiseinsatz erforderlich.

## E-Mail-Testmodus

`AYRA_DEMO=1 python app.py` startet eine ungeschützte Testansicht mit fiktiven Anhängen, keine echten Zugangsdaten verwenden. Echte IMAP-Anmeldungen werden im Demo-Modus und für Remote-Clients abgewiesen. Die gesammelten Anhänge sind temporär pro Browser-Session im Arbeitsspeicher (bis zu 20 Minuten), nicht persistent und nicht automatisch aktualisiert.

## Bankabgleich – Sicherheitsanpassung

Automatische Zuordnung nur bei gleichem Betrag auf den Cent, Datum innerhalb von fünf Tagen und erkennbarer Händlerübereinstimmung. Bei gleich gut passenden Kandidaten bleibt der Umsatz offen. Bereits zugeordnete Belege werden nicht erneut vergeben. Nach der Korrektur eines verknüpften Belegs wird der Umsatz wieder geöffnet. Bitte Zuordnungen dennoch fachlich prüfen.
