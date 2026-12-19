# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fachbegriffe als Aufzählungen, mit den Werten aus Fachkonzept Kap. 4.5, 5.1 bis 5.3."""

from enum import StrEnum


class Gruppe(StrEnum):
    """Gruppe, auf die eine Zahlung angerechnet wird (Kap. 5.3)."""

    KOSTEN = "kosten"
    ZINSEN = "zinsen"
    HAUPTFORDERUNG = "hauptforderung"
    # Entscheidung vom 19.12.2026 (E-65): Nebenforderung, die nur als Summe vorliegt. Bei
    # ``bgb_367`` vor Kosten, Zinsen und Hauptforderung, bei ``individuell`` dort, wo der Nutzer
    # sie einreiht; bei ``bgb_497`` gibt es sie nicht.
    NEBENFORDERUNG = "nebenforderung"


class Grund(StrEnum):
    """Warum ein Abschnitt beginnt (Kap. 5.2 Schritte 1 und 2, Kap. 12 Spalte ``grund``).

    Die Reihenfolge der Werte ist die, in der mehrere Gründe stehen; ``zinsbeginn`` steht allein.
    """

    ZINSBEGINN = "zinsbeginn"
    HALBJAHR = "halbjahr"
    JAHRESWECHSEL = "jahreswechsel"
    TEILUNGSTAG = "teilungstag"
    ZAHLUNG = "zahlung"
    ERLASS = "erlass"
    REGELWECHSEL = "regelwechsel"


class Bestandteilart(StrEnum):
    """Art eines Bestandteils (Kap. 3, Kontenrahmen Kap. 4.2)."""

    HAUPTFORDERUNG = "hauptforderung"
    ZINSEN = "zinsen"
    KOSTEN_VORGERICHTLICH = "kosten_vorgerichtlich"
    KOSTEN_VERFAHREN = "kosten_verfahren"
    KOSTEN_VOLLSTRECKUNG = "kosten_vollstreckung"
    # Entscheidung vom 19.12.2026 (E-65): Kosten und Zinsen, die nur als Summe vorliegen, bis
    # zur Aufteilung in Bestandteile nach Art und Betrag.
    NEBENFORDERUNG_UNAUFGETEILT = "nebenforderung_unaufgeteilt"

    @property
    def gruppe(self) -> Gruppe:
        """Gruppe des Betrags dieses Bestandteils; seine berechneten Zinsen sind immer Zinsen."""
        if self is Bestandteilart.HAUPTFORDERUNG:
            return Gruppe.HAUPTFORDERUNG
        if self is Bestandteilart.ZINSEN:
            return Gruppe.ZINSEN
        if self is Bestandteilart.NEBENFORDERUNG_UNAUFGETEILT:
            return Gruppe.NEBENFORDERUNG
        return Gruppe.KOSTEN

    @property
    def verzinslich(self) -> bool:
        """Ob Zinsregeln auf den Betrag wirken. Zinsen sind nie verzinslich (§ 289 S. 1 BGB,
        Kap. 5.2). Eine nicht aufgeteilte Nebenforderung trägt bis zur Aufteilung keine Zinsen,
        weil ihre Zusammensetzung unbekannt ist (E-65)."""
        return self not in {Bestandteilart.ZINSEN, Bestandteilart.NEBENFORDERUNG_UNAUFGETEILT}


class Zinsregeltyp(StrEnum):
    """Typ einer Zinsregel (Kap. 5.2, Tabelle)."""

    GESETZLICH_288_1 = "gesetzlich_288_1"
    GESETZLICH_288_2 = "gesetzlich_288_2"
    KOSTENFESTSETZUNG = "kostenfestsetzung"
    BASISZINS_PLUS = "basiszins_plus"
    FEST = "fest"
    KEINE = "keine"

    @property
    def verzinslich(self) -> bool:
        return self is not Zinsregeltyp.KEINE

    @property
    def basiszinsabhaengig(self) -> bool:
        """Satz hängt vom Basiszinssatz ab; dann wird halbjährlich geteilt (Kap. 5.2 Schritt 2)."""
        return self not in {Zinsregeltyp.FEST, Zinsregeltyp.KEINE}


