# Projektregeln

Tapemouth ist eine Open-Source-DAW für Windows und Linux nach dem Vorbild von Logic Pro.

- **Geringe Latenz ist Pflicht.** Kein pauschaler Zusatzpuffer. Latenz entsteht nur, wo ein Effekt vorausschauen muss, und wird zwischen den Spuren ausgeglichen. Regler wirken beim nächsten Gerätepuffer.
- **Schneller Workflow.** Häufige Handgriffe brauchen einen Klick oder eine Taste.
- **Die Oberfläche ist schlicht.** Sauber, selbsterklärend, alles gut erreichbar. Kein Overengineering: erst prüfen, ob ein vorhandenes Bedienelement reicht, bevor ein neues Fenster oder ein neuer Schalter entsteht.
- Design, Leistung und Performance messen sich an Logic Pro.
- Die neue Engine muss nicht bitgenau wie die alte klingen. Nachgearbeitet wird nur bei hörbarer Verschlechterung oder Fehlern.
- Audio-Thread: keine Allokation, keine Sperren, keine Dateien.
- Doku auf Deutsch; Code, Oberfläche und IDs auf Englisch.
