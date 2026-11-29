"""Copie du téléphone vers le clone : les applis et les fichiers.

Tout passe par une copie sur le PC (dossier « copie »), qui sert aussi de
sauvegarde. Les copies suivantes ne transfèrent que ce qui a changé.
"""

from __future__ import annotations

import posixpath
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from clone import adb, chemins
from clone.rapport import Rapport

# (libellé affiché, dossier dans la mémoire du téléphone)
DOSSIERS = [
    ("Photos et vidéos (appareil photo)", "DCIM"),
    ("Images et captures d'écran", "Pictures"),
    ("Vidéos", "Movies"),
    ("Musique", "Music"),
    ("Téléchargements", "Download"),
    ("Documents", "Documents"),
    ("Enregistrements audio", "Recordings"),
    ("Médias reçus sur WhatsApp", "Android/media/com.whatsapp/WhatsApp/Media"),
]

# Caractères acceptés par Android mais interdits dans un nom de fichier Windows.
CARACTERES_INTERDITS = set('<>:"\\|?*')
LONGUEUR_MAX_COMMANDE = 24000  # Windows limite une ligne de commande à ~32 000 caractères


@dataclass
class Bilan:
    reussis: list[str] = field(default_factory=list)
    a_jour: list[str] = field(default_factory=list)
    echecs: list[tuple[str, str]] = field(default_factory=list)
    ignores: list[str] = field(default_factory=list)

    def resume(self, quoi: str) -> str:
        lignes = [f"{len(self.reussis)} {quoi} copié(s)."]
        if self.a_jour:
            lignes.append(f"{len(self.a_jour)} déjà à jour sur le clone.")
        if self.ignores:
            lignes.append(f"{len(self.ignores)} ignoré(s) (nom de fichier impossible sous Windows).")
        if self.echecs:
            lignes.append(f"{len(self.echecs)} échec(s) :")
            lignes += [f"  • {nom} : {raison}" for nom, raison in self.echecs[:15]]
            if len(self.echecs) > 15:
                lignes.append(f"  … et {len(self.echecs) - 15} autre(s).")
        return "\n".join(lignes)


def _lots(elements: list[str], longueur_max: int = LONGUEUR_MAX_COMMANDE) -> list[list[str]]:
    """Découpe une liste d'arguments pour ne pas dépasser la longueur maximale d'une commande."""
    lots: list[list[str]] = []
    courant: list[str] = []
    longueur = 0
    for e in elements:
        if courant and longueur + len(e) + 3 > longueur_max:
            lots.append(courant)
            courant, longueur = [], 0
        courant.append(e)
        longueur += len(e) + 3
    if courant:
        lots.append(courant)
    return lots


# --------------------------------------------------------------------------
# Applications
# --------------------------------------------------------------------------

def a_copier(appli: adb.Appli, versions_clone: dict[str, int]) -> bool:
    """Vrai si l'appli manque sur le clone ou si le téléphone en a une version plus récente."""
    if appli.paquet not in versions_clone:
        return True
    sur_clone = versions_clone[appli.paquet]
    if not appli.version_code or not sur_clone:
        return False  # versions inconnues : on ne réinstalle pas pour rien
    return appli.version_code > sur_clone


def copier_applis(telephone: str, clone: str, applis: list[adb.Appli], rapport: Rapport,
                  forcer: bool = False) -> Bilan:
    from clone.noms_applis import nom_appli

    bilan = Bilan()
    versions_clone = adb.versions_installees(clone)
    for i, appli in enumerate(applis):
        rapport.verifier()
        nom = appli.nom or nom_appli(appli.paquet)
        rapport.progression(i, len(applis))
        if not forcer and not a_copier(appli, versions_clone):
            bilan.a_jour.append(nom)
            rapport.journal(f"Déjà à jour : {nom}")
            continue
        try:
            rapport.etape(f"Copie de l'appli « {nom} » ({i + 1}/{len(applis)})…")
            fichiers = _recuperer_apks(telephone, appli)
            rapport.etape(f"Installation de « {nom} » sur le clone ({i + 1}/{len(applis)})…")
            adb.installer_apks(clone, fichiers)
            bilan.reussis.append(nom)
            rapport.journal(f"Copiée : {nom}")
        except adb.ErreurAdb as exc:
            raison = _expliquer_erreur_installation(str(exc))
            bilan.echecs.append((nom, raison))
            rapport.journal(f"Échec pour {nom} : {raison}")
    rapport.progression(len(applis), len(applis))
    return bilan


def _recuperer_apks(telephone: str, appli: adb.Appli) -> list[Path]:
    dossier_appli = chemins.dossier_copie_applis() / appli.paquet
    dossier = dossier_appli / appli.cle_version
    attendus = [dossier / posixpath.basename(a) for a in appli.apks]
    if not all(f.exists() and f.stat().st_size > 0 for f in attendus) or appli.version_code == 0:
        if dossier.exists():
            shutil.rmtree(dossier)
        adb.recuperer(telephone, appli.apks, dossier)
    # On ne garde que la dernière version de chaque appli sur le PC.
    if dossier_appli.exists():
        for ancien in dossier_appli.iterdir():
            if ancien != dossier and ancien.is_dir():
                shutil.rmtree(ancien, ignore_errors=True)
    return attendus


