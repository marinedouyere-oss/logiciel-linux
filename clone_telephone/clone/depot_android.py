"""Installation automatique de l'« Android du PC » (l'émulateur officiel de Google).

On lit directement les catalogues publics de Google (les mêmes que ceux
d'Android Studio), on télécharge les trois briques nécessaires et on crée le
téléphone virtuel. Pas besoin d'Android Studio ni de Java :

1. platform-tools : contient « adb », qui sert à parler aux téléphones ;
2. emulator       : le programme qui fait tourner Android sur le PC ;
3. une image système Android avec le Play Store (Google Play).
"""

from __future__ import annotations

import ctypes
import hashlib
import os
import shutil
import stat
import sys
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path

from clone import chemins
from clone.rapport import Rapport

URL_DEPOT = "https://dl.google.com/android/repository/"
URL_CATALOGUE = URL_DEPOT + "repository2-3.xml"
URL_IMAGES = URL_DEPOT + "sys-img/google_apis_playstore/"
URL_CATALOGUE_IMAGES = URL_IMAGES + "sys-img2-3.xml"

# Android 14 : récent, bien supporté par les applis, et ses images x86_64
# savent faire tourner les applis prévues pour les processeurs de téléphone (ARM).
API_PREFEREE = 34
ESPACE_NECESSAIRE = 12 * 1024**3  # téléchargements + décompression + données du clone

CANAL_STABLE = "channel-0"


@dataclass
class Paquet:
    chemin: str           # ex. "emulator" ou "system-images;android-34;google_apis_playstore;x86_64"
    revision: tuple[int, int, int]
    url: str              # adresse complète du .zip
    taille: int
    sha1: str
    licence: str = ""

    @property
    def revision_texte(self) -> str:
        return ".".join(str(n) for n in self.revision)


# --------------------------------------------------------------------------
# Lecture des catalogues
# --------------------------------------------------------------------------

def _sans_espace_de_noms(racine: ET.Element) -> ET.Element:
    for element in racine.iter():
        if isinstance(element.tag, str) and "}" in element.tag:
            element.tag = element.tag.split("}", 1)[1]
    return racine


def _revision(paquet: ET.Element) -> tuple[int, int, int]:
    rev = paquet.find("revision")
    if rev is None:
        return (0, 0, 0)
    return tuple(int(rev.findtext(cle) or 0) for cle in ("major", "minor", "micro"))  # type: ignore[return-value]


def systeme_hote() -> str:
    if chemins.est_windows():
        return "windows"
    if sys.platform == "darwin":
        return "macosx"
    return "linux"


def _archive_pour_hote(paquet: ET.Element, hote: str) -> ET.Element | None:
    candidates = []
    for archive in paquet.iterfind("archives/archive"):
        os_archive = archive.findtext("host-os")
        if os_archive not in (None, hote):
            continue
        arch = archive.findtext("host-arch")
        if arch not in (None, "x64", "x86_64"):
            continue
        candidates.append(archive)
    # Une archive spécifique au système passe avant une archive « générique ».
    candidates.sort(key=lambda a: a.findtext("host-os") is None)
    return candidates[0] if candidates else None


def _licences(racine: ET.Element) -> dict[str, str]:
    return {lic.get("id", ""): (lic.text or "").strip() for lic in racine.iterfind("license")}


def lire_catalogue(xml: bytes, base_url: str, hote: str | None = None) -> list[Paquet]:
    """Tous les paquets stables du catalogue disponibles pour ce système."""
    hote = hote or systeme_hote()
    racine = _sans_espace_de_noms(ET.fromstring(xml))
    licences = _licences(racine)
    paquets = []
    for element in racine.iterfind("remotePackage"):
        canal = element.find("channelRef")
        if canal is not None and canal.get("ref") != CANAL_STABLE:
            continue
        archive = _archive_pour_hote(element, hote)
        if archive is None:
            continue
        complet = archive.find("complete")
        if complet is None:
            continue
        url = complet.findtext("url") or ""
        if not url.startswith("http"):
            url = base_url + url
        checksum = complet.find("checksum")
        licence_ref = element.find("uses-license")
        paquets.append(Paquet(
            chemin=element.get("path", ""),
            revision=_revision(element),
            url=url,
            taille=int(complet.findtext("size") or 0),
            sha1=(checksum.text or "").strip() if checksum is not None else "",
            licence=licences.get(licence_ref.get("ref", ""), "") if licence_ref is not None else "",
        ))
    return paquets


