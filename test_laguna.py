"""Tests de Laguna Optimizer :  python test_laguna.py

Données d'exemple dans un dossier temporaire, aucun accès réseau : les vraies données ne sont jamais lues ni modifiées.
"""
import copy
import importlib.util
import itertools
import json
import math
import sys
import tempfile
import tkinter as tk
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
PROGRAM = Path(__file__).with_name("laguna_optimiseur.pyw")
_loader = SourceFileLoader("laguna", str(PROGRAM))
m = importlib.util.module_from_spec(importlib.util.spec_from_loader("laguna", _loader))
_loader.exec_module(m)

_tmp = tempfile.TemporaryDirectory()
unittest.addModuleCleanup(_tmp.cleanup)
m.DATA_FILE = Path(_tmp.name, "data.json")
m.LOG_FILE = Path(_tmp.name, "log.jsonl")
m._http_get = mock.Mock(side_effect=OSError("réseau interdit pendant les tests"))


def sample():
    """Données d'exemple prêtes à calculer (modèle de prix compris)."""
    d = copy.deepcopy(m.DEFAULT_DATA)
    m.merge_catalog(d)
    m.apply_globals(d)
    return d


def building(d, name):
    return next(b for b in d["buildings"] if b["name"] == name)


class Numbers(unittest.TestCase):
    def test_parse(self):
        for text, value in (("51.1B", 51.1e9), ("51,1 b", 51.1e9), ("202.85M", 202.85e6), ("10120", 10120), ("49,7%", 49.7)):
            self.assertAlmostEqual(m.parse_amount(text), value, places=3)
        self.assertEqual(m.parse_gold("34.5"), 34.5e9)   # sans lettre : unité par défaut
        self.assertRaises(ValueError, m.parse_amount, "")

    def test_format(self):
        self.assertEqual(m.fmt_gold(4.39e12), "4.39 T")
        self.assertEqual(m.gold_text(4.39e12), "4.39T")
        self.assertAlmostEqual(m.typed_precision("1.23T"), 0.005e12)


class Prices(unittest.TestCase):
    def setUp(self):
        self.d = sample()
        self.g = self.d["default_growth"]

    def test_cost_matches_the_definition(self):
        """Prix ×10 = somme de 10 prix unitaires : comparé au calcul direct, avec et sans relevés de prix."""
        for has_history in (True, False):
            if not has_history:
                for b in self.d["buildings"]:
                    b["history"] = []
                m.apply_globals(self.d)
            for name in ("Hotel", "Alchemy Lab"):
                b = building(self.d, name)
                with self.subTest(name, releves=has_history):
                    e0 = b["employees"]
                    price = lambda e: m.project_price(b, b["price"], e0, e, self.g)
                    unit = lambda e: price(e) / sum(m.project_price(b, 1.0, e, e + k, self.g) for k in range(10))
                    total, final = m.cost_to_reach(b, e0 + 137, self.g)
                    self.assertAlmostEqual(total / sum(unit(e) for e in range(e0, e0 + 137)), 1, places=9)
                    self.assertAlmostEqual(final / price(e0 + 137), 1, places=9)
                    steps = m.purchase_steps(b, e0 + 137, self.g)
                    self.assertEqual([n for _, n in steps], [10] * 13 + [7])
                    self.assertAlmostEqual(sum(c for c, _ in steps) / total, 1, places=9)

    def test_budget_is_the_inverse_of_cost(self):
        b = building(self.d, "Hotel")
        total, _ = m.cost_to_reach(b, b["employees"] + 50, self.g)
        self.assertEqual(m.reach_with_budget(b, total * 1.000001, self.g)[0], b["employees"] + 50)
        self.assertEqual(m.reach_with_budget(b, total * 0.999999, self.g)[0], b["employees"] + 49)
        self.assertEqual(m.reach_with_budget(b, 1e30, self.g)[0], b["max_emp"])

    def test_model_follows_new_prices(self):
        before = m._PRICE_MODEL[0]
        m.apply_globals(self.d)
        self.assertIs(m._PRICE_MODEL[0], before)   # rien de neuf : pas recalculé
        b = building(self.d, "Hotel")
        b["history"].append([1410, 60e9])
        m.apply_globals(self.d)
        self.assertIsNot(m._PRICE_MODEL[0], before)

    def test_best_hires(self):
        """Comparé à une recherche exhaustive à chaque étape."""
        for budget in (0, 5e10, 2e12):
            state = [[b["price"], b["employees"]] for b in self.d["buildings"]]
            left, expected = budget, []
            while True:
                options = [(m.payback_days(b, p), i) for i, (b, (p, e)) in enumerate(zip(self.d["buildings"], state))
                           if m.hire_gain(b) > 0 and 0 < p <= left and e + 10 <= b["max_emp"]]
                if not options:
                    break
                i = min(options)[1]
                p, e = state[i]
                expected.append((i, p))
                left -= p
                state[i] = [m.project_price(self.d["buildings"][i], p, e, e + 10, self.g), e + 10]
            with self.subTest(budget=budget):
                steps, rest = m.spend_all(self.d, budget)
                self.assertEqual([i for i, _ in steps], [i for i, _ in expected])
                self.assertAlmostEqual(rest, left, delta=1)
        self.assertEqual(len(m.plan(self.d, 25)), 25)


