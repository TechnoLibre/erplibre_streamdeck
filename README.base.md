<!---------------------------->
<!-- multilingual suffix: en, fr -->
<!-- no suffix: en -->
<!---------------------------->

<!-- [en] -->
# ERPLibre Stream Deck

The deck program of ERPLibre Home for the Elgato Stream Deck: a small
kernel that runs plugin pages (accessibility, Bluetooth, sound, window
layouts, tiling, timers, Claude and mpv sessions, TODO terminals,
terminal windows,
speech-to-text translator, workstation resources, surveillance and
doctor), the classic controller, the deck lock that
lets one program at a time open the deck, and the translator. Every
program adapts to the model plugged in (Mini, Original, MK.2, XL, Plus,
Neo) through `deck.key_layout()`.

It runs on its own, and ERPLibre clones it at `script/stream_deck/deck/`
(see [Inside ERPLibre](#inside-erplibre)). `CONTRACT.md` states what
ERPLibre and the GNOME extension rely on.

## Install

The Stream Deck library talks to the deck through hidapi, and the deck
needs a udev rule to open without root; `wmctrl` serves key 3 of the
controller. Inside ERPLibre, skip this block: `install_erplibre_home.sh
--stream-deck` installs the same packages and manages its own rule,
`70-streamdeck.rules`, which also starts the deck service when a deck is
plugged in. On its own, on Debian and Ubuntu, the rule goes in a file of
its own name, which ERPLibre's installer neither overwrites nor removes:

<!-- [fr] -->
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

<!-- [end] -->
<!-- [common] -->

```bash
sudo apt install -y libudev-dev libusb-1.0-0-dev libhidapi-libusb0 python3-venv wmctrl
sudo tee /etc/udev/rules.d/70-streamdeck-standalone.rules << 'RULES'
SUBSYSTEM=="usb", ATTRS{idVendor}=="0fd9", TAG+="uaccess"
KERNEL=="hidraw*", ATTRS{idVendor}=="0fd9", TAG+="uaccess"
RULES
sudo udevadm control --reload-rules && sudo udevadm trigger
```

<!-- [end] -->
<!-- [en] -->
Then clone the repository and install its packages in a venv; every
command below runs from the repository root, under that venv:

<!-- [fr] -->
Puis cloner le dépôt et installer ses paquets dans un venv ; chaque
commande plus bas se lance depuis la racine du dépôt, sous ce venv :

<!-- [end] -->
<!-- [common] -->

```bash
git clone https://github.com/TechnoLibre/erplibre_streamdeck.git
cd erplibre_streamdeck
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python erplibre_streamdeck
```

<!-- [end] -->

<!-- [en] -->

## Controller

### erplibre_controller.py

Main Stream Deck controller for ERPLibre. Handles physical buttons with assigned actions:

| Button | Action |
|--------|--------|
| 0 | Launch ERPLibre's `todo.py` (interactive CLI), inside ERPLibre |
| 1 | Brightness + |
| 2 | Brightness - |
| 3 | Launch `keyboard_talk.py` (keyboard automation) |
| 4 | Reset Stream Deck |
| 5 | Cycle display mode: Animation -> Big image -> Webcam |

Supports the Stream Deck Plus (touchscreen, dials), USB hotplug detection (pyudev), and GIF animations. `-h` and `--help` print the usage and the exit codes (1: driver cannot probe, 2: deck lock held or bad option, 143: SIGTERM), then exit 0; any other argument prints the usage on stderr and exits 2. Neither takes the deck lock nor needs cv2, PIL or the Stream Deck library.

<!-- [fr] -->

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

<!-- [common] -->

```bash
python erplibre_controller.py
python erplibre_controller.py --help
```

<!-- [en] -->

### keyboard_talk.py

Keyboard automation script, key 3 of the controller. Uses `wmctrl` to target a terminal window, then sends an automated key sequence via the `keyboard` library, under `sudo`.

<!-- [fr] -->

### keyboard_talk.py

Script d'automatisation clavier, touche 3 du contrôleur. Utilise `wmctrl` pour cibler une fenêtre terminal, puis envoie une séquence de touches automatisée via la librairie `keyboard`, sous `sudo`.

<!-- [en] -->

## Deck program

`erplibre_streamdeck/` is the deck program of ERPLibre Home (`DECK_PROGRAM=tiler`, `make streamdeck_erplibre` inside ERPLibre). It is a package run as a directory: a small kernel owns the deck, the lock, the flash, the home screen and the key dispatch, and every feature is a plugin.

<!-- [fr] -->

## Programme du deck

`erplibre_streamdeck/` est le programme du deck d'ERPLibre Home (`DECK_PROGRAM=tiler`, `make streamdeck_erplibre` dans ERPLibre). C'est un paquet lancé comme un répertoire : un petit noyau possède le deck, le verrou, le flash, l'écran d'accueil et la distribution des touches, et chaque fonction est un plugin.

<!-- [common] -->

```bash
python erplibre_streamdeck
python erplibre_streamdeck --list-plugins
python erplibre_streamdeck --catalog
python erplibre_streamdeck --help
```

<!-- [en] -->

`--list-plugins` prints what the loader finds (one line per plugin: `active`, `off`, `replaced by user` or `refused` with its reason; `unreadable` for a plugin directory it cannot list) without opening the deck or taking its lock. `-h` and `--help` print the usage, the settings file and the exit codes (2: deck lock held or bad option, 3: no Stream Deck with a screen, 143: SIGTERM), then exit 0; any other argument prints the usage on stderr and exits 2. Neither takes the lock nor needs the Stream Deck library. `--catalog` prints, as JSON, what a `keymap.json` layout may name (see below); it reads the deck models from the Stream Deck library without opening any deck, and takes no lock. `--preflight` imports every module and plugin a start imports, without the lock or a deck, and exits 0 when all import: the check a hot reload runs. Layout of the package:

<!-- [fr] -->

`--list-plugins` affiche ce que le chargeur trouve (une ligne par plugin : `active`, `off`, `replaced by user` ou `refused` avec sa raison ; `unreadable` pour un répertoire de plugins illisible) sans ouvrir le deck ni prendre son verrou. `-h` et `--help` affichent l'usage, le fichier de réglages et les codes de sortie (2 : verrou du deck tenu ou option invalide, 3 : aucun Stream Deck à écran, 143 : SIGTERM), puis sortent en 0 ; tout autre argument affiche l'usage sur la sortie d'erreur et sort en 2. Ni l'un ni l'autre ne prend le verrou ni n'a besoin de la bibliothèque Stream Deck. `--catalog` affiche en JSON ce qu'une disposition de `keymap.json` peut nommer (voir plus bas) ; il lit les modèles de deck dans la bibliothèque Stream Deck sans ouvrir aucun deck, et ne prend pas de verrou. `--preflight` importe tous les modules et plugins qu'un démarrage importe, sans verrou ni deck, et sort en 0 quand tous s'importent : la vérification que fait un rechargement à chaud. Disposition du paquet :

<!-- [common] -->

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

<!-- [en] -->

### Hot reload

The deck program reloads its own code: when a `.py` file of `erplibre_streamdeck/` (plugins and `ui/` included), of the user plugin directory, or a module it imported from the repository root such as `deck_lock.py` or from the ERPLibre checkout's `script/` such as `script/todo/system_resources.py` changes, it waits until the files have held still for 1 s, compiles the changed files in memory and imports the program once more with `--preflight` (every module and plugin a start imports). When both pass, it shuts the plugins down, resets the deck as on a stop, and replaces itself with the same command (`os.execv`): same PID, so systemd sees neither a stop nor a start, and the deck shows its home screen again. When either fails, the journal says why, once, and the old code keeps running until the next change. If the new code still fails while starting, the process does not exit: it journals the error, leaves the deck dark and reloads as soon as a fixed file has settled. `__pycache__`, files starting with `.` and other suffixes are ignored; data files such as `settings.json` and `keymap.json` are not watched.

SIGHUP does the same after checking every watched file, so the service reloads with:

```bash
systemctl --user reload erplibre-home-streamdeck.service
```

`ERPLIBRE_STREAMDECK_HOT_RELOAD=0` (or `off`, `false`, `no`) in the program's environment turns the file watcher off; SIGHUP still reloads. While no deck is plugged in, a reload waits for the deck to come back. The controller has no hot reload: it answers SIGHUP with a line on stderr and keeps running.

<!-- [fr] -->

### Rechargement à chaud

Le programme du deck recharge son propre code : quand un fichier `.py` de `erplibre_streamdeck/` (plugins et `ui/` compris), du répertoire de plugins de l'utilisateur, ou un module qu'il a importé de la racine du dépôt comme `deck_lock.py` ou du `script/` du dépôt ERPLibre comme `script/todo/system_resources.py` change, il attend que les fichiers soient restés immobiles 1 s, compile en mémoire les fichiers changés et importe une fois de plus le programme avec `--preflight` (tous les modules et plugins qu'un démarrage importe). Quand les deux passent, il arrête les plugins, remet le deck à zéro comme à un arrêt, et se remplace par la même commande (`os.execv`) : même PID, si bien que systemd ne voit ni arrêt ni démarrage, et le deck revient à son écran d'accueil. Quand l'une échoue, le journal dit pourquoi, une fois, et l'ancien code continue jusqu'à la modification suivante. Si le nouveau code échoue encore au démarrage, le processus ne sort pas : il journalise l'erreur, laisse le deck éteint et recharge dès qu'un fichier corrigé s'est stabilisé. `__pycache__`, les fichiers qui commencent par `.` et les autres suffixes sont ignorés ; les fichiers de données comme `settings.json` et `keymap.json` ne sont pas surveillés.

SIGHUP fait de même après avoir vérifié tous les fichiers surveillés, si bien que le service se recharge par :

```bash
systemctl --user reload erplibre-home-streamdeck.service
```

`ERPLIBRE_STREAMDECK_HOT_RELOAD=0` (ou `off`, `false`, `no`) dans l'environnement du programme coupe la surveillance des fichiers ; SIGHUP recharge toujours. Tant qu'aucun deck n'est branché, un rechargement attend le retour du deck. Le contrôleur n'a pas de rechargement à chaud : il répond à SIGHUP par une ligne sur la sortie d'erreur et continue.

<!-- [en] -->

### Turning plugins off

The setting `DECK_PLUGINS_OFF` in `$XDG_CONFIG_HOME/erplibre-home/streamdeck.conf` is a comma-separated list of plugin ids that are not imported. Inside ERPLibre, set it from TODO › ERPLibre Home › Plugins on/off, or by hand; the deck reads it through ERPLibre's settings library (see [Inside ERPLibre](#inside-erplibre)), so on its own it imports every plugin. A plugin that raises on import, has no `PLUGIN`, declares another `api` than `PLUGIN_API`, takes a page id already taken, or fails in `setup` is refused and the others keep running; the journal names the plugin and the reason.

<!-- [fr] -->

### Couper des plugins

Le réglage `DECK_PLUGINS_OFF` de `$XDG_CONFIG_HOME/erplibre-home/streamdeck.conf` est une liste d'identifiants de plugins, séparés par des virgules, qui ne sont pas importés. Dans ERPLibre, le régler depuis TODO › ERPLibre Home › Plugins on/off, ou à la main ; le deck le lit par la bibliothèque de réglages d'ERPLibre (voir [Dans ERPLibre](#dans-erplibre)), si bien que seul, il importe tous les plugins. Un plugin qui lève à l'import, n'a pas de `PLUGIN`, déclare un autre `api` que `PLUGIN_API`, prend un identifiant de page déjà pris ou échoue dans `setup` est refusé et les autres continuent ; le journal nomme le plugin et la raison.

<!-- [common] -->

```
DECK_PLUGINS_OFF=bluetooth,translate
```

<!-- [en] -->

### Resources page

The RSRC home button opens the workstation's gauges, and shows the CPU share as a gauge in the style GEAR chooses, with its icon until the first read. Key 0 is BACK, the last key GEAR, and every key between them shows one metric, in this order: CPU, RAM, each disk, the network interface of the default route, each disk's IO, CPU temperature, GPU, GPU memory, GPU temperature, Internet connectivity, open file descriptors (FD), power profile, swap, GPU power. A gauge fills between the metric's limits: green under 60 %, orange under 85 %, red above; a temperature is measured against its critical limit, the network against the link speed or, when the link does not tell, the highest rate seen lately. An Intel GPU, which publishes neither its load nor its temperature to the user, shows its frequency against its maximum, "GPU MHz". A metric the host does not have takes no key; one it has but cannot read this time is a grey N/A gauge. When the metrics outnumber the keys, the key before GEAR is MORE: it shows the next ones, and after the last the first again. A gauge whose press opens something carries a white triangle in its upper right corner; a gauge without it only shows its value.

FD is the process of the user running the deck that is nearest its open-files limit: its share of the soft `Max open files` of `/proc/<pid>/limits`, with its name under the label; it reads no other account's processes, so it needs no sudo. It turns orange from 60 % and red from 80 %, when the process should get a higher limit. Only a red FD takes a press: it opens TODO in a terminal on that process's limit, `script/todo/todo.py fd-limit <pid>` by the python of the ERPLibre checkout's tooling venv (`./script/todo/source_todo.sh fd-limit <pid>` while that venv does not exist) (TODO › Execute › System › File descriptors › Limit of a process); raising it with prlimit asks for sudo there. Under 80 % the limit has room, and a green, orange or grey N/A FD does nothing.

A press on CPU, RAM, a disk, a temperature, swap, GPU or GPU memory opens its detail page: BACK, with the subject under it (CPU, RAM, TEMP, SWAP, GPU, DISK), then one gauge per row, drawn like the others, MORE when they do not fit. TEMP lists every temperature the host reports, hottest first, each against its own critical limit; SWAP every swap area and every zram device, a zram that serves as swap once, with the data it holds; DISK every mounted disk; GPU the processes that hold GPU memory, read from the `fdinfo` of their DRM files (only the deck user's own processes are readable), with nvidia-smi's processes as well on an NVIDIA host. CPU and RAM list the busiest processes of every user, at most 24, by CPU share (100 % is one full core) or by memory; the last key, SORT, switches between the two. The CPU share is measured between two reads, so it shows N/A for the first 2 s. The rows are read every 2 s while the page shows; a press on a row does nothing. When the integrated GPU has no memory of its own, GPU MEM sums the memory its clients hold against the RAM.

POWER shows the active power profile of `powerprofilesctl`, ECO, BAL or PERF, on a host that has it, read every 10 s while the page shows. A press opens the profiles, the active one highlighted: a press on another runs `powerprofilesctl set`, flashes OK and returns to the gauges, or flashes ERR with the reason and stays; the active one just returns.

GEAR opens the gauge style: a vertical bar filled from the bottom (the default), a ring, or a thin line along the bottom edge; the choice is `resources_gauge` in `~/.config/erplibre-home/settings.json`.

The metrics come from ERPLibre's `script/todo/system_resources.py`, shared with TODO, read every 2 s while the page shows; it reads `/proc` and `/sys` only. nvidia-smi (every 4 s), `nmcli networking connectivity` (every 30 s) and `powerprofilesctl list` (every 10 s) run in a thread of the plugin, also only while the page shows, and only on a host that has them. On its own, without an ERPLibre checkout, the page shows CPU, RAM, DISK and NET as N/A, and the journal says why once.

<!-- [fr] -->

### Page Ressources

Le bouton d'accueil RESS ouvre les jauges du poste, et montre la part du processeur en jauge du style choisi par JAUGE, avec son icône jusqu'à la première lecture. La touche 0 est RETOUR, la dernière JAUGE, et chaque touche entre les deux montre une métrique, dans cet ordre : processeur, mémoire, chaque disque, l'interface réseau de la route par défaut, les entrées-sorties de chaque disque, température du processeur, carte graphique, sa mémoire, sa température, connectivité Internet, descripteurs de fichiers ouverts (FD), profil d'énergie, swap, puissance de la carte graphique. Une jauge se remplit entre les bornes de sa métrique : vert sous 60 %, orange sous 85 %, rouge au-delà ; une température se mesure à sa limite critique, le réseau à la vitesse du lien ou, quand le lien ne la dit pas, au plus haut débit vu récemment. Une carte Intel, qui ne publie à l'utilisateur ni sa charge ni sa température, montre sa fréquence rapportée à son maximum, « GPU MHz ». Une métrique que le poste n'a pas ne prend aucune touche ; une qu'il a mais ne lit pas cette fois est une jauge grise N/D. Quand les métriques dépassent les touches, celle d'avant JAUGE est PLUS : elle montre les suivantes, et après la dernière la première de nouveau. Une jauge dont l'appui ouvre quelque chose porte un triangle blanc dans son coin supérieur droit ; une jauge sans lui ne fait que montrer sa valeur.

FD est le processus de l'utilisateur du deck le plus proche de sa limite de fichiers ouverts : sa part de la limite soft `Max open files` de `/proc/<pid>/limits`, avec son nom sous l'étiquette ; il ne lit pas les processus des autres comptes, et n'a donc pas besoin de sudo. Il passe à l'orange dès 60 % et au rouge dès 80 %, quand le processus devrait recevoir une limite plus haute. Seul un FD rouge prend un appui : il ouvre TODO dans un terminal sur la limite de ce processus, `script/todo/todo.py fd-limit <pid>` par le python du venv d'outillage du checkout ERPLibre (`./script/todo/source_todo.sh fd-limit <pid>` tant que ce venv n'existe pas) (TODO › Execute › System › File descriptors › Limite d'un processus) ; la relever avec prlimit y demande sudo. Sous 80 % la limite a de la marge, et un FD vert, orange ou gris N/D ne fait rien.

Un appui sur CPU, RAM, un disque, une température, la swap, la carte graphique ou sa mémoire ouvre sa page de détail : RETOUR, avec le sujet dessous (CPU, RAM, TEMP, SWAP, GPU, DISQ), puis une jauge par ligne, dessinée comme les autres, PLUS quand elles ne tiennent pas. TEMP liste chaque température que le poste rapporte, la plus chaude d'abord, chacune contre sa propre limite critique ; SWAP chaque zone de swap et chaque périphérique zram, un zram qui sert de swap une seule fois, avec les données qu'il porte ; DISQ chaque disque monté ; GPU les processus qui tiennent de la mémoire graphique, lus dans le `fdinfo` de leurs fichiers DRM (seuls les processus de l'utilisateur du deck sont lisibles), plus ceux de nvidia-smi sur un poste NVIDIA. CPU et RAM listent les processus les plus actifs de tous les utilisateurs, au plus 24, par part de processeur (100 % est un cœur entier) ou par mémoire ; la dernière touche, TRI, passe de l'un à l'autre. La part du processeur se mesure entre deux lectures, elle montre donc N/D les 2 premières secondes. Les lignes sont lues toutes les 2 s tant que la page est affichée ; un appui sur une ligne ne fait rien. Quand la carte graphique intégrée n'a pas de mémoire à elle, MÉM GPU additionne la mémoire que tiennent ses clients, rapportée à la RAM.

ÉNERGIE montre le profil d'énergie actif de `powerprofilesctl`, ÉCO, ÉQUI ou PERF, sur un poste qui l'a, lu toutes les 10 s tant que la page est affichée. Un appui ouvre les profils, l'actif en surbrillance : un appui sur un autre lance `powerprofilesctl set`, montre OK et revient aux jauges, ou montre ERR avec la raison et reste ; l'actif revient simplement.

JAUGE ouvre le style de jauge : une barre verticale remplie par le bas (par défaut), un anneau, ou une fine ligne le long du bord inférieur ; le choix est `resources_gauge` dans `~/.config/erplibre-home/settings.json`.

Les métriques viennent de `script/todo/system_resources.py` d'ERPLibre, partagé avec TODO, lu toutes les 2 s tant que la page est affichée ; il ne lit que `/proc` et `/sys`. nvidia-smi (toutes les 4 s), `nmcli networking connectivity` (toutes les 30 s) et `powerprofilesctl list` (toutes les 10 s) tournent dans un fil du plugin, eux aussi seulement pendant que la page est affichée, et seulement sur un poste qui les a. Seul, sans checkout ERPLibre, la page montre CPU, RAM, DISQ et RÉS en N/D, et le journal dit pourquoi une fois.

<!-- [en] -->

### Tiling page

The TILE home button opens a grid in which every key stands for one cell of the work area of the focused window's monitor, labelled `column,row` from `0,0`. Press one corner, then the other: the extension tiles the focused window onto the box they span, out of fullscreen or maximized first, and the deck goes home with OK. Without a press for 5 s the page goes home on its own; the last key counts the seconds left in its lower right corner, from 5, starting again at each press. The keys are striped so the rows and columns read at a glance: counted from 0 as their labels show, an even row is orange, an odd row blue, and an even column the stronger shade of its row's colour. The focused window shows over the grid as a translucent grey, on the part of each key it covers, before the first corner and while the second is picked, outlined in that grey on the selected first corner; it is read every second while the page shows, from the extension's `GetFocusedWindowRect` (its contract 1.8), or, with an older extension, from `GetFocusedWindowId`, `ListWindows` and `GetMonitorGeometry`, which give the primary monitor only. A window whose application refuses a size as small as its box (a minimum size, frequent on the narrow cells of an XL or a Studio) ends larger, kept inside the work area by the extension. Five seconds without a press go home, and the keys a deck reports past its grid, such as a Neo's touch points, do nothing.

<!-- [fr] -->

### Page Pavage

Le bouton d'accueil TUILE ouvre une grille où chaque touche représente une case de la zone de travail de l'écran de la fenêtre active, étiquetée `colonne,ligne` à partir de `0,0`. Appuyez sur un coin, puis sur l'autre : l'extension pose la fenêtre active sur la boîte qu'ils couvrent, après l'avoir sortie du plein écran ou de la maximisation, et le deck revient à l'accueil avec OK. Sans appui pendant 5 s, la page revient seule à l'accueil ; la dernière touche compte les secondes restantes dans son coin inférieur droit, à partir de 5, et repart à chaque appui. Les touches sont rayées pour lire lignes et colonnes d'un coup d'œil : en comptant à partir de 0 comme leurs étiquettes, une ligne paire est orange, une ligne impaire bleue, et une colonne paire la teinte la plus vive de la couleur de sa ligne. La fenêtre active apparaît sur la grille en gris translucide, sur la part de chaque touche qu'elle couvre, avant le premier coin et pendant le choix du second, entourée de ce gris sur le premier coin choisi ; elle est lue chaque seconde tant que la page est affichée, par `GetFocusedWindowRect` de l'extension (son contrat 1.8), ou, avec une extension plus ancienne, par `GetFocusedWindowId`, `ListWindows` et `GetMonitorGeometry`, qui ne donnent que l'écran principal. Une fenêtre dont l'application refuse une taille aussi petite que sa boîte (une taille minimale, fréquente sur les cases étroites d'un XL ou d'un Studio) finit plus grande, gardée dans la zone de travail par l'extension. Cinq secondes sans appui ramènent à l'accueil, et les touches qu'un deck signale au-delà de sa grille, comme les points tactiles d'un Neo, ne font rien.

<!-- [en] -->

### Layout page

The LAYOUT home button opens three window layout slots: SAVE 1-3 record every window, LOAD 1-3 put them back, and DEL 1-3, on a deck of four rows, ask before emptying a slot; on the home screen of a deck of three rows or more, the three keys under LAYOUT load a slot directly. Each window is saved with its screen, identified by its connector (`DP-1`, `HDMI-1`…), and its rectangle on that screen: a load puts it back on that same screen even when the screens were rearranged or plugged into other ports in another order, scales it on a screen of another size, and sends the windows of a screen that is absent to the primary one. Maximized and fullscreen windows get that state back once their rectangle has settled. A filled LOAD key previews its slot: one frame per screen that held a window, laid out as the screens were, with its windows inside.

Two toggles sit beside BACK, kept in `~/.config/erplibre-home/settings.json`: WKSP (`layout_workspaces`, on by default) also puts each window back on its workspace (or on every workspace, as saved); off, the windows stay on the workspaces they are on and only their screen and rectangle change. TERM (`layout_terminals`, off by default) makes a save also record which windows are terminals (ptyxis, GNOME Terminal, Console) and the folder of their shells, best effort, as the extension's terminals menu reads them; a load then reopens each saved terminal that is closed, with its terminal, in that folder, and places it like the others, while a terminal still open is only placed. The deck reads the windows with the extension's `CaptureLayout` and restores them with `RestoreLayout`, passing both options (its contract 1.10); with an older extension it uses `ListWindows` and `ApplyLayout`, which always restore the workspaces and reopen no terminal. A slot saved before the screens were recorded restores its windows at their saved coordinates, and previews them in one frame.

<!-- [fr] -->

### Page Dispositions

Le bouton d'accueil DISPO ouvre trois emplacements de disposition de fenêtres : ENREG 1-3 enregistrent toutes les fenêtres, LOAD 1-3 les remettent en place, et DEL 1-3, sur un deck de quatre rangées, demandent confirmation avant de vider un emplacement ; sur l'accueil d'un deck de trois rangées ou plus, les trois touches sous DISPO chargent un emplacement directement. Chaque fenêtre est enregistrée avec son écran, reconnu par son connecteur (`DP-1`, `HDMI-1`…), et son rectangle sur cet écran : un chargement la remet sur ce même écran même quand les écrans ont été réarrangés ou branchés sur d'autres ports dans un autre ordre, la met à l'échelle sur un écran d'une autre taille, et envoie les fenêtres d'un écran absent sur l'écran principal. Les fenêtres maximisées ou en plein écran retrouvent cet état une fois leur rectangle stabilisé. Une touche LOAD remplie montre un aperçu de son emplacement : un cadre par écran qui portait une fenêtre, placés comme l'étaient les écrans, avec ses fenêtres dedans.

Deux bascules se trouvent à côté de RETOUR, gardées dans `~/.config/erplibre-home/settings.json` : ESPACE (`layout_workspaces`, activée par défaut) remet aussi chaque fenêtre sur son espace de travail (ou sur tous les espaces, comme enregistré) ; désactivée, les fenêtres restent sur les espaces où elles sont et seuls leur écran et leur rectangle changent. TERM (`layout_terminals`, désactivée par défaut) fait aussi enregistrer quelles fenêtres sont des terminaux (ptyxis, GNOME Terminal, Console) et le dossier de leurs shells, au mieux, comme les lit le menu des terminaux de l'extension ; un chargement rouvre alors chaque terminal enregistré qui est fermé, avec son terminal, dans ce dossier, et le place comme les autres, tandis qu'un terminal encore ouvert est seulement placé. Le deck lit les fenêtres par `CaptureLayout` de l'extension et les restaure par `RestoreLayout`, en passant les deux options (son contrat 1.10) ; avec une extension plus ancienne, il utilise `ListWindows` et `ApplyLayout`, qui restaurent toujours les espaces de travail et ne rouvrent aucun terminal. Un emplacement enregistré avant que les écrans le soient remet ses fenêtres à leurs coordonnées enregistrées, et les montre dans un seul cadre.

<!-- [en] -->

### Workspaces page

The workspace home button shows the label the ERPLibre Home extension puts in the top bar for the active GNOME workspace, with its row or column prefix when the extension shows one (`R2 · Code`), on a dark shade of that workspace's colour under a band of the colour itself; it follows switches and renames within a second. Before the first read it shows WKSP; without the extension, WKSP N/A; with an extension older than its contract 1.7, EXT OLD. Its page has BACK, RENAME, which opens in GNOME Shell the same rename dialog as the extension's workspaces menu, for the active workspace, and one key per workspace in index order, its label on its colour, with that workspace's own row or column prefix when the extension shows one (`R1 · Mail`, `R2 · Code`), the active one lighter and framed; a press switches to that workspace. When the workspaces outnumber the keys, the last key is MORE, and the page opens on the screen that holds the active workspace. The workspaces are read from the extension's `GetWorkspaces` every second, only while the button or the page shows.

<!-- [fr] -->

### Page Espaces de travail

Le bouton d'accueil des espaces de travail montre l'étiquette que l'extension ERPLibre Home met dans la barre supérieure pour l'espace de travail GNOME actif, avec son préfixe de ligne ou de colonne quand l'extension en montre un (`L2 · Code`), sur une teinte sombre de la couleur de cet espace sous une bande de la couleur elle-même ; il suit les changements d'espace et les renommages en moins d'une seconde. Avant la première lecture, il montre ESPACE ; sans l'extension, ESPACE N/D ; avec une extension plus ancienne que son contrat 1.7, EXT ANCIEN. Sa page a RETOUR, NOMMER, qui ouvre dans GNOME Shell la même fenêtre de renommage que le menu des espaces de travail de l'extension, pour l'espace actif, et une touche par espace de travail dans l'ordre des index, son étiquette sur sa couleur, avec le préfixe de ligne ou de colonne de cet espace quand l'extension en montre un (`L1 · Courriel`, `L2 · Code`), l'actif plus clair et encadré ; un appui bascule vers cet espace. Quand les espaces dépassent les touches, la dernière touche est PLUS, et la page s'ouvre sur l'écran qui contient l'espace actif. Les espaces de travail sont lus par `GetWorkspaces` de l'extension chaque seconde, seulement tant que le bouton ou la page est affiché.

<!-- [en] -->

### Terminals page

The TERM home button, on a terminal icon, counts the terminal windows (ptyxis, GNOME Terminal, Console) and opens one key per window, in the order of the ERPLibre Home extension: by workspace, windows on every workspace last, then by window. Each key shows, on its first line, the place of the window's workspace in the layout in GNOME Shell's language (`R2C3` on a grid, `C3` on a single row, `R3` on a single column; `L2C3`, `L3` in a French Shell), then the window's name, or its title when it has none, on a dark shade of the workspace's colour (the theme's for a workspace without one) under a band of the window's own colour, or of the workspace's when the window has none; the focused window is lighter and framed. A window on every workspace has no place and keeps its own colour. A tap focuses the window. Holding a key 3 s, while a ring fills around it from 12 o'clock, opens that window's menu: BACK to the list, the window itself on a deck of 8 keys or more (a press focuses it), RENAME, which opens in GNOME Shell the same rename dialog as the extension's terminals menu, NO COLOR, and one key per colour of the extension's palette, the current one framed, MORE paging them on a small deck. A release before 3 s is a tap; another key pressed meanwhile cancels the hold. Both act on the window the key showed when pressed, even when the list has moved since; ERR when that window has closed. Names and colours are the extension's, shared with its terminals menu, and survive a restart of GNOME Shell. Before the first read the button shows TERM; without the extension, TERM N/A; with an extension older than its contract 1.9, EXT OLD. The windows are read from the extension's `ListTerminals` every second, with its `GetWorkspaces` for the workspaces' colours and places (the places from its contract 1.12; an older extension shows none, and a failed read leaves the windows' own colours), only while the button or a terminals page shows; when the window of an open menu closes, the menu goes back to the list.

<!-- [fr] -->

### Page Terminaux

Le bouton d'accueil TERM, sur une icône de terminal, compte les fenêtres de terminal (ptyxis, GNOME Terminal, Console) et ouvre une touche par fenêtre, dans l'ordre de l'extension ERPLibre Home : par espace de travail, les fenêtres présentes sur tous les espaces en dernier, puis par fenêtre. Chaque touche montre, sur sa première ligne, la place de l'espace de travail de la fenêtre dans la disposition, écrite dans la langue de GNOME Shell (`L2C3` sur une grille, `C3` sur une seule ligne, `L3` sur une seule colonne dans un Shell en français, `R2C3`, `C3`, `R3` en anglais), puis le nom de la fenêtre, ou son titre quand elle n'en a pas, sur une teinte sombre de la couleur de l'espace de travail (celle du thème pour un espace sans couleur) sous une bande de la couleur propre de la fenêtre, ou de celle de l'espace quand la fenêtre n'en a pas ; la fenêtre active est plus claire et encadrée. Une fenêtre présente sur tous les espaces n'a pas de place et garde sa propre couleur. Un appui bref met la fenêtre au premier plan. Garder une touche enfoncée 3 s, pendant qu'un anneau se remplit autour d'elle à partir de midi, ouvre le menu de cette fenêtre : RETOUR vers la liste, la fenêtre elle-même sur un deck de 8 touches ou plus (un appui la met au premier plan), NOMMER, qui ouvre dans GNOME Shell la même fenêtre de renommage que le menu des terminaux de l'extension, SANS COULEUR, et une touche par couleur de la palette de l'extension, la couleur actuelle encadrée, PLUS les faisant défiler sur un petit deck. Relâcher avant 3 s donne un appui bref ; une autre touche enfoncée entre-temps annule l'appui long. L'un et l'autre visent la fenêtre que la touche montrait à l'appui, même si la liste a bougé depuis ; ERR quand cette fenêtre s'est fermée. Les noms et les couleurs sont ceux de l'extension, partagés avec son menu des terminaux, et survivent à un redémarrage de GNOME Shell. Avant la première lecture, le bouton montre TERM ; sans l'extension, TERM N/D ; avec une extension plus ancienne que son contrat 1.9, EXT ANCIEN. Les fenêtres sont lues par `ListTerminals` de l'extension chaque seconde, avec son `GetWorkspaces` pour les couleurs et les places des espaces de travail (les places à partir de son contrat 1.12 ; une extension plus ancienne n'en montre pas, et une lecture ratée laisse aux fenêtres leurs propres couleurs), seulement tant que le bouton ou une page des terminaux est affiché ; quand la fenêtre d'un menu ouvert se ferme, le menu revient à la liste.

<!-- [en] -->

### Surveillance and doctor

The deck keeps an alert book: the problems open now and the history of the alerts, the 200 newest, kept in `$XDG_STATE_HOME/erplibre-home/alerts.json` across restarts. Two sources fill it. ERPLibre's doctor, `script/todo/erplibre_home_doctor.py --json`, which the deck runs with `.venv.erplibre` in a thread every minute, probes the known problems before any key is pressed (the extension, the tracker, the deck service, the settings, the tools the plugins need), with stable ids shared with TODO › ERPLibre Home › Diagnosis. The deck itself records what goes wrong while it runs: an ERR flash with a reason, an exception of a plugin, and the problems a plugin reports by id, such as the timers plugin with the reason the extension gives for the tracker (`tracker_absent`, `tracker_disabled`, `tracker_error`, `tracker_api_changed`). A failure that reads as the extension's D-Bus object missing is held 10 s and dropped when the object is back by then: a hot reload of the extension removes it for a few seconds. The doctor likewise opens a problem of the extension's D-Bus interface only when a second probe, 10 s later, still finds it. A method missing on a present object is a contract mismatch and is recorded at once.

SURV, a permanent home key (also on the last key of the deck on every home page that does not show its button), is red while a broken problem is open, orange while only degraded ones are. Its page has one key per probe group (extension, tracker, service, settings, tools, translator, hooks, then each plugin that failed): dim when nothing is open, red or orange with the number of open problems otherwise. A group key opens the page of that group: BACK returns to the groups, SHOW (with the group's name below it) opens in the ERPLibre Home extension the log of that group, its open problems with the commands that repair them and its alerts, then one key per open problem, red or orange, MORE paging them on a small deck. A group with nothing open shows ALL OK, or NOT PROBED before its first probe. HIST shows the newest alerts, their age and group, one per key, and opens the whole history in the extension.

The doctor has no key of its own: its repairs are reached from the Surveillance page. A problem key of a group page opens its confirmation page: CANCEL, which returns to the group, the problem (its log), and one key per repair, OK for those the deck runs, the name alone for a manual one, which opens the log. A problem the doctor does not know, such as the failure of a plugin, opens the group's log instead. Nothing runs before OK is pressed. The tracker absent offers two: GNOME's own install dialog for the tracker alone (no sudo), or the whole set of suggested GNOME extensions in a terminal. A repair that needs sudo always runs in a terminal (ptyxis, gnome-terminal, kgx, then xterm) through the doctor's `--run-repair`, which shows the exact command and asks before running it; the password is typed there, never through the deck, and nothing uses pkexec. After a repair the doctor probes again and the deck returns to the group page: a solved problem disappears, one that needs a new session stays orange as RELOGIN. With the surveillance plugin turned off (`DECK_PLUGINS_OFF`) and the doctor on, the doctor still probes, but none of its repairs is reachable from the deck: keep both on to repair.

<!-- [fr] -->

### Surveillance et docteur

Le deck tient un registre d'alertes : les problèmes ouverts et l'historique des alertes, les 200 plus récentes, gardé dans `$XDG_STATE_HOME/erplibre-home/alerts.json` d'un démarrage à l'autre. Deux sources le remplissent. Le docteur d'ERPLibre, `script/todo/erplibre_home_doctor.py --json`, que le deck lance avec `.venv.erplibre` dans un fil chaque minute, sonde les problèmes connus avant tout appui (l'extension, le tracker, le service du deck, les réglages, les outils dont les plugins ont besoin), avec des identifiants stables partagés avec TODO › ERPLibre Home › Diagnostic. Le deck consigne lui-même ce qui échoue pendant qu'il tourne : un clignotement ERR qui porte une raison, une exception d'un plugin, et les problèmes qu'un plugin signale par identifiant, comme le plugin des minuteurs avec la raison que l'extension donne pour le tracker (`tracker_absent`, `tracker_disabled`, `tracker_error`, `tracker_api_changed`). Un échec qui se lit comme l'objet D-Bus de l'extension absent est retenu 10 s et abandonné quand l'objet est revenu entre-temps : un rechargement à chaud de l'extension le retire quelques secondes. De même, le docteur n'ouvre un problème de l'interface D-Bus de l'extension que si une seconde sonde, 10 s plus tard, le trouve encore. Une méthode absente d'un objet présent est un écart de contrat, consigné aussitôt.

SURV, une touche d'accueil permanente (aussi sur la dernière touche du deck sur chaque page d'accueil qui ne montre pas son bouton), est rouge tant qu'un problème cassé est ouvert, orange tant que seuls des problèmes dégradés le sont. Sa page a une touche par groupe de sondes (extension, tracker, service, réglages, outils, traducteur, hooks, puis chaque plugin qui a échoué) : éteinte quand rien n'est ouvert, rouge ou orange avec le nombre de problèmes ouverts sinon. Une touche de groupe ouvre la page de ce groupe : RETOUR revient aux groupes, AFFICHER (avec le nom du groupe en dessous) ouvre dans l'extension ERPLibre Home le journal de ce groupe, ses problèmes ouverts avec les commandes qui les réparent et ses alertes, puis une touche par problème ouvert, rouge ou orange, PLUS les faisant défiler sur un petit deck. Un groupe sans problème ouvert montre TOUT OK, ou NON SONDÉ avant sa première sonde. HIST montre les alertes les plus récentes, leur âge et leur groupe, une par touche, et ouvre tout l'historique dans l'extension.

Le docteur n'a pas de touche à lui : ses réparations s'atteignent depuis la page Surveillance. Une touche de problème d'une page de groupe ouvre sa page de confirmation : ANNULER, qui revient au groupe, le problème (son journal), et une touche par réparation, OK pour celles que le deck lance, le nom seul pour une réparation manuelle, qui ouvre le journal. Un problème que le docteur ne connaît pas, comme l'échec d'un plugin, ouvre plutôt le journal du groupe. Rien ne se lance avant l'appui sur OK. Le tracker absent en propose deux : la fenêtre d'installation de GNOME pour le tracker seul (sans sudo), ou tout le lot d'extensions GNOME suggérées dans un terminal. Une réparation qui demande sudo passe toujours par un terminal (ptyxis, gnome-terminal, kgx, puis xterm) qui lance `--run-repair` du docteur : il montre la commande exacte et demande avant de la lancer ; le mot de passe se tape là, jamais par le deck, et rien ne passe par pkexec. Après une réparation, le docteur sonde de nouveau et le deck revient à la page du groupe : un problème réglé disparaît, un qui demande une nouvelle session reste orange en RECONN. Le plugin surveillance désactivé (`DECK_PLUGINS_OFF`) et le docteur actif, le docteur sonde toujours, mais aucune de ses réparations ne s'atteint depuis le deck : garder les deux actifs pour réparer.

<!-- [en] -->

### Info page

The INFO home button opens what runs: key 0 is BACK, then one key per item, in this order. DECK: the deck's contract version, the short commit of its clone, and HOT while the hot reload watcher runs, so the code of the working tree is the code on the deck; with the watcher off, RESTART in orange once the checkout has moved since the deck started. EXT: the ERPLibre Home extension's GNOME state (ON, OFF, ERROR, OUTDATED, ABSENT), its version and the version of its contract (`v1 c1.10`), dim green when all is well, orange with NEED 1.10 when its contract is older than the one the deck relies on, `c2.0≠1.10` when it has a newer major, or NO D-BUS when its D-Bus object does not answer, red when it does not run. SHELL EXT: every installed GNOME Shell extension, counted: the number ON, then the number in ERROR or OUT OF DATE while enabled in red when there is one, else the number OFF (a turned off extension counts as OFF, whatever its state); orange while one is enabled but not active. A press opens the extensions page: BACK returns to the Info page, then one key per extension, the enabled ones first, then by name, MORE paging them on a small deck; each key shows the extension's name on two lines and its state (ON, OFF, ERROR, OUTDATED, or a short word for a transient state: STARTING, STOPPING, LOADING, REMOVED), dim green when active, grey when disabled, red in error or out of date, orange otherwise. Pressing an extension opens its own page: BACK returns to the list, then the extension's key, ENABLE or DISABLE, and PREFS when the extension has preferences, which opens its preferences window. Each runs `gnome-extensions` and flashes OK or ERR; the page then shows the new state. GNOME shows one preferences window at a time: while another one is open, PREFS brings that window forward instead and reads PREFS OPEN in orange for a few seconds; close it, then press PREFS again. Disabling ERPLibre Home itself cuts the deck's D-Bus features, so its DISABLE asks first: a press turns it into DISABLE SURE? in red, and a second press within 5 s disables; any other key, or the delay, cancels. The page returns to the list once the extension is uninstalled. ERPLIBRE: the checkout's release and Odoo version. GNOME: GNOME Shell's version and the session type. KERNEL, cut to fit a key, UPTIME, and LOAD, the 1-minute load with the CPU count, orange from one runnable task per CPU and red from two. PROBLEMS: the number of problems open in the alert book, coloured like SURV; a press opens the Surveillance page. When the items outnumber the keys, the last key is MORE.

The page reads `gnome-extensions info`, the extension's `CONTRACT.md` and `gnome-extensions list --details` every 5 s while it, the extensions page or an extension's page shows, and `gnome-shell --version` until it answers once, only while the page shows and away from the deck's lock; the commit is read from the clone's `.git` without running git, the rest from `/proc` and the checkout's version files. Before the first read each item shows "…"; what cannot be read shows N/A (`?` for the extension's state without `gnome-extensions`), and the journal says why once.

<!-- [fr] -->

### Page Info

Le bouton d'accueil INFO ouvre ce qui tourne : la touche 0 est RETOUR, puis une touche par élément, dans cet ordre. DECK : la version du contrat du deck, le commit court de son clone, et À CHAUD tant que la surveillance du rechargement à chaud tourne, si bien que le code de l'arbre de travail est celui du deck ; surveillance coupée, REDÉM en orange dès que le checkout a bougé depuis le démarrage du deck. EXT : l'état GNOME de l'extension ERPLibre Home (ACTIVE, INACTIVE, ERREUR, PÉRIMÉE, ABSENTE), sa version et celle de son contrat (`v1 c1.10`), vert éteint quand tout va bien, orange avec MIN 1.10 quand son contrat est plus ancien que celui dont le deck dépend, `c2.0≠1.10` quand sa version majeure est plus récente, ou D-BUS ABS quand son objet D-Bus ne répond pas, rouge quand elle ne tourne pas. EXT SHELL : les extensions GNOME Shell installées, comptées : le nombre ACTIVE, puis le nombre en erreur ou périmées parmi les activées, en rouge, quand il y en a, sinon le nombre INACT (une extension désactivée compte INACT, quel que soit son état) ; orange tant qu'une extension activée ne tourne pas. Un appui ouvre la page des extensions : RETOUR revient à la page Info, puis une touche par extension, les activées d'abord, puis par nom, PLUS les faisant défiler sur un petit deck ; chaque touche montre le nom de l'extension sur deux lignes et son état (ACTIVE, INACTIVE, ERREUR, PÉRIMÉE, ou un mot court pour un état transitoire : DÉMARRE, S'ARRÊTE, TÉLÉCH., RETIRÉE), vert éteint quand elle tourne, gris quand elle est désactivée, rouge en erreur ou périmée, orange sinon. Un appui sur une extension ouvre sa propre page : RETOUR revient à la liste, puis la touche de l'extension, ACTIVER ou DÉSACTIV., et RÉGLAGES quand l'extension a des préférences, qui ouvre leur fenêtre. Chacune lance `gnome-extensions` et affiche OK ou ERR ; la page montre ensuite le nouvel état. GNOME n'affiche qu'une fenêtre de préférences à la fois : tant qu'une autre est ouverte, RÉGLAGES ramène plutôt cette fenêtre au premier plan et affiche RÉGLAGES OUVERTS en orange quelques secondes ; la fermer, puis appuyer de nouveau sur RÉGLAGES. Désactiver ERPLibre Home elle-même coupe les fonctions D-Bus du deck, aussi son DÉSACTIV. demande d'abord : un appui la change en DÉSACTIV. CERTAIN? en rouge, et un second appui dans les 5 s désactive ; toute autre touche, ou le délai, annule. La page revient à la liste une fois l'extension désinstallée. ERPLIBRE : la version du checkout et celle d'Odoo. GNOME : la version de GNOME Shell et le type de session. NOYAU, raccourci pour tenir sur une touche, ALLUMÉ (`2j 7h`), et CHARGE, la charge sur 1 minute avec le nombre de processeurs, orange dès une tâche prête par processeur et rouge dès deux. ALERTES : le nombre de problèmes ouverts dans le registre d'alertes, coloré comme SURV ; un appui ouvre la page Surveillance. Quand les éléments dépassent les touches, la dernière est PLUS.

La page lit `gnome-extensions info`, le `CONTRACT.md` de l'extension et `gnome-extensions list --details` toutes les 5 s tant qu'elle, la page des extensions ou la page d'une extension est affichée, et `gnome-shell --version` jusqu'à ce qu'il réponde une fois, seulement tant que la page est affichée et hors du verrou du deck ; le commit se lit dans le `.git` du clone sans lancer git, le reste dans `/proc` et les fichiers de version du checkout. Avant la première lecture, chaque élément montre « … » ; ce qui ne se lit pas montre N/D (`?` pour l'état de l'extension sans `gnome-extensions`), et le journal dit pourquoi une fois.

<!-- [en] -->

### Home key layout (`keymap.json`)

Without a layout, the home buttons take row 0 in their order (and row 1 on a deck of three rows or more), and the dashboard every other key from row 1 on. When the buttons outnumber those rows, none is dropped: the last key of the button rows is MORE, with the page and the page count (`MORE 1/2`), and each press shows the next buttons, the first again after the last. The keys a page leaves free in the button rows stay empty, so the dashboard keeps its keys on every page, and coming back from a button's page shows the home page that holds it. A deck whose buttons fit, such as the XL, shows no MORE. The layout shortcuts, three keys of the last row under LAYOUT, show only on a deck of three rows or more: on a two-row deck that row holds the mic and SURV. `~/.config/erplibre-home/keymap.json` replaces that for the deck models it names. The GNOME extension writes it, from a layout Odoo offers and the employee applies; the deck program reads it each time it starts, or its deck comes back. Format 1:

<!-- [fr] -->

### Disposition des touches d'accueil (`keymap.json`)

Sans disposition, les boutons d'accueil prennent la rangée 0 dans leur ordre (et la rangée 1 sur un deck de trois rangées ou plus), et le tableau de bord toutes les autres touches à partir de la rangée 1. Quand les boutons dépassent ces rangées, aucun n'est abandonné : la dernière touche des rangées de boutons est PLUS, avec la page et le nombre de pages (`PLUS 1/2`), et chaque appui montre les boutons suivants, puis de nouveau les premiers après les derniers. Les touches qu'une page laisse libres dans les rangées de boutons restent vides, si bien que le tableau de bord garde ses touches sur chaque page, et le retour depuis la page d'un bouton montre la page d'accueil qui le contient. Un deck où tous les boutons tiennent, comme le XL, ne montre pas PLUS. Les raccourcis de dispositions de fenêtres, trois touches de la dernière rangée sous LAYOUT, n'apparaissent que sur un deck de trois rangées ou plus : sur un deck de deux rangées, cette rangée porte le micro et SURV. `~/.config/erplibre-home/keymap.json` remplace cela pour les modèles de deck qu'il nomme. L'extension GNOME l'écrit, à partir d'une disposition qu'Odoo propose et que l'employé applique ; le programme du deck le lit à chaque démarrage, ou au retour de son deck. Format 1 :

<!-- [common] -->

```json
{"format": 1, "revision": 7,
 "layouts": {"0084": {"keys": [
   {"key": 0, "action": "plugin:timers", "icon": "timer", "label": "Timers"},
   {"key": 1, "action": "tiles"},
   {"key": 2, "action": "empty"}]}}}
```

<!-- [en] -->

- `layouts`: by USB product id, 4 lowercase hex digits, at most 16 models.
- `keys`: at most the model's key count. `key` is an integer from 0 to the key count minus one, used once. `action` is `plugin:<id>` (that plugin's home button), `tiles` (a dashboard key) or `empty` (a black key). `icon` is a name of `ui/icons.py` `ICONS`, or absent. `label` has at most 16 characters and no control character, or is absent.
- With a layout, it is the home screen: a plugin's home button goes to the key that names it, and a plugin with a home button the layout does not name gets no key. Fixtures (the mic, the layout shortcuts) only take keys the layout does not name. The dashboard takes the `tiles` keys, then every key left. `icon` and `label` replace the icon and the text of the home button; its colour and state stay the plugin's.
- A missing or unreadable file, another `format`, more than 16 models, a model absent, a layout without a `keys` list or with more entries than keys: the automatic layout. An invalid entry is skipped; a `plugin:<id>` of a plugin turned off or absent leaves its key black. Each case is one journal line, ten at most per start, then one line counting the rest.
- Dials and the touch screen of the Stream Deck + are outside format 1; the controller (`DECK_PROGRAM=controller`) ignores the file.

`--catalog` gives what a layout may name on this checkout: `{"format": 1, "actions": [...], "icons": [...], "models": {"0084": {"cols": 4, "rows": 2, "keys": 8}, ...}}`. The actions are, sorted, the loaded plugins with a home button and the plugins turned off by `DECK_PLUGINS_OFF` (listed from their file name without being imported, and left out when their file, read without being run, shows they have no home button: a `PLUGIN = Plugin(...)` with no `home_button`, or `home_button=None`), then `tiles` and `empty`; an id of more than 64 characters, which a layout cannot name, is left out; the models are every deck with a screen the Stream Deck library knows.

<!-- [fr] -->

- `layouts` : par identifiant de produit USB, 4 chiffres hexadécimaux minuscules, au plus 16 modèles.
- `keys` : au plus le nombre de touches du modèle. `key` est un entier de 0 au nombre de touches moins un, employé une fois. `action` vaut `plugin:<id>` (le bouton d'accueil de ce plugin), `tiles` (une touche du tableau de bord) ou `empty` (une touche noire). `icon` est un nom de `ui/icons.py` `ICONS`, ou absent. `label` a au plus 16 caractères et aucun caractère de contrôle, ou est absent.
- Avec une disposition, elle fait l'écran d'accueil : le bouton d'accueil d'un plugin va à la touche qui le nomme, et un plugin à bouton d'accueil que la disposition ne nomme pas n'a pas de touche. Les fixtures (le micro, les raccourcis de dispositions de fenêtres) ne prennent que des touches que la disposition ne nomme pas. Le tableau de bord prend les touches `tiles`, puis toutes les touches restantes. `icon` et `label` remplacent l'icône et le texte du bouton d'accueil ; sa couleur et son état restent ceux du plugin.
- Fichier absent ou illisible, autre `format`, plus de 16 modèles, modèle absent, disposition sans liste `keys` ou avec plus d'entrées que de touches : la disposition automatique. Une entrée invalide est sautée ; un `plugin:<id>` d'un plugin coupé ou absent laisse sa touche noire. Chaque cas fait une ligne de journal, dix au plus par démarrage, puis une ligne qui compte le reste.
- Les molettes et l'écran tactile du Stream Deck + sont hors du format 1 ; le contrôleur (`DECK_PROGRAM=controller`) ignore le fichier.

`--catalog` donne ce qu'une disposition peut nommer sur ce checkout : `{"format": 1, "actions": [...], "icons": [...], "models": {"0084": {"cols": 4, "rows": 2, "keys": 8}, ...}}`. Les actions sont, triés, les plugins chargés à bouton d'accueil et les plugins coupés par `DECK_PLUGINS_OFF` (listés d'après leur nom de fichier sans être importés, et laissés de côté quand leur fichier, lu sans être exécuté, montre qu'ils n'ont pas de bouton d'accueil : un `PLUGIN = Plugin(...)` sans `home_button`, ou avec `home_button=None`), puis `tiles` et `empty` ; un identifiant de plus de 64 caractères, qu'une disposition ne peut nommer, est laissé de côté ; les modèles sont tous les decks à écran que connaît la bibliothèque Stream Deck.

<!-- [en] -->

### Writing a plugin

A plugin is one `.py` file. Its id is its file stem (`[a-z][a-z0-9_]*`; files starting with `_` are skipped) and it exposes `PLUGIN = Plugin(api=PLUGIN_API, ...)`. Every callable receives a `Context` (`ctx`) and runs with the kernel lock held. This plugin adds a home button and one page with a back key:

<!-- [fr] -->

### Écrire un plugin

Un plugin est un fichier `.py`. Son identifiant est le nom du fichier sans extension (`[a-z][a-z0-9_]*` ; les fichiers qui commencent par `_` sont ignorés) et il expose `PLUGIN = Plugin(api=PLUGIN_API, ...)`. Chaque fonction reçoit un `Context` (`ctx`) et s'exécute avec le verrou du noyau tenu. Ce plugin ajoute un bouton d'accueil et une page avec une touche retour :

<!-- [common] -->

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

<!-- [en] -->

A `Plugin` also takes `fixtures` (keys placed on the home screen), `tiles` (dashboard tiles), `home_tick`, `setup(ctx)` and `shutdown(ctx)`; `plugin.py` documents each. `shutdown` runs with the lock held (without it when a key press still holds it after 5 s): it must not take `ctx.locked()` nor wait for a thread that does. A thread a plugin starts takes the lock with `with ctx.locked():`.

A plugin of the user goes in `$XDG_CONFIG_HOME/erplibre-home/deck-plugins/` (`~/.config/erplibre-home/deck-plugins/` when unset), and replaces a plugin of the repository with the same id. **Trust:** user plugins run inside the deck service with the user's rights, like a shell profile; put there only code you wrote or read.

<!-- [fr] -->

Un `Plugin` prend aussi `fixtures` (touches placées sur l'accueil), `tiles` (tuiles du tableau de bord), `home_tick`, `setup(ctx)` et `shutdown(ctx)` ; `plugin.py` documente chacun. `shutdown` s'exécute verrou tenu (sans lui quand une touche le tient encore après 5 s) : il ne doit ni prendre `ctx.locked()` ni attendre un fil qui le prend. Un fil lancé par un plugin prend le verrou par `with ctx.locked():`.

Un plugin de l'utilisateur va dans `$XDG_CONFIG_HOME/erplibre-home/deck-plugins/` (`~/.config/erplibre-home/deck-plugins/` si la variable est absente) et remplace le plugin du dépôt de même identifiant. **Confiance :** les plugins de l'utilisateur s'exécutent dans le service du deck avec les droits de l'utilisateur, comme un profil de shell ; n'y mettre que du code écrit ou relu par soi.

<!-- [en] -->

#### Slow actions, polls and settings

A callable runs with the lock held, so it must not wait on a process. `ctx.run_blocking(work, then=None)` runs `work()` in a thread, without the lock, and returns `True`:

- `work` takes no argument and touches only what it captured before the call, plus `ctx.dbus` and `ctx.log`; never `ctx` itself.
- The pressed key shows "…" while the job runs and the rest of the deck stays usable.
- On the next loop pass, under the lock, the kernel calls `then(ctx, result, error)` (`error` is the exception `work` raised, or `None`). `then` renders itself, like a handler. Without `then`, the kernel flashes OK when `error` is `None` and the result is truthy, ERR otherwise, and renders.
- A plugin has one job at a time: `run_blocking` while one runs returns `False` and flashes ERR. A press that would reach a busy plugin flashes ERR without calling it; key 0 of its page (BACK on most pages) goes home instead. Its polls and ticks wait.
- A job that raises is journaled once, with its traceback, before `then` runs.

`Plugin.polls` is a list of `Poll(period, active, read, store)`. A render reads `ctx.state()` and starts no process; a poll fills that state:

- `active(ctx)` (lock held) says whether the data is needed now, for example because the plugin's page shows.
- `read()` (no lock) runs the processes and returns the data. It never touches `ctx`; a failing `read` keeps the previous data.
- A `read` that writes its own failures wraps its pass in `with repeat_log.watch() as log:`, where `repeat_log = RepeatLog(write, what)` is created once with the module: `log(msg)` records a failure, written once while it repeats on every pass, again when it changes, and `what: recovered` is written on the first pass without failure. A pass that comes more than `RepeatLog.FORGET_SEC` (10 s) after the last one, the poll having been inactive, starts afresh: its failures are written again.
- `store(ctx, data)` (lock held) keeps the data in `ctx.state()` and returns `True` to ask for one render.

`ctx.setting(name, default=None)` reads a deck setting given to the kernel at start (`session_refresh_sec`, from `DECK_SESSION_REFRESH_SEC`), or `default`. A render may run before the first poll ends: set the state in `setup(ctx)`. This plugin runs a job on a key press and shows a counter that a poll refreshes:

<!-- [fr] -->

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

<!-- [common] -->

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

<!-- [en] -->

#### Reporting problems

`ctx.report(problem_id, severity="broken", message="", detail="", group=None)` opens a problem in the deck's alert book, shown on the Surveillance page; `"degraded"` is the milder severity, and `"ok"` resolves the problem. A report that repeats the open problem only refreshes it, so a poll may report on every pass. The id follows `[a-z][a-z0-9_.-]{0,63}`: one of the doctor's catalogue when the problem is one it knows, so its Surveillance group page offers the doctor's repair. `ctx.flash(False, reason)` also records the reason as an alert of the plugin, for 10 minutes; `grace=False` skips the 10 s D-Bus grace delay, for a failure that is not the extension's D-Bus. `ctx.alerts()` reads the book. These are additions to `PLUGIN_API` 1: a plugin that ignores them works as before.

#### Long presses

A page that passes `holds=` and `hold=` to `Page` gets long presses: a press of a key for which `holds(ctx, key)` is true shows a ring that fills around the key, and reaches `handle` only at the release, as a short press; held 3 s (`kernel.HOLD_SEC`), it calls `hold(ctx, key)` once instead, and the release that follows reaches no one. Key 0 never holds; a flash, a page change or another key cancels the hold. A page without them sees a press at once, as before. This too is an addition to `PLUGIN_API` 1.

<!-- [fr] -->

#### Signaler un problème

`ctx.report(problem_id, severity="broken", message="", detail="", group=None)` ouvre un problème dans le registre d'alertes du deck, montré sur la page Surveillance ; `"degraded"` est la gravité moindre, et `"ok"` résout le problème. Un signalement qui répète le problème ouvert ne fait que le rafraîchir : un sondage peut signaler à chaque passage. L'identifiant suit `[a-z][a-z0-9_.-]{0,63}` : un de ceux du catalogue du docteur quand le problème est l'un des siens, pour que sa page de groupe de Surveillance propose la réparation du docteur. `ctx.flash(False, reason)` consigne aussi la raison comme alerte du plugin, pour 10 minutes ; `grace=False` saute le délai de grâce D-Bus de 10 s, pour un échec qui ne vient pas du D-Bus de l'extension. `ctx.alerts()` lit le registre. Ce sont des ajouts à `PLUGIN_API` 1 : un plugin qui les ignore marche comme avant.

#### Appuis longs

Une page qui passe `holds=` et `hold=` à `Page` reçoit les appuis longs : l'appui d'une touche pour laquelle `holds(ctx, key)` est vrai montre un anneau qui se remplit autour de la touche, et n'atteint `handle` qu'au relâchement, comme un appui bref ; gardée 3 s (`kernel.HOLD_SEC`), elle appelle `hold(ctx, key)` une fois à la place, et le relâchement qui suit n'atteint personne. La touche 0 n'a jamais d'appui long ; un flash, un changement de page ou une autre touche annule l'appui long. Une page sans eux reçoit l'appui aussitôt, comme avant. C'est aussi un ajout à `PLUGIN_API` 1.

<!-- [en] -->

## Translator

The speech-to-text translator (`translator.py`, its page in the
`translate` plugin, `translator_doctor.py`, `translator_test.py`,
`translator_stream.py`) is described in [TRANSLATOR.md](TRANSLATOR.md).

## Inside ERPLibre

ERPLibre clones this repository at `script/stream_deck/deck/`, installs
`requirements.txt` in its `.venv.streamdeck`, and runs the deck program
as its `erplibre-home-streamdeck` user service. The deck then finds the
ERPLibre checkout three levels up from the clone, or in the variable
`ERPLIBRE_ROOT` when it is set and not empty, and uses these files of
it:

- `script/install/erplibre_home_settings.sh`, which reads
  `DECK_PLUGINS_OFF` and `DECK_SESSION_REFRESH_SEC` in `streamdeck.conf`;
- `script/todo/todo.py` and `.venv.erplibre`, for the TODO terminals;
- `script/todo/source_todo.sh`, for key 0 of the controller.

Without a checkout, the deck runs with the default settings, and the TODO
keys flash ERR. The GNOME extension, a repository of its own
([erplibre-home-gnome-extension](https://github.com/TechnoLibre/erplibre-home-gnome-extension)),
gives the deck the D-Bus methods of window tiling, layouts, timers and
sessions; without it, those keys flash ERR.

<!-- [fr] -->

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

<!-- [en] -->

## Tests

The tests replace the Stream Deck library, Pillow and every outside
command, and need no deck. The pages are checked against the goldens of
`tests/fixtures/erplibre_streamdeck/`;
`STREAMDECK_GOLDEN=update-from-package` writes them from the run instead.
A golden is JSON with sorted keys and one line per key of a screen, so a
diff shows which key changed at which step.
A few tests run the real program, with the interpreter of
`STREAMDECK_PYTHON` or the one running the tests, and are skipped when it
lacks the Stream Deck library. Outside ERPLibre, the settings library is
replaced by `tests/fixtures/erplibre_home_settings.sh`.

`update-from-package` writes a golden from the package under test, so a
fault of the package lands in the golden as it lands in the output. This
risk is accepted, and the commit is where it is reviewed: a commit that
rewrites goldens lists, in its body, each rewritten golden and the
behaviour change behind it. A golden that changes without a behaviour
change is a bug.

<!-- [fr] -->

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

<!-- [end] -->
<!-- [common] -->

```bash
.venv/bin/python -m unittest discover -s tests
```

<!-- [en] -->

## Files

<!-- [fr] -->

## Fichiers

<!-- [common] -->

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

<!-- [en] -->

## License

AGPL-3.0 — [TechnoLibre](http://www.technolibre.ca), see `LICENSE`.

Third-party files in `Assets/` keep their own license, compatible with
AGPL-3.0: `Assets/ATTRIBUTION.txt` gives each file its license and source.

<!-- [fr] -->

## Licence

AGPL-3.0 — [TechnoLibre](http://www.technolibre.ca), voir `LICENSE`.

Les fichiers tiers de `Assets/` gardent leur propre licence, compatible avec
l'AGPL-3.0 : `Assets/ATTRIBUTION.txt` donne pour chacun sa licence et sa
source.
