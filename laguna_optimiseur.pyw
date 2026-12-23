"""Laguna Rosa - optimiseur d'achats (embauches, améliorations, objets).

Formule du jeu (vérifiée sur 9 bâtiments) :
    Revenu = Base x (1 + Companions) x (1 + Crewmates + Upgrades + Fish Farm + Alliance + Trophy + Fishing)
    Base   = employés x revenu/employé + Crewmate Commerce Ability + Trophy (/s) + Fishing (/s)
    Upgrades = bonus du niveau du bâtiment - 100 %
"""
import bisect
import copy
import heapq
import itertools
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import traceback
import urllib.request
from collections import deque
from pathlib import Path
from tkinter import ttk, messagebox, simpledialog

VERSION = "1.2"   # à augmenter à chaque Release GitHub (tag « v1.2 », etc.)
REPO = "dzuntini/Laguna-Optimizer"
DATA_FILE = Path(__file__).with_name("laguna_donnees.json")
LOG_FILE = Path(__file__).with_name("laguna_journal_prix.jsonl")  # une ligne JSON par prix validé (prévu vs réel)

# ----------------------------------------------------------------------------- données de départ
def _b(name, per_emp, emp, max_emp, price, level, nxt, upg, crew, fish, alliance, comp, history):
    return dict(name=name, per_emp=per_emp, employees=emp, max_emp=max_emp, price=price, price_estimated=False,
                level=level, next_level=nxt, upg_cost=upg, crew=crew, fish=fish, alliance=alliance, trophy=0.0,
                fishing=0.0, companions=comp, cca=10120.0, trophy_flat=0.0, fishing_flat=0.0, history=history)

FACTIONS = ["Muses", "Keepers", "Brawlers", "Analysts", "Mavericks"]
FACTION_OF = {"Hotel": "Mavericks", "Rental Store": "Keepers", "Administration Hall": "Analysts", "Cruise Port": "Muses",
              "Arena": "Brawlers", "Market": "Keepers", "Pirate Restaurant": "Brawlers", "Host Club": "Muses",
              "Alchemy Lab": "Analysts"}

DEFAULT_DATA = dict(
    book_costs={},   # coûts en Commerce Books relevés en jeu : {"niveau": livres}, prioritaires sur la formule
    gold=4.81e9, gold_time=0, live_gold=True, materials=43, spies=76090.0, items_min=0, items_hour=0, default_growth=8.0, default_suffix="B",
    cca=10290.0, fish_bonus=70.0, fish_income=37800.0, factions={"Muses": 4.55, "Keepers": 21.3, "Brawlers": 1.5, "Analysts": 49.7, "Mavericks": 20.0},
    buildings=[
        _b("Hotel", 6, 1400, 5000, 53.04e9, 800, 1200, 120, 495, 70, 19, 502, [[1390, 51.1e9], [1400, 53.04e9]]),
        _b("Rental Store", 1, 1050, 4000, 211.44e6, 600, 800, 50, 255, 70, 18.8, 537, [[1040, 202.85e6], [1050, 211.44e6]]),
        _b("Administration Hall", 2, 1465, 4000, 2.96e9, 600, 800, 57, 390, 70, 49.7, 542, [[1455, 2.85e9], [1465, 2.96e9]]),
        _b("Cruise Port", 8, 625, 4000, 4.15e9, 600, 800, 87, 115, 70, 4.5, 518, [[615, 3.88e9], [625, 4.15e9]]),
        _b("Arena", 15, 455, 3000, 6.78e9, 400, 600, 51, 325, 70, 1.5, 518, [[445, 6.27e9], [455, 6.78e9]]),
        _b("Market", 10, 391, 3000, 1.95e9, 400, 600, 47, 125, 70, 18.8, 537, [[391, 1.95e9]]),
        _b("Pirate Restaurant", 3, 1009, 4000, 1.39e9, 600, 800, 65, 240, 70, 1.5, 518, [[999, 1.33e9], [1009, 1.39e9]]),
        _b("Host Club", 4, 734, 4000, 1.17e9, 600, 800, 72, 85, 70, 4.5, 518, [[724, 1.11e9], [734, 1.17e9]]),
        _b("Alchemy Lab", 20, 274, 3000, 3.11e9, 400, 600, 55, 0, 70, 49.7, 542, [[264, 2.69e9], [274, 3.11e9]]),
    ],
)

ANY = "Any"   # cible « any class »
OLD_ANY = "Toutes"
NO_BUILDING = "— none —"

def _h(name, faction, level, ability, ab_target, e1_target, e2_target, building, e1=20.0, e2=30.0):
    return dict(name=name, faction=faction, level=level, ability=float(ability), ability_target=ab_target,
                e1=e1, e1_target=e1_target, e2=e2, e2_target=e2_target, building=building)

DEFAULT_HEROES = [
    _h("Kalmi", "Mavericks", 299, 190, "Mavericks", "Mavericks", "Mavericks", "Hotel"),
    _h("Priscilla", "Analysts", 183, 105, "Analysts", "Analysts", "Analysts", "Alchemy Lab"),
    _h("Velzaria", "Keepers", 18, 100, "Keepers", "Keepers", "Keepers", "Market"),
    _h("Vane", "Keepers", 203, 120, "Keepers", "Keepers", "Keepers", "Market"),
    _h("Rin", "Brawlers", 200, 110, "Brawlers", "Pirate Restaurant", "Brawlers", "Pirate Restaurant"),
    _h("Aveline", "Analysts", 200, 140, "Analysts", "Analysts", "Analysts", "Alchemy Lab"),
    _h("Poppy", "Mavericks", 200, 170, ANY, ANY, ANY, "Arena"),
    _h("Romilda", "Keepers", 200, 75, "Keepers", "Market", "Keepers", "Market"),
    _h("Kailani", "Muses", 200, 65, "Muses", "Cruise Port", "Muses", "Cruise Port"),
    _h("Whoona", "Analysts", 200, 60, "Analysts", "Administration Hall", "Analysts", "Administration Hall"),
    _h("Rae", "Mavericks", 200, 60, "Mavericks", "Mermaid Pub", "Mavericks", "Hotel"),
    _h("Joy", "Mavericks", 200, 55, "Mavericks", "Hotel", "Mavericks", "Hotel"),
    _h("Daisy", "Brawlers", 200, 55, "Brawlers", "Arena", "Brawlers", "Arena"),
    _h("Marielle", "Keepers", 200, 40, "Keepers", "Rental Store", "Keepers", "Rental Store"),
    _h("Lavern", "Analysts", 200, 40, "Analysts", "Administration Hall", "Analysts", "Administration Hall"),
    _h("Airi", "Muses", 200, 35, "Muses", "Host Club", "Muses", "Host Club"),
    _h("Teevie", "Mavericks", 200, 40, "Mavericks", "Hotel", "Mavericks", "Hotel"),
    _h("Setsu", "Brawlers", 200, 35, "Brawlers", "Pirate Restaurant", "Brawlers", "Pirate Restaurant"),
]
DEFAULT_DATA["heroes"] = DEFAULT_HEROES

# Catalogue de tout ce qui existe dans le jeu (connu à ce jour) : ce qui manque dans les données est ajouté
# au démarrage en état « verrouillé » (pas encore débloqué), à compléter le jour où on le débloque.
CATALOG_HEROES = [   # (nom, qualité, classe)
    ("Kalmi", "SSR", "Mavericks"), ("Priscilla", "SSR", "Analysts"), ("Velzaria", "SSR", "Keepers"),
    ("Honey", "SSR", "Keepers"), ("Drax", "SSR", "Brawlers"), ("Aurelia", "SSR", "Keepers"),
    ("Azura", "SSR", "Brawlers"), ("Captain Ava", "SSR", "Mavericks"), ("Celestina", "SSR", "Muses"),
    ("Miss Lapin", "SSR", "Muses"), ("Shang Hongyao", "SSR", "Muses"), ("Ulrika", "SSR", "Brawlers"),
    ("Vectra", "SSR", "Mavericks"), ("Wilhelmina", "SSR", "Analysts"),
    ("Eydra", "UR", "Analysts"), ("Vittoria", "UR", "Mavericks"), ("Shuimu", "UR", "Keepers"),   # infos d'autres joueurs
    ("Keto", "SSR", "Brawlers"), ("Gallea", "SSR", "Analysts"), ("Amalthea", "SSR", "Keepers"), ("Candice", "SSR", "Analysts"),
    ("Vane", "SR", "Keepers"), ("Rin", "SR", "Brawlers"), ("Aveline", "SR", "Analysts"), ("Poppy", "SR", "Mavericks"),
    ("Romilda", "R", "Keepers"), ("Kailani", "R", "Muses"), ("Whoona", "R", "Analysts"), ("Rae", "R", "Mavericks"),
    ("Joy", "R", "Mavericks"), ("Daisy", "R", "Brawlers"),
    ("Marielle", "N", "Keepers"), ("Lavern", "N", "Analysts"), ("Airi", "N", "Muses"), ("Teevie", "N", "Mavericks"),
    ("Setsu", "N", "Brawlers"),
]
CATALOG_COMPANIONS = [   # (nom, qualité) ; les compagnons n'ont pas de classe
    ("Yasmina", "SSR"), ("Serissa", "SSR"), ("Theona", "SSR"), ("Lumi", "SSR"),
    ("Amelie", "SR"), ("Asami", "SR"), ("Lottie", "SR"), ("Fiora", "SR"), ("Mara Quinn", "SR"),
    ("Felicity", "SR"), ("Fizzy", "SR"), ("Solange", "SR"), ("Winky", "SR"),
    ("Talmirra", "R"), ("Lexi", "R"), ("Greta", "R"), ("Emily", "R"),
    ("Ilsa", "R"), ("Irma", "R"), ("Shaya", "R"), ("Sia", "R"), ("Starla", "R"),
    ("Moko", "N"), ("Thalia", "N"), ("Rogneda", "N"),
    ("Heidi", "UR"), ("Velarisse", "UR"), ("Refrane", "SSR"), ("Sylmarin", "SSR"),   # infos d'autres joueurs
]
CATALOG_BUILDINGS = [   # (nom, classe, revenu par employé ; 0 = inconnu) des bâtiments absents des données d'exemple
    ("Mermaid Pub", "Mavericks", 25), ("Casino", "Muses", 30), ("Black Market", "Keepers", 35),
    ("Wrestling Show", "Brawlers", 40), ("Museum", "Analysts", 50),
    ("Glass Garden", "Mavericks", 0), ("Cabaret", "Muses", 0), ("Healing Springs", "Keepers", 0),
]

# Compagnons dont le lien (Bond) réduit le prix d'embauche d'une classe ; un seul par classe connu à ce jour
COMPANION_DISCOUNT = {"Talmirra": "Muses", "Greta": "Brawlers", "Shaya": "Keepers"}
BONDS = [("0 %", 0.0), ("5 % (Buddies / Acquaintances)", 5.0), ("10 % (Friends)", 10.0), ("15 % (Close Friends)", 15.0),
         ("20 % (Sweethearts)", 20.0), ("25 % (Soulmates)", 25.0)]

def hire_discounts(comps):
    """Réduction (%) du prix d'embauche par classe, d'après les compagnons débloqués."""
    out = {f: 0.0 for f in FACTIONS}
    for c in comps:
        if not c.get("locked") and c.get("disc_class") in out:
            out[c["disc_class"]] += c.get("disc_pct", 0.0)
    return {f: min(v, 95.0) for f, v in out.items()}

def rescale_prices(data, ratios):
    """Réduction changée : prix actuel et historique de chaque classe ramenés à la nouvelle réduction (les hausses
    par achat restent justes). ratios : {classe: facteur}. Renvoie les indices des bâtiments à vérifier."""
    changed = []
    for i, b in enumerate(data["buildings"]):
        r = ratios.get(b["faction"], 1.0)
        if abs(r - 1) < 1e-9:
            continue
        b["history"] = [[e, p * r] for e, p in b.get("history", [])]
        if b["price"] > 0:
            b["price"] *= r
            b["price_estimated"] = True
            if not b.get("locked"):
                changed.append(i)
    return changed

def merge_catalog(d):
    """Ajoute, verrouillés, les héros et compagnons du catalogue absents des données (une seule fois chacun :
    un élément supprimé à la main ne revient pas)."""
    seen = set(d.setdefault("catalog_added", []))
    heroes, comps = d.setdefault("heroes", []), d.setdefault("companions", [])
    have_h = {h["name"].lower() for h in heroes}
    have_c = {c["name"].lower() for c in comps}
    have_b = {b["name"].lower() for b in d.setdefault("buildings", [])}
    # anciennes versions du catalogue : nom ou classe faux, corrigés tant que la fiche n'a pas été remplie
    for old, old_f, new, new_f in (("Glass Garden", "Analysts", "Glass Garden", "Mavericks"),
                                   ("Hot Springs", "Mavericks", "Healing Springs", "Keepers")):
        for b in d["buildings"]:
            if (b["name"], b.get("faction")) == (old, old_f) and b.get("locked") and not b["price"] \
                    and (new == old or new.lower() not in have_b):
                b.update(name=new, faction=new_f)
                have_b.add(new.lower())
        if "building:" + old in seen:
            seen.add("building:" + new)
    for name, faction, per_emp in CATALOG_BUILDINGS:
        key = "building:" + name
        if name.lower() not in have_b and key not in seen:
            b = _b(name, per_emp, 0, 1000, 0.0, 100, 200, 0, 0, 0, 0, 0, [])   # valeurs à recopier du jeu au déblocage
            b.update(faction=faction, locked=True)
            d["buildings"].append(b)
        for b in d["buildings"]:   # revenu par employé appris depuis : complète les fiches verrouillées encore vides
            if b["name"] == name and b.get("locked") and not b["per_emp"]:
                b["per_emp"] = per_emp
        seen.add(key)
    for name, rarity, faction in CATALOG_HEROES:
        key = "hero:" + name
        if name.lower() not in have_h and key not in seen:
            h = _h(name, faction, 1, 100, faction, faction, faction, "")   # valeurs de départ : +100 %, +20 %, +30 % (sa classe)
            h.update(rarity=rarity, locked=True)
            heroes.append(h)
        seen.add(key)
    for name, rarity in CATALOG_COMPANIONS:
        key = "comp:" + name
        if name.lower() not in have_c and key not in seen:
            comps.append(dict(name=name, rarity=rarity, bonus={f: 0.0 for f in FACTIONS}, locked=True))
        seen.add(key)
    for c in comps:   # classe de réduction connue ; le palier reste à 0 % tant qu'il n'est pas saisi
        if "disc_class" not in c:
            c["disc_class"] = COMPANION_DISCOUNT.get(c["name"], "")
            c.setdefault("disc_pct", 0.0)
    d["catalog_added"] = sorted(seen)

