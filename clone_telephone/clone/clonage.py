"""Copie du téléphone vers le clone : les applis et les fichiers.

Tout passe par une copie sur le PC (dossier « copie »), qui sert aussi de
sauvegarde. Les copies suivantes ne transfèrent que ce qui a changé.
"""

from __future__ import annotations

import posixpath
import shutil
from concurrent.futures import ThreadPoolExecutor, as_completed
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
LONGUEUR_MAX_COMMANDE = 24000
INSTALLATIONS_SIMULTANEES = 3

# Applis installées d'office par les fabricants ou par Google : décochées par défaut.
PREFIXES_FABRICANT = (
    "com.miui.", "com.xiaomi.", "com.mi.", "com.mfashiongallery.", "com.android.", "com.google.android.",
    "com.google.ar.", "com.qualcomm.", "com.qti.", "com.samsung.", "com.sec.", "com.oneplus.", "com.oppo.",
    "com.coloros.", "com.heytap.", "com.huawei.", "com.hihonor.", "com.motorola.", "com.facebook.appmanager",
    "com.facebook.services", "com.facebook.system", "com.netflix.partner", "com.amazon.appmanager",
)


def est_appli_fabricant(paquet: str) -> bool:
    return paquet.startswith(PREFIXES_FABRICANT)  # Windows limite une ligne de commande à ~32 000 caractères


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


def preparer_clone_pour_installations(clone: str) -> None:
    """Désactive la vérification « Play Protect » des installations faites depuis le PC.

    Elle analyse chaque appli installée, ce qui ralentit beaucoup la copie et peut
    faire apparaître des fenêtres de confirmation dans le clone.
    """
    for reglage in ("verifier_verify_adb_installs", "package_verifier_enable"):
        try:
            adb.shell(clone, f"settings put global {reglage} 0", delai=30)
        except adb.ErreurAdb:
            pass


def copier_applis(telephone: str, clone: str, applis: list[adb.Appli], rapport: Rapport,
                  forcer: bool = False) -> Bilan:
    """Copie les applis : pendant qu'une appli s'installe sur le clone, les suivantes
    sont déjà en train d'être récupérées sur le téléphone."""
    from clone.noms_applis import nom_appli

    bilan = Bilan()
    versions_clone = adb.versions_installees(clone)
    a_traiter = []
    for appli in applis:
        nom = appli.nom or nom_appli(appli.paquet)
        if not forcer and not a_copier(appli, versions_clone):
            bilan.a_jour.append(nom)
        else:
            a_traiter.append((appli, nom))
    if bilan.a_jour:
        rapport.journal(f"Déjà à jour sur le clone : {len(bilan.a_jour)} appli(s).")
    if not a_traiter:
        return bilan

    preparer_clone_pour_installations(clone)
    total = len(a_traiter)
    rapport.etape(f"Copie de {total} appli(s) vers le clone, {INSTALLATIONS_SIMULTANEES} à la fois…")
    rapport.progression(0, total)

    def traiter(appli: adb.Appli, nom: str) -> tuple[str, str | None]:
        rapport.verifier()
        try:
            adb.installer_apks(clone, _recuperer_apks(telephone, appli))
            return nom, None
        except adb.ErreurAdb as exc:
            return nom, _expliquer_erreur_installation(str(exc))

    groupe = ThreadPoolExecutor(max_workers=INSTALLATIONS_SIMULTANEES)
    try:
        futurs = [groupe.submit(traiter, appli, nom) for appli, nom in a_traiter]
        for i, futur in enumerate(as_completed(futurs)):
            rapport.verifier()
            nom, raison = futur.result()
            if raison is None:
                bilan.reussis.append(nom)
                rapport.journal(f"Copiée : {nom}")
            else:
                bilan.echecs.append((nom, raison))
                rapport.journal(f"Échec pour {nom} : {raison}")
            rapport.etape(f"Copie des applis : {i + 1}/{total} terminée(s) (dernière : « {nom} »)…")
            rapport.progression(i + 1, total)
    finally:
        groupe.shutdown(wait=False, cancel_futures=True)
    rapport.progression(total, total)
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

    # Découpage en lots (un dossier, une ligne de commande raisonnable).
    lots: list[tuple[str, list[adb.FichierDistant]]] = []
    for dossier, fichiers in par_dossier.items():
        par_chemin = {f"/sdcard/{f.chemin}": f for f in fichiers}
        for lot in _lots(list(par_chemin)):
            lots.append((dossier, [par_chemin[c] for c in lot]))

    def recuperer_lot(dossier: str, fichiers: list[adb.FichierDistant]) -> str | None:
        """Téléphone -> PC (on saute ce qui est déjà sur le PC). Renvoie une erreur éventuelle."""
        manque = [f for f in fichiers
                  if not ((local / f.chemin).exists() and (local / f.chemin).stat().st_size == f.taille)]
        if not manque:
            return None
        (local / dossier).mkdir(parents=True, exist_ok=True)
        try:
            adb.executer(["pull", "-a", *[f"/sdcard/{f.chemin}" for f in manque], str(local / dossier)],
                         telephone, delai=3600)
        except adb.ErreurAdb as exc:
            return str(exc)[:200]
        return None

    rapport.etape(f"Copie de {len(manquants)} fichier(s) ({chemins.taille_lisible(total)}) vers le clone…")
    rapport.progression(0, total)
    adb.creer_dossiers(clone, [f"/sdcard/{d}" for d in par_dossier])
    fait = 0
    # Pendant qu'un lot part vers le clone, les suivants arrivent déjà du téléphone.
    recuperations = ThreadPoolExecutor(max_workers=2)
    try:
        en_cours = [recuperations.submit(recuperer_lot, d, f) for d, f in lots]
        for (dossier, fichiers), futur in zip(lots, en_cours):
            rapport.verifier()
            erreur = futur.result()
            if erreur:
                bilan.echecs.append((dossier or "/", erreur))
            presents = [local / f.chemin for f in fichiers if (local / f.chemin).exists()]
            if presents:
                try:
                    adb.envoyer(clone, presents, f"/sdcard/{dossier}", delai=3600)
                    bilan.reussis += [str(p) for p in presents]
                except adb.ErreurAdb as exc:
                    bilan.echecs.append((dossier or "/", str(exc)[:200]))
            fait += sum(f.taille for f in fichiers)
            rapport.progression(fait, total)
    finally:
        recuperations.shutdown(wait=False, cancel_futures=True)

    rapport.etape("Mise à jour de la galerie du clone…")
    adb.actualiser_galerie(clone)
    return bilan
