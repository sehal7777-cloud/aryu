# Ayra Scanner – Test und Grenzen

## Testen
1. Öffne Ayra über eine sichere HTTPS-Adresse. Nur Testdaten verwenden, solange die App öffentlich ohne Anmeldung bereitgestellt wird.
2. Scannen → Kamera öffnen. Kamera-Berechtigung erlauben. Den Beleg vollständig sichtbar auf eine gut beleuchtete Fläche legen.
3. Die Automatik sucht die Belegkanten bei zwei Empfindlichkeiten und fotografiert, wenn der erkannte Rahmen über mehrere Bildfolgen ruhig bleibt. Der Rahmen folgt den erkannten Kanten; die Kanten müssen vollständig sichtbar sein. Die letzten live erkannten Ecken werden in die Vorschau übernommen, wo sie kontrolliert und bei Bedarf korrigiert werden können. Du kannst die Automatik oben im Kamerabild ausschalten und den runden Auslöser nutzen. Die Aufnahme wird vor deiner Bestätigung nicht hochgeladen.
4. Das Bild überprüfen. Ayra schlägt die vier erkannten Ecken vor. Prüfe den Rahmen; wenn er falsch ist, ziehe jede Ecke an die Belegkante oder wähle „Ganzes Bild“. Mit „Erneut aufnehmen“ wird das Bild verworfen.
5. Einzelne Seite: „Bild verwenden & erkennen“. Für mehrere Seiten desselben Belegs auf „Seite hinzufügen“ tippen. Weitere Seiten scannen, bei Bedarf löschen oder umsortieren, dann „Dokument fertigstellen & erkennen“ wählen. Bis zu acht Seiten werden zu einem PDF zusammengefügt. Noch nicht übernommene Seiten gehen beim Schließen oder Neuladen verloren. Nach Bestätigung sendet der Browser das Dokument an den Ayra-Rechner. Die Ergebnisansicht zeigt Händler, Datum, Betrag und Ordner; bitte prüfen.
6. Statt der Kamera kann ein Foto oder PDF gewählt werden. Text-PDFs werden nach Möglichkeit direkt ausgelesen, gescannte PDFs via OCR.

## Grenzen
- Die Ränderkennung ist heuristisch und kann danebenliegen oder nichts erkennen. Vier Ecken können manuell korrigiert werden; vor dem Upload wird das Bild perspektivisch begradigt. Die Automatik prüft die Stabilität der gefundenen Ecken, garantiert aber weder Schärfe noch korrekte Dokumentkanten. Eine iPhone-Kamera wurde nicht physisch getestet.
- Mehrere Seiten werden als ein Dokument verarbeitet: Die OCR-Texte werden zusammengeführt und daraus ein gemeinsamer Satz von Feldern ermittelt, nicht ein separater Beleg pro Seite. Daher nur Seiten desselben Belegs zusammenfassen und die Ergebnisse besonders sorgfältig kontrollieren.
- Die Bilderkennung nutzt Tesseract und einfache Regeln; sie ist keine leistungsfähige KI. Beträge, Datum, Kategorie und DATEV-Vorschläge müssen geprüft werden. Fehlende Werte werden nicht erfunden.
- Beim Test mit 150 synthetischen, überwiegend gut lesbaren Bildern wurden 150 Daten und 147 Beträge richtig erkannt. Reale Bilder können schlechter abschneiden.
- Die Railway-Version ist eine ungeschützte öffentliche Demo. Echte Dokumente, Bankdaten und Mail-Zugänge nicht verwenden. Die Version ist kein vollständig offline auf dem Handy laufender Scanner.
- Die neue Kategorie „Baustelle & Werkzeug“ dient der Ablage. Ein DATEV-Konto dafür muss durch die Steuerberatung geprüft werden; der momentane Export verwendet mangels spezifischem Mapping den bisherigen Standardwert.

## Ruhigere Oberfläche
Auf kleinen Bildschirmen öffnet „Menü“ die Navigation, ohne den Seiteninhalt zu verschieben. Tabellen werden als gut lesbare Beleg-Karten angezeigt. Nach dem Upload wird die Seite nicht mehr automatisch neu geladen: bei Bedarf auf „Übersicht aktualisieren“ tippen.

## Technik und Datenschutz

Die Ränderkennung und das Entzerren laufen lokal im Browser mit OpenCV.js (Apache 2.0; siehe `static/OPENCV-LICENSE.txt`). Mehrseitige PDFs erstellt pdf-lib (MIT; siehe `static/PDF-LIB-LICENSE.txt`). Die ca. 10 MB große Bibliothek wird von der eigenen App geladen. Das Bild wird erst nach Bestätigung an den Ayra-Server zur Texterkennung gesendet. Falls die Bibliothek nicht geladen werden kann, kann das ganze Bild ohne Zuschnitt übernommen werden. Für die Kamera und das erstmalige Laden ist eine sichere HTTPS-Verbindung nötig.

