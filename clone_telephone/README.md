# Clone Téléphone (Windows)

Logiciel Windows qui **copie votre téléphone Android dans un Android qui tourne sur le PC**.
Le clone s'ouvre dans une fenêtre et se pilote à la souris et au clavier. Il fonctionne
**même quand le téléphone est éteint**.

## Télécharger

Les fichiers sont fabriqués automatiquement et publiés dans la page **Releases** du dépôt
(version `clone-telephone-v…`) :

- `CloneTelephone-Installation-<version>.exe` : l'installateur (recommandé) ;
- `CloneTelephone-portable-<version>.zip` : la version sans installation.

Windows peut afficher « Windows a protégé votre ordinateur », car le logiciel n'est pas
signé. Cliquez sur **Informations complémentaires**, puis sur **Exécuter quand même**.

## Comment ça marche

1. **Installer l'Android du PC** : le logiciel télécharge depuis les serveurs de Google
   l'émulateur Android officiel et un système Android 14 avec le Play Store (environ 2 Go,
   une seule fois). Pas besoin d'Android Studio ni de Java.
2. **Brancher le téléphone** en USB avec le « Débogage USB » activé. La marche à suivre
   est dans la page Aide du logiciel.
3. **Démarrer le clone** et s'y connecter avec son compte Google : contacts, agenda,
   Gmail, Photos et Drive reviennent.
4. **Copier le téléphone** : vous cochez les applis et les dossiers (photos, vidéos,
   téléchargements, documents, médias WhatsApp…). Les copies suivantes ne transfèrent
   que les nouveautés. Une copie des fichiers reste sur le PC et sert de sauvegarde.

### Limites (imposées par Android, pas par le logiciel)

- Les **données internes des applis** qui ne sont pas sauvegardées en ligne ne peuvent
  pas être lues sans « rooter » le téléphone : il faut se reconnecter dans chaque appli.
- Les **SMS et appels** dépendent de la carte SIM. Pour les faire depuis le PC, utilisez
  Google Messages pour le web ou Lien avec Windows (expliqués dans la page « SMS et
  appels »). Le téléphone doit alors être allumé, mais il peut rester dans une autre pièce.
- Les **applis bancaires** refusent souvent de tourner dans un émulateur.
- **WhatsApp** : utilisez « Appareils connectés » (WhatsApp pour Windows) plutôt que de
  le réinstaller dans le clone, car un numéro ne peut être actif que sur un seul téléphone.

### Configuration conseillée

Windows 10 ou 11 en 64 bits, 8 Go de mémoire vive, 15 Go d'espace libre, virtualisation
du processeur activée. Le logiciel propose d'activer la « Plateforme de l'hyperviseur
Windows » si elle manque.

## Pour les développeurs

```bash
cd clone_telephone
python -m pip install -r requirements.txt
python -m clone            # lance le logiciel
python -m pytest -q tests  # tests (adb est simulé, aucun téléphone requis)
```

Organisation du code :

| Fichier | Rôle |
|---|---|
| `clone/depot_android.py` | lecture des catalogues Google, téléchargement vérifié (SHA-1, reprise), création du téléphone virtuel |
| `clone/emulateur.py` | démarrage et arrêt du clone, vérification de la virtualisation |
| `clone/adb.py` | dialogue avec les appareils : liste, applis, fichiers |
| `clone/clonage.py` | copie incrémentale des applis (y compris les APK en plusieurs morceaux) et des fichiers |
| `clone/fenetre.py` | interface (PySide6) |

Toutes les données vont dans `%LOCALAPPDATA%\CloneTelephone` (la variable
`CLONE_TELEPHONE_DOSSIER` permet de changer ce dossier). Le logiciel marche aussi sous
Linux, ce qui sert pour le développement.

Le programme Windows est fabriqué par `.github/workflows/clone-telephone-windows.yml` :
tests, PyInstaller, vérification que le `.exe` démarre, installateur Inno Setup, puis
publication dans Releases. Pour une nouvelle version, augmentez `__version__` dans
`clone/__init__.py`.
