"""Dialogue avec les appareils Android (le vrai téléphone et le clone) via « adb »."""

from __future__ import annotations

import re
import shlex
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from clone import chemins


class ErreurAdb(RuntimeError):
    pass


@dataclass
class Appareil:
    serie: str
    etat: str                       # "device", "unauthorized", "offline"…
    infos: dict[str, str] = field(default_factory=dict)

    @property
    def est_clone(self) -> bool:
        return self.serie.startswith("emulator-")

    @property
    def pret(self) -> bool:
        return self.etat == "device"

    @property
    def nom(self) -> str:
        modele = self.infos.get("model", "").replace("_", " ")
        return modele or self.serie


def _adb() -> str:
    adb = chemins.chemin_adb()
    if not adb.exists():
        raise ErreurAdb("Les outils Android ne sont pas encore installés.")
    return str(adb)


def executer(args: list[str], serie: str | None = None, delai: float | None = 60,
             verifier: bool = True) -> str:
    commande = [_adb()] + (["-s", serie] if serie else []) + args
    try:
        resultat = subprocess.run(
            commande, capture_output=True, timeout=delai, env=chemins.environnement_android(),
            **chemins.options_sans_console(),
        )
    except subprocess.TimeoutExpired as exc:
        raise ErreurAdb(f"Pas de réponse de l'appareil ({' '.join(args[:2])}).") from exc
    sortie = resultat.stdout.decode("utf-8", "replace")
    if verifier and resultat.returncode != 0:
        erreur = (resultat.stderr.decode("utf-8", "replace") or sortie).strip()
        raise ErreurAdb(erreur or f"adb a échoué ({' '.join(args[:2])})")
    return sortie


def shell(serie: str, commande: str, delai: float | None = 60) -> str:
    return executer(["shell", commande], serie, delai).replace("\r\n", "\n")


# --------------------------------------------------------------------------
# Appareils
# --------------------------------------------------------------------------

def analyser_appareils(sortie: str) -> list[Appareil]:
    appareils = []
    for ligne in sortie.splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith(("List of devices", "*")):
            continue
        morceaux = ligne.split()
        if len(morceaux) < 2:
            continue
        infos = dict(m.split(":", 1) for m in morceaux[2:] if ":" in m)
        appareils.append(Appareil(morceaux[0], morceaux[1], infos))
    return appareils


def appareils() -> list[Appareil]:
    return analyser_appareils(executer(["devices", "-l"], delai=15))


def demarrer_serveur() -> None:
    executer(["start-server"], delai=30, verifier=False)


def propriete(serie: str, nom: str) -> str:
    return shell(serie, f"getprop {nom}", delai=15).strip()


def version_android(serie: str) -> str:
    return propriete(serie, "ro.build.version.release")


def niveau_api(serie: str) -> int:
    try:
        return int(propriete(serie, "ro.build.version.sdk"))
    except (ValueError, ErreurAdb):
        return 0


# --------------------------------------------------------------------------
# Applications
# --------------------------------------------------------------------------

@dataclass
class Appli:
    paquet: str
    apks: list[str] = field(default_factory=list)   # chemins sur l'appareil
    version_code: int = 0
    taille: int = 0

    @property
    def cle_version(self) -> str:
        return str(self.version_code or "inconnue")


def analyser_chemins_apk(sortie: str) -> dict[str, list[str]]:
    """Analyse la sortie de notre petit script « #paquet » + « package:/chemin.apk »."""
    applis: dict[str, list[str]] = {}
    courant = None
    for ligne in sortie.splitlines():
        ligne = ligne.strip()
        if ligne.startswith("#"):
            courant = ligne[1:]
            applis[courant] = []
        elif ligne.startswith("package:") and courant:
            applis[courant].append(ligne[len("package:"):])
    return {p: c for p, c in applis.items() if c}


def analyser_versions(sortie: str) -> dict[str, int]:
    """Sortie de « pm list packages --show-versioncode » : package:nom versionCode:123"""
    versions = {}
    for ligne in sortie.splitlines():
        m = re.match(r"package:(\S+)\s+versionCode:(\d+)", ligne.strip())
        if m:
            versions[m.group(1)] = int(m.group(2))
    return versions


def analyser_paquets(sortie: str) -> list[str]:
    return sorted(
        l.strip()[len("package:"):].split()[0]
        for l in sortie.splitlines() if l.strip().startswith("package:")
    )


