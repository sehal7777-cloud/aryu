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

## Bankabgleich – Sicherheitsanpassung

Automatische Zuordnung nur bei gleichem Betrag auf den Cent, Datum innerhalb von fünf Tagen und erkennbarer Händlerübereinstimmung. Bei gleich gut passenden Kandidaten bleibt der Umsatz offen. Bereits zugeordnete Belege werden nicht erneut vergeben. Nach der Korrektur eines verknüpften Belegs wird der Umsatz wieder geöffnet. Bitte Zuordnungen dennoch fachlich prüfen.


## Ayra Ultra Premium, Konten und Railway

- Registrierung/Anmeldung mit E-Mail und Passwort (sicher gehasht). Jeder Nutzer sieht nur eigene Belege, Bankdaten, Pakete und Einträge.
- Übersicht: nur Kamera „Beleg scannen“, darunter „Hochladen“, darunter Grafik. Premium-Weiß, kein Schwarz/Demo.
- Bestehende Daten ohne Besitzer werden beim ersten Konto zugeordnet. Optional in Railway `AYRA_LEGACY_OWNER_EMAIL` setzen, damit nur diese E-Mail alte Daten übernehmen kann.
- Persistenz: In Railway ein Volume anhängen und `AYRA_DATA_DIR` auf den Mount-Pfad setzen, sonst gehen Datenbank/Dateien bei Redeploy verloren.
- Pflicht: `AYRA_SESSION_SECRET` als lange Zufallszeichenkette in Railway setzen.
- Passwort vergessen per Resend (API-Key niemals in Code/Chat):
  - `RESEND_API_KEY` = Resend API-Key
  - `RESEND_FROM_EMAIL` = verifizierte Absenderadresse, z. B. `Ayra <noreply@leout.de>`
  - `APP_BASE_URL` = öffentliche HTTPS-Adresse, z. B. `https://www.leout.de`
  In Resend zuerst Domain/Absender verifizieren. Ohne diese Variablen zeigt Ayra ehrlich „nicht eingerichtet“. Reset-Links laufen nach 1 Stunde ab, sind einmalig und nur gehasht gespeichert.
- Optional: `AYRA_ALLOW_IMAP=1` für einmalige IMAP-Suche (WEB.DE/GMX/Gmail, Passwort wird nicht gespeichert). Echtes Gmail OAuth braucht zusätzlich Google Client-ID/Secret und feste Redirect-URI; noch nicht aktiv.
- KI-Beleglesen läuft hier über Tesseract OCR auf dem Server, nicht über einen externen KI-Key. Ergebnisse prüfen.
