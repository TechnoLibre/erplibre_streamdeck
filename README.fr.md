
# ERPLibre Stream Deck

Le programme du deck d'ERPLibre Home pour l'Elgato Stream Deck : un petit
noyau qui fait tourner des pages de plugins (accessibilité, Bluetooth,
son, dispositions de fenêtres, tuilage, minuteurs, sessions Claude et
mpv, terminaux TODO, fenêtres de terminal, traducteur vocal, ressources
du poste), le contrôleur classique, le
verrou du deck qui ne laisse qu'un programme à la fois ouvrir le deck, et
le traducteur. Chaque programme s'adapte au modèle branché (Mini,
Original, MK.2, XL, Plus, Neo) par `deck.key_layout()`.

Il tourne seul, et ERPLibre le clone dans `script/stream_deck/deck/`
(voir [Dans ERPLibre](#dans-erplibre)). `CONTRACT.md` dit ce dont ERPLibre
et l'extension GNOME dépendent.

## Installer

La bibliothèque Stream Deck parle au deck par hidapi, et le deck demande
une règle udev pour s'ouvrir sans root ; `wmctrl` sert la touche 3 du
contrôleur. Dans ERPLibre, sauter ce bloc : `install_erplibre_home.sh
--stream-deck` installe les mêmes paquets et gère sa propre règle,
`70-streamdeck.rules`, qui démarre aussi le service du deck quand un deck
est branché. Seul, sur Debian et Ubuntu, la règle va dans un fichier à
son propre nom, que l'installateur d'ERPLibre n'écrase ni ne retire :


```bash
sudo apt install -y libudev-dev libusb-1.0-0-dev libhidapi-libusb0 python3-venv wmctrl
sudo tee /etc/udev/rules.d/70-streamdeck-standalone.rules << 'RULES'
SUBSYSTEM=="usb", ATTRS{idVendor}=="0fd9", TAG+="uaccess"
KERNEL=="hidraw*", ATTRS{idVendor}=="0fd9", TAG+="uaccess"
RULES
sudo udevadm control --reload-rules && sudo udevadm trigger
```

Puis cloner le dépôt et installer ses paquets dans un venv ; chaque
commande plus bas se lance depuis la racine du dépôt, sous ce venv :


```bash
git clone https://github.com/TechnoLibre/erplibre_streamdeck.git
cd erplibre_streamdeck
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python erplibre_streamdeck
```


## Contrôleur

### erplibre_controller.py

Contrôleur principal du Stream Deck pour ERPLibre. Gère les boutons physiques avec des actions assignées :

| Bouton | Action |
|--------|--------|
| 0 | Lance le `todo.py` d'ERPLibre (CLI interactif), dans ERPLibre |
| 1 | Luminosité + |
| 2 | Luminosité - |
| 3 | Lance `keyboard_talk.py` (automatisation clavier) |
| 4 | Reset du Stream Deck |
| 5 | Cycle mode d'affichage : Animation → Big image → Webcam |

Supporte le Stream Deck Plus (touchscreen, dials), la détection USB hotplug (pyudev), et les animations GIF. `-h` et `--help` affichent l'usage et les codes de sortie (1 : le pilote ne peut sonder, 2 : verrou du deck tenu ou option invalide, 143 : SIGTERM), puis sortent en 0 ; tout autre argument affiche l'usage sur la sortie d'erreur et sort en 2. Ni l'un ni l'autre ne prend le verrou du deck ni n'a besoin de cv2, de PIL ou de la bibliothèque Stream Deck.


```bash
python erplibre_controller.py
python erplibre_controller.py --help
```


### keyboard_talk.py

Script d'automatisation clavier, touche 3 du contrôleur. Utilise `wmctrl` pour cibler une fenêtre terminal, puis envoie une séquence de touches automatisée via la librairie `keyboard`, sous `sudo`.


## Programme du deck

`erplibre_streamdeck/` est le programme du deck d'ERPLibre Home (`DECK_PROGRAM=tiler`, `make streamdeck_erplibre` dans ERPLibre). C'est un paquet lancé comme un répertoire : un petit noyau possède le deck, le verrou, le flash, l'écran d'accueil et la distribution des touches, et chaque fonction est un plugin.


```bash
python erplibre_streamdeck
python erplibre_streamdeck --list-plugins
python erplibre_streamdeck --catalog
python erplibre_streamdeck --help
```


`--list-plugins` affiche ce que le chargeur trouve (une ligne par plugin : `active`, `off`, `replaced by user` ou `refused` avec sa raison ; `unreadable` pour un répertoire de plugins illisible) sans ouvrir le deck ni prendre son verrou. `-h` et `--help` affichent l'usage, le fichier de réglages et les codes de sortie (2 : verrou du deck tenu ou option invalide, 3 : aucun Stream Deck à écran, 143 : SIGTERM), puis sortent en 0 ; tout autre argument affiche l'usage sur la sortie d'erreur et sort en 2. Ni l'un ni l'autre ne prend le verrou ni n'a besoin de la bibliothèque Stream Deck. `--catalog` affiche en JSON ce qu'une disposition de `keymap.json` peut nommer (voir plus bas) ; il lit les modèles de deck dans la bibliothèque Stream Deck sans ouvrir aucun deck, et ne prend pas de verrou. `--preflight` importe tous les modules et plugins qu'un démarrage importe, sans verrou ni deck, et sort en 0 quand tous s'importent : la vérification que fait un rechargement à chaud. Disposition du paquet :


```
erplibre_streamdeck/
├── __main__.py   # entry point, --help, --list-plugins / point d'entrée
├── app.py        # build(): settings, plugins, kernel / assemblage
├── kernel.py     # deck, lock, flash, loop, dispatch / noyau
├── home.py       # home screen: buttons, fixtures, tiles / accueil
├── keymap.py     # keymap.json, --catalog / disposition des touches
├── loader.py     # discovery of the plugins / découverte
├── plugin.py     # Plugin, Page, HomeButton, Fixture, TileProvider
├── context.py    # Context, the one object a plugin receives
├── alerts.py     # alert book: open problems, history / alertes
├── hot_reload.py # source watcher, SIGHUP, exec / rechargement à chaud
├── doctor_client.py  # ERPLibre's doctor, run by the deck / docteur
├── probe_log.py  # the extension's log windows / fenêtres de journal
├── paths.py, settings.py, dbus.py
├── ui/           # rendering, colours, gauges, i18n / rendu,
│                 # couleurs, jauges, i18n
└── plugins/      # a11y, bluetooth, claude_sessions, dev_reload,
                  # doctor, info, layouts, mpv_sessions, resources,
                  # sound, surveillance, tiling, timers, todo_terminals,
                  # translate, workspaces
```


### Rechargement à chaud

Le programme du deck recharge son propre code : quand un fichier `.py` de `erplibre_streamdeck/` (plugins et `ui/` compris), du répertoire de plugins de l'utilisateur, ou un module qu'il a importé de la racine du dépôt comme `deck_lock.py` ou du `script/` du dépôt ERPLibre comme `script/todo/system_resources.py` change, il attend que les fichiers soient restés immobiles 1 s, compile en mémoire les fichiers changés et importe une fois de plus le programme avec `--preflight` (tous les modules et plugins qu'un démarrage importe). Quand les deux passent, il arrête les plugins, remet le deck à zéro comme à un arrêt, et se remplace par la même commande (`os.execv`) : même PID, si bien que systemd ne voit ni arrêt ni démarrage, et le deck revient à son écran d'accueil. Quand l'une échoue, le journal dit pourquoi, une fois, et l'ancien code continue jusqu'à la modification suivante. Si le nouveau code échoue encore au démarrage, le processus ne sort pas : il journalise l'erreur, laisse le deck éteint et recharge dès qu'un fichier corrigé s'est stabilisé. `__pycache__`, les fichiers qui commencent par `.` et les autres suffixes sont ignorés ; les fichiers de données comme `settings.json` et `keymap.json` ne sont pas surveillés.

SIGHUP fait de même après avoir vérifié tous les fichiers surveillés, si bien que le service se recharge par :

```bash
systemctl --user reload erplibre-home-streamdeck.service
```

`ERPLIBRE_STREAMDECK_HOT_RELOAD=0` (ou `off`, `false`, `no`) dans l'environnement du programme coupe la surveillance des fichiers ; SIGHUP recharge toujours. Tant qu'aucun deck n'est branché, un rechargement attend le retour du deck. Le contrôleur n'a pas de rechargement à chaud : il répond à SIGHUP par une ligne sur la sortie d'erreur et continue.


### Couper des plugins

Le réglage `DECK_PLUGINS_OFF` de `$XDG_CONFIG_HOME/erplibre-home/streamdeck.conf` est une liste d'identifiants de plugins, séparés par des virgules, qui ne sont pas importés. Dans ERPLibre, le régler depuis TODO › ERPLibre Home › Plugins on/off, ou à la main ; le deck le lit par la bibliothèque de réglages d'ERPLibre (voir [Dans ERPLibre](#dans-erplibre)), si bien que seul, il importe tous les plugins. Un plugin qui lève à l'import, n'a pas de `PLUGIN`, déclare un autre `api` que `PLUGIN_API`, prend un identifiant de page déjà pris ou échoue dans `setup` est refusé et les autres continuent ; le journal nomme le plugin et la raison.


```
DECK_PLUGINS_OFF=bluetooth,translate
```


### Page Ressources

Le bouton d'accueil RESS ouvre les jauges du poste, et montre la part du processeur en jauge du style choisi par JAUGE, avec son icône jusqu'à la première lecture. La touche 0 est RETOUR, la dernière JAUGE, et chaque touche entre les deux montre une métrique, dans cet ordre : processeur, mémoire, chaque disque, l'interface réseau de la route par défaut, les entrées-sorties de chaque disque, température du processeur, carte graphique, sa mémoire, sa température, connectivité Internet, descripteurs de fichiers ouverts (FD), profil d'énergie, swap, puissance de la carte graphique. Une jauge se remplit entre les bornes de sa métrique : vert sous 60 %, orange sous 85 %, rouge au-delà ; une température se mesure à sa limite critique, le réseau à la vitesse du lien ou, quand le lien ne la dit pas, au plus haut débit vu récemment. Une carte Intel, qui ne publie à l'utilisateur ni sa charge ni sa température, montre sa fréquence rapportée à son maximum, « GPU MHz ». Une métrique que le poste n'a pas ne prend aucune touche ; une qu'il a mais ne lit pas cette fois est une jauge grise N/D. Quand les métriques dépassent les touches, celle d'avant JAUGE est PLUS : elle montre les suivantes, et après la dernière la première de nouveau. Une jauge dont l'appui ouvre quelque chose porte un triangle blanc dans son coin supérieur droit ; une jauge sans lui ne fait que montrer sa valeur.

FD est le processus de l'utilisateur du deck le plus proche de sa limite de fichiers ouverts : sa part de la limite soft `Max open files` de `/proc/<pid>/limits`, avec son nom sous l'étiquette ; il ne lit pas les processus des autres comptes, et n'a donc pas besoin de sudo. Il passe à l'orange dès 60 % et au rouge dès 80 %, quand le processus devrait recevoir une limite plus haute. Seul un FD rouge prend un appui : il ouvre TODO dans un terminal sur la limite de ce processus, `script/todo/todo.py fd-limit <pid>` par le python du venv d'outillage du checkout ERPLibre (`./script/todo/source_todo.sh fd-limit <pid>` tant que ce venv n'existe pas) (TODO › Execute › System › File descriptors › Limite d'un processus) ; la relever avec prlimit y demande sudo. Sous 80 % la limite a de la marge, et un FD vert, orange ou gris N/D ne fait rien.

Un appui sur CPU, RAM, un disque, une température, la swap, la carte graphique ou sa mémoire ouvre sa page de détail : RETOUR, avec le sujet dessous (CPU, RAM, TEMP, SWAP, GPU, DISQ), puis une jauge par ligne, dessinée comme les autres, PLUS quand elles ne tiennent pas. TEMP liste chaque température que le poste rapporte, la plus chaude d'abord, chacune contre sa propre limite critique ; SWAP chaque zone de swap et chaque périphérique zram, un zram qui sert de swap une seule fois, avec les données qu'il porte ; DISQ chaque disque monté ; GPU les processus qui tiennent de la mémoire graphique, lus dans le `fdinfo` de leurs fichiers DRM (seuls les processus de l'utilisateur du deck sont lisibles), plus ceux de nvidia-smi sur un poste NVIDIA. CPU et RAM listent les processus les plus actifs de tous les utilisateurs, au plus 24, par part de processeur (100 % est un cœur entier) ou par mémoire ; la dernière touche, TRI, passe de l'un à l'autre. La part du processeur se mesure entre deux lectures, elle montre donc N/D les 2 premières secondes. Les lignes sont lues toutes les 2 s tant que la page est affichée ; un appui sur une ligne ne fait rien. Quand la carte graphique intégrée n'a pas de mémoire à elle, MÉM GPU additionne la mémoire que tiennent ses clients, rapportée à la RAM.

ÉNERGIE montre le profil d'énergie actif de `powerprofilesctl`, ÉCO, ÉQUI ou PERF, sur un poste qui l'a, lu toutes les 10 s tant que la page est affichée. Un appui ouvre les profils, l'actif en surbrillance : un appui sur un autre lance `powerprofilesctl set`, montre OK et revient aux jauges, ou montre ERR avec la raison et reste ; l'actif revient simplement.

JAUGE ouvre le style de jauge : une barre verticale remplie par le bas (par défaut), un anneau, ou une fine ligne le long du bord inférieur ; le choix est `resources_gauge` dans `~/.config/erplibre-home/settings.json`.

Les métriques viennent de `script/todo/system_resources.py` d'ERPLibre, partagé avec TODO, lu toutes les 2 s tant que la page est affichée ; il ne lit que `/proc` et `/sys`. nvidia-smi (toutes les 4 s), `nmcli networking connectivity` (toutes les 30 s) et `powerprofilesctl list` (toutes les 10 s) tournent dans un fil du plugin, eux aussi seulement pendant que la page est affichée, et seulement sur un poste qui les a. Seul, sans checkout ERPLibre, la page montre CPU, RAM, DISQ et RÉS en N/D, et le journal dit pourquoi une fois.


### Page Pavage

Le bouton d'accueil TUILE ouvre une grille où chaque touche représente une case de la zone de travail de l'écran de la fenêtre active, étiquetée `colonne,ligne` à partir de `0,0`. Appuyez sur un coin, puis sur l'autre : l'extension pose la fenêtre active sur la boîte qu'ils couvrent, après l'avoir sortie du plein écran ou de la maximisation, et le deck revient à l'accueil avec OK. Sans appui pendant 5 s, la page revient seule à l'accueil ; la dernière touche compte les secondes restantes dans son coin inférieur droit, à partir de 5, et repart à chaque appui. Les touches sont rayées pour lire lignes et colonnes d'un coup d'œil : en comptant à partir de 0 comme leurs étiquettes, une ligne paire est orange, une ligne impaire bleue, et une colonne paire la teinte la plus vive de la couleur de sa ligne. La fenêtre active apparaît sur la grille en gris translucide, sur la part de chaque touche qu'elle couvre, avant le premier coin et pendant le choix du second, entourée de ce gris sur le premier coin choisi ; elle est lue chaque seconde tant que la page est affichée, par `GetFocusedWindowRect` de l'extension (son contrat 1.8), ou, avec une extension plus ancienne, par `GetFocusedWindowId`, `ListWindows` et `GetMonitorGeometry`, qui ne donnent que l'écran principal. Une fenêtre dont l'application refuse une taille aussi petite que sa boîte (une taille minimale, fréquente sur les cases étroites d'un XL ou d'un Studio) finit plus grande, gardée dans la zone de travail par l'extension. Cinq secondes sans appui ramènent à l'accueil, et les touches qu'un deck signale au-delà de sa grille, comme les points tactiles d'un Neo, ne font rien.


### Page Dispositions

Le bouton d'accueil DISPO ouvre trois emplacements de disposition de fenêtres : ENREG 1-3 enregistrent toutes les fenêtres, LOAD 1-3 les remettent en place, et DEL 1-3, sur un deck de quatre rangées, demandent confirmation avant de vider un emplacement ; sur l'accueil d'un deck de trois rangées ou plus, les trois touches sous DISPO chargent un emplacement directement. Chaque fenêtre est enregistrée avec son écran, reconnu par son connecteur (`DP-1`, `HDMI-1`…), et son rectangle sur cet écran : un chargement la remet sur ce même écran même quand les écrans ont été réarrangés ou branchés sur d'autres ports dans un autre ordre, la met à l'échelle sur un écran d'une autre taille, et envoie les fenêtres d'un écran absent sur l'écran principal. Les fenêtres maximisées ou en plein écran retrouvent cet état une fois leur rectangle stabilisé. Une touche LOAD remplie montre un aperçu de son emplacement : un cadre par écran qui portait une fenêtre, placés comme l'étaient les écrans, avec ses fenêtres dedans.

Deux bascules se trouvent à côté de RETOUR, gardées dans `~/.config/erplibre-home/settings.json` : ESPACE (`layout_workspaces`, activée par défaut) remet aussi chaque fenêtre sur son espace de travail (ou sur tous les espaces, comme enregistré) ; désactivée, les fenêtres restent sur les espaces où elles sont et seuls leur écran et leur rectangle changent. TERM (`layout_terminals`, désactivée par défaut) fait aussi enregistrer quelles fenêtres sont des terminaux (ptyxis, GNOME Terminal, Console) et le dossier de leurs shells, au mieux, comme les lit le menu des terminaux de l'extension ; un chargement rouvre alors chaque terminal enregistré qui est fermé, avec son terminal, dans ce dossier, et le place comme les autres, tandis qu'un terminal encore ouvert est seulement placé. Le deck lit les fenêtres par `CaptureLayout` de l'extension et les restaure par `RestoreLayout`, en passant les deux options (son contrat 1.10) ; avec une extension plus ancienne, il utilise `ListWindows` et `ApplyLayout`, qui restaurent toujours les espaces de travail et ne rouvrent aucun terminal. Un emplacement enregistré avant que les écrans le soient remet ses fenêtres à leurs coordonnées enregistrées, et les montre dans un seul cadre.


### Page Espaces de travail

Le bouton d'accueil des espaces de travail montre l'étiquette que l'extension ERPLibre Home met dans la barre supérieure pour l'espace de travail GNOME actif, avec son préfixe de ligne ou de colonne quand l'extension en montre un (`L2 · Code`), sur une teinte sombre de la couleur de cet espace sous une bande de la couleur elle-même ; il suit les changements d'espace et les renommages en moins d'une seconde. Avant la première lecture, il montre ESPACE ; sans l'extension, ESPACE N/D ; avec une extension plus ancienne que son contrat 1.7, EXT ANCIEN. Sa page a RETOUR, NOMMER, qui ouvre dans GNOME Shell la même fenêtre de renommage que le menu des espaces de travail de l'extension, pour l'espace actif, et une touche par espace de travail dans l'ordre des index, son étiquette sur sa couleur, avec le préfixe de ligne ou de colonne de cet espace quand l'extension en montre un (`L1 · Courriel`, `L2 · Code`), l'actif plus clair et encadré ; un appui bascule vers cet espace. Quand les espaces dépassent les touches, la dernière touche est PLUS, et la page s'ouvre sur l'écran qui contient l'espace actif. Les espaces de travail sont lus par `GetWorkspaces` de l'extension chaque seconde, seulement tant que le bouton ou la page est affiché.


### Page Terminaux

Le bouton d'accueil TERM, sur une icône de terminal, compte les fenêtres de terminal (ptyxis, GNOME Terminal, Console) et ouvre une touche par fenêtre, dans l'ordre de l'extension ERPLibre Home : par espace de travail, les fenêtres présentes sur tous les espaces en dernier, puis par fenêtre. Chaque touche montre, sur sa première ligne, la place de l'espace de travail de la fenêtre dans la disposition, écrite dans la langue de GNOME Shell (`L2C3` sur une grille, `C3` sur une seule ligne, `L3` sur une seule colonne dans un Shell en français, `R2C3`, `C3`, `R3` en anglais), puis le nom de la fenêtre, ou son titre quand elle n'en a pas, sur une teinte sombre de la couleur de l'espace de travail (celle du thème pour un espace sans couleur) sous une bande de la couleur propre de la fenêtre, ou de celle de l'espace quand la fenêtre n'en a pas ; la fenêtre active est plus claire et encadrée. Une fenêtre présente sur tous les espaces n'a pas de place et garde sa propre couleur. Un appui bref met la fenêtre au premier plan. Garder une touche enfoncée 3 s, pendant qu'un anneau se remplit autour d'elle à partir de midi, ouvre le menu de cette fenêtre : RETOUR vers la liste, la fenêtre elle-même sur un deck de 8 touches ou plus (un appui la met au premier plan), NOMMER, qui ouvre dans GNOME Shell la même fenêtre de renommage que le menu des terminaux de l'extension, SANS COULEUR, et une touche par couleur de la palette de l'extension, la couleur actuelle encadrée, PLUS les faisant défiler sur un petit deck. Relâcher avant 3 s donne un appui bref ; une autre touche enfoncée entre-temps annule l'appui long. L'un et l'autre visent la fenêtre que la touche montrait à l'appui, même si la liste a bougé depuis ; ERR quand cette fenêtre s'est fermée. Les noms et les couleurs sont ceux de l'extension, partagés avec son menu des terminaux, et survivent à un redémarrage de GNOME Shell. Avant la première lecture, le bouton montre TERM ; sans l'extension, TERM N/D ; avec une extension plus ancienne que son contrat 1.9, EXT ANCIEN. Les fenêtres sont lues par `ListTerminals` de l'extension chaque seconde, avec son `GetWorkspaces` pour les couleurs et les places des espaces de travail (les places à partir de son contrat 1.12 ; une extension plus ancienne n'en montre pas, et une lecture ratée laisse aux fenêtres leurs propres couleurs), seulement tant que le bouton ou une page des terminaux est affiché ; quand la fenêtre d'un menu ouvert se ferme, le menu revient à la liste.


### Surveillance et docteur

Le deck tient un registre d'alertes : les problèmes ouverts et l'historique des alertes, les 200 plus récentes, gardé dans `$XDG_STATE_HOME/erplibre-home/alerts.json` d'un démarrage à l'autre. Deux sources le remplissent. Le docteur d'ERPLibre, `script/todo/erplibre_home_doctor.py --json`, que le deck lance avec `.venv.erplibre` dans un fil chaque minute, sonde les problèmes connus avant tout appui (l'extension, le tracker, le service du deck, les réglages, les outils dont les plugins ont besoin), avec des identifiants stables partagés avec TODO › ERPLibre Home › Diagnostic. Le deck consigne lui-même ce qui échoue pendant qu'il tourne : un clignotement ERR qui porte une raison, une exception d'un plugin, et les problèmes qu'un plugin signale par identifiant, comme le plugin des minuteurs avec la raison que l'extension donne pour le tracker (`tracker_absent`, `tracker_disabled`, `tracker_error`, `tracker_api_changed`). Un échec qui se lit comme l'objet D-Bus de l'extension absent est retenu 10 s et abandonné quand l'objet est revenu entre-temps : un rechargement à chaud de l'extension le retire quelques secondes. De même, le docteur n'ouvre un problème de l'interface D-Bus de l'extension que si une seconde sonde, 10 s plus tard, le trouve encore. Une méthode absente d'un objet présent est un écart de contrat, consigné aussitôt.

SURV, une touche d'accueil permanente (aussi sur la dernière touche du deck sur chaque page d'accueil qui ne montre pas son bouton), est rouge tant qu'un problème cassé est ouvert, orange tant que seuls des problèmes dégradés le sont. Sa page a une touche par groupe de sondes (extension, tracker, service, réglages, outils, traducteur, hooks, puis chaque plugin qui a échoué) : éteinte quand rien n'est ouvert, rouge ou orange avec le nombre de problèmes ouverts sinon. Une touche de groupe ouvre la page de ce groupe : RETOUR revient aux groupes, AFFICHER (avec le nom du groupe en dessous) ouvre dans l'extension ERPLibre Home le journal de ce groupe, ses problèmes ouverts avec les commandes qui les réparent et ses alertes, puis une touche par problème ouvert, rouge ou orange, PLUS les faisant défiler sur un petit deck. Un groupe sans problème ouvert montre TOUT OK, ou NON SONDÉ avant sa première sonde. HIST montre les alertes les plus récentes, leur âge et leur groupe, une par touche, et ouvre tout l'historique dans l'extension.

Le docteur n'a pas de touche à lui : ses réparations s'atteignent depuis la page Surveillance. Une touche de problème d'une page de groupe ouvre sa page de confirmation : ANNULER, qui revient au groupe, le problème (son journal), et une touche par réparation, OK pour celles que le deck lance, le nom seul pour une réparation manuelle, qui ouvre le journal. Un problème que le docteur ne connaît pas, comme l'échec d'un plugin, ouvre plutôt le journal du groupe. Rien ne se lance avant l'appui sur OK. Le tracker absent en propose deux : la fenêtre d'installation de GNOME pour le tracker seul (sans sudo), ou tout le lot d'extensions GNOME suggérées dans un terminal. Une réparation qui demande sudo passe toujours par un terminal (ptyxis, gnome-terminal, kgx, puis xterm) qui lance `--run-repair` du docteur : il montre la commande exacte et demande avant de la lancer ; le mot de passe se tape là, jamais par le deck, et rien ne passe par pkexec. Après une réparation, le docteur sonde de nouveau et le deck revient à la page du groupe : un problème réglé disparaît, un qui demande une nouvelle session reste orange en RECONN. Le plugin surveillance désactivé (`DECK_PLUGINS_OFF`) et le docteur actif, le docteur sonde toujours, mais aucune de ses réparations ne s'atteint depuis le deck : garder les deux actifs pour réparer.


### Page Info

Le bouton d'accueil INFO ouvre ce qui tourne : la touche 0 est RETOUR, puis une touche par élément, dans cet ordre. DECK : la version du contrat du deck, le commit court de son clone, et À CHAUD tant que la surveillance du rechargement à chaud tourne, si bien que le code de l'arbre de travail est celui du deck ; surveillance coupée, REDÉM en orange dès que le checkout a bougé depuis le démarrage du deck. EXT : l'état GNOME de l'extension ERPLibre Home (ACTIVE, INACTIVE, ERREUR, PÉRIMÉE, ABSENTE), sa version et celle de son contrat (`v1 c1.10`), vert éteint quand tout va bien, orange avec MIN 1.10 quand son contrat est plus ancien que celui dont le deck dépend, `c2.0≠1.10` quand sa version majeure est plus récente, ou D-BUS ABS quand son objet D-Bus ne répond pas, rouge quand elle ne tourne pas. EXT SHELL : les extensions GNOME Shell installées, comptées : le nombre ACTIVE, puis le nombre en erreur ou périmées parmi les activées, en rouge, quand il y en a, sinon le nombre INACT (une extension désactivée compte INACT, quel que soit son état) ; orange tant qu'une extension activée ne tourne pas. Un appui ouvre la page des extensions : RETOUR revient à la page Info, puis une touche par extension, les activées d'abord, puis par nom, PLUS les faisant défiler sur un petit deck ; chaque touche montre le nom de l'extension sur deux lignes et son état (ACTIVE, INACTIVE, ERREUR, PÉRIMÉE, ou un mot court pour un état transitoire : DÉMARRE, S'ARRÊTE, TÉLÉCH., RETIRÉE), vert éteint quand elle tourne, gris quand elle est désactivée, rouge en erreur ou périmée, orange sinon. Un appui sur une extension ouvre sa propre page : RETOUR revient à la liste, puis la touche de l'extension, ACTIVER ou DÉSACTIV., et RÉGLAGES quand l'extension a des préférences, qui ouvre leur fenêtre. Chacune lance `gnome-extensions` et affiche OK ou ERR ; la page montre ensuite le nouvel état. GNOME n'affiche qu'une fenêtre de préférences à la fois : tant qu'une autre est ouverte, RÉGLAGES ramène plutôt cette fenêtre au premier plan et affiche RÉGLAGES OUVERTS en orange quelques secondes ; la fermer, puis appuyer de nouveau sur RÉGLAGES. Désactiver ERPLibre Home elle-même coupe les fonctions D-Bus du deck, aussi son DÉSACTIV. demande d'abord : un appui la change en DÉSACTIV. CERTAIN? en rouge, et un second appui dans les 5 s désactive ; toute autre touche, ou le délai, annule. La page revient à la liste une fois l'extension désinstallée. ERPLIBRE : la version du checkout et celle d'Odoo. GNOME : la version de GNOME Shell et le type de session. NOYAU, raccourci pour tenir sur une touche, ALLUMÉ (`2j 7h`), et CHARGE, la charge sur 1 minute avec le nombre de processeurs, orange dès une tâche prête par processeur et rouge dès deux. ALERTES : le nombre de problèmes ouverts dans le registre d'alertes, coloré comme SURV ; un appui ouvre la page Surveillance. Quand les éléments dépassent les touches, la dernière est PLUS.

La page lit `gnome-extensions info`, le `CONTRACT.md` de l'extension et `gnome-extensions list --details` toutes les 5 s tant qu'elle, la page des extensions ou la page d'une extension est affichée, et `gnome-shell --version` jusqu'à ce qu'il réponde une fois, seulement tant que la page est affichée et hors du verrou du deck ; le commit se lit dans le `.git` du clone sans lancer git, le reste dans `/proc` et les fichiers de version du checkout. Avant la première lecture, chaque élément montre « … » ; ce qui ne se lit pas montre N/D (`?` pour l'état de l'extension sans `gnome-extensions`), et le journal dit pourquoi une fois.


### Disposition des touches d'accueil (`keymap.json`)

Sans disposition, les boutons d'accueil prennent la rangée 0 dans leur ordre (et la rangée 1 sur un deck de trois rangées ou plus), et le tableau de bord toutes les autres touches à partir de la rangée 1. Quand les boutons dépassent ces rangées, aucun n'est abandonné : la dernière touche des rangées de boutons est PLUS, avec la page et le nombre de pages (`PLUS 1/2`), et chaque appui montre les boutons suivants, puis de nouveau les premiers après les derniers. Les touches qu'une page laisse libres dans les rangées de boutons restent vides, si bien que le tableau de bord garde ses touches sur chaque page, et le retour depuis la page d'un bouton montre la page d'accueil qui le contient. Un deck où tous les boutons tiennent, comme le XL, ne montre pas PLUS. Les raccourcis de dispositions de fenêtres, trois touches de la dernière rangée sous LAYOUT, n'apparaissent que sur un deck de trois rangées ou plus : sur un deck de deux rangées, cette rangée porte le micro et SURV. `~/.config/erplibre-home/keymap.json` remplace cela pour les modèles de deck qu'il nomme. L'extension GNOME l'écrit, à partir d'une disposition qu'Odoo propose et que l'employé applique ; le programme du deck le lit à chaque démarrage, ou au retour de son deck. Format 1 :


```json
{"format": 1, "revision": 7,
 "layouts": {"0084": {"keys": [
   {"key": 0, "action": "plugin:timers", "icon": "timer", "label": "Timers"},
   {"key": 1, "action": "tiles"},
   {"key": 2, "action": "empty"}]}}}
```


- `layouts` : par identifiant de produit USB, 4 chiffres hexadécimaux minuscules, au plus 16 modèles.
- `keys` : au plus le nombre de touches du modèle. `key` est un entier de 0 au nombre de touches moins un, employé une fois. `action` vaut `plugin:<id>` (le bouton d'accueil de ce plugin), `tiles` (une touche du tableau de bord) ou `empty` (une touche noire). `icon` est un nom de `ui/icons.py` `ICONS`, ou absent. `label` a au plus 16 caractères et aucun caractère de contrôle, ou est absent.
- Avec une disposition, elle fait l'écran d'accueil : le bouton d'accueil d'un plugin va à la touche qui le nomme, et un plugin à bouton d'accueil que la disposition ne nomme pas n'a pas de touche. Les fixtures (le micro, les raccourcis de dispositions de fenêtres) ne prennent que des touches que la disposition ne nomme pas. Le tableau de bord prend les touches `tiles`, puis toutes les touches restantes. `icon` et `label` remplacent l'icône et le texte du bouton d'accueil ; sa couleur et son état restent ceux du plugin.
- Fichier absent ou illisible, autre `format`, plus de 16 modèles, modèle absent, disposition sans liste `keys` ou avec plus d'entrées que de touches : la disposition automatique. Une entrée invalide est sautée ; un `plugin:<id>` d'un plugin coupé ou absent laisse sa touche noire. Chaque cas fait une ligne de journal, dix au plus par démarrage, puis une ligne qui compte le reste.
- Les molettes et l'écran tactile du Stream Deck + sont hors du format 1 ; le contrôleur (`DECK_PROGRAM=controller`) ignore le fichier.

`--catalog` donne ce qu'une disposition peut nommer sur ce checkout : `{"format": 1, "actions": [...], "icons": [...], "models": {"0084": {"cols": 4, "rows": 2, "keys": 8}, ...}}`. Les actions sont, triés, les plugins chargés à bouton d'accueil et les plugins coupés par `DECK_PLUGINS_OFF` (listés d'après leur nom de fichier sans être importés, et laissés de côté quand leur fichier, lu sans être exécuté, montre qu'ils n'ont pas de bouton d'accueil : un `PLUGIN = Plugin(...)` sans `home_button`, ou avec `home_button=None`), puis `tiles` et `empty` ; un identifiant de plus de 64 caractères, qu'une disposition ne peut nommer, est laissé de côté ; les modèles sont tous les decks à écran que connaît la bibliothèque Stream Deck.


### Écrire un plugin

Un plugin est un fichier `.py`. Son identifiant est le nom du fichier sans extension (`[a-z][a-z0-9_]*` ; les fichiers qui commencent par `_` sont ignorés) et il expose `PLUGIN = Plugin(api=PLUGIN_API, ...)`. Chaque fonction reçoit un `Context` (`ctx`) et s'exécute avec le verrou du noyau tenu. Ce plugin ajoute un bouton d'accueil et une page avec une touche retour :


```python
from erplibre_streamdeck.plugin import (
    PLUGIN_API, HomeButton, KeyFace, Page, Plugin,
)


def _keys(geo):
    return {"back": 0} if geo.cols >= 2 else None


def _render(ctx):
    for key in range(ctx.geo.total_keys):
        ctx.set_key(key, (20, 20, 30))
    ctx.set_key(0, (60, 60, 60), ctx.t("BACK"))


def _handle(ctx, key):
    if key == 0:
        ctx.home()


PLUGIN = Plugin(
    api=PLUGIN_API,
    pages=[Page("hello", _keys, _render, _handle)],
    home_button=HomeButton(
        90,
        face=lambda ctx: KeyFace((30, 90, 60), "HELLO"),
        press=lambda ctx: ctx.goto("hello"),
    ),
)
```


Un `Plugin` prend aussi `fixtures` (touches placées sur l'accueil), `tiles` (tuiles du tableau de bord), `home_tick`, `setup(ctx)` et `shutdown(ctx)` ; `plugin.py` documente chacun. `shutdown` s'exécute verrou tenu (sans lui quand une touche le tient encore après 5 s) : il ne doit ni prendre `ctx.locked()` ni attendre un fil qui le prend. Un fil lancé par un plugin prend le verrou par `with ctx.locked():`.

Un plugin de l'utilisateur va dans `$XDG_CONFIG_HOME/erplibre-home/deck-plugins/` (`~/.config/erplibre-home/deck-plugins/` si la variable est absente) et remplace le plugin du dépôt de même identifiant. **Confiance :** les plugins de l'utilisateur s'exécutent dans le service du deck avec les droits de l'utilisateur, comme un profil de shell ; n'y mettre que du code écrit ou relu par soi.


#### Actions lentes, sondages et réglages

Une fonction s'exécute verrou tenu : elle ne doit pas attendre un processus. `ctx.run_blocking(work, then=None)` exécute `work()` dans un fil, sans le verrou, et rend `True` :

- `work` ne prend aucun argument et ne touche que ce qu'elle a capturé avant l'appel, plus `ctx.dbus` et `ctx.log` ; jamais `ctx`.
- La touche pressée affiche « … » pendant la tâche et le reste du deck reste utilisable.
- Au prochain passage de la boucle, verrou tenu, le noyau appelle `then(ctx, result, error)` (`error` est l'exception levée par `work`, ou `None`). `then` fait son propre rendu, comme un gestionnaire. Sans `then`, le noyau fait clignoter OK quand `error` vaut `None` et que le résultat est vrai, ERR sinon, et rend.
- Un plugin n'a qu'une tâche à la fois : `run_blocking` pendant qu'une tâche tourne rend `False` et fait clignoter ERR. Une touche qui atteindrait un plugin occupé clignote en ERR sans l'appeler ; la touche 0 de sa page (RETOUR sur la plupart des pages) ramène à l'accueil. Ses sondages et ses ticks attendent.
- Une tâche qui lève est inscrite une fois au journal, avec sa trace, avant l'appel de `then`.

`Plugin.polls` est une liste de `Poll(period, active, read, store)`. Un rendu lit `ctx.state()` et ne lance aucun processus ; un sondage remplit cet état :

- `active(ctx)` (verrou tenu) dit si la donnée est utile maintenant, par exemple parce que la page du plugin est affichée.
- `read()` (sans verrou) lance les processus et rend la donnée. Il ne touche jamais `ctx` ; un `read` qui échoue garde la donnée précédente.
- Un `read` qui inscrit ses propres échecs enveloppe son passage dans `with repeat_log.watch() as log:`, où `repeat_log = RepeatLog(write, what)` est créé une fois avec le module : `log(msg)` consigne un échec, inscrit une fois tant qu'il se répète à chaque passage, de nouveau quand il change, et `what: recovered` est inscrit au premier passage sans échec. Un passage qui vient plus de `RepeatLog.FORGET_SEC` (10 s) après le précédent, le sondage ayant été inactif, repart de zéro : ses échecs sont inscrits de nouveau.
- `store(ctx, data)` (verrou tenu) garde la donnée dans `ctx.state()` et rend `True` pour demander un rendu.

`ctx.setting(name, default=None)` lit un réglage du deck donné au noyau au démarrage (`session_refresh_sec`, issu de `DECK_SESSION_REFRESH_SEC`), ou `default`. Un rendu peut avoir lieu avant la fin du premier sondage : poser l'état dans `setup(ctx)`. Ce plugin lance une tâche à l'appui d'une touche et affiche un compteur qu'un sondage rafraîchit :


```python
import subprocess

from erplibre_streamdeck.plugin import (
    PLUGIN_API, HomeButton, KeyFace, Page, Plugin, Poll,
)


def _setup(ctx):
    ctx.state().lines = 0


def _keys(geo):
    return {"back": 0, "run": 1} if geo.total_keys > 1 else None


def _render(ctx):
    for key in range(ctx.geo.total_keys):
        ctx.set_key(key, (20, 20, 30))
    ctx.set_key(0, (60, 60, 60), ctx.t("BACK"))
    ctx.set_key(1, (30, 90, 60), f"RUN\n{ctx.state().lines}")


def _work():
    # no ctx, no lock / ni ctx, ni verrou
    done = subprocess.run(["uptime"], capture_output=True, timeout=5)
    return done.returncode == 0


def _then(ctx, result, error):
    ctx.flash(error is None and result)
    ctx.render()


def _handle(ctx, key):
    if key == 0:
        ctx.home()
    elif key == 1:
        ctx.run_blocking(_work, _then)


def _read():
    done = subprocess.run(["uptime"], capture_output=True, timeout=5)
    return len(done.stdout.splitlines())


def _store(ctx, lines):
    changed = ctx.state().lines != lines
    ctx.state().lines = lines
    return changed


PLUGIN = Plugin(
    api=PLUGIN_API,
    pages=[Page("hello", _keys, _render, _handle)],
    home_button=HomeButton(
        90,
        face=lambda ctx: KeyFace((30, 90, 60), "HELLO"),
        press=lambda ctx: ctx.goto("hello"),
    ),
    polls=[Poll(2.0, lambda ctx: ctx.page == "hello", _read, _store)],
    setup=_setup,
)
```


#### Signaler un problème

`ctx.report(problem_id, severity="broken", message="", detail="", group=None)` ouvre un problème dans le registre d'alertes du deck, montré sur la page Surveillance ; `"degraded"` est la gravité moindre, et `"ok"` résout le problème. Un signalement qui répète le problème ouvert ne fait que le rafraîchir : un sondage peut signaler à chaque passage. L'identifiant suit `[a-z][a-z0-9_.-]{0,63}` : un de ceux du catalogue du docteur quand le problème est l'un des siens, pour que sa page de groupe de Surveillance propose la réparation du docteur. `ctx.flash(False, reason)` consigne aussi la raison comme alerte du plugin, pour 10 minutes ; `grace=False` saute le délai de grâce D-Bus de 10 s, pour un échec qui ne vient pas du D-Bus de l'extension. `ctx.alerts()` lit le registre. Ce sont des ajouts à `PLUGIN_API` 1 : un plugin qui les ignore marche comme avant.

#### Appuis longs

Une page qui passe `holds=` et `hold=` à `Page` reçoit les appuis longs : l'appui d'une touche pour laquelle `holds(ctx, key)` est vrai montre un anneau qui se remplit autour de la touche, et n'atteint `handle` qu'au relâchement, comme un appui bref ; gardée 3 s (`kernel.HOLD_SEC`), elle appelle `hold(ctx, key)` une fois à la place, et le relâchement qui suit n'atteint personne. La touche 0 n'a jamais d'appui long ; un flash, un changement de page ou une autre touche annule l'appui long. Une page sans eux reçoit l'appui aussitôt, comme avant. C'est aussi un ajout à `PLUGIN_API` 1.


## Traducteur

Le traducteur vocal (`translator.py`, sa page dans le plugin `translate`,
`translator_doctor.py`, `translator_test.py`, `translator_stream.py`) est
décrit dans [TRANSLATOR.fr.md](TRANSLATOR.fr.md).

## Dans ERPLibre

ERPLibre clone ce dépôt dans `script/stream_deck/deck/`, installe
`requirements.txt` dans son `.venv.streamdeck`, et lance le programme du
deck comme son service utilisateur `erplibre-home-streamdeck`. Le deck
trouve alors le checkout d'ERPLibre trois niveaux au-dessus du clone, ou
dans la variable `ERPLIBRE_ROOT` quand elle est posée et non vide, et se
sert de ces fichiers :

- `script/install/erplibre_home_settings.sh`, qui lit `DECK_PLUGINS_OFF`
  et `DECK_SESSION_REFRESH_SEC` dans `streamdeck.conf` ;
- `script/todo/todo.py` et `.venv.erplibre`, pour les terminaux TODO ;
- `script/todo/source_todo.sh`, pour la touche 0 du contrôleur.

Sans checkout, le deck tourne avec les réglages par défaut, et les
touches TODO clignotent en ERR. L'extension GNOME, un dépôt à part
([erplibre-home-gnome-extension](https://github.com/TechnoLibre/erplibre-home-gnome-extension)),
donne au deck les méthodes D-Bus du tuilage, des dispositions, des
minuteurs et des sessions ; sans elle, ces touches clignotent en ERR.


## Tests

Les tests remplacent la bibliothèque Stream Deck, Pillow et toute commande
extérieure, et ne demandent aucun deck. Les pages se comparent aux golden
de `tests/fixtures/erplibre_streamdeck/` ;
`STREAMDECK_GOLDEN=update-from-package` les écrit plutôt depuis la passe.
Un golden est du JSON aux clés triées, une ligne par touche d'un écran :
un diff montre quelle touche a changé à quelle étape.
Quelques tests lancent le vrai programme, sous l'interpréteur de
`STREAMDECK_PYTHON` ou celui des tests, et sont sautés quand il n'a pas la
bibliothèque Stream Deck. Hors d'ERPLibre, la bibliothèque de réglages est
remplacée par `tests/fixtures/erplibre_home_settings.sh`.

`update-from-package` écrit un golden d'après le paquet testé : un défaut
du paquet passe dans le golden comme dans la sortie. Ce risque est
accepté, et c'est le commit qui le relit : un commit qui réécrit des
golden en donne la liste dans son corps, chacun avec le changement de
comportement qui l'explique. Un golden qui change sans changement de
comportement est un bogue.


```bash
.venv/bin/python -m unittest discover -s tests
```


## Fichiers


```
├── CONTRACT.md                # What ERPLibre relies on / Ce dont ERPLibre dépend
├── CHANGELOG.md               # Changes / Changements
├── requirements.txt           # Python dependencies / Dépendances Python
├── deck_lock.py               # One deck program at a time / Un programme à la fois
├── erplibre_streamdeck/       # Deck program package (plugins) / Paquet du deck
├── erplibre_controller.py     # Controller / Contrôleur
├── keyboard_talk.py           # Keyboard automation / Automatisation clavier
├── translator*.py             # Speech-to-text / Traducteur vocal
├── Assets/                    # Controller images and fonts / Images et polices
├── draw_assets.py             # Draws the controller images / Dessine les images
└── tests/                     # Unit tests and goldens / Tests et golden
```


## Licence

AGPL-3.0 — [TechnoLibre](http://www.technolibre.ca), voir `LICENSE`.

Les fichiers tiers de `Assets/` gardent leur propre licence, compatible avec
l'AGPL-3.0 : `Assets/ATTRIBUTION.txt` donne pour chacun sa licence et sa
source.