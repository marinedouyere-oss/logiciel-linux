"""Lecture du vrai nom des applis (celui affiché sous l'icône), directement dans leurs fichiers.

Android ne donne pas ce nom en ligne de commande. On lit donc, dans le fichier
base.apk de chaque appli (une archive zip), seulement les deux petites parties
utiles : AndroidManifest.xml (qui dit où est le nom) et resources.arsc (qui
contient les textes, dans chaque langue). On ne transfère que ces morceaux,
pas l'appli entière.
"""

from __future__ import annotations

import json
import shlex
import struct
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable

from clone import adb, chemins

LireMorceau = Callable[[int, int], bytes]  # (position, longueur) -> octets

ID_ATTRIBUT_LABEL = 0x01010001
TYPE_REFERENCE = 0x01
TYPE_CHAINE = 0x03


# --------------------------------------------------------------------------
# Lecture d'une archive zip à distance
# --------------------------------------------------------------------------

def repertoire_zip(lire: LireMorceau, taille: int) -> dict[str, tuple[int, int, int]]:
    """Table des matières d'un zip : {nom: (méthode, taille compressée, position de l'en-tête)}."""
    fin = min(taille, 65557)
    queue = lire(taille - fin, fin)
    pos = queue.rfind(b"PK\x05\x06")
    if pos < 0:
        raise ValueError("archive zip illisible")
    taille_cd, debut_cd = struct.unpack_from("<II", queue, pos + 12)
    if debut_cd >= taille - fin:  # la table des matières est déjà dans ce qu'on a lu
        repertoire = queue[debut_cd - (taille - fin):debut_cd - (taille - fin) + taille_cd]
    else:
        repertoire = lire(debut_cd, taille_cd)
    entrees = {}
    i = 0
    while i + 46 <= len(repertoire) and repertoire[i:i + 4] == b"PK\x01\x02":
        methode = struct.unpack_from("<H", repertoire, i + 10)[0]
        taille_comp = struct.unpack_from("<I", repertoire, i + 20)[0]
        lg_nom, lg_extra, lg_comm = struct.unpack_from("<HHH", repertoire, i + 28)
        position_locale = struct.unpack_from("<I", repertoire, i + 42)[0]
        nom = repertoire[i + 46:i + 46 + lg_nom].decode("utf-8", "replace")
        entrees[nom] = (methode, taille_comp, position_locale)
        i += 46 + lg_nom + lg_extra + lg_comm
    return entrees


def extraire(lire: LireMorceau, entrees: dict[str, tuple[int, int, int]], nom: str) -> bytes | None:
    if nom not in entrees:
        return None
    methode, taille_comp, position = entrees[nom]
    if methode not in (0, 8):
        return None
    entete = lire(position, 30)
    lg_nom, lg_extra = struct.unpack_from("<HH", entete, 26)
    donnees = lire(position + 30 + lg_nom + lg_extra, taille_comp)
    return zlib.decompress(donnees, -15) if methode == 8 else donnees


# --------------------------------------------------------------------------
# Formats binaires d'Android
# --------------------------------------------------------------------------

def _lire_pool(donnees: bytes, debut: int) -> list[str]:
    """Table de chaînes (ResStringPool)."""
    taille_entete = struct.unpack_from("<H", donnees, debut + 2)[0]
    nb, _nb_styles, drapeaux, debut_chaines = struct.unpack_from("<IIII", donnees, debut + 8)
    utf8 = bool(drapeaux & 0x100)
    decalages = struct.unpack_from(f"<{nb}I", donnees, debut + taille_entete)
    base = debut + debut_chaines
    chaines = []
    for d in decalages:
        p = base + d
        try:
            if utf8:
                p += 2 if donnees[p] & 0x80 else 1        # longueur en caractères (ignorée)
                lg = donnees[p]
                if lg & 0x80:
                    lg = ((lg & 0x7F) << 8) | donnees[p + 1]
                    p += 2
                else:
                    p += 1
                chaines.append(donnees[p:p + lg].decode("utf-8", "replace"))
            else:
                lg = struct.unpack_from("<H", donnees, p)[0]
                p += 2
                if lg & 0x8000:
                    lg = ((lg & 0x7FFF) << 16) | struct.unpack_from("<H", donnees, p)[0]
                    p += 2
                chaines.append(donnees[p:p + lg * 2].decode("utf-16-le", "replace"))
        except (IndexError, struct.error):
            chaines.append("")
    return chaines