# ----------------------------------------------------------------------------- nombres
SUFFIX = {"K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}

def parse_amount(text):
    """'51.1B', '51,1 b', '202.85M', '10120', '49,7%' -> float"""
    t = str(text).strip().upper().replace(" ", "").replace(" ", "").replace("%", "").replace("+", "")
    t = t.replace("/SEC", "").replace("/S", "")
    if not t:
        raise ValueError("empty")
    factor = 1.0
    if t[-1] in SUFFIX:
        factor, t = SUFFIX[t[-1]], t[:-1]
    t = t.replace(",", ".")
    return float(t) * factor

DEFAULT_SUFFIX = ["B"]  # unité supposée pour un montant d'or tapé sans lettre (réglable en haut)
NO_SUFFIX = "none"

def parse_gold(text):
    """Montant d'or : comme parse_amount, mais un nombre sans lettre prend l'unité par défaut (ex. 34.5 -> 34.5B)."""
    t = str(text).strip().upper()
    suf = DEFAULT_SUFFIX[0]
    if t and t[-1].isdigit() and suf in SUFFIX:
        t += suf
    return parse_amount(t)

def typed_precision(text):
    """Demi-unité du dernier chiffre tapé (« 1.23T » -> 0.005T) : l'incertitude due à l'arrondi du prix affiché."""
    t = str(text).strip().upper().replace(" ", "").replace(" ", "").replace(",", ".")
    if t and t[-1] in SUFFIX:
        unit, t = SUFFIX[t[-1]], t[:-1]
    else:
        unit = SUFFIX.get(DEFAULT_SUFFIX[0], 1.0)
    dec = len(t.split(".")[1]) if "." in t else 0
    return 0.5 * 10 ** -dec * unit

NUDGE_STEPS = [0.01, 0.1, 1, 10]   # boutons de correction des prix à vérifier, dans l'unité affichée

def parse_or(text, default):
    try:
        return parse_amount(text)
    except ValueError:
        return default

def fmt_gold(x):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "—"
    sign = "-" if x < 0 else ""
    x = abs(x)
    for suf, val in (("T", 1e12), ("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if x >= val:
            return f"{sign}{x / val:.2f} {suf}"
    return f"{sign}{x:.0f}"

def gold_text(x):
    """Montant pour une case de saisie : « 4.39T », sans espace."""
    return fmt_gold(x).replace(" ", "")

def fmt_int(x):
    return f"{x:,.0f}".replace(",", " ")

def fmt_num(x, dec=1):
    return f"{x:.{dec}f}"

def fmt_duration(seconds):
    if seconds < 60:
        return f"{seconds:.0f} s"
    if seconds < 3600:
        return f"{seconds / 60:.0f} min"
    if seconds < 86400:
        return f"{seconds / 3600:.1f} h"
    return f"{seconds / 86400:.1f} days"

# ----------------------------------------------------------------------------- calculs
def multiplier(b):
    upgrades = b["level"] - 100
    others = b["crew"] + b["fish"] + b["alliance"] + b["trophy"] + b["fishing"] + upgrades
    return (1 + b["companions"] / 100) * (1 + others / 100)

def base_income(b):
    return b["per_emp"] * b["employees"] + b["cca"] + b["trophy_flat"] + b["fishing_flat"]

LOCK_TEXT = "Locked (not unlocked yet in game: ignored in all calculations)"

def locked(x):
    """Bâtiment, héros ou compagnon pas encore débloqué dans le jeu : gardé mais ignoré dans les calculs."""
    return bool(x and x.get("locked"))

def income(b):
    return 0.0 if locked(b) else base_income(b) * multiplier(b)

def hire_gain(b):
    return 0.0 if locked(b) else 10 * b["per_emp"] * multiplier(b)

def can_hire(b):
    return b["employees"] + 10 <= b["max_emp"] and hire_gain(b) > 0 and b["price"] > 0

def payback_days(b, price=None):
    g = hire_gain(b)
    return (price if price is not None else b["price"]) / g / 86400 if g > 0 else math.inf

UPG_LEVEL_STEPS = [(800, 400), (200, 200), (0, 100)]   # niv. 1 100 %, niv. 2 200 %, puis +200 % jusqu'à 800 %, puis +400 % (800 -> 1200)
UPG_COST_MULT = 2        # le coût en matériaux double
UPG_EMP_STEP = 1000      # le nombre max d'employés augmente de 1000

def next_level_for(level):
    """Bonus du niveau suivant prévu : même règle pour tous les bâtiments."""
    return level + next(step for start, step in UPG_LEVEL_STEPS if level >= start)

def apply_upgrade(b):
    """Amélioration faite : nouveau niveau, puis niveau suivant, coût et employés max prévus par la règle."""
    b["level"] = b["next_level"]
    b["next_level"] = next_level_for(b["level"])
    b["upg_cost"] = b["upg_cost"] * UPG_COST_MULT
    b["max_emp"] = int(b["max_emp"] + UPG_EMP_STEP)

def upgrade_prefill(data, b):
    """Valeurs proposées après l'amélioration de b, apprises des améliorations déjà saisies (data["upg_log"]) :
    bonus suivant et coût vus quand un bâtiment a atteint ce niveau, sinon la règle (coût ×2, +1000 employés).
    Renvoie (nouveau niveau, bonus suivant, coût, employés max, source)."""
    lvl = b["next_level"]
    log = [r for r in data.get("upg_log", []) if r["level"] == lvl]
    nxt, cost, emp, src = next_level_for(lvl), b["upg_cost"] * UPG_COST_MULT, b["max_emp"] + UPG_EMP_STEP, "rule"
    if log:
        r = log[-1]
        same = [x for x in log if x["old_cost"] == b["upg_cost"]]
        nxt = r["next"]
        cost = same[-1]["cost"] if same else b["upg_cost"] * r["cost"] / r["old_cost"]
        emp = b["max_emp"] + (r["max_emp"] - r["old_max_emp"])
        src = r["name"]
    return lvl, nxt, int(round(cost)), int(emp), src

def upgrade_gain(b):
    if locked(b) or b["next_level"] <= b["level"]:
        return 0.0
    return base_income(b) * (1 + b["companions"] / 100) * (b["next_level"] - b["level"]) / 100

# ----- modèle de prix par paliers
# Le prix « Hire » est multiplié par un facteur fixe à chaque employé, et ce facteur change à des paliers
# d'employés communs à tous les bâtiments (vers 515, 656, 817, 1200, 1740 ...). Le facteur de chaque nombre
# d'employés est appris sur les relevés de TOUS les bâtiments (testé sur 221 achats : erreur moyenne 0,3 %,
# contre 1,1 % pour l'ancien modèle en puissance par bâtiment).
TAIL_SPAN = 100      # employés pris en compte pour prolonger la hausse au-delà du dernier relevé
MIN_SEG = 5          # relevés trop rapprochés ignorés (le prix affiché est arrondi)
# Au-delà du dernier palier (~2040 employés), la hausse par employé baisse régulièrement selon une loi de puissance
# A × employés^-a (vérifié jusqu'à 6009 employés, contrats au-delà du max compris) : utilisée là où il n'y a pas de relevé.
CURVE_FROM = 2045
CURVE_MIN_SEGS = 10  # relevés nécessaires pour ajuster la courbe
_PRICE_MODEL = [None]   # cumul des log-hausses par employé, tenu à jour par update_price_model
_PRICE_KEY = [None]     # relevés et nombre d'employés utilisés pour ce modèle

def _rounding(p):
    """Erreur relative du prix affiché par le jeu (2 décimales : « 1.52B » est moins précis que « 55.37B »)."""
    for unit in (1e12, 1e9, 1e6, 1e3):
        if p >= unit:
            return 0.005 / (p / unit)
    return 0.5 / max(p, 1.0)

def price_segments(data):
    """(employés début, fin, log-hausse par employé) entre relevés successifs de chaque bâtiment."""
    segs = []
    for b in data["buildings"]:
        h = sorted({int(e): p for e, p in b.get("history", []) if p > 0 and e > 0}.items())
        for (e1, p1), (e2, p2) in zip(h, h[1:]):
            if e2 - e1 >= MIN_SEG and p2 > p1:   # un prix qui ne monte pas est une erreur de saisie : ignoré
                w = 1.0 / ((e2 - e1) * (_rounding(p1) ** 2 + _rounding(p2) ** 2))   # relevés proches et précis favorisés
                segs.append((e1, e2, math.log(p2 / p1) / (e2 - e1), w))
    return segs

def fit_curve(segs):
    """(A, a) de la hausse par employé A × e^-a au-delà de CURVE_FROM (régression log-log), ou None si trop peu de relevés."""
    if CURVE_FROM is None:
        return None
    pts = [(math.log((e1 + e2) / 2), math.log(g)) for e1, e2, g, w in segs if e1 >= CURVE_FROM and e2 - e1 <= 120 and g > 0]
    if len(pts) < CURVE_MIN_SEGS:
        return None
    mx, my = sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts)
    sxx = sum((x - mx) ** 2 for x, _ in pts)
    if sxx <= 0:
        return None
    a = -sum((x - mx) * (y - my) for x, y in pts) / sxx
    return math.exp(my + a * mx), a

def update_price_model(data):
    """Refait le modèle de prix seulement si les relevés (ou les nombres d'employés) ont changé."""
    key = (price_segments(data), max((int(max(b["max_emp"], b["employees"])) for b in data["buildings"]), default=0))
    if key != _PRICE_KEY[0]:
        _PRICE_KEY[0], _PRICE_MODEL[0] = key, build_price_model(*key)

def build_price_model(segs, top_emp):
    """Hausse par employé = médiane pondérée (relevés proches et précis favorisés) des relevés qui couvrent ce nombre d'employés ;
    sans relevé : la courbe au-delà de CURVE_FROM, sinon celle du nombre d'employés couvert le plus proche."""
    if not segs:
        return None
    curve = fit_curve(segs)
    top = max([top_emp] + [s[1] for s in segs]) + 1000
    bins = [[] for _ in range(top)]
    for e1, e2, g, w in segs:
        for e in range(e1, min(e2, top)):
            bins[e].append((g, w))
    rate = [None] * top
    for e, lst in enumerate(bins):
        if lst:
            lst.sort()
            half, acc = sum(w for _, w in lst) / 2, 0.0
            for g, w in lst:
                acc += w
                if acc >= half:
                    rate[e] = g
                    break
    known = [e for e in range(top) if rate[e] is not None]
    hi = known[-1]
    tail = sorted(rate[e] for e in known if e > hi - TAIL_SPAN)
    tail_rate = tail[len(tail) // 2]   # au-delà du dernier relevé : hausse médiane des derniers employés connus
    for e in range(top):
        if rate[e] is None and curve and e >= CURVE_FROM:
            rate[e] = curve[0] * e ** -curve[1]
        elif rate[e] is None and e > hi:
            rate[e] = tail_rate
        elif rate[e] is None:
            j = bisect.bisect_left(known, e)
            cands = [known[k] for k in (j - 1, j) if 0 <= k < len(known)]
            rate[e] = rate[min(cands, key=lambda x: abs(x - e))]
    cum = [0.0]
    for g in rate:
        cum.append(cum[-1] + g)
    return cum

def _cum_at(cum, e):
    n = len(cum) - 1
    e = max(0, e)
    return cum[e] if e <= n else cum[n] + (e - n) * (cum[n] - cum[n - 1])

def project_price(b, price, emp_from, emp_to, default_pct):
    """Prix « Hire » prévu quand le bâtiment passe de emp_from à emp_to employés."""
    cum = _PRICE_MODEL[0]
    if cum is not None:
        return price * math.exp(_cum_at(cum, int(emp_to)) - _cum_at(cum, int(emp_from)))
    return price * (1 + default_pct / 100) ** ((emp_to - emp_from) / 10)  # aucun relevé : hausse par défaut

def hire_curve(b, default_pct):
    """Employé par employé, sans fin : (employés avant l'achat, prix de cet employé, prix « Hire ×10 » avant l'achat).
    Le prix ×10 est la somme de 10 prix unitaires (vérifié en jeu), donc un total ne dépend pas de la façon
    d'acheter (×10, ×1, partiel)."""
    e0, price0 = int(b["employees"]), b["price"]
    factor = lambda e: project_price(b, 1.0, e0, e, default_pct)
    window = deque((factor(e0 + k) for k in range(10)), maxlen=10)   # hausses cumulées des 10 prochains employés
    for e in itertools.count(e0):
        price = price0 * window[0]
        yield e, price * window[0] / sum(window), price
        window.append(factor(e + 10))

def cost_profile(b, targets, default_pct):
    """{cible: (coût total, prix « Hire ×10 » une fois arrivé)} pour amener b à chaque cible, en un seul passage."""
    out, total, todo = {}, 0.0, deque(sorted({int(t) for t in targets}))
    for e, unit, price in hire_curve(b, default_pct):
        while todo and todo[0] <= e:
            out[todo.popleft()] = (total, price)
        if not todo:
            return out
        total += unit

def cost_to_reach(b, target, default_pct):
    return cost_profile(b, [target], default_pct)[int(target)]

def purchase_steps(b, target, default_pct):
    """Achats (coût, employés) pour atteindre target : des ×10, puis un dernier partiel si besoin."""
    e = int(b["employees"])
    ts = list(range(e + 10, int(target), 10)) + [int(target)]
    prof, prev, steps = cost_profile(b, ts, default_pct), 0.0, []
    for t0, t in zip([e] + ts, ts):
        steps.append((prof[t][0] - prev, t - t0))
        prev = prof[t][0]
    return steps

def reach_with_budget(b, budget, default_pct):
    """(employés atteints, coût) en dépensant au plus budget dans b, sans dépasser son max."""
    total = 0.0
    for e, unit, _ in hire_curve(b, default_pct):
        if e >= b["max_emp"] or total + unit > budget:
            return e, total
        total += unit

def growth(b, default_pct):
    """Hausse du prochain achat (facteur) au nombre d'employés actuel, et si elle vient de relevés."""
    e = b["employees"]
    return project_price(b, 1.0, e, e + 10, default_pct), _PRICE_MODEL[0] is not None

def total_income(data):
    return sum(income(b) for b in data["buildings"]) + data["spies"]  # le Fish farm n'est pas compté par le jeu

# ----------------------------------------------------------------------------- héros
def target_matches(target, b):
    return target == ANY or target == b["faction"] or target == b["name"]

def hero_bonus(h, b):
    """Bonus (%) que le héros donne au bâtiment : capacité + effet 1 (niv. 50) + effet 2 (niv. 200), si la cible correspond."""
    s = h["ability"] if target_matches(h["ability_target"], b) else 0.0
    if h["level"] >= 50 and target_matches(h["e1_target"], b):
        s += h["e1"]
    if h["level"] >= 200 and target_matches(h["e2_target"], b):
        s += h["e2"]
    return s

def crew_value(b):
    """Or/s rapporté par 1 % de Crewmates dans ce bâtiment."""
    return base_income(b) * (1 + b["companions"] / 100) / 100

def hero_gain(h, b):
    return 0.0 if locked(h) or locked(b) else hero_bonus(h, b) * crew_value(b)

# Commerce Ability : chaque niveau ajoute +5 % au bonus du héros ; coût en points de talent (stock commun)
TALENT_STEP = 5.0
TALENT_MAX = 300

def talent_cost(level, known=None):
    """Points pour passer du niveau `level` au suivant.
    Relevés du jeu : 2->2, 4->3, 9->5, 15->8, 20->9, 21->10, 24->11, 26->11, 28->12, 29->12, 31->13, 32->14, 251->102.
    Trois morceaux ajustés sur ces relevés (entre 33 et 250 : estimation).
    known : coûts relevés par le joueur (data["book_costs"]), prioritaires sur la formule."""
    forced = (known or {}).get(str(level))
    if forced:
        return forced
    if level <= 15:
        return level // 2 + 1
    return 7 * (level + 8) // 20 if level <= 32 else (2 * level + 8) // 5

def talent_gain(h, b):
    """Or/s gagné par un niveau de Commerce Ability, le héros restant dans ce bâtiment."""
    if b is None or locked(h) or locked(b) or not target_matches(h["ability_target"], b):
        return 0.0
    return TALENT_STEP * crew_value(b)

def talent_plan(data, points, levels):
    """Répartit les points niveau par niveau : à chaque fois, le meilleur gain par point qu'on peut encore payer.
    levels : {indice du héros: niveau actuel}. Renvoie ({indice: niveaux ajoutés}, points dépensés, gain/s)."""
    by_name = {b["name"]: b for b in data["buildings"]}
    gains = {i: talent_gain(data["heroes"][i], by_name.get(data["heroes"][i].get("building"))) for i in levels}
    cur, add, spent, gain = dict(levels), {}, 0, 0.0
    while True:
        best = None
        for i, lv in cur.items():
            c = talent_cost(lv, data.get("book_costs"))
            if gains[i] <= 0 or lv >= TALENT_MAX or spent + c > points:
                continue
            r = gains[i] / c
            if best is None or r > best[0]:
                best = (r, i, c)
        if best is None:
            return add, spent, gain
        _, i, c = best
        cur[i] += 1
        add[i] = add.get(i, 0) + 1
        spent += c
        gain += gains[i]

SLOT_STEPS = [(50, 2), (200, 3), (800, 4), (5000, 5)]   # 1 place au départ, puis 2e à 50 employés, 3e à 200, 4e à 800, 5e à 5000

def default_slots(b):
    return max((slots for emp, slots in SLOT_STEPS if b["employees"] >= emp), default=1)

def next_slot(b):
    """(employés requis, n° de la place) de la prochaine place de héros, ou None."""
    return next(((emp, slots) for emp, slots in SLOT_STEPS if b["employees"] < emp), None)

def _hungarian(cost):
    """Affectation de coût minimal (lignes <= colonnes). Renvoie la colonne choisie pour chaque ligne."""
    n, m = len(cost), len(cost[0])
    INF = float("inf")
    u, v, p, way = [0.0] * (n + 1), [0.0] * (m + 1), [0] * (m + 1), [0] * (m + 1)
    for i in range(1, n + 1):
        p[0], j0 = i, 0
        minv, used = [INF] * (m + 1), [False] * (m + 1)
        while True:
            used[j0] = True
            i0, delta, j1 = p[j0], INF, 0
            for j in range(1, m + 1):
                if not used[j]:
                    cur = cost[i0 - 1][j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j], way[j] = cur, j0
                    if minv[j] < delta:
                        delta, j1 = minv[j], j
            for j in range(m + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    res = [None] * n
    for j in range(1, m + 1):
        if p[j]:
            res[p[j] - 1] = j - 1
    return res

def best_assignment(data):
    """Meilleur bâtiment pour chaque héros (gain total maximal en respectant les places).
    Renvoie une liste de noms de bâtiment (ou None si le héros ne rapporte rien nulle part)."""
    heroes, buildings = data.get("heroes", []), data["buildings"]
    if not heroes:
        return []
    cols = [b for b in buildings for _ in range(int(b.get("slots", default_slots(b))))] + [None] * len(heroes)
    cost = []
    for h in heroes:
        row = []
        for b in cols:
            if b is None:
                row.append(0.0)
            else:
                g = hero_gain(h, b)
                if g > 0 and b["name"] == h.get("building"):
                    g *= 1 + 1e-6   # à gain égal, on ne déplace pas le héros
                row.append(-g)
        cost.append(row)
    res = _hungarian(cost)
    return [cols[j]["name"] if cols[j] is not None and -cost[i][j] > 0 else None for i, j in enumerate(res)]

def best_hires(data, budget=math.inf):
    """Embauches ×10 successives (indice, prix, rentabilité en jours) : à chaque fois la plus rentable qu'on peut
    encore payer avec budget, en tenant compte de la hausse des prix."""
    blds = data["buildings"]
    heap = [(payback_days(b), i, b["price"], b["employees"]) for i, b in enumerate(blds) if can_hire(b)]
    heapq.heapify(heap)
    while heap:
        payback, i, price, emp = heap[0]
        if price > budget:   # l'or ne fait que baisser et le prix que monter : plus jamais payable
            heapq.heappop(heap)
            continue
        yield i, price, payback
        budget -= price
        b, emp2 = blds[i], emp + 10
        if emp2 + 10 <= b["max_emp"]:
            price = project_price(b, price, emp, emp2, data["default_growth"])
            heapq.heapreplace(heap, (payback_days(b, price), i, price, emp2))
        else:
            heapq.heappop(heap)

def plan(data, steps=30):
    """Suite des prochaines embauches, la plus rentable d'abord."""
    out, cum = [], 0.0
    for i, price, payback in itertools.islice(best_hires(data), steps):
        b = data["buildings"][i]
        cum += price
        out.append(dict(i=i, name=b["name"], price=price, gain=hire_gain(b), payback=payback, cum=cum))
    return out

def spend_all(data, budget, max_steps=5000):
    """Dépense tout le budget : ([(indice, prix)...], or restant)."""
    steps = [(i, price) for i, price, _ in itertools.islice(best_hires(data, budget), max_steps)]
    for _, price in steps:
        budget -= price
    return steps, budget

def plan_gain(data, budget):
    """Ce que rapporte le plan conseillé pour ce budget : (gain /s, achats, or dépensé)."""
    steps, left = spend_all(data, budget)
    return sum(hire_gain(data["buildings"][i]) for i, _ in steps), len(steps), budget - left

def hero_slot_value(data, i, target):
    """Places de héros débloquées en amenant le bâtiment i à target employés : (n° de la dernière place,
    gain /s du meilleur placement des héros avec ces places, héros à y mettre), ou None si aucune place."""
    d = copy.deepcopy(data)
    b = d["buildings"][i]
    old = default_slots(b)
    b["employees"] = int(target)
    new = default_slots(b)
    if new <= old or not d.get("heroes"):
        return None
    def placed(slots):
        b["slots"] = slots
        dd = copy.deepcopy(d)
        for h, name in zip(dd["heroes"], best_assignment(d)):
            h["building"] = name or ""
        _apply_globals(dd)
        return total_income(dd), [h["name"] for h in dd["heroes"] if h["building"] == b["name"] and not locked(h)]
    inc_old, names_old = placed(old)
    inc_new, names_new = placed(new)
    return new, inc_new - inc_old, [n for n in names_new if n not in names_old]

# ----------------------------------------------------------------------------- persistance
def load_data():
    if DATA_FILE.exists():
        try:
            d = json.loads(DATA_FILE.read_text(encoding="utf-8"))
            for k, v in DEFAULT_DATA.items():
                d.setdefault(k, copy.deepcopy(v))
            for f in FACTIONS:
                d["factions"].setdefault(f, 0.0)
            merge_catalog(d)
            apply_globals(d)
            return d
        except Exception:
            messagebox.showwarning("Data", "The data file could not be read: default data reloaded.")
    d = copy.deepcopy(DEFAULT_DATA)
    merge_catalog(d)
    apply_globals(d)
    return d

def apply_globals(data):
    if "companions_f" not in data:   # migration : Companions devient un bonus par faction (valeur la plus récente = la plus haute)
        comp = {}
        for b in data["buildings"]:
            fa = b.get("faction") if b.get("faction") in FACTIONS else FACTION_OF.get(b["name"], "Keepers")
            comp[fa] = max(comp.get(fa, 0.0), b.get("companions", 0.0))
        data["companions_f"] = comp
    for f in FACTIONS:
        data["companions_f"].setdefault(f, 0.0)
    for h in data.get("heroes", []):   # migration : interface passée en anglais
        for k in ("ability_target", "e1_target", "e2_target"):
            if h.get(k) == OLD_ANY:
                h[k] = ANY
    if "fishing_f" not in data:   # migration : Fishing Boost = un % par classe (Income Bonus) + un montant global /s (Basic Income)
        data["fishing_f"] = {f: data.get("fishing_bonus", 0.0) for f in FACTIONS}
        data["fishing_flat"] = max([b.get("fishing_flat", 0.0) for b in data["buildings"]] + [0.0])
        data.pop("fishing_bonus", None)
    for f in FACTIONS:
        data["fishing_f"].setdefault(f, 0.0)
    if data.get("default_suffix") == "aucune":
        data["default_suffix"] = NO_SUFFIX
    if any(not locked(c) for c in data.get("companions", [])):   # compagnons saisis : Companions de chaque faction = somme exacte
        for f in FACTIONS:
            data["companions_f"][f] = float(sum(c["bonus"].get(f, 0.0) for c in data["companions"] if not locked(c)))
    _apply_globals(data)
    update_price_model(data)

def shared_bonuses(data, faction):
    """Bonus communs à tous les bâtiments, ou à ceux d'une classe."""
    return dict(alliance=data["factions"][faction], companions=data["companions_f"][faction], cca=data["cca"],
                fish=data["fish_bonus"], fishing=data["fishing_f"][faction], fishing_flat=data["fishing_flat"])

def _apply_globals(data):
    """Recopie dans chaque bâtiment les bonus communs : Crewmate Commerce Ability, Fish Farm, Fishing Boost (/s)
    et l'Alliance Boost et le Fishing Boost (%) de sa faction. Crewmates = somme des bonus des héros affectés au bâtiment."""
    for b in data["buildings"]:
        if b.get("faction") not in FACTIONS:
            b["faction"] = FACTION_OF.get(b["name"], "Keepers")
        b.update(shared_bonuses(data, b["faction"]))
        b["slots"] = default_slots(b)   # dépend du nombre d'employés
        if data.get("heroes"):
            b["crew"] = sum(hero_bonus(h, b) for h in data["heroes"] if h.get("building") == b["name"] and not locked(h))

def log_validation(entries):
    """Ajoute les validations de prix au journal (JSON Lines : un objet par ligne, le fichier ne fait que grandir)."""
    try:
        with LOG_FILE.open("a", encoding="utf-8") as f:
            for e in entries:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
    except OSError:
        pass  # le journal est un bonus : ne jamais bloquer l'application

def save_data(data):
    tmp = DATA_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(DATA_FILE)

# ----------------------------------------------------------------------------- mise à jour (Releases GitHub)
PROGRAM_FILE = Path(__file__).resolve()

def version_tuple(text):
    """« v1.10 » -> (1, 10) ; texte illisible -> ()."""
    try:
        return tuple(int(x) for x in str(text).strip().lstrip("vV").split("."))
    except ValueError:
        return ()

def _http_get(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": "Laguna-Optimizer/" + VERSION})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

def latest_release():
    """(tag, notes) de la dernière Release publiée si elle est plus récente que VERSION, sinon None.
    Hors ligne ou GitHub indisponible : None, sans message."""
    try:
        rel = json.loads(_http_get(f"https://api.github.com/repos/{REPO}/releases/latest", 8))
    except Exception:
        return None
    tag = rel.get("tag_name", "")
    if rel.get("draft") or rel.get("prerelease") or not version_tuple(tag) > version_tuple(VERSION):
        return None
    return tag, (rel.get("body") or "").strip()

def install_release(tag):
    """Télécharge le programme de la Release, le vérifie, garde l'ancien en .bak et le remplace.
    Lève une exception (fichier actuel intact) si quelque chose ne va pas."""
    src = _http_get(f"https://raw.githubusercontent.com/{REPO}/{tag}/{PROGRAM_FILE.name}", 30)
    compile(src, PROGRAM_FILE.name, "exec")   # fichier invalide : refusé
    if b"VERSION = " not in src or not src.rstrip().endswith(b"main()"):   # coupé en route (peut rester du Python valide)
        raise ValueError("incomplete or unexpected file")
    tmp = PROGRAM_FILE.with_name(PROGRAM_FILE.name + ".new")
    tmp.write_bytes(src)
    shutil.copy2(PROGRAM_FILE, PROGRAM_FILE.with_name(PROGRAM_FILE.name + ".bak"))
    os.replace(tmp, PROGRAM_FILE)

# ----------------------------------------------------------------------------- fenêtre d'édition
FIELDS = [
    ("Building", None),
    ("name", "Name"), ("faction", "Faction"), ("per_emp", "Income per employee"), ("employees", "Current employees"),
    ("max_emp", "Max employees"), ("price", "Hire ×10 price (e.g. 2.96B)"),
    ("level", "Current level bonus (%)"), ("next_level", "Next level bonus (%)"),
    ("upg_cost", "Upgrade cost (materials)"),
    ("Income Bonus (%)", None),
    ("trophy", "Trophy Boost"),
    ("Basic Income (/s)", None),
    ("trophy_flat", "Trophy Boost (/s)"),
]

class Dialog(tk.Toplevel):
    """Base des fenêtres : cadre self.frm, boutons du bas, touches Entrée / Échap. result reste None si on annule."""
    def __init__(self, parent, title):
        super().__init__(parent)
        self.result = None
        self.title(title)
        self.transient(parent)
        self.resizable(False, False)
        self.frm = ttk.Frame(self, padding=12)
        self.frm.pack(fill="both", expand=True)
        self.bind("<Escape>", lambda e: self.destroy())

    def buttons(self, row, columns, text, command, style="TButton", pady=10):
        """Bouton principal + Cancel. Renvoie leur cadre."""
        box = ttk.Frame(self.frm)
        box.grid(row=row, column=0, columnspan=columns, pady=(pady, 0))
        ttk.Button(box, text=text, style=style, command=command).pack(side="left", padx=4)
        ttk.Button(box, text="Cancel", command=self.destroy).pack(side="left", padx=4)
        return box

    def modal(self):
        """Bloque la fenêtre principale ; Entrée valide."""
        self.grab_set()
        self.bind("<Return>", lambda e: self._ok())
        if hasattr(self, "locked"):   # bâtiment, héros ou compagnon : état à l'ouverture, pour offer_unlock
            self.opened = self.locked.get(), {k: v.get() for k, v in self.vars.items()}

    def offer_unlock(self, name):
        """Fiche verrouillée dont on vient de changer les valeurs : la case « Locked » a pu être oubliée."""
        was_locked, values = self.opened
        if was_locked and self.locked.get() and values != {k: v.get() for k, v in self.vars.items()} and messagebox.askyesno(
                "Still locked", f"“{name}” is still locked, so it is ignored in all calculations.\n\n"
                                "Have you unlocked it in the game?", parent=self):
            self.locked.set(False)
        return self.locked.get()

class EditDialog(Dialog):
    def __init__(self, app, b, title, message=None):
        super().__init__(app.root, title)
        frm = self.frm
        self.app, self.b = app, b
        row = 0
        if message:
            ttk.Label(frm, text=message, foreground="#b35c00", wraplength=420).grid(row=row, column=0, columnspan=2, sticky="w", pady=(0, 8))
            row += 1
        self.vars = {}
        for key, label in FIELDS:
            if label is None:
                ttk.Label(frm, text=key, font=("Segoe UI", 10, "bold")).grid(row=row, column=0, columnspan=2, sticky="w", pady=(8, 2))
            else:
                ttk.Label(frm, text=label).grid(row=row, column=0, sticky="w", padx=(0, 10))
                v = tk.StringVar(value=self._show(key, b.get(key, 0)))
                if key == "faction":
                    ent = ttk.Combobox(frm, textvariable=v, values=FACTIONS, state="readonly", width=20)
                    ent.bind("<<ComboboxSelected>>", lambda e: self._preview())
                else:
                    ent = ttk.Entry(frm, textvariable=v, width=22)
                    ent.bind("<KeyRelease>", lambda e: self._preview())
                ent.grid(row=row, column=1, sticky="w", pady=1)
                self.vars[key] = v
                if key == "price":
                    row += 1
                    self.price_note = ttk.Label(frm, text="", foreground="#b35c00")
                    self.price_note.grid(row=row, column=0, columnspan=2, sticky="w")
            row += 1
        self.locked = tk.BooleanVar(value=locked(b))
        ttk.Checkbutton(frm, text=LOCK_TEXT, variable=self.locked, command=self._preview).grid(
            row=row, column=0, columnspan=2, sticky="w", pady=(6, 0)); row += 1
        ttk.Label(frm, text="Alliance Boost, Fish Farm, Fishing Boost and Crewmate Commerce Ability are shared: set them in the Buildings tab. "
                       "Companions comes from the Companions tab, Crewmates from the heroes (Heroes tab).",
                  foreground="#666", wraplength=420).grid(row=row, column=0, columnspan=2, sticky="w", pady=(4, 0)); row += 1
        ttk.Separator(frm).grid(row=row, column=0, columnspan=2, sticky="ew", pady=8); row += 1
        self.preview = ttk.Label(frm, text="", font=("Segoe UI", 10, "bold"))
        self.preview.grid(row=row, column=0, columnspan=2, sticky="w"); row += 1
        ttk.Label(frm, text="Income shown in game (check, optional)").grid(row=row, column=0, sticky="w")
        self.shown = tk.StringVar()
        e = ttk.Entry(frm, textvariable=self.shown, width=22)
        e.grid(row=row, column=1, sticky="w"); e.bind("<KeyRelease>", lambda ev: self._preview()); row += 1
        self.check = ttk.Label(frm, text="", wraplength=420)
        self.check.grid(row=row, column=0, columnspan=2, sticky="w"); row += 1
        self.buttons(row, 2, "Save", self._ok)
        self.price_auto = False   # True quand le prix vient d'être calculé à partir des employés
        self.vars["employees"].trace_add("write", lambda *a: self._employees_changed())
        self.vars["price"].trace_add("write", lambda *a: self._price_typed())
        self._preview()
        self.modal()

    def _employees_changed(self):
        """Nombre d'employés modifié : prix « Hire » recalculé avec la hausse par achat du bâtiment."""
        try:
            emp = int(round(parse_amount(self.vars["employees"].get())))
        except ValueError:
            return
        old_emp, old_price = self.b.get("employees", 0), self.b.get("price", 0)
        if old_price <= 0:
            return
        if not self.price_auto and abs(parse_or(self.vars["price"].get(), old_price) - old_price) > 1e-6 * old_price:
            return  # prix déjà saisi à la main : on n'y touche pas
        new_price = project_price(self.b, old_price, old_emp, emp, self.app.data["default_growth"])
        self._setting_price = True
        self.vars["price"].set(gold_text(new_price))
        self._setting_price = False
        self.price_auto = emp != old_emp
        self.price_note.config(text="↑ price predicted from the employee count (correct it if the game differs)"
                               if self.price_auto else "")

    def _price_typed(self):
        if not getattr(self, "_setting_price", False):
            self.price_auto = False
            self.price_note.config(text="")

    @staticmethod
    def _show(key, val):
        if key in ("name", "faction"):
            return val
        if key == "price":
            return gold_text(val)
        return fmt_num(val, 2).rstrip("0").rstrip(".") if isinstance(val, float) else str(val)

    def _read(self):
        nb = copy.deepcopy(self.b)
        for key, v in self.vars.items():
            if key == "name":
                nb[key] = v.get().strip() or "Unnamed"
            elif key == "faction":
                nb[key] = v.get() if v.get() in FACTIONS else "Keepers"
            elif key == "price":
                nb[key] = parse_gold(v.get())
            else:
                nb[key] = parse_amount(v.get())
        for k in ("employees", "max_emp"):
            nb[k] = int(round(nb[k]))
        nb.update(shared_bonuses(self.app.data, nb["faction"]), locked=self.locked.get())
        return nb

    def _preview(self):
        try:
            nb = self._read()
        except ValueError:
            self.preview.config(text="A value is not a valid number.", foreground="red")
            return
        inc = income(dict(nb, locked=False))   # aperçu calculé même si le bâtiment est verrouillé
        self.preview.config(text=f"Computed income: {fmt_gold(inc)}/s ({fmt_int(inc)}/s)"
                                 + ("  — locked: not counted" if nb["locked"] else ""), foreground="")
        try:
            shown = parse_amount(self.shown.get())
            ecart = (inc / shown - 1) * 100
        except (ValueError, ZeroDivisionError):
            self.check.config(text="")
            return
        compare = (f"Compare with the game: Crewmates +{fmt_num(nb['crew'], 0)} %, Alliance Boost +{fmt_num(nb['alliance'], 2)} %, "
                   f"Companions +{fmt_num(nb['companions'], 1)} %, Upgrades +{fmt_num(nb['level'] - 100, 0)} %, "
                   f"Fish Farm +{fmt_num(nb['fish'], 0)} %, Fishing +{fmt_num(nb['fishing'], 1)} %, Basic Income {fmt_gold(base_income(nb))}/s.")
        if abs(ecart) <= 0.1:   # le revenu affiché (« 8.59M ») est lui-même arrondi à ~0,06 %
            self.check.config(text=f"Difference: {fmt_num(ecart, 2)} % — OK", foreground="#006100")
        else:
            self.check.config(text=f"Difference: {fmt_num(ecart, 2)} % — a bonus differs. " + compare
                                   + " (Crewmates wrong → check the heroes' Commerce Ability; Companions wrong → check the Companions tab.)", foreground="red")

    def _ok(self):
        try:
            nb = self._read()
        except ValueError:
            messagebox.showerror("Error", "One of the values is not a valid number.", parent=self)
            return
        nb["locked"] = self.offer_unlock(nb["name"])
        if self.price_auto:
            nb["price_estimated"] = True   # prix prévu : pas ajouté à l'historique des relevés
        elif abs(nb["price"] - self.b.get("price", 0)) > 1e-6 * max(1, nb["price"]) or nb["employees"] != self.b.get("employees"):
            if nb["price"] > 0 and (nb["price"] != self.b.get("price") or not self.b.get("price_estimated")):
                nb.setdefault("history", []).append([nb["employees"], nb["price"]])
                nb["price_estimated"] = False
        self.result = nb
        self.destroy()

# ----------------------------------------------------------------------------- fenêtre d'édition d'un héros
RARITIES = ["UR", "SSR", "SR", "R", "N"]   # qualité des héros, de la meilleure à la plus basse
NO_RARITY = "—"

def rarity_rank(x):
    """Rang de tri d'un héros ou compagnon : UR d'abord, qualité inconnue en dernier."""
    return RARITIES.index(x["rarity"]) if x.get("rarity") in RARITIES else len(RARITIES)

HERO_FIELDS = [("name", "Name"), ("rarity", "Rarity"), ("faction", "Faction"), ("level", "Level"),
               ("ability", "Commerce Ability: bonus (%)"), ("ability_target", "   … for"),
               ("e1", "Effect 1 (level 50): bonus (%)"), ("e1_target", "   … for"),
               ("e2", "Effect 2 (level 200): bonus (%)"), ("e2_target", "   … for"),
               ("building", "Current building")]

class HeroDialog(Dialog):
    def __init__(self, app, h, title):
        super().__init__(app.root, title)
        frm = self.frm
        self.app, self.h = app, h
        names = [b["name"] for b in app.data["buildings"]]
        targets = [ANY] + FACTIONS + names
        self.vars = {}
        for row, (key, label) in enumerate(HERO_FIELDS):
            ttk.Label(frm, text=label).grid(row=row, column=0, sticky="w", padx=(0, 10))
            val = h.get(key, "")
            if key == "building" and not val:
                val = NO_BUILDING
            v = tk.StringVar(value=fmt_num(val, 1).replace(".0", "") if isinstance(val, float) else str(val))
            if key == "rarity":
                v.set(val if val in RARITIES else NO_RARITY)
                ent = ttk.Combobox(frm, textvariable=v, values=RARITIES + [NO_RARITY], state="readonly", width=22)
            elif key == "faction":
                ent = ttk.Combobox(frm, textvariable=v, values=FACTIONS, state="readonly", width=22)
            elif key == "building":
                ent = ttk.Combobox(frm, textvariable=v, values=[NO_BUILDING] + names, state="readonly", width=22)
            elif key.endswith("_target"):
                ent = ttk.Combobox(frm, textvariable=v, values=targets, width=22)   # modifiable : bâtiment pas encore débloqué
            else:
                ent = ttk.Entry(frm, textvariable=v, width=24)
            ent.grid(row=row, column=1, sticky="w", pady=1)
            v.trace_add("write", lambda *a: self._preview())
            self.vars[key] = v
        row = len(HERO_FIELDS)
        self.locked = tk.BooleanVar(value=locked(h))
        ttk.Checkbutton(frm, text=LOCK_TEXT, variable=self.locked, command=self._preview).grid(
            row=row, column=0, columnspan=2, sticky="w", pady=(6, 0))
        row += 1
        ttk.Label(frm, text=f"“{ANY}” = any class. A target can be a class or a specific building.",
                  foreground="#666", wraplength=380).grid(row=row, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.preview = ttk.Label(frm, text="", font=("Segoe UI", 10, "bold"), wraplength=380)
        self.preview.grid(row=row + 1, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.buttons(row + 2, 2, "Save", self._ok)
        self._preview()
        self.modal()

    def _read(self):
        nh = copy.deepcopy(self.h)
        for key, v in self.vars.items():
            val = v.get().strip()
            if key in ("level", "ability", "e1", "e2"):
                nh[key] = parse_amount(val)
            elif key == "building":
                nh[key] = "" if val == NO_BUILDING else val
            elif key == "rarity":
                nh[key] = val if val in RARITIES else ""
            else:
                nh[key] = val or (ANY if key.endswith("_target") else "Unnamed")
        nh["level"] = int(round(nh["level"]))
        nh["locked"] = self.locked.get()
        return nh

    def _preview(self):
        try:
            nh = self._read()
        except ValueError:
            self.preview.config(text="A value is not a valid number.", foreground="red")
            return
        b = next((b for b in self.app.data["buildings"] if b["name"] == nh["building"]), None)
        if nh["locked"]:
            self.preview.config(text="Locked: this hero is ignored in the calculations.", foreground="")
        elif b is None:
            self.preview.config(text="No building: this hero earns nothing.", foreground="")
        else:
            self.preview.config(text=f"In {b['name']}: +{fmt_num(hero_bonus(nh, b), 0)} % → +{fmt_int(hero_gain(nh, b))}/s",
                                foreground="")

    def _ok(self):
        try:
            nh = self._read()
        except ValueError:
            messagebox.showerror("Error", "One of the values is not a valid number.", parent=self)
            return
        nh["locked"] = self.offer_unlock(nh["name"])
        self.result = nh
        self.destroy()

# ----------------------------------------------------------------------------- compagnons (bonus Companions par faction)
COMP_ORDER = ["Keepers", "Analysts", "Brawlers", "Mavericks", "Muses"]   # ordre des icônes dans le jeu

class CompanionDialog(Dialog):
    def __init__(self, app, c, title):
        super().__init__(app.root, title)
        frm = self.frm
        self.c = c
        ttk.Label(frm, text="Name").grid(row=0, column=0, sticky="w", padx=(0, 10))
        self.name = tk.StringVar(value=c.get("name", ""))
        e = ttk.Entry(frm, textvariable=self.name, width=20)
        e.grid(row=0, column=1, sticky="w", pady=1)
        e.focus_set()
        ttk.Label(frm, text="Rarity").grid(row=1, column=0, sticky="w", padx=(0, 10))
        self.rarity = tk.StringVar(value=c.get("rarity") if c.get("rarity") in RARITIES else NO_RARITY)
        ttk.Combobox(frm, textvariable=self.rarity, values=RARITIES + [NO_RARITY], state="readonly", width=17).grid(
            row=1, column=1, sticky="w", pady=1)
        self.vars = {}
        for r, f in enumerate(COMP_ORDER, start=2):
            ttk.Label(frm, text=f"{f} (%)").grid(row=r, column=0, sticky="w", padx=(0, 10))
            v = tk.StringVar(value=fmt_num(c.get("bonus", {}).get(f, 0.0), 1).replace(".0", ""))
            ttk.Entry(frm, textvariable=v, width=10).grid(row=r, column=1, sticky="w", pady=1)
            self.vars[f] = v
        ttk.Label(frm, text="Values from “Companion's Abilities” (icons: quill = Keepers, book = Analysts,\n"
                            "swords = Brawlers, masks = Mavericks, lips = Muses).", foreground="#666").grid(
            row=7, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Label(frm, text="Hiring discount: class").grid(row=8, column=0, sticky="w", padx=(0, 10), pady=(8, 0))
        self.disc_class = tk.StringVar(value=c.get("disc_class") or NO_BUILDING)
        ttk.Combobox(frm, textvariable=self.disc_class, values=[NO_BUILDING] + COMP_ORDER, state="readonly", width=28).grid(
            row=8, column=1, sticky="w", pady=(8, 1))
        ttk.Label(frm, text="Hiring discount: bond").grid(row=9, column=0, sticky="w", padx=(0, 10))
        self.disc_pct = tk.StringVar(value=next((t for t, v in BONDS if v == c.get("disc_pct", 0.0)), BONDS[0][0]))
        ttk.Combobox(frm, textvariable=self.disc_pct, values=[t for t, _ in BONDS], state="readonly", width=28).grid(
            row=9, column=1, sticky="w", pady=1)
        ttk.Label(frm, text="Only for companions whose Bond reduces hiring costs (“Buddy Discount”).", foreground="#666").grid(
            row=10, column=0, columnspan=2, sticky="w")
        self.locked = tk.BooleanVar(value=locked(c))
        ttk.Checkbutton(frm, text=LOCK_TEXT, variable=self.locked).grid(row=11, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.buttons(12, 2, "Save", self._ok)
        self.modal()

    def _ok(self):
        try:
            bonus = {f: parse_amount(v.get() or "0") for f, v in self.vars.items()}
        except ValueError:
            messagebox.showerror("Error", "One of the values is not a valid number.", parent=self)
            return
        r = self.rarity.get()
        cls = self.disc_class.get()
        name = self.name.get().strip() or "Unnamed"
        self.result = dict(name=name, rarity=r if r in RARITIES else "", bonus=bonus, locked=self.offer_unlock(name),
                           disc_class=cls if cls in FACTIONS else "",
                           disc_pct=dict(BONDS).get(self.disc_pct.get(), 0.0) if cls in FACTIONS else 0.0)
        self.destroy()

# ----------------------------------------------------------------------------- achats réellement faits (mode « tout dépenser »)
class BoughtDialog(Dialog):
    """Combien d'achats ont vraiment été faits pour chaque bâtiment (si l'or a manqué avant la fin)."""
    def __init__(self, app, steps):
        super().__init__(app.front, "Purchases made")
        frm = self.frm
        self.app = app
        ttk.Label(frm, text="If you ran out of gold, enter the employee count shown in game:",
                  font=("Segoe UI", 10, "bold")).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        planned = {}
        for i, _ in steps:
            planned[i] = planned.get(i, 0) + 1
        self.vars = {}
        for row, (i, n) in enumerate(planned.items(), start=1):
            b = app.data["buildings"][i]
            ttk.Label(frm, text=b["name"]).grid(row=row, column=0, sticky="w", padx=(0, 10))
            v = tk.StringVar(value=str(b["employees"] + 10 * n))
            ttk.Entry(frm, textvariable=v, width=8).grid(row=row, column=1, sticky="w", pady=1)
            ttk.Label(frm, text=f"employees   (before: {b['employees']}, all bought: {b['employees'] + 10 * n})",
                      foreground="#666").grid(row=row, column=2, sticky="w", padx=(8, 0))
            self.vars[i] = (v, b["employees"], 10 * n)
        row = len(planned) + 1
        ttk.Label(frm, text="Gold left in game (optional)").grid(row=row, column=0, sticky="w", pady=(10, 0))
        self.gold = tk.StringVar()
        ttk.Entry(frm, textvariable=self.gold, width=12).grid(row=row, column=1, columnspan=2, sticky="w", pady=(10, 0))
        self.err = ttk.Label(frm, text="", foreground="red")
        self.err.grid(row=row + 1, column=0, columnspan=3, sticky="w")
        self.buttons(row + 2, 3, "Confirm", self._ok, "Go.TButton", pady=8)
        self.modal()

    def _ok(self):
        counts = {}
        try:
            for i, (v, before, maxi) in self.vars.items():
                emp = int(round(parse_amount(v.get())))   # état réel du jeu : plus ou moins que prévu accepté
                if emp < 0:
                    raise ValueError
                counts[i] = emp - before
            g = self.gold.get().strip()
            gold = parse_gold(g) if g else None
        except ValueError:
            self.err.config(text="Invalid value (employees: a whole number; gold like 1.12B).")
            return
        self.result = (counts, gold)
        self.destroy()

# ----------------------------------------------------------------------------- amélioration : valeurs suivantes lues en jeu
class UpgradeDialog(Dialog):
    """Après une amélioration : bonus suivant, coût en matériaux et employés max affichés en jeu (pré-remplis)."""
    def __init__(self, app, b, lvl, nxt, cost, emp, src):
        super().__init__(app.root, f"Upgrade — {b['name']}")
        frm = self.frm
        ttk.Label(frm, text=f"{b['name']} is now at {fmt_num(lvl, 0)} %. Enter what the game shows for the next upgrade:",
                  font=("Segoe UI", 10, "bold")).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        self.vars = []
        rows = [("Next level bonus (%)", nxt, f"current: {fmt_num(lvl, 0)} %"),
                ("Upgrade cost (materials)", cost, f"before: {int(b['upg_cost'])}"),
                ("Max employees", emp, f"before: {int(b['max_emp'])}")]
        for r, (lab, val, hint) in enumerate(rows, start=1):
            ttk.Label(frm, text=lab).grid(row=r, column=0, sticky="w", padx=(0, 10))
            v = tk.StringVar(value=str(int(val)))
            e = ttk.Entry(frm, textvariable=v, width=10)
            e.grid(row=r, column=1, sticky="w", pady=1)
            if r == 1:
                e.focus_set()
            ttk.Label(frm, text=hint, foreground="#666").grid(row=r, column=2, sticky="w", padx=(8, 0))
            self.vars.append(v)
        note = (f"Pre-filled from {src}, which already reached {fmt_num(lvl, 0)} %." if src != "rule"
                else "Pre-filled by the default rule (no building reached this level yet): check it in game.")
        ttk.Label(frm, text=note, foreground="#666").grid(row=4, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self.err = ttk.Label(frm, text="", foreground="red")
        self.err.grid(row=5, column=0, columnspan=3, sticky="w")
        self.buttons(6, 3, "Confirm upgrade", self._ok, "Go.TButton", pady=8)
        self.lvl = lvl
        self.modal()

    def _ok(self):
        try:
            nxt, cost, emp = (int(round(parse_amount(v.get()))) for v in self.vars)
            if nxt < self.lvl or cost <= 0 or emp <= 0:
                raise ValueError
        except ValueError:
            self.err.config(text="Invalid value (next bonus ≥ current bonus, cost and employees > 0).")
            return
        self.result = (nxt, cost, emp)
        self.destroy()

# ----------------------------------------------------------------------------- contrats (employés ajoutés dans un bâtiment au hasard)
CONTRACTS = [("Bronze", 1), ("Silver", 3), ("Gold", 5)]   # employés par contrat, tous dans le même bâtiment tiré au hasard

class ContractsDialog(Dialog):
    """Contrats utilisés par type + nouveaux employés de chaque bâtiment ; le total ajouté doit correspondre."""
    def __init__(self, app):
        super().__init__(app.root, "Contracts used")
        frm = self.frm
        self.app = app
        ttk.Label(frm, text="Contracts used", font=("Segoe UI", 10, "bold")).grid(row=0, column=0, columnspan=3, sticky="w")
        top = ttk.Frame(frm)
        top.grid(row=1, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self.counts = []
        for c, (name, n) in enumerate(CONTRACTS):
            ttk.Label(top, text=f"{name} (×{n})").grid(row=0, column=c, sticky="w", padx=(0, 14))
            v = tk.StringVar()
            ent = ttk.Entry(top, textvariable=v, width=8)
            ent.grid(row=1, column=c, sticky="w", padx=(0, 14))
            if c == 0:
                ent.focus_set()
            v.trace_add("write", lambda *a: self._update())
            self.counts.append((v, n))
        self.expected = ttk.Label(frm, text="", foreground="#666")
        self.expected.grid(row=2, column=0, columnspan=3, sticky="w", pady=(2, 0))
        ttk.Label(frm, text="Then enter the employee count shown in game for the buildings that changed:",
                  font=("Segoe UI", 10, "bold")).grid(row=3, column=0, columnspan=3, sticky="w", pady=(10, 6))
        self.vars = {}
        open_b = [(i, b) for i, b in enumerate(app.data["buildings"]) if not locked(b)]
        for r, (i, b) in enumerate(open_b, start=4):
            ttk.Label(frm, text=b["name"]).grid(row=r, column=0, sticky="w", padx=(0, 10))
            v = tk.StringVar(value=str(b["employees"]))
            ttk.Entry(frm, textvariable=v, width=8).grid(row=r, column=1, sticky="w", pady=1)
            lab = ttk.Label(frm, text="", foreground="#666")
            lab.grid(row=r, column=2, sticky="w", padx=(8, 0))
            v.trace_add("write", lambda *a: self._update())
            self.vars[i] = (v, b["employees"], b["max_emp"], lab)
        row = len(self.vars) + 4
        self.status = ttk.Label(frm, text="", font=("Segoe UI", 10, "bold"))
        self.status.grid(row=row, column=0, columnspan=3, sticky="w", pady=(10, 0))
        self.buttons(row + 1, 3, "Confirm", self._ok, "Go.TButton", pady=8)
        self._update()
        self.modal()

    def _read(self):
        """(nouveaux employés par bâtiment modifié, total ajouté, employés attendus des contrats ou None) ; ValueError si invalide."""
        new, added = {}, 0
        for i, (v, before, maxi, lab) in self.vars.items():
            e = int(v.get().strip())
            if e < before:   # pas de plafond : en jeu, les contrats dépassent le nombre max d'employés
                raise ValueError
            if e != before:
                new[i] = e
                added += e - before
        typed = [(v.get().strip(), n) for v, n in self.counts]
        if not any(t for t, _ in typed):
            return new, added, None
        counts = [(int(t) if t else 0, n) for t, n in typed]
        if any(c < 0 for c, _ in counts):
            raise ValueError
        return new, added, sum(c * n for c, n in counts)

    def _update(self):
        for v, before, maxi, lab in self.vars.values():
            try:
                d = int(v.get().strip()) - before
                over = f" (over max {maxi})" if d > 0 and before + d > maxi else ""
                lab.config(text=f"+{d}{over}" if d > 0 else "", foreground="#006100" if d > 0 else "red")
            except ValueError:
                lab.config(text="?", foreground="red")
        try:
            new, added, count = self._read()
        except ValueError:
            self.status.config(text="Invalid value (whole numbers; employees not below the current count).", foreground="red")
            self.expected.config(text="")
            return
        self.expected.config(text=f"Total: {count} employees" if count is not None else "Total: —")
        if count is None:
            self.status.config(text=f"Employees added: {added}", foreground="")
        elif added == count:
            self.status.config(text=f"✓ Employees added: {added} / {count}", foreground="#006100")
        else:
            self.status.config(text=f"Employees added: {added} / {count} — {abs(count - added)} "
                                    f"{'missing' if added < count else 'too many'}", foreground="#b35c00")

    def _ok(self):
        try:
            new, added, count = self._read()
        except ValueError:
            return
        if not new:
            self.destroy()
            return
        if count is not None and added != count and not messagebox.askyesno(
                "Contracts", f"You added {added} employees but your contracts give {count}. Save anyway?", parent=self):
            return
        self.result = new
        self.destroy()

# ----------------------------------------------------------------------------- coût pour atteindre un nombre d'employés
class TargetDialog(Dialog):
    """Bâtiment + nombre d'employés visé -> coût, gain (places de héros comprises), comparaison avec le plan conseillé,
    achats appliqués d'un clic ; budget -> employés atteints ; tableau de tous les bâtiments (prochaine place, max)."""
    def __init__(self, app):
        super().__init__(app.root, "Cost to reach")
        frm = self.frm
        self.app, self._job = app, None
        ttk.Label(frm, text="Building").grid(row=0, column=0, sticky="w", padx=(0, 10))
        self.name = tk.StringVar()
        self.cb = ttk.Combobox(frm, textvariable=self.name, state="readonly", width=24)
        self.cb.grid(row=0, column=1, sticky="w", pady=1)
        self.cb.bind("<<ComboboxSelected>>", lambda e: self._building_changed())
        ttk.Label(frm, text="Target employees").grid(row=1, column=0, sticky="w", padx=(0, 10))
        self.target = tk.StringVar()
        ent = ttk.Entry(frm, textvariable=self.target, width=10)
        ent.grid(row=1, column=1, sticky="w", pady=1)
        ent.focus_set()
        self.quick = ttk.Frame(frm)
        self.quick.grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self.out = ttk.Label(frm, text="", style="Mid.TLabel", justify="left", wraplength=620)
        self.out.grid(row=3, column=0, columnspan=2, sticky="w", pady=(10, 0))
        self.b_buy = ttk.Button(frm, text="✓ I bought them", style="Go.TButton", command=self._bought)
        self.b_buy.grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 0))

        ttk.Separator(frm).grid(row=5, column=0, columnspan=2, sticky="ew", pady=(10, 6))
        bud = ttk.Frame(frm)
        bud.grid(row=6, column=0, columnspan=2, sticky="w")
        ttk.Label(bud, text="With a budget of").pack(side="left")
        self.budget = tk.StringVar()
        ttk.Entry(bud, textvariable=self.budget, width=12).pack(side="left", padx=6)
        self.bud_out = ttk.Label(bud, text="")
        self.bud_out.pack(side="left")

        ttk.Separator(frm).grid(row=7, column=0, columnspan=2, sticky="ew", pady=(10, 6))
        cheap = ttk.Frame(frm)
        cheap.grid(row=8, column=0, columnspan=2, sticky="w")
        self.cheap = ttk.Label(cheap, text="", justify="left", wraplength=540)
        self.cheap.pack(side="left")
        self.cheap_btn = ttk.Button(cheap, text="Show", command=lambda: self._select(self.best_max, "max"))
        self.tree = make_table(frm, [("name", "Building", 150), ("emp", "Employees", 90), ("slot", "Next hero slot", 110),
                                     ("slot_cost", "Cost to slot", 95), ("max_cost", "Cost to max", 95),
                                     ("payback", "Payback to max", 105)], ("name",), 8, app.sort_by, scroll=False)
        self.tree.grid(row=9, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self.tree.bind("<Double-1>", self._tree_pick)
        ttk.Label(frm, text="Double-click a row to see it above (target = max).", foreground="#666").grid(
            row=10, column=0, columnspan=2, sticky="w")
        ttk.Button(frm, text="Close", command=self.destroy).grid(row=11, column=0, columnspan=2, pady=(10, 0))

        self.target.trace_add("write", lambda *a: self._schedule())
        self.budget.trace_add("write", lambda *a: self._schedule())
        self._refresh_all()

    # données relues à chaque fois : la fenêtre reste juste après un achat ou une annulation (↶)
    def _blds(self):
        return [b for b in self.app.data["buildings"] if not locked(b) and b["price"] > 0]

    def _building(self):
        return next((b for b in self._blds() if b["name"] == self.name.get()), None)

    def _refresh_all(self):
        d = self.app.data
        names = [b["name"] for b in self._blds()]
        self.cb.config(values=names)
        if self.name.get() not in names:
            self.name.set(getattr(self.app, "target_building", None) if getattr(self.app, "target_building", None) in names
                          else names[0] if names else "")
        items = (d["items_min"] * 60 + d["items_hour"] * 3600) * total_income(d)
        self.budget.set(gold_text(self.app.gold_now() + items))
        self._table()
        self._building_changed()

    def _table(self):
        """Tous les bâtiments : coût jusqu'à la prochaine place de héros et jusqu'au max ; ligne du moins cher au max."""
        d, g = self.app.data, self.app.data["default_growth"]
        self.tree.delete(*self.tree.get_children())
        best = None
        for b in self._blds():
            nxt = next_slot(b)
            prof = cost_profile(b, [b["max_emp"]] + ([nxt[0]] if nxt else []), g)
            slot_txt = f"{nxt[1]} at {nxt[0]}" + (" (> max)" if nxt[0] > b["max_emp"] else "") if nxt else "—"
            if b["employees"] < b["max_emp"]:
                cost = prof[b["max_emp"]][0]
                gain = (b["max_emp"] - b["employees"]) * hire_gain(b) / 10
                max_txt, pay = fmt_gold(cost), f"{fmt_num(cost / gain / 86400)} d" if gain > 0 else "—"
                if best is None or cost < best[0]:
                    best = (cost, b)
            else:
                max_txt, pay = "MAX", "—"
            self.tree.insert("", "end", iid=b["name"], values=(
                b["name"], f"{b['employees']}/{b['max_emp']}", slot_txt, fmt_gold(prof[nxt[0]][0]) if nxt else "—", max_txt, pay))
        self.app.apply_sort(self.tree)
        self.best_max = best[1] if best else None
        if not best:
            self.cheap.config(text="Cheapest to max: every building is already at its max.", foreground="")
            self.cheap_btn.pack_forget()
            return
        total, b = best
        missing, v_hour = total - self.app.gold_now(), total_income(d) * 3600
        if missing <= 0:
            fund = "affordable now"
        elif v_hour > 0:
            fund = f"≈ {math.ceil(missing / v_hour)} 1 h item(s) after your gold (you have {d['items_hour']})"
        else:
            fund = f"missing {fmt_gold(missing)}"
        self.cheap.config(text=f"Cheapest to max: {b['name']} ({b['employees']} → {b['max_emp']}) — {fmt_gold(total)}, {fund}",
                          foreground="#006100" if missing <= 0 else "")
        self.cheap_btn.pack(side="left", padx=(8, 0))

    def _tree_pick(self, event):
        row = self.tree.identify_row(event.y)
        b = next((b for b in self._blds() if b["name"] == row), None)
        if b:
            self._select(b, "max")

    def _select(self, b, what):
        if b is None:
            return
        self.name.set(b["name"])
        self._building_changed()
        if what == "max":
            self.target.set(str(b["max_emp"]))

    def _building_changed(self):
        """Raccourcis du bâtiment choisi : +100, +500, prochaine place de héros, max."""
        b = self._building()
        for w in self.quick.winfo_children():
            w.destroy()
        if b is None:
            self.out.config(text="No unlocked building with a known price.", foreground="")
            self.b_buy.state(["disabled"])
            return
        self.app.target_building = b["name"]
        e = b["employees"]
        opts = [("+100", e + 100), ("+500", e + 500)]
        nxt = next_slot(b)
        if nxt:
            opts.append((f"Hero slot {nxt[1]} ({nxt[0]})", nxt[0]))
        if b["max_emp"] > e:
            opts.append((f"Max ({b['max_emp']})", b["max_emp"]))
        for text, val in opts:
            ttk.Button(self.quick, text=text, command=lambda v=val: self.target.set(str(v))).pack(side="left", padx=(0, 4))
        self.target.set(str(next((v for _, v in opts if v > e), e + 100)))
        self._update()

    def _schedule(self):
        """Calcul relancé un instant après la dernière touche (le plan conseillé et les héros prennent un peu de temps)."""
        if self._job:
            self.after_cancel(self._job)
        self._job = self.after(250, self._update)

    def _update(self):
        self._job = None
        self._update_budget()
        b = self._building()
        self.b_buy.state(["disabled"])
        self.steps = None
        if b is None:
            return
        try:
            target = int(round(parse_amount(self.target.get())))
        except ValueError:
            self.out.config(text="Enter a number of employees.", foreground="red")
            return
        d, e = self.app.data, b["employees"]
        if target <= e:
            self.out.config(text=f"{b['name']} already has {e} employees.", foreground="")
            return
        i = d["buildings"].index(b)
        total, final = cost_to_reach(b, target, d["default_growth"])
        n = target - e
        gain = n * hire_gain(b) / 10
        lines = [f"{b['name']}: {e} → {target} employees  ({math.ceil(n / 10)} purchases of ×10"
                 + (f", the last one of {n % 10}" if n % 10 else "") + ")",
                 f"Total cost: {fmt_gold(total)}   •   Hire ×10 price once there: {fmt_gold(final)}"]
        slot = hero_slot_value(d, i, target)
        if slot and slot[1] > 0:
            who = f" ({', '.join(slot[2])} here)" if slot[2] else ""
            lines.append(f"Gain: +{fmt_int(gain)}/s employees + {fmt_int(slot[1])}/s hero slot {slot[0]}{who} "
                         f"= +{fmt_int(gain + slot[1])}/s")
            gain += slot[1]
        elif slot:
            lines.append(f"Gain: +{fmt_int(gain)}/s   (hero slot {slot[0]} unlocked, but no hero would earn more there)")
        else:
            lines.append(f"Gain: +{fmt_int(gain)}/s")
        lines[-1] += f"   •   Paid back in {fmt_num(total / gain / 86400) if gain > 0 else '—'} days"
        p_gain, p_n, p_spent = plan_gain(d, total)
        if p_gain > 0:
            diff = (gain / p_gain - 1) * 100
            verdict = ("about the same as" if abs(diff) < 5 else f"{fmt_num(abs(diff), 0)} % {'better' if diff > 0 else 'worse'} than")
            lines.append(f"Advised plan with the same gold: +{fmt_int(p_gain)}/s ({p_n} purchases) → this target is {verdict} the plan.")
        gold = self.app.gold_now()
        tot = total_income(d)
        if gold >= total:
            lines.append(f"✓ Affordable now: {fmt_gold(gold - total)} gold left.")
            color = "#006100"
        else:
            missing = total - gold
            items_val = d["items_min"] * tot * 60 + d["items_hour"] * tot * 3600
            txt = f"Missing {fmt_gold(missing)}: about {fmt_duration(missing / tot) if tot > 0 else '—'} of income"
            if items_val >= missing and tot > 0:
                txt += f", or ≈ {math.ceil(missing / (tot * 3600))} 1 h item(s)"
            lines.append(txt + ".")
            color = "#b35c00"
        if target > b["max_emp"]:
            lines.append(f"⚠ Max is {b['max_emp']} employees: upgrade the building first.")
        else:
            self.steps = (i, target)
            self.b_buy.state(["!disabled"])
        if len(b.get("history", [])) < 2:
            lines.append("Few prices recorded for this building: the estimate may be rough.")
        self.out.config(text="\n".join(lines), foreground=color)

    def _update_budget(self):
        b = self._building()
        if b is None:
            self.bud_out.config(text="")
            return
        try:
            budget = parse_gold(self.budget.get())
        except ValueError:
            self.bud_out.config(text="(not a valid amount)", foreground="red")
            return
        e, cost = reach_with_budget(b, budget, self.app.data["default_growth"])
        if e <= b["employees"]:
            self.bud_out.config(text=f"→ not even one employee at {b['name']}.", foreground="")
            return
        self.bud_out.config(text=f"→ {b['name']} up to {e} employees (+{e - b['employees']}) for {fmt_gold(cost)}"
                                 + ("  — max reached" if e >= b["max_emp"] else ""), foreground="")

    def _bought(self):
        """Achats faits en jeu jusqu'à la cible : appliqués comme les autres (or, employés, prix à vérifier)."""
        if not self.steps:
            return
        i, target = self.steps
        b = self.app.data["buildings"][i]
        d = self.app.data
        steps = purchase_steps(b, target, d["default_growth"])
        total = sum(c for c, _ in steps)
        gold = self.app.gold_now()
        msg = f"{b['name']}: {b['employees']} → {target} employees for {fmt_gold(total)}."
        if total > gold:
            msg += (f"\n\nThat is more than your gold in the app ({fmt_gold(gold)}): it will drop to 0. "
                    "Correct “Current gold” at the top afterwards.")
        if not messagebox.askyesno("Purchases made", msg + "\n\nApply?", parent=self):
            return
        self.app.apply_purchases([(i, c, n) for c, n in steps])
        self._refresh_all()

# ----------------------------------------------------------------------------- points de talent (Commerce Ability)
class BookCostsDialog(Dialog):
    """Tableau des coûts en Commerce Books de tous les niveaux, modifiable. result : coûts relevés {"niveau": livres}, ou None."""
    ROWS = 25

    def __init__(self, parent):
        super().__init__(parent, "Commerce Books — cost of each level")
        frm = self.frm
        self.known = dict(parent.app.data.get("book_costs", {}))
        cols = -(-TALENT_MAX // self.ROWS)
        ttk.Label(frm, text="Books needed to go from each level to the next one (e.g. 29 = cost of 29 → 30). Blue = your costs, black = calculated. "
                            "Empty a box to go back to the calculated cost. Enter or ↓ = next level, ↑ = previous level.",
                  foreground="#666", wraplength=900, justify="left").grid(row=0, column=0, columnspan=2 * cols, sticky="w", pady=(0, 8))
        self.cells = []
        for lv in range(TALENT_MAX):
            c, r = divmod(lv, self.ROWS)
            ttk.Label(frm, text=str(lv), foreground="#666").grid(row=r + 1, column=2 * c, sticky="e", padx=(10, 3))
            v = tk.StringVar(value=str(talent_cost(lv, self.known)))
            ent = tk.Entry(frm, textvariable=v, width=5, justify="right", relief="solid", bd=1)
            ent.grid(row=r + 1, column=2 * c + 1)
            ent.bind("<FocusIn>", lambda e: e.widget.select_range(0, "end"))
            ent.bind("<Return>", lambda e, lv=lv: self._go(lv + 1))
            ent.bind("<Down>", lambda e, lv=lv: self._go(lv + 1))
            ent.bind("<Up>", lambda e, lv=lv: self._go(lv - 1))
            v.trace_add("write", lambda *a, lv=lv: self._paint(lv))
            self.cells.append((v, ent))
            self._paint(lv)
        self.buttons(self.ROWS + 1, 2 * cols, "Save costs", self._save, "Go.TButton")
        self.grab_set()
        self._go(0)

    def _go(self, lv):
        if 0 <= lv < TALENT_MAX:
            self.cells[lv][1].focus_set()
        return "break"

    def _value(self, lv):
        """Coût relevé pour ce niveau, ou None si c'est le coût calculé ; ValueError si la case est invalide."""
        t = self.cells[lv][0].get().strip()
        if not t:
            return None
        if not t.isdecimal() or int(t) < 1:
            raise ValueError
        n = int(t)
        return n if n != talent_cost(lv) or self.known.get(str(lv)) == n else None   # un relevé égal au calcul reste un relevé

    def _paint(self, lv):
        try:
            forced, bad = self._value(lv) is not None, False
        except ValueError:
            forced, bad = False, True
        self.cells[lv][1].config(fg="#0b57d0" if forced else "black", bg="#ffc7ce" if bad else "white")

    def _save(self):
        out = {}
        for lv in range(TALENT_MAX):
            try:
                n = self._value(lv)
            except ValueError:
                self._go(lv)
                messagebox.showerror("Book cost", f"Level {lv}: enter a whole number above 0.", parent=self)
                return
            if n is not None:
                out[str(lv)] = n
        self.result = out
        self.destroy()

class TalentDialog(Dialog):
    """Niveaux de Commerce Ability des héros + points disponibles -> où mettre les points."""
    def __init__(self, app):
        super().__init__(app.root, "Commerce Books — Commerce Ability")
        frm = self.frm
        self.app = app
        d = app.data
        top = ttk.Frame(frm); top.grid(row=0, column=0, columnspan=10, sticky="w")
        ttk.Label(top, text="Commerce Books available").pack(side="left")
        self.points = tk.StringVar(value=str(int(d.get("talent_points", 0))))
        e = ttk.Entry(top, textvariable=self.points, width=8)
        e.pack(side="left", padx=8)
        e.focus_set()
        ttk.Label(frm, text="Each level adds +5 % to the hero's Commerce Ability. Enter each hero's ability level "
                            "(e.g. “Head for Business IV 19/300” → 19). Gains are for the hero's current building. "
                            "Wrong cost? Click ✎ and type the one shown in the game: it is kept for every hero at that level (in blue).",
                  foreground="#666", wraplength=900).grid(row=1, column=0, columnspan=10, sticky="w", pady=(6, 8))
        heads = ("Hero", "Plan", "Rarity", "Lv.", "Building", "Ability", "Ability lv.", "Next cost (books)", "Gain / level", "Gain / book")
        for c, h in enumerate(heads):
            ttk.Label(frm, text=h, style="Head.TLabel").grid(row=2, column=c, sticky="w", padx=6)
        self.bg = ttk.Style().lookup("TFrame", "background") or self.cget("bg")
        font = ("Segoe UI", 9)

        def cell(r, c, text="", anchor="w", **kw):
            # tk.Label : fond modifiable pour surligner la ligne d'un héros qui reçoit des points
            lab = tk.Label(frm, text=text, anchor=anchor, font=kw.pop("font", font), bg=self.bg, padx=6, **kw)
            lab.grid(row=r, column=c, sticky="nsew")
            return lab
        by_name = {b["name"]: b for b in d["buildings"]}
        heroes = d.get("heroes", [])
        # comme dans le jeu : qualité (UR d'abord), puis niveau du héros, puis nom
        order = sorted((i for i in range(len(heroes)) if not locked(heroes[i])),
                       key=lambda i: (rarity_rank(heroes[i]), -heroes[i]["level"], heroes[i]["name"]))
        self.rows = {}
        for r, i in enumerate(order, start=3):
            h = heroes[i]
            b = by_name.get(h.get("building"))
            g = talent_gain(h, b)
            cells = [cell(r, 0, h["name"]),
                     cell(r, 2, h.get("rarity") or NO_RARITY), cell(r, 3, str(h["level"]), "e"),
                     cell(r, 4, b["name"] if b else NO_BUILDING), cell(r, 5, f"+{fmt_num(h['ability'], 0)} %", "e")]
            plan_l = cell(r, 1, font=("Segoe UI", 10, "bold"), fg="#006100")
            lv = h.get("ability_lvl")
            v = tk.StringVar(value="" if lv is None else str(int(lv)))
            box = tk.Frame(frm, bg=self.bg)
            box.grid(row=r, column=6, sticky="nsew")
            ttk.Entry(box, textvariable=v, width=6).pack(side="left", padx=6, pady=1)
            cbox = tk.Frame(frm, bg=self.bg)
            cbox.grid(row=r, column=7, sticky="nsew")
            ttk.Button(cbox, text="✎", width=3, command=lambda i=i: self._force_cost(i)).pack(side="right", padx=(0, 6))
            cost = tk.Label(cbox, anchor="e", font=font, bg=self.bg, padx=6)
            cost.pack(side="right")
            cells += [cell(r, 8, f"+{fmt_int(g)}/s" if g else "—", "e"), box, cbox, cost, plan_l]
            per = cell(r, 9, anchor="e")
            cells.append(per)
            v.trace_add("write", lambda *a: self._update())
            self.rows[i] = (v, cost, per, plan_l, g, cells)
        row = len(order) + 3
        self.summary = ttk.Label(frm, text="", style="Mid.TLabel", wraplength=900, justify="left")
        self.summary.grid(row=row, column=0, columnspan=10, sticky="w", pady=(10, 0))
        btns = ttk.Frame(frm); btns.grid(row=row + 1, column=0, columnspan=10, pady=(10, 0))
        self.b_apply = ttk.Button(btns, text="✓ I spent the books as advised", style="Go.TButton", command=self._apply)
        self.b_apply.pack(side="left", padx=4)
        ttk.Button(btns, text="Save levels and close", command=self._save).pack(side="left", padx=4)
        ttk.Button(btns, text="✎ All book costs…", command=self._all_costs).pack(side="left", padx=4)
        ttk.Button(btns, text="Cancel", command=self.destroy).pack(side="left", padx=4)
        self.points.trace_add("write", lambda *a: self._update())
        self._update()
        self.grab_set()

    def _levels(self):
        """{indice: niveau} des héros dont le niveau est renseigné ; ValueError si une case est invalide."""
        out = {}
        for i, (v, *_rest) in self.rows.items():
            t = v.get().strip()
            if t:
                lv = int(t)
                if not 0 <= lv <= TALENT_MAX:
                    raise ValueError
                out[i] = lv
        return out

    def _update(self):
        self.plan = None
        try:
            levels = self._levels()
            pts = int(self.points.get().strip() or 0)
        except ValueError:
            self.summary.config(text="Invalid value (whole numbers; level between 0 and 300).", foreground="red")
            self.b_apply.state(["disabled"])
            return
        add, spent, gain = talent_plan(self.app.data, pts, levels)
        for i, (v, cost, per, plan_l, g, cells) in self.rows.items():
            if i in levels:
                known = self.app.data.get("book_costs", {})
                c = talent_cost(levels[i], known)
                forced = levels[i] < TALENT_MAX and str(levels[i]) in known
                cost.config(text=str(c) if levels[i] < TALENT_MAX else "MAX", fg="#0b57d0" if forced else "black")
                per.config(text=f"{fmt_int(g / c)}/s" if g and levels[i] < TALENT_MAX else "—")
            else:
                cost.config(text="?", fg="black")
                per.config(text="enter level" if g else "—")
            n = add.get(i, 0)
            plan_l.config(text=f"+{n} lv → {levels[i] + n}" if n else "")
            for w in cells:   # ligne surlignée si le héros reçoit des points
                w.config(bg="#c6efce" if n else self.bg)
        missing = [self.app.data["heroes"][i]["name"] for i, r in self.rows.items() if i not in levels and r[4] > 0]
        txt = (f"➜ Spend {spent} of {pts} Commerce Books: +{fmt_int(gain)}/s" if add else
               "Not enough Commerce Books for any level." if levels else "Enter the heroes' ability levels.")
        if missing:
            txt += "\nLevel missing for: " + ", ".join(missing) + " (not included in the plan)."
        self.summary.config(text=txt, foreground="#006100" if add else "")
        self.b_apply.state(["!disabled"] if add else ["disabled"])
        self.plan = (levels, add, pts - spent)

    def _all_costs(self):
        dlg = BookCostsDialog(self)
        self.wait_window(dlg)
        self.grab_set()
        if dlg.result is None or dlg.result == self.app.data.get("book_costs", {}):
            return
        self.app.snapshot()
        self.app.data["book_costs"] = dlg.result
        save_data(self.app.data)
        self._update()

    def _force_cost(self, i):
        """Coût vu en jeu pour le niveau de ce héros : enregistré tout de suite, valable pour tous les héros à ce niveau."""
        try:
            lv = int(self.rows[i][0].get().strip())
        except ValueError:
            lv = -1
        if not 0 <= lv < TALENT_MAX:
            messagebox.showinfo("Book cost", f"Enter the hero's ability level first (0 to {TALENT_MAX - 1}).", parent=self)
            return
        known = self.app.data.get("book_costs", {})
        t = simpledialog.askstring("Book cost", f"Books needed in the game for level {lv} → {lv + 1}:\n"
                                   f"(leave empty to use the calculated cost: {talent_cost(lv)})",
                                   initialvalue=str(talent_cost(lv, known)), parent=self)
        self.grab_set()   # la petite fenêtre a pris la main : on la reprend
        if t is None:
            return
        t = t.strip()
        if t and not (t.isdecimal() and int(t) > 0):
            messagebox.showerror("Book cost", "Enter a whole number above 0.", parent=self)
            return
        self.app.snapshot()
        known = self.app.data.setdefault("book_costs", {})
        if t:
            known[str(lv)] = int(t)
        else:
            known.pop(str(lv), None)
        save_data(self.app.data)
        self._update()

    def _save(self):
        if self.plan is None:
            return
        levels, _, _ = self.plan
        self.result = (levels, {}, int(self.points.get().strip() or 0))
        self.destroy()

    def _apply(self):
        if self.plan is None:
            return
        self.result = self.plan
        self.destroy()

# ----------------------------------------------------------------------------- application
def make_table(parent, columns, left, height, sort=None, scroll=True, **tags):
    """Tableau à colonnes (clé, titre, largeur) ; left : clés alignées à gauche ; sort(tableau, clé) au clic sur un titre ;
    tags : {étiquette: options de couleur}."""
    tree = ttk.Treeview(parent, columns=[c for c, _, _ in columns], show="headings", height=height)
    for c, title, width in columns:
        tree.heading(c, text=title, **({"command": lambda c=c: sort(tree, c)} if sort else {}))
        tree.column(c, width=width, anchor="w" if c in left else "e")
    for tag, options in tags.items():
        tree.tag_configure(tag, **options)
    if scroll:
        sb = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
    return tree

GREY = dict(foreground="#999999")   # éléments verrouillés

class App:
    def __init__(self, root):
        self.root = root
        self.data = load_data()
        self.undo_stack = []
        self.pending = []
        self.fix_vars = {}
        self.fix_entries = {}   # cases de prix à vérifier de la grande fenêtre
        self.mini = None
        self.mini_entries = {}  # les mêmes dans la mini-fenêtre
        self.front = root       # fenêtre où le joueur vient de cliquer : l'autre ne doit pas passer devant
        self.spend_budget = None
        root.title(f"Laguna Rosa — Purchase optimizer v{VERSION}")
        root.geometry("1100x760")
        root.minsize(950, 650)
        style = ttk.Style()
        style.configure("Big.TLabel", font=("Segoe UI", 15, "bold"))
        style.configure("Mid.TLabel", font=("Segoe UI", 11))
        style.configure("Head.TLabel", font=("Segoe UI", 10, "bold"))
        style.configure("Treeview", rowheight=24)
        style.configure("Go.TButton", font=("Segoe UI", 10, "bold"))
        self._build_top()
        nb = ttk.Notebook(root)
        nb.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.tab_guide = ttk.Frame(nb, padding=10)
        self.tab_build = ttk.Frame(nb, padding=10)
        nb.add(self.tab_guide, text="  What to do?  ")
        nb.add(self.tab_build, text="  Buildings  ")
        self.tab_heroes = ttk.Frame(nb, padding=10)
        nb.add(self.tab_heroes, text="  Heroes  ")
        self.tab_comp = ttk.Frame(nb, padding=10)
        nb.add(self.tab_comp, text="  Companions  ")
        self._build_guide()
        self._build_buildings()
        self._build_heroes()
        self._build_companions()
        self.refresh()

    # ---------- or en temps réel (estimé à partir du revenu)
    def gold_now(self):
        d = self.data
        if not d.get("live_gold", True) or not d.get("gold_time"):
            return d["gold"]
        return d["gold"] + total_income(d) * max(0.0, time.time() - d["gold_time"])

    def materialize_gold(self):
        self.data["gold"] = self.gold_now()
        self.data["gold_time"] = time.time()

    # ---------- haut : or, objets, revenu
    def _build_top(self):
        top = ttk.Frame(self.root, padding=(10, 8))
        top.pack(fill="x")
        self.top_vars = {}
        fields = [("gold", "Current gold", 11), ("materials", "Materials", 6), ("items_min", "1 min items", 6),
                  ("items_hour", "1 h items", 6), ("spies", "Spies (/s)", 9), ("default_growth", "Default increase (%)", 5)]
        for col, (key, label, w) in enumerate(fields):
            ttk.Label(top, text=label).grid(row=0, column=col, sticky="w", padx=4)
            v = tk.StringVar()
            ent = tk.Entry(top, textvariable=v, width=w, font=("Segoe UI", 11), bg="#fff3c4", relief="solid", bd=1)
            ent.grid(row=1, column=col, sticky="w", padx=4)
            ent.bind("<Return>", lambda e, k=key: self._commit_top(k))
            ent.bind("<FocusOut>", lambda e, k=key: self._commit_top(k))
            self.top_vars[key] = (v, ent)
        ttk.Button(top, text="↶ Undo last action", command=self.undo).grid(row=1, column=len(fields), padx=(20, 4))
        opts = ttk.Frame(top)
        opts.grid(row=0, column=len(fields), sticky="w", padx=(20, 4))
        self.live_var = tk.BooleanVar(value=self.data.get("live_gold", True))
        ttk.Checkbutton(opts, text="Live gold (estimated)", variable=self.live_var, command=self.on_toggle_live).pack(side="left")
        ttk.Button(top, text="▣ Mini window", command=self.open_mini).grid(row=1, column=len(fields) + 1, padx=4)
        ttk.Label(top, text="Default unit").grid(row=0, column=len(fields) + 2, sticky="w", padx=(12, 4))
        DEFAULT_SUFFIX[0] = self.data.get("default_suffix", "B")
        self.suffix_var = tk.StringVar(value=DEFAULT_SUFFIX[0])
        cb = ttk.Combobox(top, textvariable=self.suffix_var, values=["K", "M", "B", "T", NO_SUFFIX], width=7, state="readonly")
        cb.grid(row=1, column=len(fields) + 2, sticky="w", padx=(12, 4))
        cb.bind("<<ComboboxSelected>>", lambda e: self.on_suffix())
        self.top_info = ttk.Label(top, text="", style="Mid.TLabel")
        self.top_info.grid(row=2, column=0, columnspan=len(fields) + 1, sticky="w", padx=4, pady=(6, 0))

    def _commit_top(self, key):
        v, ent = self.top_vars[key]
        try:
            val = parse_gold(v.get()) if key == "gold" else parse_amount(v.get())
            if key in ("materials", "items_min", "items_hour"):
                val = int(round(val))
        except ValueError:
            ent.config(bg="#ffc7ce")
            return
        ent.config(bg="#fff3c4")
        current = self.gold_now() if key == "gold" else self.data[key]
        if key == "gold" and abs(val - current) < 0.005 * max(1.0, abs(current)):
            return  # valeur affichée non modifiée
        if val != current:
            self.snapshot()
            if key != "gold":
                self.materialize_gold()
            self.data[key] = val
            if key == "gold":
                self.data["gold_time"] = time.time()
            self.save_refresh()

    def on_suffix(self):
        """Unité supposée quand on tape un montant d'or sans lettre (prix, or actuel)."""
        DEFAULT_SUFFIX[0] = self.suffix_var.get()
        self.data["default_suffix"] = DEFAULT_SUFFIX[0]
        self.save_refresh()

    # ---------- onglet guide
    def _build_guide(self):
        f = self.tab_guide
        card = ttk.LabelFrame(f, text=" Next hire ", padding=10)
        card.pack(fill="x")
        self.g_title = ttk.Label(card, text="", style="Big.TLabel")
        self.g_title.pack(anchor="w")
        self.g_detail = ttk.Label(card, text="", style="Mid.TLabel", justify="left")
        self.g_detail.pack(anchor="w", pady=(4, 8))
        mode = ttk.Frame(card); mode.pack(anchor="w", pady=(0, 6))
        self.spend_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(mode, text="“Spend all” mode: use all my current gold at once",
                        variable=self.spend_var, command=self.on_toggle_spend).pack(side="left")
        self.b_recalc = ttk.Button(mode, text="↻ Recalculate with my current gold", command=self.on_toggle_spend)
        btns = ttk.Frame(card); btns.pack(anchor="w")
        self.b_bought = ttk.Button(btns, text="✓ I bought it (10 employees)", style="Go.TButton", command=self.on_bought)
        self.b_bought.pack(side="left", padx=(0, 6))
        self.b_hour = ttk.Button(btns, text="✓ I used 1 × 1 h item", command=lambda: self.on_item("items_hour", 3600))
        self.b_hour.pack(side="left", padx=6)
        self.b_min = ttk.Button(btns, text="✓ I used 1 × 1 min item", command=lambda: self.on_item("items_min", 60))
        self.b_min.pack(side="left", padx=6)
        ttk.Button(btns, text="📜 Contracts used", command=self.on_contracts).pack(side="left", padx=6)
        ttk.Button(btns, text="🎯 Cost to reach…", command=lambda: TargetDialog(self)).pack(side="left", padx=6)
        self.fix = ttk.Frame(card)
        self.fix_built = None

        up = ttk.LabelFrame(f, text=" Upgrade (materials) ", padding=10)
        up.pack(fill="x", pady=(10, 0))
        self.u_text = ttk.Label(up, text="", style="Mid.TLabel", justify="left")
        self.u_text.pack(side="left", anchor="w")
        self.b_upg = ttk.Button(up, text="✓ I upgraded", command=self.on_upgraded)
        self.b_upg.pack(side="right")

        lst = ttk.LabelFrame(f, text=" Upcoming purchases (price rises with each purchase) ", padding=6)
        lst.pack(fill="both", expand=True, pady=(10, 0))
        self.plan_tree = make_table(lst, [("n", "#", 40), ("name", "Building", 190), ("price", "Price", 100), ("gain", "Gain (/s)", 100),
                                          ("payback", "Payback", 100), ("cum", "Cumulative cost", 110), ("fin", "Funding", 330)],
                                    ("name", "fin"), 12, gold=dict(background="#c6efce"), items=dict(background="#fff3c4"),
                                    wait=dict(background="#f2f2f2"))

    # ---------- onglet bâtiments
    def _build_buildings(self):
        f = self.tab_build
        glob = ttk.LabelFrame(f, text=" Shared bonuses (edit them here when they change in game) ", padding=8)
        glob.pack(fill="x", pady=(0, 8))
        self.glob_vars = {}
        def entry(key, row, col, width=8):
            v = tk.StringVar()
            ent = tk.Entry(glob, textvariable=v, width=width, font=("Segoe UI", 11), bg="#fff3c4", relief="solid", bd=1)
            ent.grid(row=row, column=col, sticky="w", padx=6, pady=1)
            ent.bind("<Return>", lambda e, k=key: self._commit_glob(k))
            ent.bind("<FocusOut>", lambda e, k=key: self._commit_glob(k))
            self.glob_vars[key] = (v, ent)
        for col, (key, label) in enumerate([("cca", "Crewmate Commerce Ability (/s)"), ("fish_bonus", "Fish Farm (%)"),
                                            ("fishing_flat", "Fishing Boost (/s)")]):
            ttk.Label(glob, text=label).grid(row=0, column=col, sticky="w", padx=6)
            entry(key, 1, col, 8 if key == "fish_bonus" else 12)
        ttk.Separator(glob, orient="vertical").grid(row=0, column=3, rowspan=3, sticky="ns", padx=10)
        for c, fa in enumerate(FACTIONS):
            ttk.Label(glob, text=fa, style="Head.TLabel").grid(row=0, column=5 + c, sticky="w", padx=6)
        ttk.Label(glob, text="Alliance (%)").grid(row=1, column=4, sticky="w", padx=6)
        for c, fa in enumerate(FACTIONS):   # Companions : onglet Companions (somme des compagnons)
            entry(fa, 1, 5 + c)
        ttk.Label(glob, text="Fishing (%)").grid(row=2, column=4, sticky="w", padx=6)
        for c, fa in enumerate(FACTIONS):   # Fishing Boost par classe (« +50% Income for Muses-class Employees »)
            entry("fishing:" + fa, 2, 5 + c)
        self.b_tree = make_table(f, [("name", "Building", 170), ("faction", "Faction", 90), ("emp", "Employees", 90),
                                     ("price", "Price ×10", 110), ("growth", "Increase/purchase", 100), ("income", "Income (/s)", 100),
                                     ("gain", "Hire gain (/s)", 120), ("payback", "Payback", 90), ("upg", "Upgrade (/s per material)", 160)],
                                 ("name",), 18, self.sort_by, scroll=False, locked=GREY)
        self.b_tree.pack(fill="both", expand=True)
        self.b_tree.bind("<Double-1>", lambda e: self.on_edit())
        btns = ttk.Frame(f); btns.pack(fill="x", pady=(8, 0))
        ttk.Button(btns, text="Edit (or double-click)", command=self.on_edit).pack(side="left")
        ttk.Button(btns, text="Add a building", command=self.on_add).pack(side="left", padx=6)
        ttk.Button(btns, text="Delete", command=self.on_delete).pack(side="left")
        self.b_total = ttk.Label(btns, text="", style="Head.TLabel")
        self.b_total.pack(side="right")
        ttk.Label(f, text="“(est.)” = price predicted by the program after a purchase. Correct it with the real in-game price when you can.",
                  foreground="#666").pack(anchor="w", pady=(6, 0))

    def _build_heroes(self):
        f = self.tab_heroes
        ttk.Label(f, text="Each hero gives their bonus (%) to the building they work in. The advice places heroes to "
                          "maximize total income, within each building's slots.",
                  foreground="#444", wraplength=1000).pack(anchor="w", pady=(0, 6))
        self.h_summary = ttk.Label(f, text="", style="Mid.TLabel")
        self.h_summary.pack(anchor="w", pady=(0, 6))
        box = ttk.Frame(f); box.pack(fill="both", expand=True)
        self.h_tree = make_table(box, [("name", "Hero", 85), ("rarity", "Rarity", 50), ("faction", "Faction", 80), ("level", "Level", 50),
                                       ("ability", "Income bonus", 135), ("e1", "Effect 1 (lv. 50)", 165), ("e2", "Effect 2 (lv. 200)", 150),
                                       ("cur", "Current building", 140), ("cur_gain", "Earns (/s)", 85),
                                       ("adv", "Advised building", 140), ("adv_gain", "Would earn (/s)", 95)],
                                 ("name", "rarity", "faction", "ability", "e1", "e2", "cur", "adv"), 16, self.sort_by,
                                 move=dict(background="#fff3c4"), locked=GREY)
        self.h_tree.bind("<Double-1>", lambda e: self.on_edit_hero())
        btns = ttk.Frame(f); btns.pack(fill="x", pady=(8, 0))
        ttk.Button(btns, text="Edit (or double-click)", command=self.on_edit_hero).pack(side="left")
        ttk.Button(btns, text="Add a hero", command=self.on_add_hero).pack(side="left", padx=6)
        ttk.Button(btns, text="Delete", command=self.on_delete_hero).pack(side="left")
        ttk.Button(btns, text="📘 Commerce Books", command=self.on_talents).pack(side="left", padx=6)
        ttk.Button(btns, text="✓ Move all as advised", style="Go.TButton",
                   command=lambda: self.on_apply_advice(all_heroes=True)).pack(side="right")
        ttk.Button(btns, text="✓ Move selection", command=lambda: self.on_apply_advice(all_heroes=False)).pack(side="right", padx=6)
        self.h_slots = ttk.Label(f, text="", foreground="#444", wraplength=1050, justify="left")
        self.h_slots.pack(anchor="w", pady=(8, 0))
        ttk.Label(f, text="Yellow rows: heroes to move (none if everything is well placed). Click a column header to sort.",
                  foreground="#666").pack(anchor="w", pady=(4, 0))

    # ---------- compagnons
    def _build_companions(self):
        f = self.tab_comp
        ttk.Label(f, text="Each companion adds a bonus to every class. The Companions bonus of a class is the sum over all "
                          "your companions (used instead of the rounded “1.26K%” shown in game).",
                  foreground="#444", wraplength=1000).pack(anchor="w", pady=(0, 6))
        self.c_summary = ttk.Label(f, text="", style="Mid.TLabel", justify="left")
        self.c_summary.pack(anchor="w", pady=(0, 6))
        box = ttk.Frame(f); box.pack(fill="both", expand=True)
        self.c_tree = make_table(box, [("name", "Companion", 150), ("rarity", "Rarity", 60), *((c, c, 100) for c in COMP_ORDER),
                                       ("total", "Total", 100), ("disc", "Hiring discount", 150)],
                                 ("name", "rarity"), 16, self.sort_by, locked=GREY)
        self.c_tree.bind("<Double-1>", lambda e: self.on_edit_companion())
        btns = ttk.Frame(f); btns.pack(fill="x", pady=(8, 0))
        ttk.Button(btns, text="Edit (or double-click)", command=self.on_edit_companion).pack(side="left")
        ttk.Button(btns, text="Add a companion", command=self.on_add_companion).pack(side="left", padx=6)
        ttk.Button(btns, text="Delete", command=self.on_delete_companion).pack(side="left")

    def refresh_companions(self):
        d = self.data
        comps = d.get("companions", [])
        self.c_tree.delete(*self.c_tree.get_children())
        for i in sorted(range(len(comps)), key=lambda i: (rarity_rank(comps[i]), comps[i]["name"])):
            c = comps[i]
            vals = [c["bonus"].get(f, 0.0) for f in COMP_ORDER]
            self.c_tree.insert("", "end", iid=str(i), tags=("locked",) if locked(c) else (), values=(
                               ("🔒 " if locked(c) else "") + c["name"], c.get("rarity") or NO_RARITY,
                               *(f"+{fmt_num(v, 0)} %" for v in vals), f"+{fmt_num(sum(vals), 0)} %",
                               f"{c['disc_class']} −{fmt_num(c.get('disc_pct', 0.0), 0)} %" if c.get("disc_class") else "—"))
        if comps:
            n_on = sum(1 for c in comps if not locked(c))
            self.c_summary.config(text="Companions bonus used: " + "   •   ".join(
                f"{f} +{fmt_num(d['companions_f'][f], 0)} %" for f in COMP_ORDER)
                + f"   ({n_on} companions" + (f", {len(comps) - n_on} locked)" if n_on < len(comps) else ")"),
                foreground="#006100")
        else:
            self.c_summary.config(text="No companions entered: Companions bonus used: " + "   •   ".join(
                f"{f} +{fmt_num(d['companions_f'][f], 0)} %" for f in COMP_ORDER)
                + ". Add your companions to get your real values.", foreground="#b35c00")
        self.apply_sort(self.c_tree)

    def _discount_changed(self, old, new):
        """Réduction d'embauche modifiée : demande si les prix du jeu viennent de bouger, et les recalcule si oui.
        old / new : listes de compagnons avant et après. Renvoie {classe: facteur}, ou None si annulé."""
        a, b = hire_discounts(old), hire_discounts(new)
        ratios = {f: (1 - b[f] / 100) / (1 - a[f] / 100) for f in FACTIONS if abs(a[f] - b[f]) > 1e-9}
        if not ratios:
            return {}
        txt = "\n".join(f"{f}: −{fmt_num(a[f], 0)} % → −{fmt_num(b[f], 0)} %  (Hire prices × {fmt_num(r, 3)})" for f, r in ratios.items())
        ans = messagebox.askyesnocancel(
            "Hiring discount", f"{txt}\n\nDid this discount just change in the game?\n\n"
                               "Yes: the Hire prices of this class are recalculated (then check them).\n"
                               "No: the prices in the app already include it, keep them.")
        return None if ans is None else ratios if ans else {}

    def _save_companions(self, comps):
        ratios = self._discount_changed(self.data.get("companions", []), comps)
        if ratios is None:
            return
        self.begin_change()
        self.data["companions"] = comps
        changed = rescale_prices(self.data, ratios)
        self.recheck_prices(changed)
        self.save_refresh()

    def on_edit_companion(self):
        i = self.selected(self.c_tree)
        if i is None:
            return
        c = self.data["companions"][i]
        dlg = CompanionDialog(self, c, f"Edit — {c['name']}")
        self.root.wait_window(dlg)
        if dlg.result:
            comps = list(self.data["companions"])
            comps[i] = dlg.result
            self._save_companions(comps)

    def on_add_companion(self):
        dlg = CompanionDialog(self, {}, "Add a companion")
        self.root.wait_window(dlg)
        if dlg.result:
            self._save_companions(self.data.get("companions", []) + [dlg.result])

    def on_delete_companion(self):
        i = self.selected(self.c_tree)
        if i is not None and self.delete_item("companions", i):
            self.save_refresh()

    @staticmethod
    def _effect_text(pct, target, level, need):
        txt = f"+{fmt_num(pct, 0)} % {target}"
        return txt if level >= need else f"🔒 {txt} (lv. {need})"

    def refresh_heroes(self):
        d = self.data
        heroes = d.get("heroes", [])
        by_name = {b["name"]: b for b in d["buildings"]}
        advice = best_assignment(d)
        self.h_advice = advice
        self.h_tree.delete(*self.h_tree.get_children())
        cur_tot = adv_tot = 0.0
        moves = 0
        order = sorted(range(len(heroes)), key=lambda i: -heroes[i]["ability"])
        for i in order:
            h = heroes[i]
            cb = by_name.get(h.get("building"))
            ab = by_name.get(advice[i]) if advice[i] else None
            cg = hero_gain(h, cb) if cb else 0.0
            ag = hero_gain(h, ab) if ab else 0.0
            cur_tot += cg
            adv_tot += ag
            # tout changement de bâtiment est signalé, même s'il fait perdre un peu à ce héros (place libérée pour un autre)
            move = (ab["name"] if ab else "") != (cb["name"] if cb else "") and not locked(h)
            moves += move
            tags = ("locked",) if locked(h) else ("move",) if move else ()
            self.h_tree.insert("", "end", iid=str(i), tags=tags, values=(
                h["name"], h.get("rarity") or NO_RARITY, h["faction"], h["level"], f"+{fmt_num(h['ability'], 0)} % {h['ability_target']}",
                self._effect_text(h["e1"], h["e1_target"], h["level"], 50),
                self._effect_text(h["e2"], h["e2_target"], h["level"], 200),
                (cb["name"] + f" (+{fmt_num(hero_bonus(h, cb), 0)} %)") if cb else NO_BUILDING, fmt_int(cg),
                "🔒 locked" if locked(h) else ("➜ " + ab["name"] if move else ab["name"]) if ab else "—", fmt_int(ag)))
        if not heroes:
            self.h_summary.config(text="No heroes. Add them with the “Add a hero” button.", foreground="")
        elif moves:
            self.h_summary.config(text=f"➜ {moves} hero(es) to move: +{fmt_gold(adv_tot - cur_tot)}/s "
                                       f"(heroes: {fmt_gold(cur_tot)}/s → {fmt_gold(adv_tot)}/s).", foreground="#b35c00")
        else:
            self.h_summary.config(text=f"✓ Your heroes are already in the best place (they earn {fmt_gold(cur_tot)}/s).",
                                  foreground="#006100")
        parts = []
        for b in d["buildings"]:
            if locked(b):
                continue
            n = sum(1 for h in heroes if h.get("building") == b["name"] and not locked(h))
            warn = " ⚠" if n > b.get("slots", 0) else ""
            nxt = next_slot(b)
            soon = f" (slot {nxt[1]} at {fmt_int(nxt[0])} emp., {fmt_int(nxt[0] - b['employees'])} to go)" if nxt and nxt[0] <= 800 else ""
            parts.append(f"{b['name']} {n}/{b.get('slots', 0)}{warn}{soon}")
        self.h_slots.config(text="Slots used: " + "   •   ".join(parts))
        self.apply_sort(self.h_tree)

    # ---------- tri des tableaux (clic sur une tête de colonne ; second clic = ordre inverse)
    @staticmethod
    def _sort_key(text):
        t = str(text).replace("➜", "").replace("🔒", "").replace("(est.)", "").replace("(default)", "").strip()
        if t in ("", "—", "MAX", NO_BUILDING):
            return (2, 0.0, "")
        if t in RARITIES:   # qualité : UR en premier
            return (0, float(len(RARITIES) - RARITIES.index(t)), "")
        head = t.split("/")[0].split("(")[0].strip()
        for cut in (" %", " d", "%"):
            head = head.split(cut)[0]
        try:
            num = parse_amount(head.replace(" ", "").replace("\u202f", "").replace("+", ""))
            return (0, num, "")
        except ValueError:
            return (1, 0.0, t.lower())

    @staticmethod
    def _locked_last(tree):
        """Les éléments verrouillés (pas encore débloqués) restent toujours en bas, quel que soit le tri."""
        iids = tree.get_children("")
        order = [i for i in iids if "locked" not in tree.item(i, "tags")] + [i for i in iids if "locked" in tree.item(i, "tags")]
        for pos, iid in enumerate(order):
            tree.move(iid, "", pos)

    def sort_by(self, tree, col):
        state = getattr(self, "sort_state", {})
        cur = state.get(str(tree))
        # premier clic : grands nombres d'abord, textes de A à Z ; second clic : inverse
        first = col == "payback"   # rentabilité : la plus courte d'abord
        state[str(tree)] = (col, not cur[1]) if cur and cur[0] == col else (col, first)
        self.sort_state = state
        self.apply_sort(tree)

    def apply_sort(self, tree):
        st = getattr(self, "sort_state", {}).get(str(tree))
        if not st:
            self._locked_last(tree)
            return
        col, rev = st
        items = [(self._sort_key(tree.set(iid, col)), iid) for iid in tree.get_children("")]
        numeric = any(k[0] == 0 for k, _ in items)
        def key(x):
            k = x[0]
            if k[0] == 2:
                return (1, 0, "")                      # cases vides toujours en bas
            return (0, -k[1] if numeric else 0, k[2])  # nombres décroissants, textes A→Z
        items.sort(key=key)
        if rev:
            filled = [x for x in items if x[0][0] != 2][::-1]
            items = filled + [x for x in items if x[0][0] == 2]
        for pos, (_, iid) in enumerate(items):
            tree.move(iid, "", pos)
        self._locked_last(tree)
        for c in tree["columns"]:
            base = tree.heading(c, "text").rstrip(" ▲▼")
            tree.heading(c, text=base + ((" ▲" if rev else " ▼") if c == col else ""))

    def on_edit_hero(self):
        i = self.selected(self.h_tree)
        if i is None:
            return
        h = self.data["heroes"][i]
        dlg = HeroDialog(self, h, f"Edit — {h['name']}")
        self.root.wait_window(dlg)
        if dlg.result:
            self.begin_change()
            self.data["heroes"][i] = dlg.result
            self.save_refresh()

    def on_add_hero(self):
        h = _h("New hero", "Keepers", 1, 0, "Keepers", "Keepers", "Keepers", "")
        dlg = HeroDialog(self, h, "Add a hero")
        self.root.wait_window(dlg)
        if dlg.result:
            self.begin_change()
            self.data.setdefault("heroes", []).append(dlg.result)
            self.save_refresh()

    def on_delete_hero(self):
        i = self.selected(self.h_tree)
        if i is not None and self.delete_item("heroes", i):
            self.save_refresh()

    def on_talents(self):
        """Points de talent : niveaux de Commerce Ability enregistrés, plan appliqué (+5 % par niveau)."""
        dlg = TalentDialog(self)
        self.root.wait_window(dlg)
        if not dlg.result:
            return
        levels, add, points_left = dlg.result
        self.begin_change()
        for i, lv in levels.items():
            h = self.data["heroes"][i]
            n = add.get(i, 0)
            h["ability_lvl"] = lv + n
            h["ability"] = h["ability"] + n * TALENT_STEP
        self.data["talent_points"] = points_left
        self.save_refresh()

    def on_apply_advice(self, all_heroes):
        advice = getattr(self, "h_advice", [])
        idx = range(len(advice)) if all_heroes else [int(x) for x in self.h_tree.selection()]
        changes = [(i, advice[i]) for i in idx if i < len(advice) and advice[i] and advice[i] != self.data["heroes"][i].get("building")]
        if not changes:
            return
        self.begin_change()
        for i, name in changes:
            self.data["heroes"][i]["building"] = name
        self.save_refresh()

    # ---------- actions
    @staticmethod
    def selected(tree):
        """Indice (dans les données) de la ligne choisie, ou None."""
        sel = tree.selection()
        return int(sel[0]) if sel else None

    def delete_item(self, key, i):
        """Supprime data[key][i] après confirmation (sans enregistrer). Renvoie son nom, ou None si annulé."""
        name = self.data[key][i]["name"]
        if not messagebox.askyesno("Delete", f"Delete “{name}”? (you can undo with ↶)"):
            return None
        self.begin_change()
        del self.data[key][i]
        return name

    def snapshot(self):
        self.undo_stack.append((copy.deepcopy(self.data), list(self.pending)))
        del self.undo_stack[:-50]

    def begin_change(self):
        """À appeler avant toute modification : point d'annulation, et or gagné jusqu'ici compté avec l'ancien revenu."""
        self.snapshot()
        self.materialize_gold()

    def recheck_prices(self, indices):
        """Met les prix de ces bâtiments en tête des prix à vérifier."""
        self.pending = list(indices) + [i for i in self.pending if i not in indices]
        for i in indices:
            self.fix_vars.pop(i, None)
        self.fix_built = None

    def undo(self):
        if not self.undo_stack:
            return
        self.data, self.pending = self.undo_stack.pop()
        self.fix_vars = {}
        self.fix_built = None
        self.save_refresh()

    def on_toggle_live(self):
        self.materialize_gold()
        self.data["live_gold"] = bool(self.live_var.get())
        self.save_refresh()

    def _commit_glob(self, key):
        v, ent = self.glob_vars[key]
        try:
            val = parse_amount(v.get())
        except ValueError:
            ent.config(bg="#ffc7ce")
            return
        ent.config(bg="#fff3c4")
        if abs(val - self._glob_get(key)) > 1e-9:
            self.begin_change()
            if key in FACTIONS:
                self.data["factions"][key] = val
            elif key.startswith("fishing:"):
                self.data["fishing_f"][key[8:]] = val
            else:
                self.data[key] = val
            self.save_refresh()

    def _glob_get(self, key):
        if key in FACTIONS:
            return self.data["factions"][key]
        if key.startswith("fishing:"):
            return self.data["fishing_f"][key[8:]]
        return self.data[key]

    def save_refresh(self):
        apply_globals(self.data)
        save_data(self.data)
        self.refresh()

    def apply_purchases(self, steps):
        """Applique une suite d'embauches (indice, prix) : or, employés, prix prévus, prix à vérifier."""
        self.begin_change()
        bought = []
        for step in steps:
            i, price = step[0], step[1]
            n = step[2] if len(step) > 2 else 10   # un « ×10 » achète moins de 10 employés si l'or manque
            b = self.data["buildings"][i]
            if price is None:   # achat hors plan (clic en trop) : prix courant prévu
                price = b["price"] * n / 10
            self.data["gold"] = max(0.0, self.data["gold"] - price)
            b["price"] = project_price(b, b["price"], b["employees"], b["employees"] + n, self.data["default_growth"])
            b["employees"] += n
            b["price_estimated"] = True
            if i not in bought:
                bought.append(i)
        self.recheck_prices(bought)
        self.save_refresh()
        ent = (self.fix_entries if self.front is self.root else self.mini_entries).get(self.pending[0]) if self.pending else None
        if ent:
            ent.focus_set()
            ent.icursor("end")

    def on_bought(self):
        if self.spend_var.get():
            steps, _ = spend_all(self.data, self.spend_budget or 0.0)
            if not steps:
                return
            dlg = BoughtDialog(self, steps)
            self.root.wait_window(dlg)
            if dlg.result is None:
                return
            added, gold_left = dlg.result   # employés réellement ajoutés par bâtiment
            done, left = [], dict(added)
            for i, price in steps:   # dans l'ordre prévu : achats complets, puis un dernier partiel
                n = min(10, left.get(i, 0))
                if n > 0:
                    done.append((i, price * n / 10, n))
                    left[i] -= n
            for i, rest in left.items():   # plus que prévu (clic en trop) : achats en plus au prix prévu
                while rest > 0:
                    n = min(10, rest)
                    done.append((i, None, n))
                    rest -= n
            fewer = {i: n for i, n in left.items() if n < 0}   # moins qu'avant l'achat : on recale juste les employés
            self.spend_var.set(False)
            self.spend_budget = None
            if done:
                self.apply_purchases(done)
            if fewer:
                if not done:
                    self.snapshot()
                for i, n in fewer.items():
                    b = self.data["buildings"][i]
                    e2 = max(0, b["employees"] + n)
                    if b["price"] > 0:
                        b["price"] = project_price(b, b["price"], b["employees"], e2, self.data["default_growth"])
                    b["employees"], b["price_estimated"] = e2, True
                    if i not in self.pending:
                        self.pending.append(i)
                self.fix_built = None
                self.save_refresh()
            if gold_left is not None:
                if not done and not fewer:
                    self.snapshot()
                self.data["gold"], self.data["gold_time"] = gold_left, time.time()
                self.save_refresh()
            return
        p = plan(self.data, 1)
        if p:
            self.apply_purchases([(p[0]["i"], p[0]["price"])])

    def on_contracts(self):
        """Contrats utilisés : employés ajoutés au hasard ; prix « Hire » recalculés puis à vérifier."""
        dlg = ContractsDialog(self)
        self.root.wait_window(dlg)
        if not dlg.result:
            return
        self.begin_change()
        changed = []
        for i, emp in dlg.result.items():
            b = self.data["buildings"][i]
            if b["price"] > 0:
                b["price"] = project_price(b, b["price"], b["employees"], emp, self.data["default_growth"])
                b["price_estimated"] = True
                changed.append(i)
            b["employees"] = emp
        self.recheck_prices(changed)
        self.save_refresh()

    def on_toggle_spend(self):
        self.spend_budget = self.gold_now() if self.spend_var.get() else None
        self.refresh()

    def on_item(self, key, seconds):
        if self.data[key] <= 0:
            messagebox.showinfo("Items", "You have no item of this type left (update the quantity at the top).", parent=self.front)
            return
        n = min(self.item_n[key], self.data[key])
        self.snapshot()
        self.data[key] -= n
        self.materialize_gold()
        self.data["gold"] += total_income(self.data) * seconds * n
        self.save_refresh()

    def on_fix_price(self, indices):
        """Valide le prix « Hire » affiché dans le jeu pour ces bâtiments (ajouté à l'historique)."""
        values, tols = {}, {}
        for i in indices:
            try:
                values[i] = parse_gold(self.fix_vars[i].get())
                tols[i] = typed_precision(self.fix_vars[i].get())
            except (ValueError, KeyError):
                self.color_price(i, "red")
                return
        for i, price in values.items():   # le prix monte à chaque embauche : un prix identique ou plus bas est suspect
            b = self.data["buildings"][i]
            prev = [p for e, p in b.get("history", []) if e < b["employees"]]
            if prev and price <= prev[-1] and not messagebox.askyesno(
                    "Price check", f"{b['name']}: {fmt_gold(price)} is not higher than the last confirmed price "
                                   f"({fmt_gold(prev[-1])}) at fewer employees.\n\nIs this really the new Hire price shown in game?", parent=self.front):
                return
        self.begin_change()
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        log = []
        for i, price in values.items():
            b = self.data["buildings"][i]
            hist = b.get("history", [])
            last = hist[-1] if hist else None
            # prix prévu compatible avec le prix affiché (arrondi) : il est plus précis, on le garde
            keep = b.get("price_estimated") and b["price"] > 0 and abs(b["price"] - price) <= tols[i] * 1.0001
            if b.get("price_estimated") and b["price"] > 0:
                model = _PRICE_MODEL[0] is not None
                log.append({
                    "date": now, "batiment": b["name"], "faction": b["faction"], "employes": b["employees"],
                    "prix_prevu": round(b["price"]), "prix_reel": round(price),
                    "ecart_pct": round((b["price"] / price - 1) * 100, 3),
                    "modele": "paliers" if model else "hausse_defaut",
                    "hausse_10_pct": round((growth(b, self.data["default_growth"])[0] - 1) * 100, 3),
                    "hausse_defaut_pct": None if model else self.data["default_growth"],
                    "dernier_releve": {"employes": last[0], "prix": round(last[1])} if last else None,
                    "achats_depuis_dernier_releve": round((b["employees"] - last[0]) / 10, 1) if last else None,
                    "groupe": len(values) > 1,
                    "prevu_garde": bool(keep),
                })
            if not keep:
                b["price"] = price
            b["price_estimated"] = False
            b.setdefault("history", []).append([b["employees"], price])   # l'historique garde le prix vu en jeu
            self.pending.remove(i)
            self.fix_vars.pop(i, None)
        log_validation(log)
        self.fix_built = None
        self.save_refresh()

    def on_upgraded(self):
        best = self.best_upgrade()
        if not best:
            return
        i, b = best
        if self.data["materials"] < b["upg_cost"]:
            return
        lvl, nxt, cost, emp, src = upgrade_prefill(self.data, b)
        dlg = UpgradeDialog(self, b, lvl, nxt, cost, emp, src)
        self.root.wait_window(dlg)
        if not dlg.result:
            return
        nxt, cost, emp = dlg.result
        self.begin_change()
        self.data["materials"] -= int(b["upg_cost"])
        self.data.setdefault("upg_log", []).append(dict(
            name=b["name"], level=lvl, next=nxt, old_cost=int(b["upg_cost"]), cost=cost,
            old_max_emp=int(b["max_emp"]), max_emp=emp))
        b["level"], b["next_level"], b["upg_cost"], b["max_emp"] = lvl, nxt, cost, emp
        self.save_refresh()

    def edit_building(self, i, message=None, snapshot=True):
        b = self.data["buildings"][i]
        dlg = EditDialog(self, b, f"Edit — {b['name']}", message)
        self.root.wait_window(dlg)
        if dlg.result:
            if snapshot:
                self.begin_change()
            old, new = b["name"], dlg.result["name"]
            if old != new:
                for h in self.data.get("heroes", []):
                    for k in ("building", "ability_target", "e1_target", "e2_target"):
                        if h.get(k) == old:
                            h[k] = new
            self.data["buildings"][i] = dlg.result
            self.save_refresh()

    def on_edit(self):
        i = self.selected(self.b_tree)
        if i is not None:
            self.edit_building(i)

    def on_add(self):
        nb = _b("New building", 1, 0, 3000, 0.0, 100, 200, 0, 0, 70, 0, 0, [])
        dlg = EditDialog(self, nb, "Add a building")
        self.root.wait_window(dlg)
        if dlg.result:
            self.begin_change()
            self.data["buildings"].append(dlg.result)
            self.save_refresh()

    def on_delete(self):
        i = self.selected(self.b_tree)
        name = self.delete_item("buildings", i) if i is not None else None
        if name:
            for h in self.data.get("heroes", []):
                if h.get("building") == name:
                    h["building"] = ""
            self.pending = []
            self.save_refresh()

    def best_upgrade(self):
        best = None
        for i, b in enumerate(self.data["buildings"]):
            gain = upgrade_gain(b)
            if gain <= 0 or b["upg_cost"] <= 0:
                continue
            per = gain / b["upg_cost"]
            if best is None or per > best[0]:
                best = (per, i, b)
        return (best[1], best[2]) if best else None

    # ---------- affichage
    def refresh(self):
        d = self.data
        for key, (v, ent) in self.top_vars.items():
            val = self.gold_now() if key == "gold" else d[key]
            v.set(gold_text(val) if key in ("gold", "spies", "fish_income") else fmt_num(val, 1).replace(".0", "") if key == "default_growth" else str(int(val)))
            ent.config(bg="#fff3c4")
        self.refresh_live()
        self.refresh_static()

    def tick(self):
        """Toutes les secondes : or estimé, conseil, mini-fenêtre ; liste des achats toutes les 10 s."""
        self._ticks = getattr(self, "_ticks", 0) + 1
        if self.data.get("live_gold", True):
            v, ent = self.top_vars["gold"]
            if self.root.focus_get() is not ent:
                v.set(gold_text(self.gold_now()))
            self.refresh_live(update_list=(self._ticks % 10 == 0))
        self.root.after(1000, self.tick)

    # ---------- mise à jour : vérifiée en arrière-plan au démarrage (Tkinter seulement dans le fil principal)
    def check_updates(self):
        self._update = []
        threading.Thread(target=lambda: self._update.append(latest_release()), daemon=True).start()
        self.root.after(500, self._poll_update, 40)

    def _poll_update(self, tries):
        if not self._update:
            if tries > 0:
                self.root.after(500, self._poll_update, tries - 1)
            return
        found = self._update[0]
        if not found:
            return
        tag, notes = found
        if len(notes) > 800:
            notes = notes[:800] + " …"
        if not messagebox.askyesno("Update available", f"Version {tag.lstrip('vV')} is available (you have {VERSION})."
                                   + (f"\n\n{notes}" if notes else "") + "\n\nUpdate now? Your data is kept.",
                                   parent=self.root):
            return
        try:
            self.materialize_gold()
            save_data(self.data)
            install_release(tag)
        except Exception as e:
            messagebox.showerror("Update", f"The update failed, nothing was changed.\n\n{e}", parent=self.root)
            return
        subprocess.Popen([sys.executable, str(PROGRAM_FILE)], cwd=str(PROGRAM_FILE.parent))
        self.root.destroy()

    def refresh_live(self, update_list=True):
        d = self.data
        gold_now = self.gold_now()
        tot = total_income(d)
        v_min, v_hour = tot * 60, tot * 3600
        self.item_n = {"items_hour": 1, "items_min": 1}   # nombre d'objets validés par un clic (celui conseillé)
        items_val = d["items_min"] * v_min + d["items_hour"] * v_hour
        self.top_info.config(text=f"Total income: {fmt_gold(tot)}/s   •   one 1 min item = {fmt_gold(v_min)}   •   "
                                  f"one 1 h item = {fmt_gold(v_hour)}   •   Gold + items: {fmt_gold(gold_now + items_val)}")

        # prochaine embauche
        p = plan(d, 40)
        if self.spend_var.get():
            self.b_recalc.pack(side="left", padx=10)
            steps, left = spend_all(d, self.spend_budget or 0.0)
            if not steps:
                self.g_title.config(text="Spend all: nothing affordable with this gold.", foreground="#b35c00")
                self.g_detail.config(text=f"Gold used: {fmt_gold(self.spend_budget or 0)}")
                self.b_bought.state(["disabled"])
            else:
                per = {}
                for i, price in steps:
                    n, c = per.get(i, (0, 0.0))
                    per[i] = (n + 1, c + price)
                total = sum(c for _, c in per.values())
                gain = sum(n * hire_gain(d["buildings"][i]) for i, (n, _) in per.items())
                lines = [f"   • {d['buildings'][i]['name']}: {n} purchase(s) = {n * 10} employees → stop at "
                         f"{d['buildings'][i]['employees'] + n * 10}  —  {fmt_gold(c)}" for i, (n, c) in per.items()]
                self.g_title.config(text=f"➜ Spend all: {len(steps)} purchases for {fmt_gold(total)}", foreground="#006100")
                self.g_detail.config(text="\n".join(lines) + f"\nGain: +{fmt_int(gain)}/s   •   Gold used: "
                                     f"{fmt_gold(self.spend_budget)}   •   Left: {fmt_gold(left)}")
                self.b_bought.state(["!disabled"])
            self.b_bought.config(text="✓ I bought everything")
        elif not p:
            self.b_recalc.pack_forget()
            self.b_bought.config(text="✓ I bought it (10 employees)")
            self.g_title.config(text="No hire possible.")
            self.g_detail.config(text="All buildings are maxed, or data is missing.")
            self.b_bought.state(["disabled"])
        else:
            self.b_recalc.pack_forget()
            self.b_bought.config(text="✓ I bought it (10 employees)")
            s = p[0]
            gold, price = gold_now, s["price"]
            detail = (f"Price: {fmt_gold(price)}   •   Gain: +{fmt_int(s['gain'])}/s   •   "
                      f"Paid back in {fmt_num(s['payback'])} days")
            if gold >= price:
                self.g_title.config(text=f"➜ Buy 10 employees at {s['name']}", foreground="#006100")
                detail += f"\nGold after purchase: {fmt_gold(gold - price)}"
                self.b_bought.state(["!disabled"])
            else:
                missing = price - gold
                wait = missing / tot if tot > 0 else math.inf
                n_min = math.ceil(missing / v_min) if v_min > 0 else 0
                if wait <= 15 * 60:
                    advice = f"wait about {fmt_duration(wait)}"
                elif d["items_min"] >= n_min and n_min <= 10:
                    advice = f"Use {n_min} × 1 min item"
                    self.item_n["items_min"] = n_min
                elif d["items_hour"] > 0:
                    # reste de 15 min ou moins : on attend plutôt que d'entamer un objet de plus
                    need = max(1, math.ceil(wait / 3600 - 0.25))
                    n = self.item_n["items_hour"] = min(need, d["items_hour"])
                    advice = f"Use {n} × 1 h item"
                    if n < need:
                        advice += f" ({need} needed)"
                    elif wait > n * 3600:
                        advice += f", then wait about {fmt_duration(wait - n * 3600)}"
                elif d["items_min"] > 0:
                    n = self.item_n["items_min"] = min(n_min, d["items_min"])
                    advice = f"Use {n} × 1 min item" + (f" ({n_min} needed)" if n < n_min else "")
                else:
                    advice = "No items left: wait"
                self.g_title.config(text=f"You need {fmt_gold(missing)} more for {s['name']} — {advice}", foreground="#b35c00")
                detail += f"\nOr wait about {fmt_duration(wait)} (normal income)."
                self.b_bought.state(["!disabled"])
            self.g_detail.config(text=detail)
        self.b_hour.config(text=f"✓ I used {self.item_n['items_hour']} × 1 h item")
        self.b_min.config(text=f"✓ I used {self.item_n['items_min']} × 1 min item")
        self.b_hour.state(["!disabled"] if d["items_hour"] > 0 else ["disabled"])
        self.b_min.state(["!disabled"] if d["items_min"] > 0 else ["disabled"])
        self.update_mini(gold_now)
        if not update_list:
            return
        self.plan_tree.delete(*self.plan_tree.get_children())
        for k, s in enumerate(p, 1):
            over = s["cum"] - gold_now
            if over <= 0:
                fin, tag = "With your gold", "gold"
            elif over <= items_val:
                n_h = math.ceil(over / v_hour) if v_hour else 0
                fin, tag = f"With your items (≈ {n_h} 1 h item(s) in total)", "items"
            else:
                fin, tag = f"Missing {fmt_gold(over - items_val)} (≈ {fmt_duration((over - items_val) / tot)} wait)", "wait"
            self.plan_tree.insert("", "end", values=(k, s["name"], fmt_gold(s["price"]), fmt_int(s["gain"]),
                                                     f"{fmt_num(s['payback'])} d", fmt_gold(s["cum"]), fin), tags=(tag,))

    def build_fix_rows(self):
        """Une ligne par bâtiment acheté : prix prévu pré-rempli, à valider ou corriger."""
        d = self.data
        for w in self.fix.winfo_children():
            w.destroy()
        self.fix_entries = {}
        self.fix_built = tuple(self.pending)
        for i in self.pending:
            if i not in self.fix_vars:
                self.fix_vars[i] = tk.StringVar(value=gold_text(d["buildings"][i]["price"]))
        self.build_mini_prices()
        if not self.pending:
            self.fix.pack_forget()
            return
        ttk.Label(self.fix, text="Check the new Hire prices in game (predicted below; correct if needed, "
                                 "then confirm) — optional, makes the price increase more accurate:",
                  foreground="#666").grid(row=0, column=0, columnspan=5, sticky="w", pady=(0, 4))
        for r, i in enumerate(self.pending, 1):
            ttk.Label(self.fix, text=f"{d['buildings'][i]['name']}:").grid(row=r, column=0, sticky="w")
            for col, steps in ((1, NUDGE_STEPS[::-1]), (3, NUDGE_STEPS)):   # -10 … -0.01 | prix | +0.01 … +10
                self.nudge_buttons(self.fix, i, [-s for s in steps] if col == 1 else steps).grid(row=r, column=col, sticky="w")
            ent = ttk.Entry(self.fix, textvariable=self.fix_vars[i], width=12)
            ent.grid(row=r, column=2, sticky="w", padx=6, pady=1)
            ent.bind("<Return>", lambda e, i=i: self.on_fix_price([i]))
            self.fix_entries[i] = ent
            ttk.Button(self.fix, text="Confirm", command=lambda i=i: self.on_fix_price([i])).grid(row=r, column=4, sticky="w", padx=(6, 0))
        if len(self.pending) > 1:
            ttk.Button(self.fix, text="✓ Confirm all", command=lambda: self.on_fix_price(list(self.pending))).grid(
                row=len(self.pending) + 1, column=2, columnspan=3, sticky="w", padx=6, pady=(4, 0))
        self.fix.pack(anchor="w", pady=(10, 0))

    def nudge_buttons(self, parent, i, steps):
        """Cadre de boutons -10 … +10 pour le prix à vérifier du bâtiment i."""
        box = ttk.Frame(parent)
        for s in steps:
            ttk.Button(box, text=f"{s:+.2f}" if abs(s) < 1 else f"{s:+g}", width=5,
                       command=lambda s=s: self.nudge_price(i, s)).pack(side="left")
        return box

    def color_price(self, i, color):
        for entries in (self.fix_entries, self.mini_entries):
            if i in entries:
                entries[i].configure(foreground=color)

    def nudge_price(self, i, step):
        """Corrige le prix à vérifier de step dans l'unité affichée (« 4.39T » + 0.01 -> « 4.40T »)."""
        v = self.fix_vars.get(i)
        if v is None:
            return
        t = v.get().strip().replace(" ", "").replace(",", ".")
        suf = t[-1].upper() if t and t[-1].upper() in SUFFIX else ""
        try:
            val = float(t[:-1] if suf else t) + step
        except ValueError:
            return
        v.set(f"{max(val, 0.01):.2f}{suf}")
        self.color_price(i, "")

    def refresh_static(self):
        d = self.data
        for key, (v, ent) in self.glob_vars.items():
            val = self._glob_get(key)
            v.set(fmt_num(val, 2).rstrip("0").rstrip("."))
            ent.config(bg="#fff3c4")
        tot = total_income(d)
        self.pending = [i for i in self.pending if i < len(d["buildings"])]
        if tuple(self.pending) != self.fix_built:
            self.build_fix_rows()

        # amélioration
        best = self.best_upgrade()
        if not best:
            self.u_text.config(text="No upgrade entered (Buildings tab: next level bonus + cost).")
            self.b_upg.state(["disabled"])
        else:
            i, b = best
            per = upgrade_gain(b) / b["upg_cost"]
            txt = (f"Best: {b['name']} ({fmt_num(b['level'], 0)} % → {fmt_num(b['next_level'], 0)} %) — "
                   f"+{fmt_int(upgrade_gain(b))}/s for {int(b['upg_cost'])} materials ({fmt_int(per)}/s per material)")
            if d["materials"] >= b["upg_cost"]:
                txt = "➜ " + txt + "\nYou have enough materials: upgrade it."
                self.b_upg.state(["!disabled"])
            else:
                txt += f"\nYou need {int(b['upg_cost'] - d['materials'])} more materials."
                self.b_upg.state(["disabled"])
            self.u_text.config(text=txt)

        # onglet bâtiments
        self.b_tree.delete(*self.b_tree.get_children())
        for i, b in enumerate(d["buildings"]):
            g, measured = growth(b, d["default_growth"])
            gtxt = f"{fmt_num((g - 1) * 100)} %" + ("" if measured else " (default)")
            ptxt = fmt_gold(b["price"]) + (" (est.)" if b.get("price_estimated") else "")
            gain = hire_gain(b) if can_hire(b) else 0
            upg = upgrade_gain(b) / b["upg_cost"] if b["upg_cost"] > 0 and upgrade_gain(b) > 0 else 0
            if locked(b):
                self.b_tree.insert("", "end", iid=str(i), tags=("locked",), values=(
                    "🔒 " + b["name"], b["faction"], f"{b['employees']}/{b['max_emp']}", ptxt, gtxt, "locked", "—", "—", "—"))
                continue
            self.b_tree.insert("", "end", iid=str(i), values=(
                b["name"], b["faction"], f"{b['employees']}/{b['max_emp']}", ptxt, gtxt, fmt_gold(income(b)),
                fmt_int(gain) if gain else "MAX", f"{fmt_num(payback_days(b))} d" if gain else "—",
                fmt_int(upg) if upg else "—"))
        self.apply_sort(self.b_tree)
        self.refresh_heroes()
        self.refresh_companions()
        self.b_total.config(text=f"Buildings: {fmt_gold(sum(income(b) for b in d['buildings']))}/s   •   "
                                 f"Total with Spies: {fmt_gold(tot)}/s")

    # ---------- mini-fenêtre
    MINI_PRICES = 3   # prix à vérifier affichés en même temps

    def mini_open(self):
        return self.mini is not None and self.mini.winfo_exists()

    def from_mini(self, action, *args):
        """Action lancée depuis la mini-fenêtre : curseur et messages restent là, la grande fenêtre ne passe pas devant."""
        self.front = self.mini
        try:
            action(*args)
        finally:
            self.front = self.root

    def build_mini_prices(self):
        """Prix à vérifier, sous les boutons de la mini-fenêtre (mêmes valeurs que dans la grande)."""
        self.mini_entries = {}
        if not self.mini_open():
            return
        for w in self.m_fix.winfo_children():
            w.destroy()
        if not self.pending:
            self.m_fix.pack_forget()   # un cadre vidé garderait sa hauteur
            return
        ttk.Label(self.m_fix, text="Check the new Hire price in game:", foreground="#666").pack(anchor="w")
        for i in self.pending[:self.MINI_PRICES]:
            confirm = lambda i=i: self.from_mini(self.on_fix_price, [i])
            line = ttk.Frame(self.m_fix)
            line.pack(anchor="w", fill="x", pady=(4, 0))
            ttk.Label(line, text=f"{self.data['buildings'][i]['name']}:").pack(side="left")
            ttk.Button(line, text="Confirm", command=confirm).pack(side="right")
            ent = ttk.Entry(line, textvariable=self.fix_vars[i], width=10)
            ent.pack(side="right", padx=6)
            ent.bind("<Return>", lambda e, confirm=confirm: confirm())
            self.mini_entries[i] = ent
            self.nudge_buttons(self.m_fix, i, [-s for s in NUDGE_STEPS[::-1]] + NUDGE_STEPS).pack(anchor="w")
        more = len(self.pending) - self.MINI_PRICES
        if more > 0:
            ttk.Label(self.m_fix, text=f"+ {more} more to check", foreground="#666").pack(anchor="w", pady=(4, 0))
        self.m_fix.pack(anchor="w", fill="x", pady=(8, 0))

    def open_mini(self):
        if self.mini_open():
            self.mini.lift()
            return
        m = tk.Toplevel(self.root)
        m.title("Laguna — mini")
        m.attributes("-topmost", True)
        m.attributes("-alpha", 0.92)
        m.resizable(False, False)
        frm = ttk.Frame(m, padding=8)
        frm.pack(fill="both", expand=True)
        self.m_gold = ttk.Label(frm, text="", font=("Segoe UI", 16, "bold"))
        self.m_gold.pack(anchor="w")
        self.m_next = ttk.Label(frm, text="", font=("Segoe UI", 10), wraplength=300, justify="left")
        self.m_next.pack(anchor="w", pady=(2, 6))
        row = ttk.Frame(frm)
        row.pack(anchor="w")
        ttk.Button(row, text="✓ Bought", command=lambda: self.from_mini(self.on_bought)).pack(side="left")
        self.m_hour = ttk.Button(row, command=lambda: self.from_mini(self.on_item, "items_hour", 3600))
        self.m_hour.pack(side="left", padx=4)
        self.m_min = ttk.Button(row, command=lambda: self.from_mini(self.on_item, "items_min", 60))
        self.m_min.pack(side="left")
        self.m_fix = ttk.Frame(frm)
        self.mini = m
        self.build_mini_prices()
        self.update_mini(self.gold_now())

    def update_mini(self, gold_now):
        if not self.mini_open():
            return
        self.m_gold.config(text=f"Gold: {fmt_gold(gold_now)}" + ("  (est.)" if self.data.get("live_gold", True) else ""))
        self.m_next.config(text=self.g_title.cget("text").replace("➜ ", "→ "))
        self.m_hour.config(text=f"✓ {self.item_n['items_hour']} × 1 h item")
        self.m_min.config(text=f"✓ {self.item_n['items_min']} × 1 min item")

def main():
    root = tk.Tk()
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    selftest, errors = "--selftest" in sys.argv, []
    if selftest:   # ouvre et ferme la fenêtre ; code de sortie 1 si une erreur est survenue
        root.report_callback_exception = lambda *exc: (errors.append(exc), traceback.print_exception(*exc))
    app = App(root)
    app.tick()
    if selftest:
        root.after(1500, root.destroy)
    else:
        app.check_updates()
    root.mainloop()
    if errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
