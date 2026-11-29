"""Lancement de l'application."""

from __future__ import annotations

import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from clone import NOM_APPLI
from clone.fenetre import FenetrePrincipale
from clone.icone import icone


def palette_claire() -> QPalette:
    """Thème clair fixe : sinon le mode sombre de Windows rendrait certains textes illisibles."""
    p = QPalette()
    couleurs = {
        QPalette.Window: "#f4f6fa", QPalette.WindowText: "#1b2430", QPalette.Base: "#ffffff",
        QPalette.AlternateBase: "#f0f3f8", QPalette.Text: "#1b2430", QPalette.Button: "#ffffff",
        QPalette.ButtonText: "#1b2430", QPalette.ToolTipBase: "#ffffe8", QPalette.ToolTipText: "#1b2430",
        QPalette.Highlight: "#1f5fbf", QPalette.HighlightedText: "#ffffff", QPalette.Link: "#1f5fbf",
        QPalette.PlaceholderText: "#6b7686",
    }
    for role, couleur in couleurs.items():
        p.setColor(role, QColor(couleur))
    p.setColor(QPalette.Disabled, QPalette.Text, QColor("#8a94a3"))
    p.setColor(QPalette.Disabled, QPalette.ButtonText, QColor("#8a94a3"))
    p.setColor(QPalette.Disabled, QPalette.WindowText, QColor("#8a94a3"))
    return p


def main() -> int:
    if sys.platform.startswith("win"):
        # Pour que Windows affiche notre icône dans la barre des tâches (et pas celle de Python).
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("CloneTelephone.App")  # type: ignore[attr-defined]
        except (AttributeError, OSError):
            pass
    app = QApplication(sys.argv)
    app.setApplicationName(NOM_APPLI)
    app.setOrganizationName("CloneTelephone")
    app.setWindowIcon(icone())
    app.setStyle("Fusion")
    app.setPalette(palette_claire())
    fenetre = FenetrePrincipale()
    fenetre.show()
    if "--test-demarrage" in sys.argv:  # vérification automatique du .exe fabriqué
        QTimer.singleShot(2000, app.quit)
    return app.exec()
