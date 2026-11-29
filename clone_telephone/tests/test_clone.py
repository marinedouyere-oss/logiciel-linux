"""Tests de Clone Téléphone (sans téléphone ni émulateur : adb est simulé)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from clone import adb, chemins, clonage, depot_android  # noqa: E402
from clone.noms_applis import nom_appli  # noqa: E402
from clone.rapport import Rapport  # noqa: E402


@pytest.fixture(autouse=True)
def dossier_temporaire(tmp_path, monkeypatch):
    monkeypatch.setenv("CLONE_TELEPHONE_DOSSIER", str(tmp_path / "donnees"))
    return tmp_path


# ---------------------------------------------------------------- adb

def test_analyser_appareils():
    sortie = (
        "List of devices attached\n"
        "R58M123ABC             device usb:1-1 product:beyond1 model:SM_G973F device:beyond1 transport_id:1\n"
        "emulator-5554          device product:sdk_gphone64 model:sdk_gphone64_x86_64 transport_id:2\n"
        "ZY22                   unauthorized usb:1-2 transport_id:3\n"
        "\n"
    )
    appareils = adb.analyser_appareils(sortie)
    assert [a.serie for a in appareils] == ["R58M123ABC", "emulator-5554", "ZY22"]
    assert appareils[0].nom == "SM G973F" and appareils[0].pret and not appareils[0].est_clone
    assert appareils[1].est_clone
    assert not appareils[2].pret and appareils[2].nom == "ZY22"


def test_analyser_chemins_apk_avec_morceaux():
    sortie = (
        "#com.whatsapp\n"
        "package:/data/app/~~a==/com.whatsapp-b==/base.apk\n"
        "#com.spotify.music\n"
        "package:/data/app/~~c==/com.spotify.music-d==/base.apk\r\n"
        "package:/data/app/~~c==/com.spotify.music-d==/split_config.arm64_v8a.apk\n"
        "#com.vide\n"
    )
    resultat = adb.analyser_chemins_apk(sortie)
    assert list(resultat) == ["com.whatsapp", "com.spotify.music"]
    assert len(resultat["com.spotify.music"]) == 2


def test_analyser_versions_et_paquets():
    sortie = "package:com.a versionCode:12\npackage:com.b versionCode:300\nbruit\n"
    assert adb.analyser_versions(sortie) == {"com.a": 12, "com.b": 300}
    assert adb.analyser_paquets("package:com.b\npackage:com.a\n") == ["com.a", "com.b"]


def test_analyser_liste_fichiers():
    sortie = ("1234|1700000000|/sdcard/DCIM/Camera/IMG 1.jpg\r\n"
              "55|1700000001|/sdcard/Download/a|b.pdf\n"
              "stat: erreur\n")
    fichiers = adb.analyser_liste_fichiers(sortie)
    assert fichiers == [
        adb.FichierDistant("DCIM/Camera/IMG 1.jpg", 1234, 1700000000),
        adb.FichierDistant("Download/a|b.pdf", 55, 1700000001),
    ]


# ------------------------------------------------------------ clonage

def test_a_copier():
    appli = adb.Appli("com.x", version_code=10)
    assert clonage.a_copier(appli, {})
    assert clonage.a_copier(appli, {"com.x": 9})
    assert not clonage.a_copier(appli, {"com.x": 10})
    assert not clonage.a_copier(adb.Appli("com.x"), {"com.x": 3})


def test_fichiers_a_copier_et_noms_windows():
    tel = [adb.FichierDistant("DCIM/a.jpg", 10, 1), adb.FichierDistant("DCIM/b.jpg", 20, 1)]
    clone = [adb.FichierDistant("DCIM/a.jpg", 10, 5)]
    assert clonage.fichiers_a_copier(tel, clone) == [tel[1]]
    assert clonage.nom_valide_windows("DCIM/photo.jpg")
    assert not clonage.nom_valide_windows("Download/quoi?.txt")


def test_lots_respectent_la_longueur():
    elements = [f"/sdcard/DCIM/{i:05d}.jpg" for i in range(5000)]
    lots = clonage._lots(elements, 2000)
    assert sum(len(l) for l in lots) == 5000
    assert all(sum(len(e) + 3 for e in l) <= 2000 for l in lots)


def test_copier_fichiers_incremental(monkeypatch):
    telephone = {
        "DCIM/Camera/a.jpg": b"aaaa",
        "DCIM/Camera/b.jpg": b"bb",
        "Download/doc?.pdf": b"x",         # nom impossible sous Windows
    }
    clone: dict[str, bytes] = {"DCIM/Camera/a.jpg": b"aaaa"}

    def lister(serie, dossier, racine="/sdcard"):
        source = telephone if serie == "tel" else clone
        return [adb.FichierDistant(c, len(d), 0) for c, d in source.items() if c.startswith(dossier + "/")]

    def executer(args, serie=None, delai=None, verifier=True):
        assert args[0] == "pull" and serie == "tel"
        destination = Path(args[-1])
        destination.mkdir(parents=True, exist_ok=True)
        for distant in args[2:-1]:
            relatif = distant.removeprefix("/sdcard/")
            (destination / Path(relatif).name).write_bytes(telephone[relatif])
        return ""

    def envoyer(serie, locaux, dossier_distant, delai=None):
        assert serie == "clone"
        for p in locaux:
            clone[f"{dossier_distant.removeprefix('/sdcard/')}/{p.name}"] = p.read_bytes()

    monkeypatch.setattr(adb, "lister_fichiers", lister)
    monkeypatch.setattr(adb, "executer", executer)
    monkeypatch.setattr(adb, "envoyer", envoyer)
    monkeypatch.setattr(adb, "creer_dossiers", lambda serie, dossiers: None)
    monkeypatch.setattr(adb, "actualiser_galerie", lambda serie: None)

    bilan = clonage.copier_fichiers("tel", "clone", ["DCIM", "Download"], Rapport())
    assert clone["DCIM/Camera/b.jpg"] == b"bb"
    assert len(bilan.reussis) == 1 and bilan.ignores == ["Download/doc?.pdf"]
    assert bilan.a_jour == ["DCIM/Camera/a.jpg"]
    assert (chemins.dossier_copie_fichiers() / "DCIM/Camera/b.jpg").read_bytes() == b"bb"

    # Deuxième passage : plus rien à copier.
    bilan = clonage.copier_fichiers("tel", "clone", ["DCIM", "Download"], Rapport())
    assert bilan.reussis == [] and len(bilan.a_jour) == 2


def test_copier_applis(monkeypatch):
    applis = [
        adb.Appli("com.whatsapp", ["/data/app/w/base.apk"], 100),
        adb.Appli("com.jeu", ["/data/app/j/base.apk", "/data/app/j/split_config.arm64_v8a.apk"], 7),
        adb.Appli("com.casse", ["/data/app/c/base.apk"], 1),
    ]
    installees: dict[str, list[str]] = {}

    def recuperer(serie, distants, dossier, delai=None):
        dossier.mkdir(parents=True, exist_ok=True)
        for d in distants:
            (dossier / d.rsplit("/", 1)[1]).write_bytes(b"apk")

    def installer(serie, apks):
        if "casse" in str(apks[0]):
            raise adb.ErreurAdb("Failure [INSTALL_FAILED_NO_MATCHING_ABIS: ...]")
        installees[apks[0].parent.parent.name] = [a.name for a in apks]

    monkeypatch.setattr(adb, "versions_installees", lambda serie, tierces=True: {"com.whatsapp": 100})
    monkeypatch.setattr(adb, "recuperer", recuperer)
    monkeypatch.setattr(adb, "installer_apks", installer)

    bilan = clonage.copier_applis("tel", "clone", applis, Rapport())
    assert bilan.a_jour == ["WhatsApp"]
    assert installees == {"com.jeu": ["base.apk", "split_config.arm64_v8a.apk"]}
    assert bilan.echecs == [("Casse", "appli incompatible avec le processeur du PC")]


def test_noms_applis():
    assert nom_appli("com.whatsapp") == "WhatsApp"
    assert nom_appli("com.example.monjeu") == "Monjeu"
    assert nom_appli("com.android") == "com.android"


# --------------------------------------------------- dépôt Android

CATALOGUE = b"""<?xml version="1.0"?>
<sdk:sdk-repository xmlns:sdk="http://schemas.android.com/sdk/android/repo/repository2/03"
    xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <license id="android-sdk-license" type="text">Licence de test</license>
  <channel id="channel-0">stable</channel>
  <remotePackage path="emulator">
    <revision><major>36</major><minor>1</minor></revision>
    <uses-license ref="android-sdk-license"/>
    <channelRef ref="channel-0"/>
    <archives>
      <archive><complete><size>10</size><checksum type="sha1">aa</checksum><url>emu-linux.zip</url></complete>
        <host-os>linux</host-os></archive>
      <archive><complete><size>11</size><checksum type="sha1">bb</checksum><url>emu-win.zip</url></complete>
        <host-os>windows</host-os><host-arch>x64</host-arch></archive>
    </archives>
  </remotePackage>
  <remotePackage path="emulator">
    <revision><major>99</major></revision>
    <channelRef ref="channel-3"/>
    <archives><archive><complete><size>1</size><url>canari.zip</url></complete></archive></archives>
  </remotePackage>
  <remotePackage path="system-images;android-34;google_apis_playstore;x86_64">
    <revision><major>14</major></revision>
    <channelRef ref="channel-0"/>
    <archives><archive><complete><size>5</size><url>x86_64-34_r14.zip</url></complete></archive></archives>
  </remotePackage>
  <remotePackage path="system-images;android-35;google_apis_playstore;x86_64">
    <revision><major>9</major></revision>
    <channelRef ref="channel-0"/>
    <archives><archive><complete><size>5</size><url>x86_64-35_r09.zip</url></complete></archive></archives>
  </remotePackage>
  <remotePackage path="system-images;android-34-ext8;google_apis_playstore;x86_64">
    <revision><major>1</major></revision>
    <channelRef ref="channel-0"/>
    <archives><archive><complete><size>5</size><url>ext.zip</url></complete></archive></archives>
  </remotePackage>