class Anrechnungsregel(StrEnum):
    """Aktenparameter ``anrechnung`` (Kap. 5.3)."""

    BGB_367 = "bgb_367"
    BGB_497 = "bgb_497"
    INDIVIDUELL = "individuell"


class Tageszaehlung(StrEnum):
    """Aktenparameter ``tageszaehlung`` (Kap. 5.1, E-22, E-31, E-34)."""

    ACT_365 = "act_365"
    ACT_ACT = "act_act"
    ACT_360 = "act_360"
    DREISSIG_360 = "30_360"


class Zinsbeginn(StrEnum):
    """Aktenparameter ``zinsbeginn`` (Kap. 5.1, E-24)."""

    GENANNTER_TAG = "genannter_tag"
    FOLGETAG = "folgetag"


class Zahltag(StrEnum):
    """Aktenparameter ``zahltag`` (Kap. 5.1, E-30)."""

    ALTER_BETRAG = "alter_betrag"
    VERMINDERTER_BETRAG = "verminderter_betrag"


class Teilung(StrEnum):
    """Aktenparameter ``teilung`` (Kap. 5.1, E-32)."""

    KALENDER = "kalender"
    SATZWECHSEL = "satzwechsel"


class Glaeubigerart(StrEnum):
    """Art eines Gläubigers (Kap. 4.5, E-57); eine Angabe des Nutzers, keine Rechengröße."""

    ORIGINAERGLAEUBIGER = "originaerglaeubiger"
    INKASSO = "inkasso"
    ERWERBER = "erwerber"
    RECHTSANWALT = "rechtsanwalt"
    SONSTIGE = "sonstige"


class Vertreterart(StrEnum):
    """Art eines Vertreters (Kap. 4.5, E-59); eine Angabe des Nutzers, keine Rechengröße."""

    INKASSO = "inkasso"
    RECHTSANWALT = "rechtsanwalt"
    SONSTIGE = "sonstige"


class Stelle(StrEnum):
    """Wer ein Aktenzeichen einer Akte vergeben hat (Kap. 4.5, E-59)."""

    GLAEUBIGER = "glaeubiger"
    VERTRETER = "vertreter"
    GERICHT = "gericht"
    GERICHTSVOLLZIEHER = "gerichtsvollzieher"
    BEHOERDE = "behoerde"
    SONSTIGE = "sonstige"


class Titelart(StrEnum):
    """Art eines Titels der Akte (Kap. 4.5, E-59); eine Angabe des Nutzers."""

    VOLLSTRECKUNGSBESCHEID = "vollstreckungsbescheid"
    URTEIL = "urteil"
    VERSAEUMNISURTEIL = "versaeumnisurteil"
    KOSTENFESTSETZUNGSBESCHLUSS = "kostenfestsetzungsbeschluss"
    VERGLEICH_GERICHTLICH = "vergleich_gerichtlich"
    VOLLSTRECKBARE_URKUNDE = "vollstreckbare_urkunde"
    VERWALTUNGSAKT = "verwaltungsakt"
    SONSTIGER = "sonstiger"
    UNBEKANNT = "unbekannt"


class Nachweis(StrEnum):
    """Ob ein Titel vorliegt oder der Gläubiger ihn nur behauptet (Kap. 4.5, E-59, P-28)."""

    LIEGT_VOR = "liegt_vor"
    BEHAUPTET = "behauptet"