def _expliquer_erreur_installation(message: str) -> str:
    explications = {
        "INSTALL_FAILED_NO_MATCHING_ABIS": "appli incompatible avec le processeur du PC",
        "INSTALL_FAILED_OLDER_SDK": "appli trop récente pour la version d'Android du clone",
        "INSTALL_FAILED_VERSION_DOWNGRADE": "le clone a déjà une version plus récente",
        "INSTALL_FAILED_UPDATE_INCOMPATIBLE": "une autre version de l'appli est déjà sur le clone "
                                              "(désinstallez-la du clone puis recommencez)",
        "INSTALL_FAILED_INSUFFICIENT_STORAGE": "plus de place dans le clone",
        "INSTALL_FAILED_MISSING_SPLIT": "il manque une partie de l'appli",
        "INSTALL_FAILED_INVALID_APK": "fichier d'appli invalide",
    }
    for code, texte in explications.items():
        if code in message:
            return texte
    return message.strip()[:200] or "erreur inconnue"


# --------------------------------------------------------------------------
# Fichiers (photos, documents…)
# --------------------------------------------------------------------------

def nom_valide_windows(chemin_relatif: str) -> bool:
    return not any(c in CARACTERES_INTERDITS for c in chemin_relatif)


def fichiers_a_copier(sur_telephone: list[adb.FichierDistant],
                      sur_clone: list[adb.FichierDistant]) -> list[adb.FichierDistant]:
    deja = {(f.chemin, f.taille) for f in sur_clone}
    return [f for f in sur_telephone if (f.chemin, f.taille) not in deja]


def copier_fichiers(telephone: str, clone: str, dossiers: list[str], rapport: Rapport) -> Bilan:
    bilan = Bilan()
    rapport.etape("Recherche des fichiers sur le téléphone…")
    rapport.progression(0, 0)
    sur_telephone: list[adb.FichierDistant] = []
    sur_clone: list[adb.FichierDistant] = []
    for dossier in dossiers:
        rapport.verifier()
        sur_telephone += adb.lister_fichiers(telephone, dossier)
        sur_clone += adb.lister_fichiers(clone, dossier)

    nouveaux = fichiers_a_copier(sur_telephone, sur_clone)
    manquants = [f for f in nouveaux if nom_valide_windows(f.chemin)]
    bilan.ignores = [f.chemin for f in nouveaux if not nom_valide_windows(f.chemin)]
    deja_copies = set(sur_telephone) - set(nouveaux)
    bilan.a_jour = [f.chemin for f in deja_copies]
    if not manquants:
        rapport.journal("Aucun nouveau fichier à copier.")
        return bilan

    total = sum(f.taille for f in manquants)
    rapport.journal(f"{len(manquants)} fichier(s) à copier ({chemins.taille_lisible(total)}).")
    local = chemins.dossier_copie_fichiers()
    par_dossier: dict[str, list[adb.FichierDistant]] = {}
    for f in manquants:
        par_dossier.setdefault(posixpath.dirname(f.chemin), []).append(f)

    # 1) Téléphone -> PC (sauf ce qui est déjà sur le PC)
    rapport.etape(f"Copie de {len(manquants)} fichier(s) du téléphone vers le PC…")
    fait = 0
    for dossier, fichiers in par_dossier.items():
        a_recuperer = []
        for f in fichiers:
            cible = local / f.chemin
            if cible.exists() and cible.stat().st_size == f.taille:
                fait += f.taille
            else:
                a_recuperer.append(f)
        for lot in _lots([f"/sdcard/{f.chemin}" for f in a_recuperer]):
            rapport.verifier()
            try:
                adb.executer(["pull", "-a", *lot, str(local / dossier)], telephone, delai=3600)
            except adb.ErreurAdb as exc:
                bilan.echecs.append((dossier or "/", str(exc)[:200]))
            dans_lot = set(lot)
            fait += sum(f.taille for f in a_recuperer if f"/sdcard/{f.chemin}" in dans_lot)
            rapport.progression(fait, total)
        if a_recuperer:
            (local / dossier).mkdir(parents=True, exist_ok=True)

    # 2) PC -> clone
    rapport.etape(f"Copie de {len(manquants)} fichier(s) du PC vers le clone…")
    adb.creer_dossiers(clone, [f"/sdcard/{d}" for d in par_dossier])
    fait = 0
    for dossier, fichiers in par_dossier.items():
        presents = [local / f.chemin for f in fichiers if (local / f.chemin).exists()]
        for lot in _lots([str(p) for p in presents]):
            rapport.verifier()
            try:
                adb.envoyer(clone, [Path(p) for p in lot], f"/sdcard/{dossier}", delai=3600)
                bilan.reussis += [p for p in lot]
            except adb.ErreurAdb as exc:
                bilan.echecs.append((dossier or "/", str(exc)[:200]))
            fait += sum(Path(p).stat().st_size for p in lot)
            rapport.progression(fait, total)

    rapport.etape("Mise à jour de la galerie du clone…")
    adb.actualiser_galerie(clone)
    return bilan
