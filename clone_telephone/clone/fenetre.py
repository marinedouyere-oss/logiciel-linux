"""Fenêtre principale de Clone Téléphone."""

from __future__ import annotations

import time
import webbrowser
from typing import Any, Callable

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QDialog, QDialogButtonBox, QFrame, QGridLayout, QGroupBox,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow,
    QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QSizePolicy, QStackedWidget,
    QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from clone import NOM_APPLI, __version__, adb, chemins, clonage, depot_android, emulateur, etiquettes
from clone.icone import icone
from clone.noms_applis import nom_appli
from clone.rapport import Rapport
from clone.taches import Tache

STYLE = """
QMainWindow, QWidget#fond { background: #f4f6fa; }
QWidget { font-size: 10.5pt; color: #1b2430; }
QListWidget#menu { background: #1f2d44; border: none; padding-top: 12px; outline: 0; }
QListWidget#menu::item { color: #dfe7f3; padding: 12px 18px; border-radius: 6px; margin: 2px 8px; }
QListWidget#menu::item:selected { background: #35507a; color: #ffffff; }
QListWidget#menu::item:hover:!selected { background: #2a3d5c; }
QFrame#carte { background: #ffffff; border: 1px solid #dde3ec; border-radius: 10px; }
QLabel#titre { font-size: 18pt; font-weight: 600; }
QLabel#titreCarte { font-size: 12.5pt; font-weight: 600; }
QLabel#etatOk { color: #0f7b3f; font-weight: 600; }
QLabel#etatAttention { color: #a35200; font-weight: 600; }
QLabel#etatNeutre { color: #4a5568; font-weight: 600; }
QLabel#discret { color: #4a5568; }
QPushButton { background: #ffffff; border: 1px solid #b9c4d4; border-radius: 6px; padding: 7px 14px; }
QPushButton:hover { background: #eef2f8; }
QPushButton:disabled { color: #8a94a3; background: #f1f3f6; border-color: #d6dbe3; }
QPushButton#principal { background: #1f5fbf; color: #ffffff; border: 1px solid #1a52a6; font-weight: 600; }
QPushButton#principal:hover { background: #1a52a6; }
QPushButton#principal:disabled { background: #9db5dc; border-color: #9db5dc; }
QGroupBox { background: #ffffff; border: 1px solid #dde3ec; border-radius: 10px; margin-top: 14px;
            padding: 14px 10px 10px 10px; font-weight: 600; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 4px; }
QFrame#panneauTache { background: #ffffff; border-top: 1px solid #dde3ec; }
QProgressBar { border: 1px solid #c5cfdd; border-radius: 5px; background: #eef2f8; height: 14px;
               text-align: center; font-size: 9pt; }
QProgressBar::chunk { background: #1f5fbf; border-radius: 4px; }
"""


def _carte() -> tuple[QFrame, QVBoxLayout]:
    cadre = QFrame()
    cadre.setObjectName("carte")
    disposition = QVBoxLayout(cadre)
    disposition.setContentsMargins(18, 16, 18, 16)
    disposition.setSpacing(8)
    return cadre, disposition


def _label(texte: str = "", nom: str | None = None, retour_ligne: bool = True) -> QLabel:
    label = QLabel(texte)
    if nom:
        label.setObjectName(nom)
    label.setWordWrap(retour_ligne)
    label.setTextFormat(Qt.RichText)
    label.setOpenExternalLinks(True)
    return label


def _changer_style(label: QLabel, nom: str) -> None:
    label.setObjectName(nom)
    label.style().unpolish(label)
    label.style().polish(label)