class Ereignistyp(StrEnum):
    """Ereignistypen in Release 1 (Kap. 4.5)."""

    ZUSTELLUNG_MAHNBESCHEID = "zustellung_mahnbescheid"
    ZUSTELLUNG_VOLLSTRECKUNGSBESCHEID = "zustellung_vollstreckungsbescheid"
    ZUSTELLUNG_URTEIL = "zustellung_urteil"
    RECHTSKRAFT = "rechtskraft"
    ERRICHTUNG_TITEL = "errichtung_titel"
    EINTRAGUNGSANORDNUNG = "eintragungsanordnung"
    ZAHLUNG = "zahlung"
    VOLLSTRECKUNGSANTRAG = "vollstreckungsantrag"
    VOLLSTRECKUNGSHANDLUNG = "vollstreckungshandlung"
    ANERKENNTNIS = "anerkenntnis"
    GLAEUBIGERWECHSEL = "glaeubigerwechsel"
    ANRECHNUNG_ABGELEHNT = "anrechnung_abgelehnt"
    AUSGLEICH = "ausgleich"
    QUITTUNG_ERHALTEN = "quittung_erhalten"
    TITEL_ERHALTEN = "titel_erhalten"
    LOESCHUNG_SCHULDNERVERZEICHNIS = "loeschung_schuldnerverzeichnis"
    ERLEDIGT_GEMELDET_AUSKUNFTEI = "erledigt_gemeldet_auskunftei"
    VERJAEHRUNG_EINGEWANDT = "verjaehrung_eingewandt"
    # Ergänzt am 20.11.2026 für die Verjährung (Kap. 5.5)
    EINSPRUCH = "einspruch"
    MAHNVERFAHREN_OHNE_TITEL_BEENDET = "mahnverfahren_ohne_titel_beendet"
    LETZTE_VERFAHRENSHANDLUNG = "letzte_verfahrenshandlung"
    VERZUG_EINGETRETEN = "verzug_eingetreten"
    # Ergänzt am 20.11.2026 für das Statusmodell (Kap. 6)
    ZUSTELLUNG_KOSTENFESTSETZUNGSBESCHLUSS = "zustellung_kostenfestsetzungsbeschluss"
    AKTE_GESCHLOSSEN = "akte_geschlossen"
    RATENPLAN_VEREINBART = "ratenplan_vereinbart"
    RATENPLAN_BEENDET = "ratenplan_beendet"
    VOLLSTRECKUNGSMASSNAHME_BEGONNEN = "vollstreckungsmassnahme_begonnen"
    VOLLSTRECKUNGSMASSNAHME_AUFGEHOBEN = "vollstreckungsmassnahme_aufgehoben"
    FORDERUNG_BESTRITTEN = "forderung_bestritten"
    BESTREITEN_BEENDET = "bestreiten_beendet"
    # Ergänzt am 21.11.2026 für die Verjährung des Kostenfestsetzungsbeschlusses (Kap. 5.5)
    SOFORTIGE_BESCHWERDE = "sofortige_beschwerde"
    # Ergänzt am 21.11.2026: Erinnerung gegen den Kostenfestsetzungsbeschluss (Kap. 5.4, 5.5)
    ERINNERUNG = "erinnerung"
    # Ergänzt am 08.12.2026: Akte als irrtümlich angelegt schließen (Kap. 6, E-46)
    AKTE_IRRTUEMLICH = "akte_irrtuemlich"
    # Ergänzt mit M9b: der Vertreter der Akte ab diesem Tag, auch „kein Vertreter“ (E-59)
    VERTRETERWECHSEL = "vertreterwechsel"
    # Ergänzt mit M9b: Schriftverkehr; er wirkt auf nichts, was das Programm berechnet (E-57)
    SCHRIFTVERKEHR = "schriftverkehr"
    # Ergänzt mit M9b: Ruhen setzt und beendet das Merkmal ``ruhend``; Fristen und Verjährung
    # laufen weiter (Kap. 6, E-57)
    AKTE_RUHT = "akte_ruht"
    AKTE_WIEDER_AUFGENOMMEN = "akte_wieder_aufgenommen"
    # Ergänzt mit M9b: außergerichtlicher Vergleich; er setzt und beendet die Merkmale
    # ``vergleich_offen`` und ``vergleich_vereinbart`` und wirkt nicht auf die Berechnung
    # (Kap. 6, E-58)
    VERGLEICH_ANGEBOTEN = "vergleich_angeboten"
    VERGLEICH_VEREINBART = "vergleich_vereinbart"
    VERGLEICH_GESCHEITERT = "vergleich_gescheitert"
    # Ergänzt mit M9b: Erlass; er wirkt in der Berechnung wie eine Zahlung, ist aber keine
    # (Kap. 5.2, E-58)
    ERLASS = "erlass"
    # Ergänzt am 19.12.2026 für die Übernahme mit Stand (E-65): ``stand_uebernommen`` legt die
    # Übernahme an, ``als_vollstaendig_markiert`` beendet das Merkmal; ``erledigt_uebernommen``
    # schließt eine erledigte Akte mit ihrem Stand; ``nebenforderung_aufgeteilt`` hält fest,
    # welche nicht aufgeteilte Nebenforderung in Bestandteile aufgeteilt wurde.
    STAND_UEBERNOMMEN = "stand_uebernommen"
    ALS_VOLLSTAENDIG_MARKIERT = "als_vollstaendig_markiert"
    ERLEDIGT_UEBERNOMMEN = "erledigt_uebernommen"
    NEBENFORDERUNG_AUFGETEILT = "nebenforderung_aufgeteilt"

    @property
    def ist_zustellung(self) -> bool:
        return self.value.startswith("zustellung_")