class Books(unittest.TestCase):
    def test_costs_seen_in_game(self):
        seen = {2: 2, 4: 3, 9: 5, 15: 8, 20: 9, 21: 10, 24: 11, 26: 11, 28: 12, 29: 12, 31: 13, 32: 14, 251: 102}
        self.assertEqual({lv: m.talent_cost(lv) for lv in seen}, seen)
        costs = [m.talent_cost(lv) for lv in range(m.TALENT_MAX)]
        self.assertEqual(costs, sorted(costs))

    def test_player_cost_wins(self):
        self.assertEqual(m.talent_cost(40, {"40": 99}), 99)
        d = sample()
        i = next(i for i, h in enumerate(d["heroes"]) if h["name"] == "Kalmi")
        d["book_costs"] = {"29": 20}
        add, spent, _ = m.talent_plan(d, 32, {i: 28})
        self.assertEqual((add, spent), ({i: 2}, 12 + 20))


class Heroes(unittest.TestCase):
    def test_assignment_is_optimal(self):
        cost = [[4, 1, 3, 9], [2, 0, 5, 8], [3, 2, 2, 7]]
        best = min(sum(cost[r][c] for r, c in enumerate(p)) for p in itertools.permutations(range(4), 3))
        self.assertEqual(sum(cost[r][c] for r, c in enumerate(m._hungarian(cost))), best)

    def test_slots(self):
        self.assertEqual([m.default_slots({"employees": e}) for e in (0, 49, 50, 200, 800, 4999, 5000)], [1, 1, 2, 3, 4, 4, 5])


class Data(unittest.TestCase):
    def test_fishing_migration(self):
        d = copy.deepcopy(m.DEFAULT_DATA)
        d["fishing_bonus"] = 50.0
        m.apply_globals(d)
        self.assertEqual(set(d["fishing_f"].values()), {50.0})
        self.assertNotIn("fishing_bonus", d)

    def test_catalog_is_added_once(self):
        d = sample()
        d["heroes"].pop()
        n = len(d["heroes"])
        m.merge_catalog(d)   # un héros supprimé à la main ne revient pas
        self.assertEqual(len(d["heroes"]), n)

    def test_save_and_load(self):
        d = sample()
        m.save_data(d)
        self.addCleanup(m.DATA_FILE.unlink)
        self.assertEqual(m.load_data(), json.loads(json.dumps(d)))


