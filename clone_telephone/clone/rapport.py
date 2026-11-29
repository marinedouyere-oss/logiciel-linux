"""Suivi d'une tâche longue (progression, messages, annulation), sans dépendre de Qt."""

from __future__ import annotations


class Annulation(Exception):
    """Levée quand l'utilisateur a demandé l'arrêt de la tâche."""


class Rapport:
    """Version « silencieuse » ; l'interface en fournit une qui met à jour l'écran."""

    def __init__(self) -> None:
        self.annule = False

    def etape(self, texte: str) -> None:
        """Titre de l'étape en cours (affiché en gros)."""

    def progression(self, fait: float, total: float) -> None:
        """Avancement de l'étape en cours (total <= 0 : durée inconnue)."""

    def journal(self, texte: str) -> None:
        """Ligne de détail pour le journal."""

    def verifier(self) -> None:
        if self.annule:
            raise Annulation()


class RapportConsole(Rapport):
    """Pratique pour les essais en ligne de commande."""

    def etape(self, texte: str) -> None:
        print(f"== {texte}")

    def journal(self, texte: str) -> None:
        print(f"   {texte}")
