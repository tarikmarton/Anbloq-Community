from django.db import migrations


BINOMIALTEST_V2 = {
    "summary": (
        "Der approximative Binomialtest ist ein statistisches Verfahren, um eine Hypothese über die "
        "Erfolgswahrscheinlichkeit \\(p\\) einer binomialverteilten Grundgesamtheit zu prüfen. Bei hinreichend "
        "großem Stichprobenumfang \\(n\\) wird die Binomialverteilung durch die Standardnormalverteilung angenähert, "
        "was die Berechnung erheblich vereinfacht."
    ),
    "facts": [
        {"label": "Typ", "value": "Statistischer Hypothesentest"},
        {"label": "Testart", "value": "Parametertest auf Erfolgswahrscheinlichkeit \\(p\\)"},
        {"label": "Grundlage", "value": "Normalapproximation der Binomialverteilung (Zentraler Grenzwertsatz)"},
        {"label": "Bedingung", "value": "\\(np_0 \\geq 5\\) und \\(n(1-p_0) \\geq 5\\)"},
        {"label": "Prüfgröße", "value": "\\(z = \\dfrac{\\hat{p} - p_0}{\\sqrt{p_0(1-p_0)/n}}\\)"},
        {"label": "Alternativhypothesen", "value": "Zweiseitig, linksseitig oder rechtsseitig"},
        {
            "label": "Signifikanzniveau",
            "value": "Typisch \\(\\alpha = 0{,}05\\) oder \\(\\alpha = 0{,}01\\)",
        },
        {"label": "Verwandte Verfahren", "value": "Exakter Binomialtest, z-Test für Proportionen"},
    ],
    "sections": [
        {
            "heading": "Was ist der approximative Binomialtest?",
            "body": (
                "Der approximative Binomialtest prüft, ob die unbekannte Erfolgswahrscheinlichkeit \\(p\\) einer "
                "Grundgesamtheit einem hypothetischen Wert \\(p_0\\) entspricht. Die Testgröße basiert auf der "
                "beobachteten relativen Häufigkeit \\(\\hat{p} = k/n\\), wobei \\(k\\) die Anzahl der Treffer und "
                "\\(n\\) der Stichprobenumfang ist.\n\n"
                "Das Wort „approximativ“ bedeutet, dass die Binomialverteilung nicht exakt verwendet wird, "
                "sondern durch die Standardnormalverteilung angenähert wird. Diese Näherung ist laut dem "
                "Zentralen Grenzwertsatz gültig, sobald der Stichprobenumfang groß genug ist. Für die Praxis "
                "hat sich die Daumenregel \\(np_0 \\geq 5\\) und \\(n(1-p_0) \\geq 5\\) bewährt.\n\n"
                "Im Vergleich zum exakten Binomialtest ist die approximative Variante schneller von Hand "
                "berechenbar und liefert bei großem \\(n\\) nahezu identische Ergebnisse. Für kleine Stichproben "
                "sollte jedoch der exakte Binomialtest bevorzugt werden."
            ),
        },
        {
            "heading": "Voraussetzungen",
            "body": (
                "Bevor der approximative Binomialtest angewendet wird, sind drei Bedingungen zu prüfen:\n\n"
                "1. Binomialverteilung: Die Daten müssen aus \\(n\\) unabhängigen Bernoulli-Experimenten stammen, "
                "bei denen jeder Versuch genau zwei mögliche Ausgänge (Treffer / Niete) hat und die "
                "Trefferwahrscheinlichkeit \\(p\\) bei jedem Versuch gleich ist.\n\n"
                "2. Hinreichende Stichprobengröße: Es müssen gelten: \\(np_0 \\geq 5\\) und "
                "\\(n(1-p_0) \\geq 5\\). Diese Bedingung stellt sicher, dass die Normalapproximation ausreichend "
                "genau ist. Sind diese Grenzen unterschritten, sollte der exakte Binomialtest verwendet werden.\n\n"
                "3. Unabhängigkeit der Beobachtungen: Die einzelnen Versuche dürfen sich nicht gegenseitig "
                "beeinflussen. Bei Stichproben ohne Zurücklegen ist die Unabhängigkeit nur näherungsweise "
                "gegeben; als Faustregel gilt \\(n \\leq 10\\,\\%\\) der Grundgesamtheit."
            ),
        },
        {
            "heading": "Hypothesen aufstellen",
            "body": (
                "Jeder Hypothesentest beginnt mit der Formulierung von Null- und Alternativhypothese.\n\n"
                "Nullhypothese \\(H_0\\colon p = p_0\\)\n"
                "Die Nullhypothese behauptet, dass die wahre Erfolgswahrscheinlichkeit gleich dem "
                "hypothetischen Wert \\(p_0\\) ist. Sie gilt als wahr, bis die Daten stark genug dagegen sprechen.\n\n"
                "Je nach Fragestellung gibt es drei mögliche Alternativhypothesen:\n"
                "Zweiseitig:    \\(H_1\\colon p \\neq p_0\\)  (\\(p\\) ist anders als \\(p_0\\), Richtung offen)\n"
                "Rechtsseitig:  \\(H_1\\colon p > p_0\\)  (\\(p\\) ist größer als \\(p_0\\))\n"
                "Linksseitig:   \\(H_1\\colon p < p_0\\)  (\\(p\\) ist kleiner als \\(p_0\\))\n\n"
                "Die Wahl der Alternativhypothese muss vor der Datenerhebung getroffen werden und hängt "
                "ausschließlich von der Fragestellung ab — nicht von der Richtung des beobachteten Ergebnisses."
            ),
        },
        {
            "heading": "Prüfgröße berechnen",
            "body": (
                "Sind die Voraussetzungen erfüllt, wird die Prüfgröße \\(z\\) berechnet:\n\n"
                "\\[ z = \\frac{\\hat{p} - p_0}{\\sqrt{\\dfrac{p_0(1-p_0)}{n}}} \\]\n\n"
                "wobei:\n"
                "\\(\\hat{p} = k/n\\) — beobachtete relative Häufigkeit\n"
                "\\(p_0\\) — hypothetische Wahrscheinlichkeit aus \\(H_0\\)\n"
                "\\(n\\) — Stichprobenumfang\n"
                "\\(k\\) — beobachtete Anzahl der Treffer\n\n"
                "Unter der Nullhypothese ist \\(z\\) näherungsweise standardnormalverteilt "
                "(Erwartungswert 0, Standardabweichung 1). Ein großer Betrag von \\(|z|\\) deutet darauf hin, "
                "dass das beobachtete Ergebnis unter \\(H_0\\) sehr unwahrscheinlich ist.\n\n"
                "Der Zähler \\((\\hat{p} - p_0)\\) misst die Abweichung des Stichprobenergebnisses vom Sollwert. "
                "Der Nenner ist der Standardfehler des Schätzers \\(\\hat{p}\\) unter \\(H_0\\) und setzt die "
                "Abweichung in Relation zur erwarteten Streuung."
            ),
        },
        {
            "heading": "Entscheidung: Kritischer Bereich und p-Wert",
            "body": (
                "Die Entscheidung für oder gegen \\(H_0\\) kann auf zwei gleichwertige Arten getroffen werden:\n\n"
                "Methode 1 — Kritischer Bereich:\n"
                "Man vergleicht \\(z\\) mit dem kritischen Wert \\(z_\\alpha\\), der aus der "
                "Standardnormalverteilung bei vorgegebenem Signifikanzniveau \\(\\alpha\\) bestimmt wird.\n"
                "Zweiseitig:   \\(H_0\\) ablehnen, wenn \\(|z| > z_{\\alpha/2}\\) "
                "(z. B. \\(> 1{,}96\\) bei \\(\\alpha = 5\\,\\%\\))\n"
                "Rechtsseitig: \\(H_0\\) ablehnen, wenn \\(z > z_\\alpha\\) "
                "(z. B. \\(> 1{,}645\\) bei \\(\\alpha = 5\\,\\%\\))\n"
                "Linksseitig:  \\(H_0\\) ablehnen, wenn \\(z < -z_\\alpha\\) "
                "(z. B. \\(< -1{,}645\\) bei \\(\\alpha = 5\\,\\%\\))\n\n"
                "Methode 2 — p-Wert:\n"
                "Der p-Wert ist die Wahrscheinlichkeit, unter \\(H_0\\) ein mindestens so extremes Ergebnis wie "
                "das beobachtete zu erhalten. Ist \\(p\\text{-Wert} \\leq \\alpha\\), wird \\(H_0\\) abgelehnt. "
                "Der p-Wert gibt an, wie stark die Daten gegen \\(H_0\\) sprechen — er ist jedoch kein Maß für "
                "die praktische Bedeutsamkeit des Ergebnisses."
            ),
        },
        {
            "heading": "Vollständiges Beispiel",
            "body": (
                "Ein Hersteller behauptet, seine Produktionslinie habe eine Ausschussquote von genau "
                "\\(p_0 = 0{,}10\\). Ein Qualitätsprüfer entnimmt eine Zufallsstichprobe von \\(n = 100\\) "
                "Produkten und findet \\(k = 17\\) defekte Stücke. Gibt es auf dem 5-%-Signifikanzniveau "
                "\\((\\alpha = 0{,}05)\\) ausreichend Belege dafür, dass die wahre Ausschussquote über "
                "\\(10\\,\\%\\) liegt?\n\n"
                "Schritt 1 — Voraussetzungen prüfen:\n"
                "\\(np_0 = 100 \\cdot 0{,}10 = 10 \\geq 5\\) ✓\n"
                "\\(n(1-p_0) = 100 \\cdot 0{,}90 = 90 \\geq 5\\) ✓\n\n"
                "Schritt 2 — Hypothesen:\n"
                "\\(H_0\\colon p = 0{,}10\\)\n"
                "\\(H_1\\colon p > 0{,}10\\)  (rechtsseitiger Test)\n\n"
                "Schritt 3 — Prüfgröße:\n"
                "\\(\\hat{p} = 17/100 = 0{,}17\\)\n\n"
                "\\[ z = \\frac{0{,}17 - 0{,}10}{\\sqrt{\\dfrac{0{,}10 \\cdot 0{,}90}{100}}} "
                "= \\frac{0{,}07}{\\sqrt{0{,}0009}} = \\frac{0{,}07}{0{,}03} = 2{,}\\overline{3} \\approx 2{,}33 \\]\n\n"
                "Schritt 4 — Entscheidung:\n"
                "Kritischer Wert bei \\(\\alpha = 0{,}05\\) (rechtsseitig): \\(z_{0{,}95} = 1{,}645\\)\n"
                "Da \\(z = 2{,}33 > 1{,}645\\), wird \\(H_0\\) abgelehnt.\n\n"
                "Alternativ: \\(p\\text{-Wert} = P(Z > 2{,}33) \\approx 0{,}0099 < 0{,}05\\) "
                "\\(\\Rightarrow H_0\\) ablehnen.\n\n"
                "Schlussfolgerung:\n"
                "Auf dem 5-%-Signifikanzniveau gibt es statistisch signifikante Evidenz dafür, dass die "
                "Ausschussquote höher als die behaupteten \\(10\\,\\%\\) ist."
            ),
        },
        {
            "heading": "Interpretation des Ergebnisses",
            "body": (
                "Das Ablehnen von \\(H_0\\) bedeutet nicht, dass \\(H_0\\) falsch ist — es bedeutet, dass die "
                "Daten bei angenommenem \\(H_0\\) sehr unwahrscheinlich wären. Die Entscheidung ist immer mit "
                "einem Restrisiko verbunden:\n\n"
                "Fehler 1. Art (\\(\\alpha\\)-Fehler): \\(H_0\\) wird abgelehnt, obwohl sie wahr ist. Die "
                "Wahrscheinlichkeit dafür ist genau das Signifikanzniveau \\(\\alpha\\). Bei "
                "\\(\\alpha = 0{,}05\\) besteht also eine \\(5\\,\\%\\)-Chance, fälschlicherweise abzulehnen.\n\n"
                "Fehler 2. Art (\\(\\beta\\)-Fehler): \\(H_0\\) wird nicht abgelehnt, obwohl \\(H_1\\) gilt. "
                "Die Wahrscheinlichkeit \\(\\beta\\) hängt vom wahren Wert von \\(p\\), von \\(n\\) und von "
                "\\(\\alpha\\) ab. Kleineres \\(\\alpha\\) erhöht das Risiko des Fehlers 2. Art.\n\n"
                "Praktische vs. statistische Signifikanz: Bei sehr großem \\(n\\) können auch kleine, praktisch "
                "bedeutungslose Abweichungen statistisch signifikant werden. Der p-Wert sagt nichts über die "
                "Effektgröße aus. Ergänzende Konfidenzintervalle helfen, die praktische Relevanz einzuschätzen."
            ),
        },
        {
            "heading": "Stetigkeitskorrektur",
            "body": (
                "Die Binomialverteilung ist diskret (ganze Zahlen), die Normalverteilung stetig. Um die "
                "Näherung zu verbessern, kann eine Stetigkeitskorrektur (auch Yates-Korrektur) angewendet "
                "werden:\n\n"
                "\\[ z_{\\text{korr}} = \\frac{|k - np_0| - 0{,}5}{\\sqrt{np_0(1-p_0)}} \\]\n\n"
                "Im Beispiel oben ergibt das:\n\n"
                "\\[ z_{\\text{korr}} = \\frac{|17 - 10| - 0{,}5}{\\sqrt{100 \\cdot 0{,}10 \\cdot 0{,}90}} "
                "= \\frac{6{,}5}{3} \\approx 2{,}17 \\]\n\n"
                "Die Korrektur verkleinert \\(|z|\\) leicht und macht den Test etwas konservativer — "
                "\\(H_0\\) wird seltener abgelehnt. Bei großem \\(n\\) ist der Effekt gering; bei kleinem "
                "\\(n\\) kann sie die Näherung deutlich verbessern."
            ),
        },
        {
            "heading": "Abgrenzung zum exakten Binomialtest",
            "body": (
                "Beim exakten Binomialtest wird kein Näherungsverfahren verwendet. Der p-Wert wird direkt "
                "aus der Binomialverteilung berechnet:\n\n"
                "\\[ P(X \\geq k \\mid X \\sim B(n,\\,p_0)) "
                "= \\sum_{i=k}^{n} \\binom{n}{i}\\, p_0^{\\,i}\\,(1-p_0)^{n-i} \\]\n\n"
                "Im Beispiel: \\(P(X \\geq 17 \\mid X \\sim B(100;\\, 0{,}10)) \\approx 0{,}0122\\)\n\n"
                "Beide Tests kommen hier zum selben Schluss (\\(H_0\\) ablehnen), liefern aber leicht "
                "unterschiedliche p-Werte (\\(0{,}0099\\) vs. \\(0{,}0122\\)). Der exakte Test ist genauer, "
                "aber aufwändiger von Hand. Für \\(n \\geq 30\\) und erfüllte Bedingung \\(np_0 \\geq 5\\) "
                "ist der approximative Test in der Praxis gut geeignet."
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
                "In all diesen Situationen ist die Grundstruktur identisch: eine Zählgröße \\(k\\) aus "
                "\\(n\\) unabhängigen Versuchen wird mit einem Referenzwert \\(p_0\\) verglichen."
            ),
        },
    ],
}


def update_binomialtest_page(apps, schema_editor):
    Page = apps.get_model("discussions", "Page")
    Page.objects.filter(slug="approximativer-binomialtest").update(
        summary=BINOMIALTEST_V2["summary"],
        facts=BINOMIALTEST_V2["facts"],
        sections=BINOMIALTEST_V2["sections"],
    )


def revert_binomialtest_page(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("discussions", "0011_approximativer_binomialtest_page"),
    ]

    operations = [
        migrations.RunPython(update_binomialtest_page, revert_binomialtest_page),
    ]
