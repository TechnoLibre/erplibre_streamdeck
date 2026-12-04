# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""Translation of the few deck labels short enough to fit a key."""

import os


# Lookup table for the few deck labels short enough to translate
# without overflowing a 72×72 pixel button. Most labels stay in their
# universal English/abbreviation form (TILE, OK, REC, STOP, BT, FOCUS,
# A11Y, etc.) since translating them would either lose recognition
# (TILE → TUILE) or no longer fit the rendered glyph budget.
LANG = os.environ.get('LANG', 'en').lower()[:2]
LABELS = {
    'fr': {
        # Navigation / actions
        'BACK':       'RETOUR',
        'QUIT':       'QUITTER',
        'KILL':       'TUER',
        'CANCEL':     'ANNULER',
        'CLEAR':      'EFFACER',
        'DELETE':     'SUPPR',
        'NEW':        'NOUV',
        # Timer page
        'RFSH':       'ACTUAL',
        'RESET\nALL': 'RAZ\nTOUT',
        'RESET':      'RAZ',
        'ALL?':       'TOUT?',
        'RESET\nALL?': 'RAZ\nTOUT?',
        'EXPT\nCSV':  'EXP\nCSV',
        'NO\nTIMERS': 'AUCUN\nMINUT',
        # Idle screen titles
        'TILE':       'TUILE',
        'TIMER':      'MINUT',
        'SOUND':      'SON',
        'LAYOUT':     'DISPO',
        'TRANSL':     'TRADUC',
        # Sound / mic / bluetooth labels
        'MIC\nN/A':   'MIC\nN/D',
        'MIC\nON':    'MIC\nON',
        'MIC\nOFF':   'MIC\nMUET',
        'MIC\nMUTE':  'MIC\nMUET',
        'OUT\nMUTE':  'SORT\nMUET',
        'BT\nN/A':    'BT\nN/D',
        # Under BACK on the sound device pickers
        'OUT':        'SORT',
        'MIC':        'MIC',
        # Layout slot prompts
        'SAVE':       'ENREG',
        'EMPTY':      'VIDE',
        'WKSP\nON':   'ESPACE\nOUI',
        'WKSP\nOFF':  'ESPACE\nNON',
        'TERM\nON':   'TERM\nOUI',
        'TERM\nOFF':  'TERM\nNON',
        # Errors
        'NO\nEXT':    'EXT\nABS',
        'DECK\nTOO\nSMALL': 'DECK\nTROP\nPETIT',
        # Project shortcuts
        'TODO':       'TODO',
        'ENTER\n↵':   'ENTRER\n↵',
        'FORGET':     'OUBLI',
        # Claude session page
        'FOCUS':      'FOCUS',
        'ACCEPT\n↵':  'OK\n↵',
        'SET\nWIN':   'DEF\nFEN',
        # MPV session page
        'PLAY\nPAUSE': 'LECT\nPAUSE',
        'VOL\n−':     'VOL\n−',
        'VOL\n+':     'VOL\n+',
        # Resources page: home button, gauge labels, paging, styles
        'RSRC':       'RESS',
        'DISK':       'DISQ',
        'NET':        'RÉS',
        'FD':         'FD',
        'N/A':        'N/D',
        'MORE':       'PLUS',
        'GAUGE':      'JAUGE',
        'BAR':        'BARRE',
        'RING':       'ANNEAU',
        'LINE':       'LIGNE',
        # Resources detail pages: titles under BACK, SORT and its orders
        'TEMP':       'TEMP',
        'SWAP':       'SWAP',
        'ZRAM':       'ZRAM',
        'RAM':        'RAM',
        'GPU':        'GPU',
        'GPU MEM':    'MÉM GPU',
        'SORT':       'TRI',
        'MEM':        'MÉM',
        # Resources power key and page: the profiles' short names
        'POWER':      'ÉNERGIE',
        'ECO':        'ÉCO',
        'BAL':        'ÉQUI',
        'PERF':       'PERF',
        # Surveillance and doctor: home button, pages
        'SURV':       'SURV',
        'HIST':       'HIST',
        'SHOW':       'AFFICHER',
        'ALL\nOK':    'TOUT\nOK',
        'NOT\nPROBED': 'NON\nSONDÉ',
        'NO\nALERTS': 'AUCUNE\nALERTE',
        'SOLVED':     'RÉGLÉ',
        'RELOGIN':    'RECONN',
        'now':        'maint.',
        # Workspaces: home button and page
        'WKSP':       'ESPACE',
        'WKSP\nN/A':  'ESPACE\nN/D',
        'RENAME':     'NOMMER',
        # Terminals: home button and menu
        'TERM':       'TERM',
        'TERM\nN/A':  'TERM\nN/D',
        'NO\nCOLOR':  'SANS\nCOULEUR',
        'NO\nTERMS':  'AUCUN\nTERM',
        # Info: home button and page
        'INFO':       'INFO',
        'DECK':       'DECK',
        'EXT':        'EXT',
        'ERPLIBRE':   'ERPLIBRE',
        'ODOO':       'ODOO',
        'GNOME':      'GNOME',
        'KERNEL':     'NOYAU',
        'UPTIME':     'ALLUMÉ',
        'LOAD':       'CHARGE',
        'PROBLEMS':   'ALERTES',
        'HOT':        'À CHAUD',
        'ON':         'ACTIVE',
        'OFF':        'INACTIVE',
        'ERROR':      'ERREUR',
        'OUTDATED':   'PÉRIMÉE',
        'ABSENT':     'ABSENTE',
        # Transient GNOME extension states (info.EXT_TRANSIENT)
        'STARTING':   'DÉMARRE',
        'STOPPING':   "S'ARRÊTE",
        'LOADING':    'TÉLÉCH.',
        'REMOVED':    'RETIRÉE',
        'UNKNOWN':    'INCONNU',
        'NEED':       'MIN',
        'NO D-BUS':   'D-BUS ABS',
        'SHELL EXT':  'EXT SHELL',
        'NONE':       'AUCUNE',
        # The extension page: ENABLE is a repair's label below.
        'DISABLE':    'DÉSACTIV.',
        'SURE?':      'CERTAIN?',
        'PREFS':      'RÉGLAGES',
        # PREFS OPEN: another preferences window is open.
        'OPEN':       'OUVERTS',
        # Counts of the SHELL EXT key: `{n}` is the number, at most two
        # digits within a key's nine characters.
        '{n} ON':     '{n} ACTIVE',
        '{n} OFF':    '{n} INACT',
        '{n} ERROR':  '{n} ERREUR',
        'CPU':        'CPU',
        'd':          'j',
        # Probe groups
        'TRACKER':    'SUIVI',
        'SERVICE':    'SERVICE',
        'CONFIG':     'RÉGL',
        'TOOLS':      'OUTILS',
        # Problems (the timer page shows the tracker ones too)
        'NO\nHOME':          'PAS DE\nHOME',
        'EXT\nUNLOAD':       'EXT\nNON CHG',
        'HOT\nCOPY':         'COPIE\nCHAUDE',
        'EXT\nOFF':          'EXT\nINACT',
        'EXT\nERROR':        'EXT\nERREUR',
        'NO\nD-BUS':         'PAS DE\nD-BUS',
        'EXT\nOLD':          'EXT\nANCIEN',
        'NO\nJOURNAL':       'PAS DE\nJOURNAL',
        'INDIC\nFAILED':     'INDIC\nÉCHEC',
        'NO\nTRACKER':       'PAS DE\nSUIVI',
        'TRACKER\nOFF':      'SUIVI\nINACT',
        'TRACKER\nERROR':    'SUIVI\nERREUR',
        'TRACKER\nAPI?':     'SUIVI\nAPI?',
        'DECK\nLEVEL':       'NIVEAU\nDECK',
        'NO\nUDEV':          'PAS DE\nUDEV',
        'NO\nPROGRAM':       'PAS DE\nPROGR',
        'NO\nUNIT':          'PAS\nD\'UNITÉ',
        'PROGRAM\n?':        'PROGR\n?',
        'DECK\nLOCKED':      'DECK\nVERROU',
        'START\nLIMIT':      'LIMITE\nDÉMARR',
        'UNIT\nSTOPPED':     'UNITÉ\nARRÊT',
        'NO\nDECK':          'PAS DE\nDECK',
        'UNIT\n?':           'UNITÉ\n?',
        'OTHER\nCOPY':       'AUTRE\nCOPIE',
        'GAMES\nVALUE':      'JEUX\nVALEUR',
        'PLUGINS\nOFF?':     'PLUGINS\nINCON',
        'REFRESH\nVALUE':    'RAFR\nVALEUR',
        'BAD\nJSON':         'JSON\nINVAL',
        'NO\nTERM':          'PAS DE\nTERM',
        'NO\nZENITY':        'PAS DE\nZENITY',
        'NO\nWPCTL':         'PAS DE\nWPCTL',
        'NO\nBTCTL':         'PAS DE\nBTCTL',
        'TRANSL\nDEPS':      'TRADUC\nDÉPEND',
        # Repairs
        'INSTALL':    'INSTALL',
        'ALL EXT':    'TOUTES',
        'CHECK':      'VÉRIF',
        'ENABLE':     'ACTIVER',
        'CLOSE':      'FERMER',
        'RELOAD':     'RECHARG',
        'START':      'DÉMARR',
        'RESTART':    'REDÉM',
        'READ':       'LIRE',
        # Texts of the extension's log windows
        'Surveillance':      'Surveillance',
        'Alert history':     'Historique des alertes',
        'Open problems:':    'Problèmes ouverts :',
        'Not probed yet.':   'Pas encore sondé.',
        'No open problem.':  'Aucun problème ouvert.',
        'Repairs:':          'Réparations :',
    },
}


def t(label):
    """Translate `label` to the active deck language. Falls back to
    the original English label when no translation is recorded."""
    return LABELS.get(LANG, {}).get(label, label)