def label_du_manifeste(manifeste: bytes) -> tuple[str | None, int | None]:
    """Renvoie (texte, None) si le nom est écrit en clair, ou (None, identifiant de ressource)."""
    taille_entete = struct.unpack_from("<H", manifeste, 2)[0]
    pos = taille_entete
    chaines: list[str] = []
    ids_ressources: list[int] = []
    while pos + 8 <= len(manifeste):
        type_bloc, entete_bloc, taille_bloc = struct.unpack_from("<HHI", manifeste, pos)
        if taille_bloc < 8:
            break
        if type_bloc == 0x0001:
            chaines = _lire_pool(manifeste, pos)
        elif type_bloc == 0x0180:
            n = (taille_bloc - entete_bloc) // 4
            ids_ressources = list(struct.unpack_from(f"<{n}I", manifeste, pos + entete_bloc))
        elif type_bloc == 0x0102:
            nom_idx = struct.unpack_from("<I", manifeste, pos + 20)[0]
            if nom_idx < len(chaines) and chaines[nom_idx] == "application":
                debut_attr, taille_attr, nb_attr = struct.unpack_from("<HHH", manifeste, pos + 24)
                for k in range(nb_attr):
                    a = pos + 16 + debut_attr + k * taille_attr
                    _ns, nom_a, brut, _t, _r, type_val, valeur = struct.unpack_from("<IIIHBBI", manifeste, a)
                    est_label = (nom_a < len(ids_ressources) and ids_ressources[nom_a] == ID_ATTRIBUT_LABEL) \
                        or (nom_a < len(chaines) and chaines[nom_a] == "label")
                    if not est_label:
                        continue
                    if brut != 0xFFFFFFFF and brut < len(chaines):
                        return chaines[brut], None
                    if type_val == TYPE_CHAINE and valeur < len(chaines):
                        return chaines[valeur], None
                    if type_val == TYPE_REFERENCE:
                        return None, valeur
                return None, None
        pos += taille_bloc
    return None, None


def _langue(config: bytes) -> str:
    if len(config) < 12:
        return ""
    brut = config[8:10]
    if brut == b"\x00\x00":
        return ""
    if brut[0] & 0x80:  # langue sur 3 lettres, codée sur 2 octets
        return "?"
    return brut.decode("ascii", "replace")


def _valeur_ressource(table: bytes, id_ressource: int, langues: tuple[str, ...]) -> tuple[int, int] | None:
    """Cherche la valeur (type, donnée) d'une ressource dans resources.arsc, langue préférée d'abord."""
    paquet_id = id_ressource >> 24
    type_id = (id_ressource >> 16) & 0xFF
    entree = id_ressource & 0xFFFF
    taille_entete = struct.unpack_from("<H", table, 2)[0]
    trouvees: dict[str, tuple[int, int]] = {}
    pos = taille_entete
    while pos + 8 <= len(table):
        type_bloc, entete_bloc, taille_bloc = struct.unpack_from("<HHI", table, pos)
        if taille_bloc < 8:
            break
        if type_bloc == 0x0200 and struct.unpack_from("<I", table, pos + 8)[0] == paquet_id:
            sous = pos + entete_bloc
            while sous + 8 <= pos + taille_bloc:
                t, e, s = struct.unpack_from("<HHI", table, sous)
                if s < 8:
                    break
                if t == 0x0201 and table[sous + 8] == type_id:
                    valeur = _entree_de_type(table, sous, e, entree)
                    if valeur is not None:
                        lg_config = struct.unpack_from("<I", table, sous + 20)[0]
                        langue = _langue(table[sous + 20:sous + 20 + lg_config])
                        trouvees.setdefault(langue, valeur)
                sous += s
        pos += taille_bloc
    for langue in langues:
        if langue in trouvees:
            return trouvees[langue]
    return next(iter(trouvees.values()), None)


def _entree_de_type(table: bytes, debut: int, taille_entete: int, index: int) -> tuple[int, int] | None:
    drapeaux = table[debut + 9]
    nb_entrees, debut_entrees = struct.unpack_from("<II", table, debut + 12)
    decalages = debut + taille_entete
    if drapeaux & 0x01:  # « clairsemé » : paires (index, décalage/4)
        for k in range(nb_entrees):
            idx, dec = struct.unpack_from("<HH", table, decalages + k * 4)
            if idx == index:
                return _lire_entree(table, debut + debut_entrees + dec * 4)
        return None
    if index >= nb_entrees:
        return None
    if drapeaux & 0x02:  # décalages sur 16 bits
        dec = struct.unpack_from("<H", table, decalages + index * 2)[0]
        if dec == 0xFFFF:
            return None
        return _lire_entree(table, debut + debut_entrees + dec * 4)
    dec = struct.unpack_from("<I", table, decalages + index * 4)[0]
    if dec == 0xFFFFFFFF:
        return None
    return _lire_entree(table, debut + debut_entrees + dec)


