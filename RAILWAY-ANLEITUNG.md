# Ayra auf Railway testen – nur Testdaten

Diese Version ist eine öffentliche Testversion ohne Anmeldung. Keine echten Belege, Kontoauszüge, Passwörter oder sonstige persönlichen Daten hochladen. Echte E-Mail-Logins sind im Demo-Modus gesperrt. Der Docker-Start erzwingt AYRA_DEMO=1.

1. ZIP entpacken. Die entpackten Dateien und Ordner (einschließlich `Dockerfile`, `app.py`, `engine.py`, `requirements.txt`, `templates/`, `static/` und `samples/`) in ein neues, möglichst privates GitHub-Repository hochladen. Keine privaten Daten oder eine bestehende Datenbank hinzufügen. Dockerfile und app.py müssen direkt im Repository-Stamm liegen.
2. Auf railway.com anmelden, New Project → Deploy from GitHub repo und das Repository auswählen. Railway die GitHub-Verbindung erlauben, falls gefragt. Railway erkennt das Dockerfile und installiert Tesseract und Poppler.
3. Warten, bis Build und Deployment erfolgreich sind. Im Railway-Service Settings → Networking → Generate Domain. Die erzeugte HTTPS-Adresse auf deinem Handy im Browser öffnen.
4. E-Mail-Belege → Geschäftlich/Privat Beispiel auswählen → Beispiel-Anhänge suchen → auswählen und übernehmen.

Die Testspeicherung ist temporär: bei Redeploys/Neustarts können Dateien und Datenbank verloren gehen. Keine echte Mail-Verbindung, kein ChatGPT und kein vollständig eigenständiger Offline-Betrieb. Für echte Daten zuerst Authentifizierung, persistenten Speicher, Schutz vor unbefugtem Zugriff und einen sicheren E-Mail-Anmeldeablauf entwickeln und prüfen. Railway kann Kosten verursachen; Tarif und Limits im Railway-Konto kontrollieren.