class DialogueLicence(QDialog):
    def __init__(self, texte: str, taille: int, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle("Installer l'Android du PC")
        self.resize(640, 520)
        d = QVBoxLayout(self)
        d.addWidget(_label(
            f"Le logiciel va télécharger <b>{chemins.taille_lisible(taille)}</b> depuis les serveurs de "
            "Google (l'émulateur Android officiel et un système Android avec le Play Store). "
            "Prévoyez environ <b>12 Go</b> d'espace libre sur le disque.<br><br>"
            "Ces composants sont fournis par Google sous la licence ci-dessous :"
        ))
        zone = QPlainTextEdit(texte or "Licence du kit de développement Android (SDK).")
        zone.setReadOnly(True)
        d.addWidget(zone, 1)
        self.case = QCheckBox("J'accepte la licence du SDK Android")
        d.addWidget(self.case)
        boutons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        boutons.button(QDialogButtonBox.Ok).setText("Télécharger et installer")
        boutons.button(QDialogButtonBox.Cancel).setText("Annuler")
        boutons.button(QDialogButtonBox.Ok).setEnabled(False)
        self.case.toggled.connect(boutons.button(QDialogButtonBox.Ok).setEnabled)
        boutons.accepted.connect(self.accept)
        boutons.rejected.connect(self.reject)
        d.addWidget(boutons)


class FenetrePrincipale(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(NOM_APPLI)
        self.setWindowIcon(icone())
        self.resize(1040, 720)
        self.setMinimumSize(860, 600)
        self.setStyleSheet(STYLE)
        self.reglages = QSettings("CloneTelephone", "CloneTelephone")

        self._tache: Tache | None = None
        self._detection: Tache | None = None
        self.telephone: adb.Appareil | None = None
        self.serie_clone: str | None = None
        self.applis: list[adb.Appli] = []
        self.versions_clone: dict[str, int] = {}
        self.boutons_actions: list[QPushButton] = []

        fond = QWidget()
        fond.setObjectName("fond")
        self.setCentralWidget(fond)
        principal = QVBoxLayout(fond)
        principal.setContentsMargins(0, 0, 0, 0)
        principal.setSpacing(0)

        haut = QHBoxLayout()
        haut.setSpacing(0)
        principal.addLayout(haut, 1)

        self.menu = QListWidget()
        self.menu.setObjectName("menu")
        self.menu.setFixedWidth(230)
        for texte in ("🏠  Accueil", "📲  Copier mon téléphone", "💬  SMS et appels", "❓  Aide"):
            self.menu.addItem(texte)
        haut.addWidget(self.menu)

        self.pages = QStackedWidget()
        haut.addWidget(self.pages, 1)
        self.pages.addWidget(self._page_accueil())
        self.pages.addWidget(self._page_copie())
        self.pages.addWidget(self._page_sms())
        self.pages.addWidget(self._page_aide())
        self.menu.currentRowChanged.connect(self._changer_page)
        self.menu.setCurrentRow(0)

        principal.addWidget(self._panneau_tache())

        self.minuteur = QTimer(self)
        self.minuteur.timeout.connect(self.detecter)
        self.minuteur.start(3000)
        self.actualiser_installation()
        QTimer.singleShot(200, self.detecter)

    # ------------------------------------------------------------------ pages

    def _page(self, titre: str, sous_titre: str = "") -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        page.setObjectName("fond")
        d = QVBoxLayout(page)
        d.setContentsMargins(28, 24, 28, 20)
        d.setSpacing(14)
        d.addWidget(_label(titre, "titre"))
        if sous_titre:
            d.addWidget(_label(sous_titre, "discret"))
        return page, d

    def _bouton(self, texte: str, action: Callable[[], Any], principal: bool = False,
                pendant_tache: bool = False) -> QPushButton:
        bouton = QPushButton(texte)
        if principal:
            bouton.setObjectName("principal")
        bouton.setCursor(Qt.PointingHandCursor)
        bouton.clicked.connect(action)
        bouton.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        if not pendant_tache:
            self.boutons_actions.append(bouton)
        return bouton

    def _page_accueil(self) -> QWidget:
        page, d = self._page(
            "Votre téléphone, cloné sur le PC",
            "Le clone est un vrai Android qui tourne dans une fenêtre sur votre PC. Il contient vos applis "
            "et vos fichiers, et il fonctionne même quand votre téléphone est éteint.",
        )
        grille = QGridLayout()
        grille.setSpacing(14)
        d.addLayout(grille)

        # 1. Android du PC
        carte, c = _carte()
        c.addWidget(_label("① L'Android du PC", "titreCarte"))
        self.etat_installation = _label("…", "etatNeutre")
        c.addWidget(self.etat_installation)
        self.detail_installation = _label("", "discret")
        self.detail_installation.setMinimumHeight(self.detail_installation.fontMetrics().lineSpacing() * 3)
        c.addWidget(self.detail_installation)
        c.addStretch(1)
        ligne = QHBoxLayout()
        self.bouton_installer = self._bouton("Installer", self.installer, principal=True)
        self.bouton_virtualisation = self._bouton("Activer la virtualisation", self.activer_virtualisation)
        self.bouton_virtualisation.hide()
        ligne.addWidget(self.bouton_installer)
        ligne.addWidget(self.bouton_virtualisation)
        ligne.addStretch(1)
        c.addLayout(ligne)
        grille.addWidget(carte, 0, 0)

        # 2. Téléphone
        carte, c = _carte()
        c.addWidget(_label("② Votre téléphone", "titreCarte"))
        self.etat_telephone = _label("Recherche…", "etatNeutre")
        c.addWidget(self.etat_telephone)
        self.detail_telephone = _label("", "discret")
        self.detail_telephone.setMinimumHeight(self.detail_telephone.fontMetrics().lineSpacing() * 3)
        c.addWidget(self.detail_telephone)
        c.addStretch(1)
        ligne = QHBoxLayout()
        ligne.addWidget(self._bouton("Comment brancher mon téléphone ?",
                                     lambda: self.menu.setCurrentRow(3), pendant_tache=True))
        ligne.addStretch(1)
        c.addLayout(ligne)
        grille.addWidget(carte, 0, 1)

        # 3. Clone
        carte, c = _carte()
        c.addWidget(_label("③ Le clone", "titreCarte"))
        self.etat_clone = _label("Arrêté", "etatNeutre")
        c.addWidget(self.etat_clone)
        c.addWidget(_label(
            "Démarrez-le pour l'utiliser : il s'ouvre dans sa propre fenêtre, vous le pilotez à la "
            "souris et au clavier comme un téléphone.", "discret"))
        c.addStretch(1)
        ligne = QHBoxLayout()
        self.bouton_demarrer = self._bouton("Démarrer le clone", self.demarrer_clone, principal=True)
        self.bouton_arreter = self._bouton("Arrêter le clone", self.arreter_clone)
        ligne.addWidget(self.bouton_demarrer)
        ligne.addWidget(self.bouton_arreter)
        ligne.addStretch(1)
        c.addLayout(ligne)
        grille.addWidget(carte, 1, 0)

        # 4. Copie
        carte, c = _carte()
        c.addWidget(_label("④ Copier le téléphone dans le clone", "titreCarte"))
        c.addWidget(_label(
            "Copie vos applis, vos photos et vos documents. Refaites-le quand vous voulez : seules les "
            "nouveautés sont copiées.", "discret"))
        c.addStretch(1)
        ligne = QHBoxLayout()
        ligne.addWidget(self._bouton("Choisir quoi copier →", lambda: self.menu.setCurrentRow(1),
                                     principal=True, pendant_tache=True))
        ligne.addStretch(1)
        c.addLayout(ligne)
        grille.addWidget(carte, 1, 1)
        grille.setColumnStretch(0, 1)
        grille.setColumnStretch(1, 1)

        d.addWidget(_label(
            "<b>À savoir :</b> les SMS et les appels restent liés à la carte SIM du téléphone (voir "
            "« SMS et appels »). Les données internes de certaines applis ne peuvent pas être copiées : "
            "il suffit de vous reconnecter à votre compte dans le clone.", "discret"))
        d.addStretch(1)
        return page

    def _page_copie(self) -> QWidget:
        page, d = self._page(
            "Copier mon téléphone",
            "Branchez votre téléphone en USB, cochez ce que vous voulez retrouver dans le clone, puis "
            "cliquez sur « Copier vers le clone ».",
        )
        corps = QHBoxLayout()
        corps.setSpacing(14)
        d.addLayout(corps, 1)

        # Applis
        groupe = QGroupBox("Applis")
        g = QVBoxLayout(groupe)
        ligne = QHBoxLayout()
        self.recherche = QLineEdit()
        self.recherche.setPlaceholderText("Rechercher une appli (nom ou identifiant)…")
        self.recherche.textChanged.connect(self._filtrer_applis)
        ligne.addWidget(self.recherche, 1)
        self.bouton_lister = self._bouton("Lire la liste du téléphone", self.lister_applis)
        ligne.addWidget(self.bouton_lister)
        g.addLayout(ligne)
        self.liste_applis = QTreeWidget()
        self.liste_applis.setHeaderLabels(["Appli", "Identifiant", "Taille", "Sur le clone"])
        self.liste_applis.setRootIsDecorated(False)
        self.liste_applis.setSelectionMode(QAbstractItemView.NoSelection)
        entete = self.liste_applis.header()
        entete.setSectionResizeMode(0, QHeaderView.Stretch)
        entete.setSectionResizeMode(1, QHeaderView.Interactive)
        entete.resizeSection(1, 125)
        entete.setStretchLastSection(False)
        entete.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        entete.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.liste_applis.itemChanged.connect(lambda *_: self._compter_selection())
        g.addWidget(self.liste_applis, 1)
        ligne = QHBoxLayout()
        ligne.addWidget(self._bouton("Tout cocher", lambda: self._cocher_tout(True), pendant_tache=True))
        ligne.addWidget(self._bouton("Tout décocher", lambda: self._cocher_tout(False), pendant_tache=True))
        ligne.addStretch(1)
        g.addLayout(ligne)
        self.compte_applis = _label("", "discret")
        g.addWidget(self.compte_applis)
        corps.addWidget(groupe, 5)

        # Fichiers
        groupe = QGroupBox("Fichiers")
        g = QVBoxLayout(groupe)
        self.cases_dossiers: dict[str, QCheckBox] = {}
        choisis = self.reglages.value("dossiers", None)
        for libelle, dossier in clonage.DOSSIERS:
            case = QCheckBox(libelle)
            case.setChecked(dossier in choisis if isinstance(choisis, list) else dossier != "Music")
            case.setToolTip(f"Dossier « {dossier} » du téléphone")
            self.cases_dossiers[dossier] = case
            g.addWidget(case)
        g.addSpacing(8)
        g.addWidget(_label(
            "Une copie de ces fichiers est aussi gardée sur le PC : elle vous sert de sauvegarde.", "discret"))
        g.addWidget(self._bouton("Ouvrir la copie sur le PC",
                                 lambda: chemins.ouvrir_dans_explorateur(self._dossier_copie()),
                                 pendant_tache=True))
        g.addStretch(1)
        groupe.setMaximumWidth(300)
        corps.addWidget(groupe, 2)

        ligne = QHBoxLayout()
        self.etat_copie = _label("", "discret")
        ligne.addWidget(self.etat_copie, 1)
        self.bouton_copier = self._bouton("Copier vers le clone", self.copier, principal=True)
        ligne.addWidget(self.bouton_copier)
        d.addLayout(ligne)
        return page

    def _page_sms(self) -> QWidget:
        page, d = self._page(
            "SMS et appels depuis le PC",
            "Les SMS et les appels passent par la carte SIM, qui reste dans votre téléphone : le clone ne "
            "peut donc pas les gérer seul. Deux outils gratuits permettent de les faire depuis le PC, "
            "à condition que le téléphone soit allumé (il peut rester dans une autre pièce).",
        )
        carte, c = _carte()
        c.addWidget(_label("💬 SMS : Google Messages pour le web", "titreCarte"))
        c.addWidget(_label(
            "Fonctionne <b>par internet, sans limite de distance</b> : le téléphone peut être chez vous "
            "pendant que vous êtes ailleurs, tant qu'il est allumé et connecté.<br>"
            "1. Sur le téléphone, ouvrez l'appli <b>Messages</b> de Google (c'est celle par défaut sur la "
            "plupart des Android ; sinon installez-la depuis le Play Store).<br>"
            "2. Touchez votre photo de profil → <b>Associer un appareil</b> (ou « Messages pour le web »).<br>"
            "3. Cliquez ci-dessous, puis scannez le QR code affiché sur le PC avec le téléphone."))
        ligne = QHBoxLayout()
        ligne.addWidget(self._bouton("Ouvrir Google Messages pour le web",
                                     lambda: webbrowser.open("https://messages.google.com/web"),
                                     principal=True, pendant_tache=True))
        ligne.addStretch(1)
        c.addLayout(ligne)
        d.addWidget(carte)

        carte, c = _carte()
        c.addWidget(_label("📞 Appels et SMS : Lien avec Windows (Phone Link)", "titreCarte"))
        c.addWidget(_label(
            "Déjà présent dans Windows 10 et 11. Les SMS passent par internet ; les <b>appels passent par "
            "le Bluetooth</b> : portée d'environ 10 mètres, souvent suffisante pour la pièce d'à côté.<br>"
            "1. Cliquez ci-dessous et choisissez <b>Android</b>.<br>"
            "2. Sur le téléphone, installez ou ouvrez <b>Lien avec Windows</b> (déjà intégré sur les "
            "Samsung et Honor) et scannez le QR code.<br>"
            "3. Pour les appels, acceptez l'association Bluetooth proposée (le PC doit avoir le Bluetooth)."))
        ligne = QHBoxLayout()
        ligne.addWidget(self._bouton("Ouvrir Lien avec Windows", self._ouvrir_lien_windows,
                                     principal=True, pendant_tache=True))
        ligne.addStretch(1)
        c.addLayout(ligne)
        d.addWidget(carte)

        d.addWidget(_label(
            "<b>Vos messageries par internet</b> (WhatsApp, Messenger, Instagram, Telegram, Signal…) "
            "fonctionnent, elles, directement dans le clone ou sur le PC, même téléphone éteint. "
            "Pour WhatsApp, utilisez <b>« Appareils connectés »</b> (WhatsApp pour Windows ou web.whatsapp.com) "
            "plutôt que de vous connecter dans le clone : WhatsApp n'accepte qu'un seul téléphone par numéro.",
            "discret"))
        d.addStretch(1)
        return page

    def _page_aide(self) -> QWidget:
        page, d = self._page("Aide")
        texte = QTextBrowser()
        texte.setOpenExternalLinks(True)
        texte.setStyleSheet("QTextBrowser { background: #ffffff; border: 1px solid #dde3ec; "
                            "border-radius: 10px; padding: 10px; }")
        texte.setHtml(AIDE_HTML.format(dossier=chemins.dossier_donnees(), version=__version__))
        d.addWidget(texte, 1)
        return page

    def _panneau_tache(self) -> QWidget:
        cadre = QFrame()
        cadre.setObjectName("panneauTache")
        d = QVBoxLayout(cadre)
        d.setContentsMargins(20, 10, 20, 10)
        ligne = QHBoxLayout()
        self.texte_etape = _label("Prêt.", retour_ligne=False)
        self.texte_etape.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        ligne.addWidget(self.texte_etape, 1)
        bouton_fichier = QPushButton("Journal technique")
        bouton_fichier.setToolTip("Ouvre le fichier où sont notées les commandes envoyées au téléphone "
                                  "(utile pour signaler un problème).")
        bouton_fichier.clicked.connect(self._ouvrir_journal_technique)
        ligne.addWidget(bouton_fichier)
        self.bouton_journal = QPushButton("Détails")
        self.bouton_journal.setCheckable(True)
        ligne.addWidget(self.bouton_journal)
        self.bouton_annuler = QPushButton("Annuler")
        self.bouton_annuler.clicked.connect(self.annuler_tache)
        self.bouton_annuler.hide()
        ligne.addWidget(self.bouton_annuler)
        d.addLayout(ligne)
        self.barre = QProgressBar()
        self.barre.hide()
        d.addWidget(self.barre)
        self.journal = QPlainTextEdit()
        self.journal.setReadOnly(True)
        self.journal.setMaximumBlockCount(2000)
        self.journal.setFixedHeight(130)
        self.journal.hide()
        self.bouton_journal.toggled.connect(self.journal.setVisible)
        d.addWidget(self.journal)
        return cadre

    def _ouvrir_journal_technique(self) -> None:
        journal = chemins.dossier_donnees() / "journal-adb.txt"
        if not journal.exists():
            journal.write_text("", encoding="utf-8")
        chemins.ouvrir_dans_explorateur(journal)

    def _changer_page(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        if index == 1 and not self.applis and self.telephone and self.telephone.pret and not self._tache:
            self.lister_applis()

    # ------------------------------------------------------------- tâches

    def lancer(self, fonction: Callable[[Rapport], Any], apres: Callable[[Any], None] | None = None,
               titre: str = "Travail en cours…") -> None:
        if self._tache is not None:
            QMessageBox.information(self, NOM_APPLI, "Une opération est déjà en cours, patientez un instant.")
            return
        tache = Tache(fonction, self)
        self._tache = tache
        s = tache.signaux
        s.etape.connect(self._afficher_etape)
        s.progression.connect(self._afficher_progression)
        s.journal.connect(self._ecrire_journal)
        s.fini.connect(lambda resultat: self._fin_tache(apres, resultat))
        s.erreur.connect(self._erreur_tache)
        s.annulee.connect(lambda: self._fin_tache(None, None, "Opération annulée."))
        self._afficher_etape(titre)
        self.barre.setRange(0, 0)
        self.barre.show()
        self.bouton_annuler.show()
        self._activer_actions(False)
        tache.start()

    def _activer_actions(self, actif: bool) -> None:
        for bouton in self.boutons_actions:
            bouton.setEnabled(actif)
        if actif:
            self.actualiser_installation()
            self._actualiser_boutons()

    def _afficher_etape(self, texte: str) -> None:
        self.texte_etape.setText(texte)
        self._ecrire_journal(texte)

    def _afficher_progression(self, fait: float, total: float) -> None:
        if total <= 0:
            self.barre.setRange(0, 0)
            self._suivi_progression = None
            return
        ratio = min(fait, total) / total
        maintenant = time.monotonic()
        suivi = getattr(self, "_suivi_progression", None)
        if suivi is None or suivi[1] != total or ratio < suivi[2]:
            suivi = (maintenant, total, ratio)  # nouvelle étape : on repart de zéro
            self._suivi_progression = suivi
        texte = f"{ratio:.0%}".replace("%", " %")
        ecoule = maintenant - suivi[0]
        avance = ratio - suivi[2]
        if ecoule > 5 and avance > 0.02 and ratio < 1:
            restant = ecoule * (1 - ratio) / avance
            if restant >= 90:
                texte += f" — environ {round(restant / 60)} min restantes"
            else:
                texte += f" — moins de {max(10, int(restant // 10 * 10 + 10))} s"
        self.barre.setRange(0, 1000)
        self.barre.setValue(int(ratio * 1000))
        self.barre.setFormat(texte)

    def _ecrire_journal(self, texte: str) -> None:
        self.journal.appendPlainText(texte)

    def _fin_tache(self, apres: Callable[[Any], None] | None, resultat: Any, message: str = "Prêt.") -> None:
        tache = self._tache
        self._tache = None
        if tache is not None:
            tache.wait(2000)
        self.barre.hide()
        self.bouton_annuler.hide()
        self.texte_etape.setText(message)
        self._activer_actions(True)
        if apres is not None:
            apres(resultat)

    def _erreur_tache(self, message: str) -> None:
        self._fin_tache(None, None, "Une erreur s'est produite.")
        self._ecrire_journal("ERREUR : " + message)
        QMessageBox.warning(self, NOM_APPLI, message)

    def annuler_tache(self) -> None:
        if self._tache is not None:
            self._tache.annuler()
            self.texte_etape.setText("Annulation en cours…")

    # ------------------------------------------------- détection périodique

    def detecter(self) -> None:
        if self._detection is not None or not depot_android.adb_installe():
            return

        def chercher(_: Rapport) -> list[adb.Appareil]:
            return adb.appareils()

        tache = Tache(chercher, self)
        tache.finished.connect(tache.deleteLater)
        self._detection = tache
        tache.signaux.fini.connect(self._appareils_detectes)
        tache.signaux.erreur.connect(lambda _m: self._appareils_detectes(None))
        tache.start()

    def _appareils_detectes(self, appareils: list[adb.Appareil] | None) -> None:
        if self._detection is not None:
            self._detection.wait(1000)
        self._detection = None
        appareils = appareils or []
        telephones = [a for a in appareils if not a.est_clone]
        prets = [a for a in telephones if a.pret]
        ancien = self.telephone.serie if self.telephone and self.telephone.pret else None
        self.telephone = prets[0] if prets else (telephones[0] if telephones else None)
        clones = [a for a in appareils if a.est_clone and a.pret]
        self.serie_clone = clones[0].serie if clones else None

        if self.telephone is None:
            self.etat_telephone.setText("Aucun téléphone branché")
            _changer_style(self.etat_telephone, "etatNeutre")
            self.detail_telephone.setText(
                "Branchez-le avec un câble USB et activez le « Débogage USB » (voir l'aide).")
        elif self.telephone.etat == "unauthorized":
            self.etat_telephone.setText("En attente de votre autorisation")
            _changer_style(self.etat_telephone, "etatAttention")
            self.detail_telephone.setText(
                "Sur l'écran du téléphone, touchez « Autoriser » (cochez « Toujours autoriser cet ordinateur »).")
        elif not self.telephone.pret:
            self.etat_telephone.setText(f"Connexion en cours ({self.telephone.etat})…")
            _changer_style(self.etat_telephone, "etatAttention")
            self.detail_telephone.setText("Si cela dure, débranchez puis rebranchez le câble.")
        else:
            self.etat_telephone.setText(f"✓ {self.telephone.nom} connecté")
            _changer_style(self.etat_telephone, "etatOk")
            self.detail_telephone.setText("Prêt à être copié.")
        if self.serie_clone:
            self.etat_clone.setText("✓ Démarré")
            _changer_style(self.etat_clone, "etatOk")
        else:
            self.etat_clone.setText("Arrêté")
            _changer_style(self.etat_clone, "etatNeutre")
        nouveau = self.telephone.serie if self.telephone and self.telephone.pret else None
        if nouveau != ancien:
            self.applis = []
            self._remplir_applis()
            if nouveau and self.pages.currentIndex() == 1 and self._tache is None:
                self.lister_applis()
        self._actualiser_boutons()

    def _actualiser_boutons(self) -> None:
        if self._tache is not None:
            return
        installe = depot_android.clone_installe()
        telephone_pret = bool(self.telephone and self.telephone.pret)
        self.bouton_demarrer.setEnabled(installe and not self.serie_clone)
        self.bouton_arreter.setEnabled(bool(self.serie_clone))
        self.bouton_lister.setEnabled(telephone_pret)
        self.bouton_copier.setEnabled(installe and telephone_pret)
        if not installe:
            self.etat_copie.setText("Installez d'abord l'Android du PC (page Accueil, étape ①).")
        elif not telephone_pret:
            self.etat_copie.setText("Branchez votre téléphone et autorisez l'ordinateur.")
        else:
            self.etat_copie.setText(f"Téléphone : {self.telephone.nom}. "  # type: ignore[union-attr]
                                    + ("Le clone est démarré." if self.serie_clone
                                       else "Le clone sera démarré automatiquement."))

    # --------------------------------------------------------- installation

    def actualiser_installation(self) -> None:
        if depot_android.clone_installe():
            self.etat_installation.setText("✓ Installé")
            _changer_style(self.etat_installation, "etatOk")
            self.detail_installation.setText(f"Dossier : {chemins.dossier_donnees()}")
            self.bouton_installer.setText("Réparer l'installation")
            self.bouton_installer.setObjectName("")
        else:
            self.etat_installation.setText("Pas encore installé")
            _changer_style(self.etat_installation, "etatAttention")
            self.detail_installation.setText(
                "Environ 2 Go à télécharger une seule fois (émulateur Android officiel de Google).")
            self.bouton_installer.setText("Installer")
            self.bouton_installer.setObjectName("principal")
            if not depot_android.adb_installe():
                self.etat_telephone.setText("En attente de l'installation")
                _changer_style(self.etat_telephone, "etatNeutre")
                self.detail_telephone.setText("Le téléphone sera détecté une fois l'étape ① terminée.")
        self.bouton_installer.style().unpolish(self.bouton_installer)
        self.bouton_installer.style().polish(self.bouton_installer)

    def installer(self) -> None:
        self.lancer(depot_android.preparer_installation, self._confirmer_installation,
                    "Préparation de l'installation…")

    def _confirmer_installation(self, plan: depot_android.PlanInstallation) -> None:
        if plan.paquets:
            dialogue = DialogueLicence(plan.licence, plan.taille_totale, self)
            if dialogue.exec() != QDialog.Accepted:
                return
        self.lancer(lambda r: depot_android.installer(plan, r), self._installation_terminee,
                    "Installation…")

    def _installation_terminee(self, _resultat: Any) -> None:
        self.actualiser_installation()
        self.detecter()
        self.lancer(lambda r: emulateur.verifier_acceleration(), self._resultat_acceleration,
                    "Vérification de la virtualisation du processeur…")

    def _resultat_acceleration(self, resultat: tuple[bool, str]) -> None:
        ok, message = resultat
        self._ecrire_journal(message)
        if ok:
            self.bouton_virtualisation.hide()
            QMessageBox.information(
                self, NOM_APPLI,
                "L'Android du PC est installé et prêt.\n\nÉtape suivante : branchez votre téléphone, "
                "puis cliquez sur « Démarrer le clone ».")
            return
        self.bouton_virtualisation.setVisible(chemins.est_windows())
        QMessageBox.warning(
            self, NOM_APPLI,
            "L'Android du PC est installé, mais la virtualisation du processeur n'est pas disponible : "
            "le clone ne pourra pas démarrer (ou sera très lent).\n\n"
            "Cliquez sur « Activer la virtualisation » (Windows demandera votre accord), puis redémarrez "
            "le PC. Si cela ne suffit pas, la virtualisation doit être activée dans le BIOS du PC "
            "(voir l'aide).\n\nDétail : " + (message or "aucun"))

    def activer_virtualisation(self) -> None:
        reponse = QMessageBox.question(
            self, NOM_APPLI,
            "Windows va vous demander l'autorisation d'activer la « Plateforme de l'hyperviseur Windows ».\n"
            "Il faudra ensuite redémarrer le PC. Continuer ?")
        if reponse == QMessageBox.Yes:
            self.lancer(lambda r: emulateur.activer_hyperviseur_windows(),
                        lambda _r: QMessageBox.information(
                            self, NOM_APPLI, "C'est fait. Redémarrez le PC, puis relancez Clone Téléphone."),
                        "Activation de la virtualisation…")

    # ---------------------------------------------------------------- clone

    def demarrer_clone(self) -> None:
        self.lancer(emulateur.demarrer, self._clone_demarre, "Démarrage du clone…")

    def _clone_demarre(self, serie: str) -> None:
        self.serie_clone = serie
        self.detecter()
        if not self.reglages.value("premier_demarrage_fait", False, type=bool):
            self.reglages.setValue("premier_demarrage_fait", True)
            QMessageBox.information(
                self, NOM_APPLI,
                "Le clone est démarré, dans sa propre fenêtre.\n\n"
                "Première chose à faire : dans le clone, ouvrez le Play Store et connectez-vous avec "
                "le même compte Google que sur votre téléphone. Vous retrouverez ainsi vos contacts, "
                "votre agenda, Gmail, Google Photos…\n\n"
                "Ensuite, utilisez « Copier mon téléphone » pour y mettre vos applis et vos fichiers.")

    def arreter_clone(self) -> None:
        self.lancer(lambda r: emulateur.arreter(), lambda _r: self.detecter(), "Arrêt du clone…")

    # ---------------------------------------------------------------- copie

    def lister_applis(self) -> None:
        if not (self.telephone and self.telephone.pret):
            return
        serie_tel = self.telephone.serie
        serie_clone = self.serie_clone

        def lire(rapport: Rapport) -> tuple[list[adb.Appli], dict[str, int]]:
            rapport.etape("Lecture des applis du téléphone…")
            applis = adb.applis_installees(serie_tel)
            noms = etiquettes.completer_noms(serie_tel, applis, rapport)
            for appli in applis:
                appli.nom = noms.get(appli.paquet, "")
            versions = adb.versions_installees(serie_clone) if serie_clone else {}
            return applis, versions

        self.lancer(lire, self._applis_lues, "Lecture des applis du téléphone…")

    def _applis_lues(self, resultat: tuple[list[adb.Appli], dict[str, int]]) -> None:
        self.applis, self.versions_clone = resultat
        self._remplir_applis()

    def _remplir_applis(self) -> None:
        decochees = set(self.reglages.value("applis_decochees", [], type=list) or [])
        deja_vues = set(self.reglages.value("applis_vues", [], type=list) or [])
        self.liste_applis.blockSignals(True)
        self.liste_applis.clear()
        for appli in sorted(self.applis, key=lambda a: (a.nom or nom_appli(a.paquet)).lower()):
            element = QTreeWidgetItem([appli.nom or nom_appli(appli.paquet), appli.paquet,
                                       chemins.taille_lisible(appli.taille), self._etat_sur_clone(appli)])
            element.setToolTip(0, appli.paquet)
            element.setData(0, Qt.UserRole, appli.paquet)
            element.setFlags(element.flags() | Qt.ItemIsUserCheckable)
            if appli.paquet in deja_vues:
                coche = appli.paquet not in decochees
            else:  # nouvelle appli : cochée, sauf si elle vient du fabricant ou de Google
                coche = not clonage.est_appli_fabricant(appli.paquet)
            element.setCheckState(0, Qt.Checked if coche else Qt.Unchecked)
            element.setTextAlignment(2, Qt.AlignRight | Qt.AlignVCenter)
            element.setForeground(1, QBrush(QColor("#5a6575")))
            self.liste_applis.addTopLevelItem(element)
        self.liste_applis.blockSignals(False)
        self._filtrer_applis(self.recherche.text())
        self._compter_selection()

    def _etat_sur_clone(self, appli: adb.Appli) -> str:
        if not self.serie_clone and not self.versions_clone:
            return "—"
        if appli.paquet not in self.versions_clone:
            return "à copier"
        if clonage.a_copier(appli, self.versions_clone):
            return "mise à jour"
        return "✓ déjà là"

    def _filtrer_applis(self, texte: str) -> None:
        texte = texte.strip().lower()
        for i in range(self.liste_applis.topLevelItemCount()):
            element = self.liste_applis.topLevelItem(i)
            visible = not texte or texte in element.text(0).lower() or texte in element.toolTip(0).lower()
            element.setHidden(not visible)

    def _cocher_tout(self, coche: bool) -> None:
        for i in range(self.liste_applis.topLevelItemCount()):
            element = self.liste_applis.topLevelItem(i)
            if not element.isHidden():
                element.setCheckState(0, Qt.Checked if coche else Qt.Unchecked)

    def _paquets_coches(self) -> list[str]:
        resultat = []
        for i in range(self.liste_applis.topLevelItemCount()):
            element = self.liste_applis.topLevelItem(i)
            if element.checkState(0) == Qt.Checked:
                resultat.append(element.data(0, Qt.UserRole))
        return resultat

    def _compter_selection(self) -> None:
        total = self.liste_applis.topLevelItemCount()
        if not total:
            self.compte_applis.setText("Aucune liste (téléphone non lu)" if not self.applis else "")
            return
        coches = set(self._paquets_coches())
        taille = sum(a.taille for a in self.applis if a.paquet in coches)
        self.compte_applis.setText(f"{len(coches)} / {total} applis cochées ({chemins.taille_lisible(taille)})")

    def _dossier_copie(self):
        dossier = chemins.dossier_copie_fichiers()
        dossier.mkdir(parents=True, exist_ok=True)
        return dossier

    def copier(self) -> None:
        if not (self.telephone and self.telephone.pret):
            QMessageBox.information(self, NOM_APPLI, "Branchez d'abord votre téléphone.")
            return
        coches = set(self._paquets_coches())
        applis = [a for a in self.applis if a.paquet in coches]
        dossiers = [d for d, case in self.cases_dossiers.items() if case.isChecked()]
        self.reglages.setValue("dossiers", dossiers)
        if self.applis:
            self.reglages.setValue("applis_decochees", [a.paquet for a in self.applis if a.paquet not in coches])
            self.reglages.setValue("applis_vues", [a.paquet for a in self.applis])
        if not applis and not dossiers:
            if not self.applis:
                QMessageBox.information(self, NOM_APPLI, "Cliquez d'abord sur « Lire la liste du téléphone », "
                                        "ou cochez des fichiers à copier.")
            else:
                QMessageBox.information(self, NOM_APPLI, "Cochez au moins une appli ou un type de fichiers.")
            return
        serie_tel = self.telephone.serie

        def travail(rapport: Rapport) -> str:
            serie_clone = emulateur.demarrer(rapport)
            messages = []
            if applis:
                bilan = clonage.copier_applis(serie_tel, serie_clone, applis, rapport)
                messages.append("📱 Applis\n" + bilan.resume("appli(s)"))
            if dossiers:
                bilan = clonage.copier_fichiers(serie_tel, serie_clone, dossiers, rapport)
                messages.append("🖼 Fichiers\n" + bilan.resume("fichier(s)"))
            rapport.etape("Copie terminée.")
            return "\n\n".join(messages)

        self.lancer(travail, self._copie_terminee, "Copie vers le clone…")

    def _copie_terminee(self, resume: str) -> None:
        self._ecrire_journal(resume)
        self.texte_etape.setText("Copie terminée.")
        self.detecter()
        QMessageBox.information(
            self, "Copie terminée",
            resume + "\n\nOuvrez les applis copiées dans le clone et reconnectez-vous à vos comptes si besoin.")
        if self.telephone and self.telephone.pret:
            self.lister_applis()

    def _ouvrir_lien_windows(self) -> None:
        if chemins.est_windows():
            import subprocess
            subprocess.Popen(["explorer.exe", r"shell:AppsFolder\Microsoft.YourPhone_8wekyb3d8bbwe!App"])
        else:
            webbrowser.open("https://www.microsoft.com/fr-fr/windows/sync-across-your-devices")

    def closeEvent(self, event) -> None:  # noqa: N802 (nom imposé par Qt)
        if self._tache is not None:
            reponse = QMessageBox.question(
                self, NOM_APPLI, "Une opération est en cours. Voulez-vous vraiment quitter ?")
            if reponse != QMessageBox.Yes:
                event.ignore()
                return
            self._tache.annuler()
            self._tache.wait(5000)
        if self._detection is not None:
            self._detection.wait(3000)
        event.accept()


AIDE_HTML = """
<h2>1. Préparer votre téléphone (une seule fois)</h2>
<p>Pour que le PC puisse lire votre téléphone, il faut activer le <b>débogage USB</b> :</p>
<ol>
<li>Ouvrez <b>Paramètres</b> → <b>À propos du téléphone</b> (sur Samsung : « Informations sur le logiciel »).</li>
<li>Touchez <b>7 fois</b> la ligne <b>Numéro de build</b> (ou « Numéro de version »). Un message indique
que vous êtes « développeur ».</li>
<li>Revenez dans <b>Paramètres</b> → <b>Système</b> → <b>Options pour les développeurs</b>
(sur Samsung, elles sont tout en bas des Paramètres).</li>
<li>Activez <b>Débogage USB</b>.</li>
<li>Branchez le téléphone au PC avec un câble USB <i>qui transfère les données</i> (certains câbles ne
font que charger). Sur le téléphone, touchez <b>Autoriser</b> et cochez « Toujours autoriser cet ordinateur ».</li>
</ol>

<h2>2. Installer et démarrer le clone</h2>
<ol>
<li>Page <b>Accueil</b> → <b>Installer</b> : environ 2 Go sont téléchargés une seule fois.</li>
<li><b>Démarrer le clone</b> : une fenêtre Android s'ouvre. Le premier démarrage prend quelques minutes.</li>
<li>Dans le clone, ouvrez le <b>Play Store</b> et connectez-vous avec <b>votre compte Google</b> : vos
contacts, agenda, Gmail, Google Photos, Drive… reviennent automatiquement.</li>
<li>Page <b>Copier mon téléphone</b> : cochez les applis et les fichiers, puis <b>Copier vers le clone</b>.</li>
</ol>
<p>Dans la fenêtre du clone : la souris remplace le doigt, la molette fait défiler, le clavier du PC
fonctionne pour écrire. La barre d'outils à droite de la fenêtre permet de tourner l'écran, régler le son,
faire une capture… Vous pouvez aussi <b>glisser un fichier</b> du PC sur la fenêtre du clone pour l'y copier.</p>

<h2>3. Si le clone ne démarre pas</h2>
<p>L'émulateur a besoin de la <b>virtualisation du processeur</b> :</p>
<ul>
<li>Cliquez sur <b>Activer la virtualisation</b> (page Accueil) puis redémarrez le PC. Cela active la
« Plateforme de l'hyperviseur Windows ».</li>
<li>Si cela ne suffit pas, activez la virtualisation dans le <b>BIOS/UEFI</b> du PC (option nommée
« Intel VT-x », « Intel Virtualization Technology », « SVM » ou « AMD-V »). On y accède en appuyant sur
F2, F10, Suppr ou Échap au démarrage du PC, selon la marque.</li>
<li>Il faut au minimum 8 Go de mémoire vive dans le PC pour un clone confortable.</li>
<li>Bouton <b>Détails</b> en bas de la fenêtre : affiche les messages techniques en cas de problème.</li>
</ul>

<h2>4. Ce qui est copié… et ce qui ne l'est pas</h2>
<ul>
<li>✅ Les applis que vous avez installées, vos photos, vidéos, téléchargements, documents, musique.</li>
<li>✅ Tout ce qui est lié à votre compte Google ou au compte de chaque appli (il suffit de se reconnecter).</li>
<li>❌ Les données internes des applis qui ne sont pas sauvegardées en ligne : Android les protège,
aucun logiciel ne peut les lire sans « rooter » le téléphone.</li>
<li>❌ Les SMS et les appels : ils dépendent de la carte SIM (voir la page « SMS et appels »).</li>
<li>⚠️ Les applis bancaires refusent souvent de fonctionner sur un émulateur, par sécurité.</li>
<li>⚠️ Le clone est une copie à un instant donné : refaites une copie pour ajouter les nouveautés
(seul ce qui a changé est transféré).</li>
</ul>

<h2>5. Où sont mes fichiers ?</h2>
<p>Tout est rangé dans : <b>{dossier}</b><br>
Le sous-dossier <b>copie</b> contient une sauvegarde de vos photos, documents et applis.
Pour tout supprimer, désinstallez le logiciel puis supprimez ce dossier.</p>

<p style="color:#4a5568">Clone Téléphone version {version}. L'émulateur et le système Android sont
fournis par Google (licence du SDK Android).</p>
"""
