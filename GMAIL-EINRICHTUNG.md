# Gmail-Verbindung: vorbereitet, noch gesperrt

**Diese Version verbindet noch keine echten Google-Konten.** Die Flask-App hat noch keinen persönlichen Zugangsschutz; Docker startet ausdrücklich im Demo-Modus. Der Google-Knopf ist deaktiviert, es gibt noch keinen OAuth-Endpunkt und kein Gmail-API-Suchmodul. Keine echten Belege, Passwörter, Google-Zugangsdaten oder Tokens in der Demo benutzen.

## Geplanter Ablauf
1. Zugriff auf Ayra selbst schützen (starke Anmeldung und weiterer Faktor), Sitzungen, CSRF, Rate-Limits und alle Endpunkte prüfen.
2. Ein eigenes Google-Cloud-Projekt und OAuth-Client vom Typ Webanwendung einrichten und die Gmail API aktivieren. Feste HTTPS-Callback-Adresse registrieren; Adresse und Pfad müssen exakt übereinstimmen. Diese Version enthält noch keinen Callback.
3. Die echten OAuth-Routen erst nach abgeschlossenem Zugangsschutz anbinden: nur serverseitige, kurzlebige und einmalig verwendete Zustandswerte mit PKCE; Callback prüfen; Fehler und abgelehnte Zustimmung behandeln; keine Tokens im Browser-Cookie, in Logs oder URLs speichern. Geheimnisse nur über eine sichere Secret-Verwaltung konfigurieren, nie in Git oder ZIP.
4. `gmail.readonly` anfragen, ausdrücklich erklären, dass dies Leserechte für Nachrichten einschließlich Anhängen gewährt. Es erlaubt keine E-Mails zu senden oder zu löschen. Keine Überwachung ohne ausdrückliche Einwilligung. Technisch wird im vorbereiteten Helfer `access_type=online` genutzt: zunächst keine dauerhafte Verbindung und kein Refresh-Token.
5. Gmail API für die konkrete Suche ergänzen und gefundene Anhänge erst nach persönlicher Auswahl importieren. Trennen und Berechtigungen widerrufen ermöglichen. Auf Inhalt, Größe und Dateityp prüfen; Protokolle ohne private Inhalte.
6. Datenspeicherung, Zugriffsschutz, Backup und Datenschutz prüfen, dann mit separatem Google-Testkonto testen. Realistische Betriebs- und Sicherheitstests durchführen, bevor echte persönliche Belege verwendet werden.

Google stuft `gmail.readonly` als eingeschränkten (restricted) Zugriff ein; je nach Nutzung und Veröffentlichung können Google-Verifizierung und Sicherheitsprüfung erforderlich sein. Selbst eine Testnutzer-Konfiguration ist keine Sicherheitsfreigabe für eine ungeschützte App.

## Was vorhanden ist
`gmail_oauth.py` enthält isolierte Bausteine zum Erzeugen einer Google-Authentifizierungsadresse mit State/PKCE und zum Tauschen eines Codes. Sie sind **nirgends in der Web-App erreichbar oder aktiviert**. Die Bausteine ersetzen keinen persönlichen Login, keinen geschützten Zustandsspeicher, keinen geprüften OAuth-Callback und keine Verbindung zu Gmail.

Google-Dokumentation: https://developers.google.com/identity/protocols/oauth2/web-server und https://developers.google.com/workspace/gmail/api/auth/scopes