def versions_installees(serie: str, tierces: bool = True) -> dict[str, int]:
    """Applis installées et leur numéro de version (0 si l'appareil ne le donne pas)."""
    option = "-3 " if tierces else ""
    sortie = shell(serie, f"pm list packages {option}--show-versioncode")
    versions = analyser_versions(sortie)
    if not versions:  # Android trop ancien pour --show-versioncode
        versions = {p: 0 for p in analyser_paquets(shell(serie, f"pm list packages {option}".strip()))}
    return versions


def applis_installees(serie: str) -> list[Appli]:
    """Les applis que l'utilisateur a installées lui-même (pas celles du système)."""
    versions = versions_installees(serie)
    script = 'for p in $(pm list packages -3 | cut -d: -f2); do echo "#$p"; pm path "$p"; done'
    chemins_apk = analyser_chemins_apk(shell(serie, script, delai=180))
    applis = [Appli(p, apks, versions.get(p, 0)) for p, apks in chemins_apk.items()]
    _completer_tailles(serie, applis)
    return sorted(applis, key=lambda a: a.paquet)


def _completer_tailles(serie: str, applis: list[Appli]) -> None:
    tous = [chemin for a in applis for chemin in a.apks]
    tailles: dict[str, int] = {}
    for i in range(0, len(tous), 150):
        lot = " ".join(shlex.quote(c) for c in tous[i:i + 150])
        try:
            sortie = shell(serie, f"stat -c '%s %n' {lot} 2>/dev/null", delai=60)
        except ErreurAdb:
            continue
        for ligne in sortie.splitlines():
            taille, _, nom = ligne.strip().partition(" ")
            if taille.isdigit():
                tailles[nom] = int(taille)
    for a in applis:
        a.taille = sum(tailles.get(c, 0) for c in a.apks)


def recuperer(serie: str, distant: list[str], dossier_local: Path, delai: float | None = 1800) -> None:
    dossier_local.mkdir(parents=True, exist_ok=True)
    executer(["pull", *distant, str(dossier_local)], serie, delai)


def envoyer(serie: str, locaux: list[Path], dossier_distant: str, delai: float | None = 1800) -> None:
    executer(["push", *[str(p) for p in locaux], dossier_distant.rstrip("/") + "/"], serie, delai)


def installer_apks(serie: str, apks: list[Path]) -> None:
    if len(apks) == 1:
        args = ["install", "-r", str(apks[0])]
    else:
        args = ["install-multiple", "-r", *[str(a) for a in apks]]
    sortie = executer(args, serie, delai=900, verifier=False)
    if "Success" not in sortie:
        message = sortie.strip().splitlines()[-1] if sortie.strip() else "erreur inconnue"
        raise ErreurAdb(message)


# --------------------------------------------------------------------------
# Fichiers
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class FichierDistant:
    chemin: str      # chemin relatif à /sdcard
    taille: int
    date: int        # date de modification (secondes)


def analyser_liste_fichiers(sortie: str, racine: str = "/sdcard") -> list[FichierDistant]:
    """Sortie de « find … -exec stat -c '%s|%Y|%n' » ; on garde les chemins relatifs."""
    racine = racine.rstrip("/") + "/"
    fichiers = []
    for ligne in sortie.splitlines():
        morceaux = ligne.rstrip("\r").split("|", 2)
        if len(morceaux) != 3 or not morceaux[0].isdigit():
            continue
        taille, date, chemin = morceaux
        if not chemin.startswith(racine):
            continue
        fichiers.append(FichierDistant(chemin[len(racine):], int(taille), int(date) if date.isdigit() else 0))
    return fichiers


def lister_fichiers(serie: str, dossier: str, racine: str = "/sdcard") -> list[FichierDistant]:
    chemin = f"{racine.rstrip('/')}/{dossier}"
    commande = (
        f"[ -d {shlex.quote(chemin)} ] && find {shlex.quote(chemin)} -type f "
        "! -name '.*' -exec stat -c '%s|%Y|%n' {} + 2>/dev/null"
    )
    try:
        return analyser_liste_fichiers(shell(serie, commande, delai=600), racine)
    except ErreurAdb:
        return []


def creer_dossiers(serie: str, dossiers: list[str]) -> None:
    for i in range(0, len(dossiers), 100):
        lot = " ".join(shlex.quote(d) for d in dossiers[i:i + 100])
        shell(serie, f"mkdir -p {lot}", delai=60)


def actualiser_galerie(serie: str) -> None:
    """Prévient la galerie du clone que de nouveaux fichiers sont arrivés."""
    try:
        shell(serie, "content call --uri content://media --method scan_volume "
                     "--arg external_primary >/dev/null 2>&1", delai=300)
    except ErreurAdb:
        pass
