"""Démarrage et arrêt du clone (le téléphone virtuel qui tourne sur le PC)."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

from clone import adb, chemins
from clone.rapport import Rapport

_processus: subprocess.Popen | None = None


def fichier_journal() -> Path:
    return chemins.dossier_donnees() / "emulateur.log"


def verifier_acceleration() -> tuple[bool, str]:
    """L'émulateur a besoin de la virtualisation du processeur pour être fluide."""
    try:
        resultat = subprocess.run(
            [str(chemins.chemin_emulateur()), "-accel-check"], capture_output=True, timeout=60,
            env=chemins.environnement_android(), **chemins.options_sans_console(),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    texte = (resultat.stdout + resultat.stderr).decode("utf-8", "replace")
    lignes = [l.strip() for l in texte.splitlines()
              if l.strip() and l.strip() not in ("accel:", "accel") and not l.strip().isdigit()]
    return resultat.returncode == 0, "\n".join(lignes)


def activer_hyperviseur_windows() -> None:
    """Active la « Plateforme de l'hyperviseur Windows » (demande les droits administrateur)."""
    commande = (
        "Start-Process dism.exe -Verb RunAs -Wait -ArgumentList "
        "'/online','/enable-feature','/featurename:HypervisorPlatform','/all','/norestart'"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", commande], check=False,
                   **chemins.options_sans_console())


def serie_clone() -> str | None:
    try:
        for appareil in adb.appareils():
            if appareil.est_clone:
                return appareil.serie
    except adb.ErreurAdb:
        pass
    return None


def est_demarre() -> bool:
    return serie_clone() is not None


def demarrer(rapport: Rapport, demarrage_a_froid: bool = False) -> str:
    """Lance le clone et attend qu'Android ait fini de démarrer. Renvoie son numéro de série."""
    global _processus
    deja = serie_clone()
    if deja:
        return deja
    rapport.etape("Démarrage du clone…")
    commande = [str(chemins.chemin_emulateur()), "-avd", chemins.NOM_AVD, "-gpu", "auto", "-no-metrics", "-no-boot-anim"]
    if demarrage_a_froid:
        commande.append("-no-snapshot-load")
    journal = open(fichier_journal(), "w", encoding="utf-8", errors="replace")
    _processus = subprocess.Popen(
        commande, stdout=journal, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
        env=chemins.environnement_android(), cwd=str(chemins.dossier_sdk() / "emulator"),
        **chemins.options_sans_console(),
    )
    journal.close()
    return attendre_demarrage(rapport)


def attendre_demarrage(rapport: Rapport, delai: float = 900) -> str:
    rapport.etape("Démarrage d'Android sur le PC (la première fois, cela peut prendre quelques minutes)…")
    rapport.progression(0, 0)
    debut = time.monotonic()
    while time.monotonic() - debut < delai:
        rapport.verifier()
        if _processus is not None and _processus.poll() is not None:
            raise RuntimeError(_expliquer_arret())
        serie = serie_clone()
        if serie:
            try:
                if adb.propriete(serie, "sys.boot_completed") == "1":
                    rapport.journal(f"Clone démarré ({serie}).")
                    return serie
            except adb.ErreurAdb:
                pass
        time.sleep(2)
    raise RuntimeError("Le clone met trop de temps à démarrer.\n\n" + _fin_journal())


def _expliquer_arret() -> str:
    journal = _fin_journal(400).lower()
    reperes = ("requires hardware acceleration", "whpx is either not available", "aehd is not installed",
               "hypervisor driver is not installed", "vt-x is disabled", "svm is disabled")
    if any(r in journal for r in reperes):
        return ("Le clone ne peut pas démarrer : la virtualisation du processeur n'est pas active sur ce PC.\n\n"
                "Cliquez sur « Activer la virtualisation » (page Accueil) puis redémarrez le PC. "
                "Si cela ne suffit pas, activez-la dans le BIOS (voir l'aide, section 3).\n\n" + _fin_journal())
    if "not enough space" in journal or "no space left" in journal:
        return "Le clone ne peut pas démarrer : le disque est plein.\n\n" + _fin_journal()
    return "Le clone s'est arrêté au démarrage.\n\n" + _fin_journal()


def _fin_journal(lignes: int = 15) -> str:
    try:
        contenu = fichier_journal().read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return "Derniers messages de l'émulateur :\n" + "\n".join(contenu[-lignes:])


def arreter() -> None:
    serie = serie_clone()
    if serie:
        try:
            adb.executer(["emu", "kill"], serie, delai=30, verifier=False)
        except adb.ErreurAdb:
            pass
    if _processus is not None and _processus.poll() is None:
        try:
            _processus.wait(timeout=20)
        except subprocess.TimeoutExpired:
            _processus.kill()