class Bestreitensumfang(StrEnum):
    """Umfang eines Bestreitens (Kap. 4.5, E-57); Angabe, keine Rechengröße."""

    GANZ = "ganz"
    TEILWEISE = "teilweise"


class Erlassumfang(StrEnum):
    """Umfang eines Erlasses (Kap. 4.5, E-58): die ganze Restschuld oder ein Betrag."""

    REST = "rest"
    BETRAG = "betrag"


class Teilerlass(StrEnum):
    """P-27: Wie ist ein Teilerlass zu verteilen, wenn der Gläubiger nichts bestimmt?

    ``nach_anrechnungsregel`` (Voreinstellung bis zur Klärung, Kap. 5.2): ohne Angabe nach der
    Anrechnungsregel der Akte wie eine Zahlung, auf Wunsch nur auf die genannten Bestandteile.
    Eine andere Verteilung kommt erst mit der Entscheidung zu P-27 dazu.
    """

    NACH_ANRECHNUNGSREGEL = "nach_anrechnungsregel"


class Vergleichspartei(StrEnum):
    """Wer einen Vergleich anbietet (Kap. 4.5, E-58)."""

    GLAEUBIGER = "glaeubiger"
    SCHULDNER = "schuldner"


class Schriftrichtung(StrEnum):
    """Richtung eines Schriftverkehrs (Kap. 4.5, E-57); ``intern`` ist eine eigene Notiz."""

    EINGEHEND = "eingehend"
    AUSGEHEND = "ausgehend"
    INTERN = "intern"


class Wiedervorlagekategorie(StrEnum):
    """Kategorie einer Wiedervorlage (Kap. 4.5, E-57). Eine Frist aus einem Verfahren, das der
    Katalog in Kap. 5.4 nicht kennt, trägt der Nutzer als ``rechtsbehelf_ausserhalb_katalog``
    ein."""

    WIEDERVORLAGE = "wiedervorlage"
    FRIST_GEGENSEITE = "frist_gegenseite"
    EIGENE_FRIST = "eigene_frist"
    RECHTSBEHELF_AUSSERHALB_KATALOG = "rechtsbehelf_ausserhalb_katalog"
    KONTROLLE = "kontrolle"