def plus_recent(paquets: list[Paquet], chemin: str) -> Paquet | None:
    choix = [p for p in paquets if p.chemin == chemin]
    return max(choix, key=lambda p: p.revision) if choix else None


def choisir_image(paquets: list[Paquet], api: int = API_PREFEREE) -> Paquet | None:
    """Image Google Play x86_64 : l'API voulue si elle existe, sinon la plus récente."""
    images = {}
    for p in paquets:
        morceaux = p.chemin.split(";")
        if len(morceaux) != 4 or morceaux[0] != "system-images":
            continue
        if morceaux[2] != "google_apis_playstore" or morceaux[3] != "x86_64":
            continue
        niveau = morceaux[1].removeprefix("android-")
        if not niveau.isdigit():  # écarte « android-34-ext8 », les préversions, etc.
            continue
        n = int(niveau)
        if n not in images or p.revision > images[n].revision:
            images[n] = p
    if not images:
        return None
    return images.get(api) or images[max(images)]


# --------------------------------------------------------------------------
# Téléchargement et décompression
# --------------------------------------------------------------------------

def telecharger_texte(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as reponse:
        return reponse.read()


def telecharger(paquet: Paquet, destination: Path, rapport: Rapport) -> Path:
    """Télécharge avec reprise possible et vérification de l'empreinte SHA-1."""
    destination.mkdir(parents=True, exist_ok=True)
    fichier = destination / paquet.url.rsplit("/", 1)[-1]
    if fichier.exists() and _sha1(fichier) == paquet.sha1:
        rapport.journal(f"Déjà téléchargé : {fichier.name}")
        return fichier

    partiel = fichier.with_suffix(fichier.suffix + ".part")
    empreinte = hashlib.sha1()
    deja = 0
    if partiel.exists():
        deja = partiel.stat().st_size
        with open(partiel, "rb") as f:
            for bloc in iter(lambda: f.read(1024 * 1024), b""):
                empreinte.update(bloc)

    requete = urllib.request.Request(paquet.url)
    if deja:
        requete.add_header("Range", f"bytes={deja}-")
    with urllib.request.urlopen(requete, timeout=60) as reponse:
        if deja and reponse.status != 206:  # le serveur refuse la reprise : on recommence
            deja = 0
            empreinte = hashlib.sha1()
        mode = "ab" if deja else "wb"
        with open(partiel, mode) as sortie:
            fait = deja
            while True:
                rapport.verifier()
                bloc = reponse.read(1024 * 1024)
                if not bloc:
                    break
                sortie.write(bloc)
                empreinte.update(bloc)
                fait += len(bloc)
                rapport.progression(fait, paquet.taille)

    if paquet.sha1 and empreinte.hexdigest() != paquet.sha1:
        partiel.unlink(missing_ok=True)
        raise RuntimeError(
            f"Le fichier {fichier.name} est arrivé abîmé (empreinte incorrecte). "
            "Relancez l'installation : il sera téléchargé à nouveau."
        )
    partiel.replace(fichier)
    return fichier


def _sha1(fichier: Path) -> str:
    empreinte = hashlib.sha1()
    with open(fichier, "rb") as f:
        for bloc in iter(lambda: f.read(1024 * 1024), b""):
            empreinte.update(bloc)
    return empreinte.hexdigest()


def decompresser(archive: Path, dossier_parent: Path, nom_attendu: str, rapport: Rapport) -> Path:
    """Décompresse l'archive (qui contient un dossier « nom_attendu ») dans dossier_parent.

    On décompresse à côté puis on remplace l'ancien dossier d'un coup, pour ne
    jamais laisser une installation à moitié faite.
    """
    dossier_parent.mkdir(parents=True, exist_ok=True)
    temporaire = Path(tempfile.mkdtemp(prefix="decompression-", dir=dossier_parent))
    try:
        with zipfile.ZipFile(archive) as zf:
            membres = zf.infolist()
            for i, membre in enumerate(membres):
                rapport.verifier()
                cible = temporaire / membre.filename
                if not cible.resolve().is_relative_to(temporaire.resolve()):
                    raise RuntimeError(f"Archive suspecte : {membre.filename}")
                zf.extract(membre, temporaire)
                droits = (membre.external_attr >> 16) & 0o777
                if droits and not chemins.est_windows():
                    os.chmod(cible, droits | stat.S_IRUSR)
                rapport.progression(i + 1, len(membres))
        source = temporaire / nom_attendu
        if not source.is_dir():
            contenu = ", ".join(sorted(p.name for p in temporaire.iterdir()))
            raise RuntimeError(f"Contenu inattendu dans {archive.name} : {contenu}")
        final = dossier_parent / nom_attendu
        if final.exists():
            shutil.rmtree(final)
        source.replace(final)
        return final
    finally:
        shutil.rmtree(temporaire, ignore_errors=True)


# --------------------------------------------------------------------------
# État de l'installation
# --------------------------------------------------------------------------

FICHIER_IMAGE = "image-installee.txt"


def image_installee() -> str | None:
    """Chemin relatif (au SDK) de l'image système installée, ex. system-images/android-34/…"""
    repere = chemins.dossier_sdk() / FICHIER_IMAGE
    if not repere.exists():
        return None
    relatif = repere.read_text(encoding="utf-8").strip()
    if not (chemins.dossier_sdk() / relatif / "system.img").exists():
        return None
    return relatif


def adb_installe() -> bool:
    return chemins.chemin_adb().exists()


def clone_installe() -> bool:
    return (
        adb_installe()
        and chemins.chemin_emulateur().exists()
        and image_installee() is not None
        and (chemins.dossier_avd() / f"{chemins.NOM_AVD}.ini").exists()
    )


@dataclass
class PlanInstallation:
    paquets: list[tuple[Paquet, str, str]]  # (paquet, dossier parent relatif au SDK, nom du dossier dans le zip)
    image: Paquet
    licence: str

    @property
    def taille_totale(self) -> int:
        return sum(p.taille for p, _, _ in self.paquets)


def preparer_installation(rapport: Rapport, api: int = API_PREFEREE) -> PlanInstallation:
    rapport.etape("Lecture du catalogue de Google…")
    outils = lire_catalogue(telecharger_texte(URL_CATALOGUE), URL_DEPOT)
    images = lire_catalogue(telecharger_texte(URL_CATALOGUE_IMAGES), URL_IMAGES)

    platform_tools = plus_recent(outils, "platform-tools")
    emulateur = plus_recent(outils, "emulator")
    image = choisir_image(images, api)
    if not (platform_tools and emulateur and image):
        manque = [n for n, p in (("platform-tools", platform_tools), ("émulateur", emulateur),
                                 ("image Android", image)) if p is None]
        raise RuntimeError("Introuvable dans le catalogue de Google : " + ", ".join(manque))

    niveau = image.chemin.split(";")[1]
    a_installer: list[tuple[Paquet, str, str]] = []
    if not adb_installe():
        a_installer.append((platform_tools, ".", "platform-tools"))
    if not chemins.chemin_emulateur().exists():
        a_installer.append((emulateur, ".", "emulator"))
    if image_installee() is None:
        a_installer.append((image, f"system-images/{niveau}/google_apis_playstore", "x86_64"))

    licence = image.licence or emulateur.licence
    return PlanInstallation(a_installer, image, licence)


def installer(plan: PlanInstallation, rapport: Rapport) -> None:
    sdk = chemins.dossier_sdk()
    sdk.mkdir(parents=True, exist_ok=True)
    libre = shutil.disk_usage(sdk).free
    if plan.paquets and libre < ESPACE_NECESSAIRE:
        raise RuntimeError(
            f"Il faut environ {chemins.taille_lisible(ESPACE_NECESSAIRE)} d'espace libre sur le disque, "
            f"il n'en reste que {chemins.taille_lisible(libre)}. Faites de la place puis recommencez."
        )

    noms = {"platform-tools": "des outils de connexion (adb)", "emulator": "de l'Android du PC (émulateur)"}
    for paquet, parent, nom in plan.paquets:
        libelle = noms.get(paquet.chemin, "du système Android avec le Play Store")
        rapport.etape(f"Téléchargement {libelle} ({chemins.taille_lisible(paquet.taille)})…")
        archive = telecharger(paquet, chemins.dossier_telechargements(), rapport)
        rapport.etape(f"Installation {libelle}…")
        decompresser(archive, sdk / parent, nom, rapport)
        archive.unlink(missing_ok=True)
        if paquet is plan.image:
            relatif = f"{parent}/{nom}"
            (sdk / FICHIER_IMAGE).write_text(relatif, encoding="utf-8")
        rapport.journal(f"Installé : {paquet.chemin} {paquet.revision_texte}")

    # L'émulateur vérifie que le SDK contient ces dossiers.
    (sdk / "platforms").mkdir(exist_ok=True)
    rapport.etape("Création du téléphone virtuel…")
    creer_avd(image_installee() or "", plan.image.chemin.split(";")[1].removeprefix("android-"))
    rapport.etape("L'Android du PC est prêt !")


# --------------------------------------------------------------------------
# Le téléphone virtuel (AVD)
# --------------------------------------------------------------------------

def memoire_totale() -> int:
    """Mémoire vive du PC en octets (0 si inconnue)."""
    try:
        if chemins.est_windows():
            class Etat(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            etat = Etat()
            etat.dwLength = ctypes.sizeof(Etat)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(etat))  # type: ignore[attr-defined]
            return int(etat.ullTotalPhys)
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (OSError, ValueError, AttributeError):
        return 0


def reglages_avd(image_relative: str, api: str, memoire_pc: int, coeurs: int) -> dict[str, str]:
    ram = 4096 if memoire_pc >= 8 * 1024**3 or memoire_pc == 0 else 2048
    sysdir = image_relative.replace("/", os.sep).rstrip(os.sep) + os.sep
    return {
        "AvdId": chemins.NOM_AVD,
        "avd.ini.displayname": "Clone de mon téléphone",
        "avd.ini.encoding": "UTF-8",
        "PlayStore.enabled": "true",
        "abi.type": "x86_64",
        "hw.cpu.arch": "x86_64",
        "hw.cpu.ncore": str(max(2, min(4, coeurs // 2))),
        "hw.ramSize": str(ram),
        "vm.heapSize": "512",
        "disk.dataPartition.size": "16G",
        "sdcard.size": "8G",
        "hw.sdCard": "yes",
        "hw.lcd.width": "1080",
        "hw.lcd.height": "2400",
        "hw.lcd.density": "420",
        "hw.keyboard": "yes",
        "hw.mainKeys": "no",
        "hw.audioInput": "yes",
        "hw.audioOutput": "yes",
        "hw.camera.back": "webcam0",
        "hw.camera.front": "webcam0",
        "hw.gpu.enabled": "yes",
        "hw.gpu.mode": "auto",
        "hw.initialOrientation": "portrait",
        "showDeviceFrame": "no",
        "fastboot.forceColdBoot": "no",
        "image.sysdir.1": sysdir,
        "tag.id": "google_apis_playstore",
        "tag.display": "Google Play",
        "target": f"android-{api}",
    }


def creer_avd(image_relative: str, api: str) -> Path:
    avd = chemins.dossier_avd()
    dossier = avd / f"{chemins.NOM_AVD}.avd"
    dossier.mkdir(parents=True, exist_ok=True)
    reglages = reglages_avd(image_relative, api, memoire_totale(), os.cpu_count() or 4)
    config = dossier / "config.ini"
    # On garde les réglages déjà présents (ex. modifiés à la main), on complète le reste.
    existants = {}
    if config.exists():
        for ligne in config.read_text(encoding="utf-8").splitlines():
            if "=" in ligne:
                cle, valeur = ligne.split("=", 1)
                existants[cle.strip()] = valeur.strip()
    existants.update({k: v for k, v in reglages.items() if k not in existants or k == "image.sysdir.1"})
    config.write_text("".join(f"{k}={v}\n" for k, v in existants.items()), encoding="utf-8")
    (avd / f"{chemins.NOM_AVD}.ini").write_text(
        "avd.ini.encoding=UTF-8\n"
        f"path={dossier}\n"
        f"path.rel=avd{os.sep}{chemins.NOM_AVD}.avd\n"
        f"target=android-{api}\n",
        encoding="utf-8",
    )
    return dossier
