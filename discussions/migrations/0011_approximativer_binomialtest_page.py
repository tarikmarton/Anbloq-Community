from django.db import migrations


BINOMIALTEST_PAGE = {
    "title": "Approximativer Binomialtest",
    "slug": "approximativer-binomialtest",
    "topic": "Mathematik & Statistik",
    "summary": (
        "Der approximative Binomialtest ist ein statistisches Verfahren, um eine Hypothese über die "
        "Erfolgswahrscheinlichkeit p einer binomialverteilten Grundgesamtheit zu prüfen. Bei hinreichend "
        "großem Stichprobenumfang wird die Binomialverteilung durch die Standardnormalverteilung angenähert, "
        "was die Berechnung erheblich vereinfacht."
    ),
    "facts": [
        {"label": "Typ", "value": "Statistischer Hypothesentest"},
        {"label": "Testart", "value": "Parametertest auf Erfolgswahrscheinlichkeit p"},
        {"label": "Grundlage", "value": "Normalapproximation der Binomialverteilung (Zentraler Grenzwertsatz)"},
        {"label": "Bedingung", "value": "np₀ ≥ 5 und n(1 − p₀) ≥ 5"},
        {"label": "Prüfgröße", "value": "z = (p̂ − p₀) / √(p₀(1−p₀)/n)"},
        {"label": "Alternativhypothesen", "value": "Zweiseitig, linksseitig oder rechtsseitig"},
        {"label": "Signifikanzniveau", "value": "Typisch α = 0,05 oder α = 0,01"},
        {"label": "Verwandte Verfahren", "value": "Exakter Binomialtest, z-Test für Proportionen"},
    ],
    "sections": [
        {
            "heading": "Was ist der approximative Binomialtest?",
            "body": (
                "Der approximative Binomialtest prüft, ob die unbekannte Erfolgswahrscheinlichkeit p einer "
                "Grundgesamtheit einem hypothetischen Wert p₀ entspricht. Die Testgröße basiert auf der "
                "beobachteten relativen Häufigkeit p̂ = k/n, wobei k die Anzahl der Treffer und n der "
                "Stichprobenumfang ist.\n\n"
                "Das Wort 'approximativ' bedeutet, dass die Binomialverteilung nicht exakt verwendet wird, "
                "sondern durch die Standardnormalverteilung angenähert wird. Diese Näherung ist laut dem "
                "Zentralen Grenzwertsatz gültig, sobald der Stichprobenumfang groß genug ist. Für die Praxis "
                "hat sich die Daumenregel np₀ ≥ 5 und n(1 − p₀) ≥ 5 bewährt.\n\n"
                "Im Vergleich zum exakten Binomialtest ist die approximative Variante schneller von Hand "
                "berechenbar und liefert bei großem n nahezu identische Ergebnisse. Für kleine Stichproben "
                "sollte jedoch der exakte Binomialtest bevorzugt werden."
            ),
        },
        {
            "heading": "Voraussetzungen",
            "body": (
                "Bevor der approximative Binomialtest angewendet wird, sind drei Bedingungen zu prüfen:\n\n"
                "1. Binomialverteilung: Die Daten müssen aus n unabhängigen Bernoulli-Experimenten stammen, "
                "bei denen jeder Versuch genau zwei mögliche Ausgänge (Treffer / Niete) hat und die "
                "Trefferwahrscheinlichkeit p bei jedem Versuch gleich ist.\n\n"
                "2. Hinreichende Stichprobengröße: Es müssen gelten: np₀ ≥ 5 und n(1 − p₀) ≥ 5. Diese "
                "Bedingung stellt sicher, dass die Normalapproximation ausreichend genau ist. Sind diese "
                "Grenzen unterschritten, sollte der exakte Binomialtest verwendet werden.\n\n"
                "3. Unabhängigkeit der Beobachtungen: Die einzelnen Versuche dürfen sich nicht gegenseitig "
                "beeinflussen. Bei Stichproben ohne Zurücklegen ist die Unabhängigkeit nur näherungsweise "
                "gegeben; als Faustregel gilt n ≤ 10 % der Grundgesamtheit."
            ),
        },
        {
            "heading": "Hypothesen aufstellen",
            "body": (
                "Jeder Hypothesentest beginnt mit der Formulierung von Null- und Alternativhypothese.\n\n"
                "Nullhypothese H₀: p = p₀\n"
                "Die Nullhypothese behauptet, dass die wahre Erfolgswahrscheinlichkeit gleich dem "
                "hypothetischen Wert p₀ ist. Sie gilt als wahr, bis die Daten stark genug dagegen sprechen.\n\n"
                "Je nach Fragestellung gibt es drei mögliche Alternativhypothesen:\n"
                "- Zweiseitig:    H₁: p ≠ p₀  (p ist anders als p₀, Richtung offen)\n"
                "- Rechtsseitig:  H₁: p > p₀  (p ist größer als p₀)\n"
                "- Linksseitig:   H₁: p < p₀  (p ist kleiner als p₀)\n\n"
                "Die Wahl der Alternativhypothese muss vor der Datenerhebung getroffen werden und hängt "
                "ausschließlich von der Fragestellung ab — nicht von der Richtung des beobachteten Ergebnisses."
            ),
        },
        {
            "heading": "Prüfgröße berechnen",
            "body": (
                "Sind die Voraussetzungen erfüllt, wird die Prüfgröße z berechnet:\n\n"
                "    z = (p̂ − p₀) / √(p₀ · (1 − p₀) / n)\n\n"
                "wobei:\n"
                "  p̂ = k / n   (beobachtete relative Häufigkeit)\n"
                "  p₀          (hypothetische Wahrscheinlichkeit aus H₀)\n"
                "  n            (Stichprobenumfang)\n"
                "  k            (beobachtete Anzahl der Treffer)\n\n"
                "Unter der Nullhypothese ist z näherungsweise standardnormalverteilt (Erwartungswert 0, "
                "Standardabweichung 1). Ein großer Betrag von |z| deutet darauf hin, dass das beobachtete "
                "Ergebnis unter H₀ sehr unwahrscheinlich ist.\n\n"
                "Der Zähler (p̂ − p₀) misst die Abweichung des Stichprobenergebnisses vom Sollwert. "
                "Der Nenner ist der Standardfehler des Schätzers p̂ unter H₀ und setzt die Abweichung "
                "in Relation zur erwarteten Streuung."
            ),
        },
        {
            "heading": "Entscheidung: Kritischer Bereich und p-Wert",
            "body": (
                "Die Entscheidung für oder gegen H₀ kann auf zwei gleichwertige Arten getroffen werden:\n\n"
                "Methode 1 — Kritischer Bereich:\n"
                "Man vergleicht z mit dem kritischen Wert z_α, der aus der Standardnormalverteilung bei "
                "vorgegebenem Signifikanzniveau α bestimmt wird.\n"
                "  - Zweiseitig:   H₀ ablehnen wenn |z| > z_{α/2}   (z.B. > 1,96 bei α = 5 %)\n"
                "  - Rechtsseitig: H₀ ablehnen wenn  z  > z_α       (z.B. > 1,645 bei α = 5 %)\n"
                "  - Linksseitig:  H₀ ablehnen wenn  z  < −z_α      (z.B. < −1,645 bei α = 5 %)\n\n"
                "Methode 2 — p-Wert:\n"
                "Der p-Wert ist die Wahrscheinlichkeit, unter H₀ ein mindestens so extremes Ergebnis wie "
                "das beobachtete zu erhalten. Ist p-Wert ≤ α, wird H₀ abgelehnt. Der p-Wert gibt an, wie "
                "stark die Daten gegen H₀ sprechen — er ist jedoch kein Maß für die praktische Bedeutsamkeit "
                "des Ergebnisses."
            ),
        },
        {
            "heading": "Vollständiges Beispiel",
            "body": (
                "Ein Hersteller behauptet, dass seine Produktionslinie eine Ausschussquote von genau 10 % hat "
                "(p₀ = 0,10). Ein Qualitätsprüfer entnimmt eine Zufallsstichprobe von n = 100 Produkten und "
                "findet k = 17 defekte Stücke. Gibt es auf dem 5-%-Signifikanzniveau (α = 0,05) ausreichend "
                "Belege dafür, dass die wahre Ausschussquote über 10 % liegt?\n\n"
                "Schritt 1 — Voraussetzungen prüfen:\n"
                "  np₀ = 100 · 0,10 = 10 ≥ 5  ✓\n"
                "  n(1−p₀) = 100 · 0,90 = 90 ≥ 5  ✓\n\n"
                "Schritt 2 — Hypothesen:\n"
                "  H₀: p = 0,10\n"
                "  H₁: p > 0,10  (rechtsseitiger Test, da der Prüfer eine erhöhte Quote vermutet)\n\n"
                "Schritt 3 — Prüfgröße:\n"
                "  p̂ = 17 / 100 = 0,17\n"
                "  z = (0,17 − 0,10) / √(0,10 · 0,90 / 100)\n"
                "    = 0,07 / √0,0009\n"
                "    = 0,07 / 0,03\n"
                "    = 2,33\n\n"
                "Schritt 4 — Entscheidung:\n"
                "  Kritischer Wert bei α = 0,05 (rechtsseitig): z_{0,95} = 1,645\n"
                "  Da z = 2,33 > 1,645, wird H₀ abgelehnt.\n\n"
                "  Alternativ: p-Wert = P(Z > 2,33) ≈ 0,0099 < 0,05  → H₀ ablehnen.\n\n"
                "Schlussfolgerung:\n"
                "Auf dem 5-%-Signifikanzniveau gibt es statistisch signifikante Evidenz dafür, dass die "
                "Ausschussquote höher als die behaupteten 10 % ist. Das Testergebnis widerspricht der "
                "Herstellerangabe."
            ),
        },
        {
            "heading": "Interpretation des Ergebnisses",
            "body": (
                "Das Ablehnen von H₀ bedeutet nicht, dass H₀ falsch ist — es bedeutet, dass die Daten "
                "bei angenommenem H₀ sehr unwahrscheinlich wären. Die Entscheidung ist immer mit einem "
                "Restrisiko verbunden:\n\n"
                "Fehler 1. Art (α-Fehler): H₀ wird abgelehnt, obwohl sie wahr ist. Die Wahrscheinlichkeit "
                "dafür ist genau das Signifikanzniveau α. Bei α = 0,05 besteht also eine 5-%-Chance, "
                "fälschlicherweise abzulehnen.\n\n"
                "Fehler 2. Art (β-Fehler): H₀ wird nicht abgelehnt, obwohl H₁ gilt. Die Wahrscheinlichkeit "
                "hängt vom wahren Wert von p, von n und von α ab. Kleinere α erhöhen das Risiko des "
                "Fehlers 2. Art.\n\n"
                "Praktische vs. statistische Signifikanz: Bei sehr großem n können auch kleine, praktisch "
                "bedeutungslose Abweichungen statistisch signifikant werden. Der p-Wert sagt nichts über "
                "die Größe des Effekts aus. Ergänzende Maße wie Konfidenzintervalle helfen, die praktische "
                "Relevanz einzuschätzen."
            ),
        },
        {
            "heading": "Stetigkeitskorrektur",
            "body": (
                "Die Binomialverteilung ist diskret (ganze Zahlen), die Normalverteilung stetig. Um die "
                "Näherung zu verbessern, kann eine Stetigkeitskorrektur (auch Yates-Korrektur genannt) "
                "angewendet werden. Dabei wird k um ±0,5 korrigiert, bevor die relative Häufigkeit "
                "berechnet wird:\n\n"
                "  z_korrigiert = (|k − np₀| − 0,5) / √(np₀(1−p₀))\n\n"
                "Beim Beispiel oben ergibt das:\n"
                "  z = (|17 − 10| − 0,5) / √(100 · 0,10 · 0,90) = 6,5 / 3 ≈ 2,17\n\n"
                "Die Korrektur verkleinert |z| leicht und macht den Test etwas konservativer — das heißt, "
                "H₀ wird seltener abgelehnt. Bei großem n ist der Effekt gering; bei kleinem n kann sie "
                "die Näherung deutlich verbessern. In der Praxis wird die Korrektur unterschiedlich "
                "gehandhabt; viele Lehrbücher und Softwarepakete weisen explizit darauf hin, ob sie "
                "angewendet wurde."
            ),
        },
        {
            "heading": "Abgrenzung zum exakten Binomialtest",
            "body": (
                "Beim exakten Binomialtest wird kein Näherungsverfahren verwendet. Der p-Wert wird direkt "
                "aus der Binomialverteilung berechnet:\n\n"
                "  p-Wert (rechtsseitig) = P(X ≥ k | X ~ B(n, p₀)) = Σ_{i=k}^{n} C(n,i) · p₀ⁱ · (1−p₀)^{n−i}\n\n"
                "Im Beispiel: P(X ≥ 17 | X ~ B(100; 0,10)) ≈ 0,0122\n\n"
                "Beide Tests kommen hier zum selben Schluss (H₀ ablehnen), liefern aber leicht "
                "unterschiedliche p-Werte (0,0099 vs. 0,0122). Der exakte Test ist genauer, aber "
                "aufwändiger von Hand. Für n ≥ 30 und erfüllte Bedingung np₀ ≥ 5 ist der approximative "
                "Test in der Praxis gut geeignet."
            ),
        },
        {
            "heading": "Typische Anwendungsgebiete",
            "body": (
                "Der approximative Binomialtest begegnet in vielen Bereichen, in denen eine "
                "Trefferwahrscheinlichkeit überprüft werden soll:\n\n"
                "Qualitätssicherung: Liegt die Ausschussquote unter dem vertraglich vereinbarten Grenzwert? "
                "Hat sich die Fehlerrate nach einer Prozessänderung signifikant verändert?\n\n"
                "Medizin und Epidemiologie: Entspricht die Ansprechrate einer Therapie dem historischen "
                "Vergleichswert? Weicht die Prävalenz einer Erkrankung in einer Stichprobe vom "
                "Bevölkerungsdurchschnitt ab?\n\n"
                "Marketing und A/B-Tests: Ist die Klickrate einer neuen Landingpage höher als die "
                "bisherige Baseline? Unterscheidet sich die Konversionsrate zweier Kampagnen?\n\n"
                "Sozialwissenschaften: Stimmt der Anteil einer Meinungsgruppe mit dem erwarteten Wert "
                "überein? Hat sich die Zustimmungsrate zu einer Policy verändert?\n\n"
                "In all diesen Situationen ist die Grundstruktur identisch: eine Zählgröße aus n "
                "unabhängigen Versuchen wird mit einem Referenzwert p₀ verglichen."
            ),
        },
    ],
}


def seed_binomialtest_page(apps, schema_editor):
    Page = apps.get_model("discussions", "Page")
    Page.objects.update_or_create(
        slug=BINOMIALTEST_PAGE["slug"],
        defaults={
            "title": BINOMIALTEST_PAGE["title"],
            "topic": BINOMIALTEST_PAGE["topic"],
            "summary": BINOMIALTEST_PAGE["summary"],
            "facts": BINOMIALTEST_PAGE["facts"],
            "sections": BINOMIALTEST_PAGE["sections"],
            "published": True,
            "sort_order": 10,
        },
    )


def remove_binomialtest_page(apps, schema_editor):
    Page = apps.get_model("discussions", "Page")
    Page.objects.filter(slug=BINOMIALTEST_PAGE["slug"]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("discussions", "0010_deepen_java_page_sections"),
    ]

    operations = [
        migrations.RunPython(seed_binomialtest_page, remove_binomialtest_page),
    ]
