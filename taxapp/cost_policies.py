"""Versioned example expense policy and lexical retrieval for the demo."""

import re
import unicodedata

POLICY_VERSION = "2026-12-05"
GENERAL = {
    "id": "KAT-00",
    "title": "Zuordnung nach dem Gegenstand der Rechnung",
    "text": "Maßgeblich ist die berechnete Leistung oder Ware. Maßgebliche Dienstleistungspositionen als externe "
            "Dienstleistungen erfassen, auch wenn sie Software betreffen. Nur bei fehlender passender Kategorie "
            "Sonstiges wählen. Unklare oder gemischte Rechnungen zur manuellen Prüfung kennzeichnen.",
}
POLICIES = (
    ("KAT-01", "Laufende Software-Nutzung",
     "Software-Abonnements umfassen wiederkehrende Nutzungsrechte, SaaS und zeitlich befristete Softwarelizenzen.",
     ("software", "saas", "lizenz", "jahreslizenz", "abonnement", "buchhaltungssoftware", "passwortverwaltung", "signaturplattform")),
    ("KAT-02", "Verbrauchsmaterial im Büro",
     "Büromaterial umfasst Papier, Ordner, Stifte, Umschläge, Etiketten, Register und andere typische Büroverbrauchsmittel.",
     ("kopierpapier", "druckerpapier", "ordner", "kugelschreiber", "textmarker", "umschlag", "umschlaeg", "etikett", "haftnotiz", "heftklammer", "register")),
    ("KAT-03", "Beratung und technische Leistungen",
     "Externe Dienstleistungen umfassen Beratung, Implementierung, Installation und Schulung durch Dritte. "
     "Eine Beratungsleistung zur Einführung von Software ist kein Software-Abonnement.",
     ("beratung", "installation", "implementierung", "techniker", "schulung", "betreuung", "einfuhrung")),
    ("KAT-04", "Weitere Fremdleistungen",
     "Externe Dienstleistungen umfassen auch ausgelagerte Leistungen wie Gebäudereinigung und Übersetzung.",
     ("reinigung", "gebaeudereinigung", "gebaudereinigung", "ubersetzung", "dienstleister")),
    ("KAT-05", "Reisekosten und übrige Sachkosten",
     "Sonstiges umfasst in diesem vereinfachten Katalog Dienstreisen, Übernachtungen, Versicherungen, "
     "Energie und Getränke für die Teeküche.",
     ("dienstreise", "bahnticket", "hotel", "ubernachtung", "versicherung", "haftpflichtversicherung", "strom", "mineralwasser", "kaffee", "teekuche")),
)


def tokens(text):
    normalized = unicodedata.normalize("NFKD", text.casefold())
    return set(re.findall(r"[a-z0-9]+", "".join(char for char in normalized if not unicodedata.combining(char))))


def retrieve_policies(items):
    words = tokens(" ".join(items))
    matches = []
    for code, title, policy, keywords in POLICIES:
        score = sum(any(word.startswith(keyword) for word in words) for keyword in keywords)
        if score:
            matches.append((-score, code, title, policy))
    results = [{"id": code, "title": title, "text": policy} for _, code, title, policy in sorted(matches)[:2]]
    return [{**policy, "version": POLICY_VERSION} for policy in [*results, GENERAL]]