def _lire_entree(table: bytes, p: int) -> tuple[int, int] | None:
    taille, drapeaux = struct.unpack_from("<HH", table, p)
    if drapeaux & 0x0008:  # entrée compacte
        return drapeaux >> 8, struct.unpack_from("<I", table, p + 4)[0]
    if drapeaux & 0x0001:  # valeur complexe (pas un simple texte)
        return None
    _t, _r, type_val, donnee = struct.unpack_from("<HBBI", table, p + taille)
    return type_val, donnee


def resoudre_texte(table: bytes, id_ressource: int, langues: tuple[str, ...] = ("fr", "")) -> str | None:
    chaines_globales = None
    for _ in range(5):  # suit les éventuels renvois d'une ressource vers une autre
        valeur = _valeur_ressource(table, id_ressource, langues)
        if valeur is None:
            return None
        type_val, donnee = valeur
        if type_val == TYPE_CHAINE:
            if chaines_globales is None:
                chaines_globales = _lire_pool(table, struct.unpack_from("<H", table, 2)[0])
            return chaines_globales[donnee] if donnee < len(chaines_globales) else None
        if type_val != TYPE_REFERENCE:
            return None
        id_ressource = donnee
    return None


def nom_depuis_apk(lire: LireMorceau, taille: int) -> str | None:
    entrees = repertoire_zip(lire, taille)
    manifeste = extraire(lire, entrees, "AndroidManifest.xml")
    if not manifeste:
        return None
    texte, id_ressource = label_du_manifeste(manifeste)
    if texte:
        return texte.strip() or None
    if id_ressource is None:
        return None
    table = extraire(lire, entrees, "resources.arsc")
    if not table:
        return None
    texte = resoudre_texte(table, id_ressource)
    return texte.strip() if texte and texte.strip() else None


# --------------------------------------------------------------------------
# Sur le téléphone, avec mémorisation sur le PC
# --------------------------------------------------------------------------

def _fichier_cache():
    return chemins.dossier_donnees() / "noms-applis.json"


def _charger_cache() -> dict:
    try:
        return json.loads(_fichier_cache().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _lecteur_distant(serie: str, chemin: str) -> LireMorceau:
    def lire(position: int, longueur: int) -> bytes:
        if longueur <= 0:
            return b""
        # « dd » saute directement au bon endroit (blocs de 4 Ko), on recoupe ensuite.
        bloc = 4096
        premier = position // bloc
        nombre = (position + longueur + bloc - 1) // bloc - premier
        commande = f"dd if={shlex.quote(chemin)} bs={bloc} skip={premier} count={nombre} 2>/dev/null"
        donnees = adb.executer_binaire(["exec-out", commande], serie, delai=120)
        debut = position - premier * bloc
        return donnees[debut:debut + longueur]
    return lire


def completer_noms(serie: str, applis: list[adb.Appli], rapport=None) -> dict[str, str]:
    """Vrais noms des applis {paquet: nom}. Les noms déjà lus sont gardés sur le PC."""
    cache = _charger_cache()
    noms: dict[str, str] = {}
    modifie = False
    a_lire = []
    for appli in applis:
        connu = cache.get(appli.paquet)
        if connu and connu.get("version") == appli.version_code and appli.version_code:
            if connu.get("nom"):
                noms[appli.paquet] = connu["nom"]
        else:
            a_lire.append(appli)
    def lire_nom(appli: adb.Appli) -> str | None:
        base = next((c for c in appli.apks if c.endswith("/base.apk")), appli.apks[0] if appli.apks else None)
        if not base or not appli.tailles.get(base):
            return None
        try:
            return nom_depuis_apk(_lecteur_distant(serie, base), appli.tailles[base])
        except (adb.ErreurAdb, ValueError, struct.error, zlib.error, IndexError) as exc:
            adb._journaliser(f"nom de {appli.paquet} illisible : {exc}")
            return None

    if a_lire and rapport is not None:
        rapport.etape(f"Lecture du nom des applis ({len(a_lire)})…")
    # Plusieurs lectures en même temps : chaque commande adb a un petit temps de mise en route.
    with ThreadPoolExecutor(max_workers=6) as groupe:
        futurs = {groupe.submit(lire_nom, appli): appli for appli in a_lire}
        for i, futur in enumerate(as_completed(futurs)):
            appli = futurs[futur]
            nom = futur.result()
            if rapport is not None:
                rapport.progression(i + 1, len(a_lire))
            cache[appli.paquet] = {"version": appli.version_code, "nom": nom}
            modifie = True
            if nom:
                noms[appli.paquet] = nom
    if modifie:
        try:
            _fichier_cache().write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass
    return noms