class Updates(unittest.TestCase):
    def release(self, tag, **more):
        with mock.patch.object(m, "_http_get", return_value=json.dumps(dict(tag_name=tag, body="notes", **more)).encode()):
            return m.latest_release()

    def test_only_newer_releases(self):
        self.assertEqual(self.release("v99.0"), ("v99.0", "notes"))
        self.assertIsNone(self.release("v" + m.VERSION))
        self.assertIsNone(self.release("v99.0", prerelease=True))
        self.assertIsNone(m.latest_release())   # hors ligne

    def test_install(self):
        target = Path(_tmp.name, "prog.pyw")
        target.write_bytes(b"ancien")
        good = PROGRAM.read_bytes()
        with mock.patch.object(m, "PROGRAM_FILE", target), mock.patch.object(m, "_http_get") as get:
            for bad in (good[:len(good) // 2], b"VERSION = '9'\n", b"def x(:\nmain()"):
                get.return_value = bad
                self.assertRaises((ValueError, SyntaxError), m.install_release, "v9")
                self.assertEqual(target.read_bytes(), b"ancien")
            get.return_value = good
            m.install_release("v9")
        self.assertEqual(target.read_bytes(), good)
        self.assertEqual(target.with_name("prog.pyw.bak").read_bytes(), b"ancien")


class Window(unittest.TestCase):
    """Vraie fenêtre, cachée, partagée par les tests ; toute erreur dans un bouton ou un champ fait échouer le test."""
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.withdraw()
        cls.addClassCleanup(cls.root.destroy)
        cls.app = m.App(cls.root)

    def setUp(self):
        self.errors = []
        self.root.report_callback_exception = lambda *exc: self.errors.append(exc[1])
        app = self.app
        app.data, app.pending, app.undo_stack, app.fix_vars, app.fix_built = sample(), [], [], {}, None
        app.data.update(live_gold=False, gold=0.0)
        app.spend_var.set(False)
        app.refresh()
        for name, answer in (("askyesno", True), ("askyesnocancel", True), ("showerror", None), ("showinfo", None)):
            patch = mock.patch.object(m.messagebox, name, return_value=answer)
            setattr(self, name, patch.start())
            self.addCleanup(patch.stop)

    def tearDown(self):
        self.root.update_idletasks()
        self.assertEqual(self.errors, [])

    def dialog(self, opener, act):
        """Lance opener et exécute act(fenêtre) à la place du joueur."""
        def play(win):
            act(win)
            if win.winfo_exists():
                win.destroy()
        with mock.patch.object(self.root, "wait_window", play):
            opener()

    def test_every_dialog_saves(self):
        app = self.app
        app.data["materials"] = 10 ** 6
        for opener in (app.on_edit, app.on_add, app.on_edit_hero, app.on_add_hero, app.on_edit_companion,
                       app.on_add_companion, app.on_upgraded):
            with self.subTest(opener.__name__):
                for tree in (app.b_tree, app.h_tree, app.c_tree):   # la sélection se perd à chaque enregistrement
                    tree.selection_set("0")
                n = len(app.undo_stack)
                self.dialog(opener, lambda w: w._ok())
                self.assertEqual(len(app.undo_stack), n + 1)
        self.showerror.assert_not_called()

    def test_forgotten_lock(self):
        """Fiche verrouillée remplie : proposer de la débloquer, mais seulement si une valeur a changé."""
        app = self.app
        cases = (("companions", m.CompanionDialog, "Keepers"), ("heroes", m.HeroDialog, "ability"), ("buildings", m.EditDialog, "employees"))
        for key, dialog, field in cases:
            item = next(x for x in app.data[key] if m.locked(x))
            for value, answer, asked, still_locked in ((None, True, 0, True), ("179", False, 1, True), ("179", True, 1, False)):
                with self.subTest(key, value=value, answer=answer):
                    self.askyesno.reset_mock()
                    self.askyesno.return_value = answer
                    w = dialog(app, item, "test")
                    if value:
                        w.vars[field].set(value)
                    w._ok()
                    self.assertEqual((self.askyesno.call_count, w.result["locked"]), (asked, still_locked))

    def test_buy_confirm_and_undo(self):
        app = self.app
        app.data["gold"] = 1e13
        i = m.plan(app.data, 1)[0]["i"]
        b, before = app.data["buildings"][i], copy.deepcopy(app.data)
        app.on_bought()
        self.assertEqual((b["employees"], app.pending), (before["buildings"][i]["employees"] + 10, [i]))
        predicted = b["price"]
        app.on_fix_price([i])   # prix affiché = prix prévu arrondi : la prévision, plus précise, est gardée
        self.assertEqual((b["price"], app.pending), (predicted, []))
        app.undo()
        app.undo()
        self.assertEqual(app.data["buildings"], before["buildings"])
        self.assertAlmostEqual(app.data["gold"], before["gold"])

    def test_price_buttons(self):
        app = self.app
        app.data["gold"] = 1e13
        app.on_bought()
        labels = [w.cget("text") for box in app.fix.winfo_children() for w in box.winfo_children()]
        self.assertEqual(labels, ["-10", "-1", "-0.10", "-0.01", "+0.01", "+0.10", "+1", "+10"])
        i = app.pending[0]
        app.fix_vars[i].set("4.39T")
        app.nudge_price(i, 0.01)
        self.assertEqual(app.fix_vars[i].get(), "4.40T")

    def test_items(self):
        app = self.app
        hour = m.total_income(app.data) * 3600
        price = m.plan(app.data, 1)[0]["price"]
        for missing, stock, used, text in ((5.6, 9, 6, "Use 6 × 1 h item"), (2.1, 9, 2, "then wait about 6 min"), (5.6, 3, 3, "(6 needed)")):
            with self.subTest(missing=missing, stock=stock):
                gold = price - missing * hour
                app.data.update(gold=gold, items_hour=stock, items_min=0)
                app.refresh()
                self.assertIn(text, app.g_title["text"])
                app.on_item("items_hour", 3600)
                self.assertEqual(app.data["items_hour"], stock - used)
                self.assertAlmostEqual((app.data["gold"] - gold) / hour, used, places=6)

    def test_spend_all(self):
        app = self.app
        app.data["gold"] = 1e12
        app.spend_var.set(True)
        app.on_toggle_spend()
        steps, _ = m.spend_all(app.data, 1e12)
        i = steps[0][0]
        stop = app.data["buildings"][i]["employees"] + 10 * sum(j == i for j, _ in steps)
        self.assertIn(f"stop at {stop}", app.g_detail["text"])
        self.dialog(app.on_bought, lambda w: w._ok())
        self.assertEqual(app.data["buildings"][i]["employees"], stop)

    def test_contracts(self):
        app = self.app
        before = app.data["buildings"][0]["employees"]
        def fill(w):
            for (v, _), n in zip(w.counts, ("2", "1", "1")):
                v.set(n)
            self.assertEqual(w.expected["text"], "Total: 10 employees")
            w.vars[0][0].set(str(before + 10))
            w._ok()
        self.dialog(app.on_contracts, fill)
        self.assertEqual(app.data["buildings"][0]["employees"], before + 10)
        self.askyesno.assert_not_called()

    def test_cost_to_reach(self):
        app = self.app
        app.data["gold"] = 1e15
        w = m.TargetDialog(app)
        self.addCleanup(w.destroy)
        w._select(building(app.data, "Hotel"), "max")
        w._update()
        self.assertIn("1400 → 5000 employees", w.out["text"])
        w.target.set("1433")
        w._update()
        w._bought()
        self.assertEqual(building(app.data, "Hotel")["employees"], 1433)

    def test_book_costs(self):
        app = self.app
        i = next(i for i, h in enumerate(app.data["heroes"]) if h["name"] == "Kalmi")
        ability = app.data["heroes"][i]["ability"]
        w = m.TalentDialog(app)
        self.addCleanup(lambda: w.winfo_exists() and w.destroy())
        w.rows[i][0].set("29")
        with mock.patch.object(m.simpledialog, "askstring", return_value="17"):
            w._force_cost(i)
        self.assertEqual((app.data["book_costs"], w.rows[i][1]["text"]), ({"29": 17}, "17"))
        def fill(table):
            table.cells[29][0].set("")      # retour au calcul
            table.cells[40][0].set("18")
            table._save()
        with mock.patch.object(w, "wait_window", fill):
            w._all_costs()
        self.assertEqual(app.data["book_costs"], {"40": 18})
        def spend(_):
            w.points.set("12")
            w._apply()
        with mock.patch.object(m, "TalentDialog", return_value=w):
            self.dialog(app.on_talents, spend)
        hero = app.data["heroes"][i]
        self.assertEqual((hero["ability_lvl"], hero["ability"], app.data["talent_points"]), (30, ability + 5, 0))

    def test_delete_counts_gold_at_the_old_income(self):
        app = self.app
        app.data.update(live_gold=True, gold_time=m.time.time() - 1000)
        expected = 1000 * m.total_income(app.data)
        app.b_tree.selection_set("0")
        app.on_delete()
        self.assertAlmostEqual(app.data["gold"] / expected, 1, places=2)

    def test_mini_window(self):
        """Achat et prix vérifié sans quitter la mini-fenêtre."""
        app = self.app
        app.open_mini()
        self.addCleanup(app.mini.destroy)
        app.data["gold"] = 1e13
        app.refresh()
        button = lambda box, text: next(w for w in box.winfo_children() if w.winfo_class() == "TButton" and w["text"] == text)
        with mock.patch.object(tk.Misc, "focus_set", autospec=True) as focus:
            button(app.m_hour.master, "✓ Bought").invoke()
        i = app.pending[0]
        ent = app.mini_entries[i]
        self.assertEqual([c.args[0] for c in focus.call_args_list], [ent])   # curseur dans la mini, pas dans la grande
        self.assertEqual(ent.get(), app.fix_entries[i].get())
        ent.delete(0, "end")
        ent.insert(0, "4.39T")
        button(app.m_fix.winfo_children()[2], "+0.01").invoke()
        self.assertEqual(app.fix_entries[i].get(), "4.40T")
        button(ent.master, "Confirm").invoke()
        self.assertEqual((app.data["buildings"][i]["price"], app.pending, app.mini_entries), (4.40e12, [], {}))
        self.assertFalse(app.m_fix.winfo_manager())
        self.assertIs(app.front, self.root)

    def test_mini_window_spend_all(self):
        app = self.app
        app.open_mini()
        self.addCleanup(app.mini.destroy)
        app.data["gold"] = 1e12
        app.spend_var.set(True)
        app.on_toggle_spend()
        def accept(w):
            self.assertIs(w.master, app.mini)
            w._ok()
        self.dialog(lambda: app.from_mini(app.on_bought), accept)
        self.assertGreater(len(app.pending), app.MINI_PRICES)
        self.assertEqual(list(app.mini_entries), app.pending[:app.MINI_PRICES])


if __name__ == "__main__":
    unittest.main()