## Kameralicht
Wenn das Handy und sein Browser die Taschenlampe über die Kamera-Schnittstelle freigeben, erscheint im Kamerabild „Licht einschalten“. Das Licht wird beim Schließen der Kamera ausgeschaltet. Falls die Schnittstelle oder die Hardware das nicht unterstützt, ist der Knopf deaktiviert; verwende dann eine helle Umgebung. Die Unterstützung insbesondere auf einem echten iPhone wurde noch nicht geprüft. Der Test für Ein-/Ausschalten nutzte eine simulierte Kamera mit nachgebildeter Lichtfunktion. Auch mit Licht können OCR-Fehler auftreten, und Reflexionen können die Erkennung verschlechtern. Bitte alle erkannten Werte vor der Buchhaltung prüfen.

## Kamera auf dem Handy
Das Kamerafenster öffnet bildschirmfüllend. Der Auslöser und „Abbrechen“ bleiben unten sichtbar; erkannte Belegkanten werden orange eingeblendet. Wenn keine Kanten angezeigt werden, hat die Automatik noch keinen sicheren Rahmen gefunden. Helle oder durchscheinende Belege auf ähnlich hellem Untergrund können schwierig sein: Lege sie auf eine dunkle, matte Fläche und zeige alle Ecken. Die Erkennung nutzt bei Bedarf zusätzlich eine lokale Kontrastverstärkung, sie bleibt aber fehlbar. Du kannst manuell auslösen und die Ecken kontrollieren.

Die Kameraansicht und Auslösung wurden in simulierten Browser-Tests überprüft; die neue Version und die Erkennung des konkreten iPhone-Belegs wurden nicht auf einem physischen iPhone bestätigt. Auf Railway erscheint eine Änderung erst nach erneutem Deployment. Keine echten persönlichen Daten in der ungeschützten Demo.

## Ränder bei wenig Kontrast
Wenn die ersten Erkennungsdurchläufe keinen Beleg finden, werden weitere lokal kontrastverstärkte Bildvarianten mit angepasster Glättung geprüft. Das kann bei hellem Papier auf hellem Hintergrund helfen, garantiert aber keine zuverlässige Erkennung; auch andere rechteckige Objekte können erkannt werden. Die Ecken immer kontrollieren. Mit einem bereitgestellten iPhone-Foto und einer daraus simulierten Kameraszene wurde die Erkennung erfolgreich getestet; reale Kamera, Bewegung und Fokus auf einem iPhone müssen zusätzlich geprüft werden.

## Abstand und Winkel
Die Ränderkennung prüft mehrere Bildverarbeitungsvarianten, um helle und schräge Belege besser zu finden. Das Kamerabild wird mit bis zu 2560 × 1920 Pixeln angefragt; das Gerät und der Browser entscheiden selbst, welche Auflösung tatsächlich geliefert wird. Automatik fordert bei sehr kleinen oder stark außermittigen erkannten Rahmen zum Näherkommen bzw. mittigen Ausrichten auf. Das ist ein grober Größenhinweis, keine Messung von Schärfe oder korrekten Kanten. Der manuelle Auslöser bleibt verfügbar.

Tests mit künstlich skalierten, gedrehten und perspektivisch veränderten Varianten eines einzelnen Nutzerfotos verbessern die Abdeckung, sind keine unabhängigen echten Kameratests. Bei einem extremen Winkel und zu nahen/angeschnittenen Motiven traten Fehler bzw. fehlende Erkennung auf. Andere Objekte können mit einem Beleg verwechselt werden. Rahmen und Lesbarkeit bitte kontrollieren. Physische iPhone-/Safari-Tests fehlen.

## Stabilere Automatik
Die automatische Aufnahme verlangt vier ähnliche Erkennungen innerhalb der letzten sechs Messungen. Einzelne kurz verlorene Kanten können überbrückt werden; stark springende Kanten lösen nicht aus. Das ist keine Schärfeprüfung und keine Garantie, dass der Rahmen richtig ist. Sehr kleine oder stark außermittige erkannte Bereiche lösen weiterhin nicht automatisch aus; der manuelle Auslöser ist möglich. Ob ein scharfes Bild bei 10 cm möglich ist, hängt vom jeweiligen Gerät, Objektiv, Fokus, Licht und der Länge des Belegs ab. Die Version wurde nicht auf einem physischen iPhone getestet.