</sdk:sdk-repository>"""


def test_lire_catalogue():
    paquets = depot_android.lire_catalogue(CATALOGUE, "https://exemple/", "windows")
    emu = depot_android.plus_recent(paquets, "emulator")
    assert emu.url == "https://exemple/emu-win.zip" and emu.revision == (36, 1, 0)
    assert emu.licence == "Licence de test" and emu.sha1 == "bb"
    assert depot_android.choisir_image(paquets).url.endswith("x86_64-34_r14.zip")
    assert depot_android.choisir_image(paquets, 33).url.endswith("x86_64-35_r09.zip")


def test_decompression_et_avd(tmp_path):
    import zipfile
    archive = tmp_path / "x.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("x86_64/system.img", b"img")
        zf.writestr("x86_64/source.properties", b"p")
    parent = chemins.dossier_sdk() / "system-images" / "android-34" / "google_apis_playstore"
    final = depot_android.decompresser(archive, parent, "x86_64", Rapport())
    assert (final / "system.img").read_bytes() == b"img"
    assert [p.name for p in parent.iterdir()] == ["x86_64"]  # pas de dossier temporaire oublié

    dossier = depot_android.creer_avd("system-images/android-34/google_apis_playstore/x86_64", "34")
    config = (dossier / "config.ini").read_text(encoding="utf-8")
    assert f"image.sysdir.1=system-images{os.sep}android-34" in config
    assert "PlayStore.enabled=true" in config
    ini = (chemins.dossier_avd() / "Clone.ini").read_text(encoding="utf-8")
    assert f"path={dossier}" in ini


def test_reglages_avd_memoire():
    peu = depot_android.reglages_avd("s/x", "34", 4 * 1024**3, 4)
    beaucoup = depot_android.reglages_avd("s/x", "34", 16 * 1024**3, 16)
    assert peu["hw.ramSize"] == "2048" and beaucoup["hw.ramSize"] == "4096"
    assert beaucoup["hw.cpu.ncore"] == "4"


@pytest.mark.skipif(sys.platform.startswith("win"), reason="faux adb écrit en shell")
def test_executer_ne_bloque_pas_si_un_service_garde_la_sortie(tmp_path, monkeypatch):
    """Reproduit le blocage vu sous Windows : adb lance un service qui hérite de la sortie."""
    faux = tmp_path / "adb"
    faux.write_text("#!/bin/sh\n( sleep 30 ) &\necho 'package:com.a versionCode:3'\n", encoding="utf-8")
    faux.chmod(0o755)
    monkeypatch.setattr(chemins, "chemin_adb", lambda: faux)
    import time
    debut = time.monotonic()
    sortie = adb.shell("tel", "pm list packages -3 --show-versioncode", delai=10)
    assert adb.analyser_versions(sortie) == {"com.a": 3}
    assert time.monotonic() - debut < 5
    assert "pm list packages" in (chemins.dossier_donnees() / "journal-adb.txt").read_text(encoding="utf-8")


# ------------------------------------------------- vrais noms des applis
# Les APK de tests/apk ont été fabriqués avec aapt2 (outil officiel de Google) :
# nom « My Claude Budget », traduit en français « Mon budget Claude é » et en allemand.

DOSSIER_APK = Path(__file__).parent / "apk"


@pytest.mark.parametrize("fichier,attendu", [
    ("normal.apk", "Mon budget Claude é"),
    ("sparse.apk", "Mon budget Claude é"),     # format « clairsemé » (Android 10+)
    ("compact.apk", "Mon budget Claude é"),    # entrées compactes (outils récents)
    ("clair.apk", "Nom En Clair"),             # nom écrit directement dans le manifeste
])
def test_nom_depuis_apk(fichier, attendu):
    from clone import etiquettes
    donnees = (DOSSIER_APK / fichier).read_bytes()
    assert etiquettes.nom_depuis_apk(lambda p, l: donnees[p:p + l], len(donnees)) == attendu


def test_nom_sans_traduction_francaise():
    from clone import etiquettes
    donnees = (DOSSIER_APK / "normal.apk").read_bytes()
    entrees = etiquettes.repertoire_zip(lambda p, l: donnees[p:p + l], len(donnees))
    table = etiquettes.extraire(lambda p, l: donnees[p:p + l], entrees, "resources.arsc")
    manifeste = etiquettes.extraire(lambda p, l: donnees[p:p + l], entrees, "AndroidManifest.xml")
    _, id_res = etiquettes.label_du_manifeste(manifeste)
    assert etiquettes.resoudre_texte(table, id_res, ("es", "")) == "My Claude Budget"
    assert etiquettes.resoudre_texte(table, id_res, ("de", "")) == "Mein Budget"


@pytest.mark.skipif(sys.platform.startswith("win"), reason="faux adb écrit en shell")
def test_completer_noms_par_dd_et_cache(tmp_path, monkeypatch):
    from clone import etiquettes
    faux = tmp_path / "adb"
    faux.write_text('#!/bin/sh\nshift 2; [ "$1" = "exec-out" ] && shift; exec sh -c "$1"\n', encoding="utf-8")
    faux.chmod(0o755)
    monkeypatch.setattr(chemins, "chemin_adb", lambda: faux)
    apk = str(DOSSIER_APK / "sparse.apk")
    appli = adb.Appli("com.claude.monbudget", [apk], 3, 0, {apk: os.path.getsize(apk)})
    assert etiquettes.completer_noms("tel", [appli]) == {"com.claude.monbudget": "Mon budget Claude é"}
    # Deuxième fois : lu depuis le cache, sans rien demander au téléphone.
    monkeypatch.setattr(chemins, "chemin_adb", lambda: tmp_path / "absent")
    assert etiquettes.completer_noms("tel", [appli]) == {"com.claude.monbudget": "Mon budget Claude é"}


def test_installations_en_parallele(monkeypatch):
    import time
    applis = [adb.Appli(f"com.perso.app{i}", [f"/data/app/{i}/base.apk"], 1) for i in range(6)]

    def recuperer(serie, distants, dossier, delai=None):
        dossier.mkdir(parents=True, exist_ok=True)
        time.sleep(0.2)
        (dossier / "base.apk").write_bytes(b"apk")

    monkeypatch.setattr(adb, "versions_installees", lambda serie, tierces=True: {})
    monkeypatch.setattr(adb, "recuperer", recuperer)
    monkeypatch.setattr(adb, "installer_apks", lambda serie, apks: time.sleep(0.3))
    monkeypatch.setattr(clonage, "preparer_clone_pour_installations", lambda clone: None)
    debut = time.monotonic()
    bilan = clonage.copier_applis("tel", "clone", applis, Rapport())
    duree = time.monotonic() - debut
    assert len(bilan.reussis) == 6
    assert duree < 6 * 0.5 * 0.6, f"trop lent : {duree:.2f} s (une par une : 3 s)"


def test_applis_fabricant():
    assert clonage.est_appli_fabricant("com.miui.gallery")
    assert clonage.est_appli_fabricant("com.xiaomi.mipicks")
    assert not clonage.est_appli_fabricant("com.claude.monbudget")
    assert not clonage.est_appli_fabricant("com.whatsapp")
