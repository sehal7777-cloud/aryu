# Railway – Ayra echt betreiben

1. Repo verbinden, Dockerfile wird genutzt. Kein Demo-Modus.
2. Volume anhängen (z. B. Mount `/data`) und Variable `AYRA_DATA_DIR=/data` setzen.
3. Variablen setzen:
   - `AYRA_SESSION_SECRET` = lange Zufallszeichenkette
   - `AYRA_LEGACY_OWNER_EMAIL` = deine E-Mail für alte Daten (empfohlen)
   - `RESEND_API_KEY` = Key aus Resend (nur Railway, nie Code/Chat)
   - `RESEND_FROM_EMAIL` = verifizierter Absender, z. B. `Ayra <noreply@leout.de>`
   - `APP_BASE_URL` = `https://www.leout.de` (deine echte HTTPS-Domain)
   - optional `AYRA_ALLOW_IMAP=1`
4. In Resend Domain leout.de verifizieren (DNS-Einträge von Resend übernehmen), sonst kann Resend nicht als deine Domain senden.
5. Domain in Railway verbinden, HTTPS abwarten, dann registrieren und Passwort-vergessen testen.
