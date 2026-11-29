"""Exécution des tâches longues en arrière-plan, pour que la fenêtre reste réactive."""

from __future__ import annotations

import traceback
from typing import Any, Callable

from PySide6.QtCore import QObject, QThread, Signal

from clone.rapport import Annulation, Rapport


class _Signaux(QObject):
    etape = Signal(str)
    progression = Signal(float, float)
    journal = Signal(str)
    fini = Signal(object)
    erreur = Signal(str)
    annulee = Signal()


class RapportQt(Rapport):
    def __init__(self, signaux: _Signaux) -> None:
        super().__init__()
        self._s = signaux

    def etape(self, texte: str) -> None:
        self._s.etape.emit(texte)

    def progression(self, fait: float, total: float) -> None:
        self._s.progression.emit(float(fait), float(total))

    def journal(self, texte: str) -> None:
        self._s.journal.emit(texte)


class Tache(QThread):
    """Lance fonction(rapport) dans un fil séparé et relaie ses signaux."""

    def __init__(self, fonction: Callable[[Rapport], Any], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.signaux = _Signaux()
        self.rapport = RapportQt(self.signaux)
        self._fonction = fonction

    def annuler(self) -> None:
        self.rapport.annule = True

    def run(self) -> None:  # noqa: D401 (méthode Qt)
        try:
            resultat = self._fonction(self.rapport)
        except Annulation:
            self.signaux.annulee.emit()
        except Exception as exc:  # on affiche toute erreur à l'utilisateur
            traceback.print_exc()
            self.signaux.erreur.emit(str(exc) or exc.__class__.__name__)
        else:
            self.signaux.fini.emit(resultat)
