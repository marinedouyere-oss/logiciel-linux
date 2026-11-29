"""Emplacements des fichiers du logiciel et petites aides système.

Tout est rangé dans un seul dossier utilisateur (sous Windows :
%LOCALAPPDATA%\\CloneTelephone), pour ne rien éparpiller et pouvoir tout
supprimer d'un coup :

    CloneTelephone/
        sdk/                 outils Android (adb, émulateur, image système)
        avd/                 le téléphone virtuel (le « clone »)
        copie/applis/        applis récupérées sur le téléphone (.apk)
        copie/fichiers/      photos, vidéos, documents… récupérés
        telechargements/     fichiers temporaires pendant l'installation
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

NOM_AVD = "Clone"


def est_windows() -> bool:
    return sys.platform.startswith("win")


def dossier_donnees() -> Path:
    racine = os.environ.get("CLONE_TELEPHONE_DOSSIER")
    if racine:
        dossier = Path(racine)
    elif est_windows():
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        dossier = Path(base) / "CloneTelephone"
    elif sys.platform == "darwin":
        dossier = Path.home() / "Library" / "Application Support" / "CloneTelephone"
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        dossier = Path(base) / "clone-telephone"
    dossier.mkdir(parents=True, exist_ok=True)
    return dossier


def dossier_sdk() -> Path:
    return dossier_donnees() / "sdk"


def dossier_avd() -> Path:
    return dossier_donnees() / "avd"


def dossier_copie_applis() -> Path:
    return dossier_donnees() / "copie" / "applis"


def dossier_copie_fichiers() -> Path:
    return dossier_donnees() / "copie" / "fichiers"


def dossier_telechargements() -> Path:
    return dossier_donnees() / "telechargements"


def _exe(nom: str) -> str:
    return nom + ".exe" if est_windows() else nom


def chemin_adb() -> Path:
    return dossier_sdk() / "platform-tools" / _exe("adb")


def chemin_emulateur() -> Path:
    return dossier_sdk() / "emulator" / _exe("emulator")


def environnement_android() -> dict[str, str]:
    """Variables d'environnement pour que l'émulateur trouve NOTRE SDK et NOTRE AVD."""
    env = dict(os.environ)
    env["ANDROID_SDK_ROOT"] = str(dossier_sdk())
    env["ANDROID_HOME"] = str(dossier_sdk())
    env["ANDROID_AVD_HOME"] = str(dossier_avd())
    return env


def options_sans_console() -> dict:
    """Évite qu'une fenêtre noire de console s'ouvre à chaque commande sous Windows."""
    if est_windows():
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def ouvrir_dans_explorateur(chemin: Path | str) -> None:
    chemin = str(chemin)
    if est_windows():
        os.startfile(chemin)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", chemin])
    else:
        subprocess.Popen(["xdg-open", chemin])


def taille_lisible(octets: float) -> str:
    for unite in ("o", "Ko", "Mo", "Go"):
        if octets < 1024 or unite == "Go":
            if unite == "o":
                return f"{int(octets)} {unite}"
            return f"{octets:.1f} {unite}".replace(".", ",")
        octets /= 1024
    return f"{octets:.1f} To"
