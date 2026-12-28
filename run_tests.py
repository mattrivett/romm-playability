#!/usr/bin/env python3
"""Offline regression tests for the matcher — stdlib only, no network.

Run:  python3 run_tests.py
"""
import unittest
import match3 as M


class Norm(unittest.TestCase):
    def test_trademark_letters_never_survive(self):
        # NFKD turns TM into letters; the strip must happen first
        self.assertEqual(M.norm_title("High Velocity Bowling\u2122"),
                         "high velocity bowling")

    def test_accents_fold(self):
        self.assertEqual(M.norm_title("\u014ckami"), "okami")

    def test_known_region_and_brackets_dropped(self):
        # from_file mode strips known region/rev parentheticals + brackets;
        # NOTE: unknown parentheticals like (En,Fr) partially survive — tuned corpus
        self.assertEqual(M.norm_title("Rugby (USA) [rev 1]", from_file=True), "rugby")

    def test_two_digit_years_expand(self):
        self.assertEqual(M.norm_title("MLB 06"), "mlb 2006")

    def test_roman_numerals_fold(self):
        self.assertEqual(M.norm_title("Dynasty Warriors III"), "dynasty warriors 3")


class Guards(unittest.TestCase):
    def test_year_conflict_blocks(self):
        self.assertTrue(M.conflict_years("backyard baseball 2010", "backyard baseball 2009"))
        self.assertFalse(M.conflict_years("madden 2008", "madden nfl 08"))

    def test_sport_code_conflict(self):
        self.assertTrue(M.sport_conflict("nhl 2k3", "nba 2k3"))
        self.assertFalse(M.sport_conflict("nhl 06", "nhl 2006"))

    def test_subset_direction(self):
        ok, d = M.subset_direction("batman origins", "batman arkham origins")
        self.assertTrue(ok)
        ok, d = M.subset_direction("backyard baseball", "backyard baseball 2009")
        self.assertEqual((ok, d), (True, "suffix-pad"))  # must stay review-band


class SequelNumbers(unittest.TestCase):
    def conflict(self, a, b, **k):
        return M.number_conflict(M.title_numbers(a), M.title_numbers(b), **k)

    def test_different_sequels_conflict(self):
        for a, b in (("Dynasty Warriors 3: Xtreme Legends", "Dynasty Warriors 5 Xtreme Legends"),
                     ("Tales of Destiny 2", "Tales of Destiny"), ("Final Fantasy XI", "Final Fantasy XIII"),
                     ("Xenoblade Chronicles X: Definitive Edition", "Xenoblade Chronicles Definitive Edition"),
                     ("Major League Baseball 2K7", "Major League Baseball 2K9"),
                     ("Neptunia Re;birth 2", "Neptunia Re;Birth 1"), ("SoulCalibur V", "SoulCalibur IV")):
            self.assertTrue(self.conflict(a, b), (a, b))

    def test_same_game_written_differently(self):
        for a, b in (("Madden NFL 08", "Madden NFL 2008"), ("NFL Blitz 2002", "NFL Blitz 20-02"),
                     ("AKB1149", "AKB1/149"), ("Ys_VIII_-_Lacrimosa", "Ys VIII: Lacrimosa"),
                     ("Puzzle Fighter II X", "Puzzle Fighter IIX"), ("Happy Feet Two", "Happy Feet 2"),
                     ("Crazy Taxi v1.004 (1999)(Sega)", "Crazy Taxi"), ("Tetris 1", "Tetris"),
                     ("World Series of Poker 2008 - Bracelets", "World Series of Poker - Bracelets")):
            self.assertFalse(self.conflict(a, b), (a, b))

    def test_extra_words_with_numbers_need_both_sides(self):
        self.assertFalse(self.conflict("Help Wanted", "Help Wanted: 50 Wacky Jobs", both=True))
        self.assertTrue(self.conflict("Final Fantasy XI", "Final Fantasy XIII", both=True))

    def test_placeholder_xbox_ids(self):
        for i in ("FFED2000", "00000000", "DEADBEEF"): self.assertFalse(M.usable_id(i), i)
        for i in ("425307E3", "545407E6", "SLUS20547", "01009B500007C000"): self.assertTrue(M.usable_id(i), i)

    def test_matcher_uses_file_name_and_numbers(self):
        import contextlib, io, json, os, sys, tempfile, plat_config
        d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, "cache"))
        def save(name, obj):
            with open(os.path.join(d, "cache", name), "w") as f: json.dump(obj, f)
        save("source_fake.json", {"schema": 1, "source": "fake", "skipped": None, "entries": [
            {"titles": [t], "ids": [], "status": "", "tier": "playable"} for t in
            ("Final Fantasy XIII", "Tales of Destiny", "Rock Band 2", "Rock Band: Country Track Pack")]})
        save("roms_fake.json", [{"id": n, "name": a, "fs_name_no_ext": b} for n, (a, b) in enumerate((
            ("Final Fantasy XIII", "Final Fantasy XI (USA)"), ("Tales of Destiny 2", "Tales of Destiny 2 (Japan)"),
            ("Rock Band 2", "Rock Band - Country Track Pack (USA)"), ("Final Fantasy XIII", "Final Fantasy XIII (USA)")))])
        old = M.ROOT, plat_config.source, sys.argv
        try:
            M.ROOT, plat_config.source, sys.argv = d, lambda p: "fake", ["match3.py", "fake"]
            with contextlib.redirect_stdout(io.StringIO()): M.main()
        finally:
            M.ROOT, plat_config.source, sys.argv = old
        with open(os.path.join(d, "reports", "fake_dryrun_v3.json")) as f: rep = json.load(f)
        self.assertEqual({x["rom_id"]: x["src_title"] for x in rep["results"]},
                         {2: "Rock Band: Country Track Pack", 3: "Final Fantasy XIII"})
        self.assertEqual([x["rom_id"] for x in rep["review_full"]], [0])


class NameAudit(unittest.TestCase):
    def levels(self, **platforms):
        import audit_names
        lists = {p: [{"id": n, "name": name, "fs_name": f + ".iso", "fs_name_no_ext": f, "alt_names": list(alt)}
                     for n, (f, name, *alt) in enumerate(files)] for p, files in platforms.items()}
        return {r["fs_name"][:-4]: level for level, _, _, r in audit_names.audit(lists)}

    def test_wrong_titles(self):
        self.assertEqual(self.levels(
            wii=[("Mario Kart Wii (USA)", "Mario Kart: Double Dash!!"), ("Rock Band 2 (USA)", "Rock Band 2"),
                 ("Rock Band - Country Track Pack (USA)", "Rock Band 2")],
            ngc=[("Mario Kart - Double Dash!! (USA)", "Mario Kart: Double Dash!!")],
            xbox360=[("Final Fantasy XI (USA)", "Final Fantasy XIII"), ("Fighting Force 2", "fforce2\\fighting force 2")]),
            {"Mario Kart Wii (USA)": "wrong", "Rock Band - Country Track Pack (USA)": "wrong",
             "Final Fantasy XI (USA)": "wrong", "Fighting Force 2": "wrong"})

    def test_other_levels(self):
        self.assertEqual(self.levels(ps3=[
            ("Thor - God of Thunder (USA)", "Thor: Dieu du Tonnerre"),
            ("Tetris (USA)", "\u30c6\u30c8\u30ea\u30b9"), ("\u30c6\u30c8 (Japan)", "Tetoris"),
            ("Battle Rage - Mech Conflict (USA)", "Battle Rage"),
            ("Seek and Destroy (USA)", "Shin Combat Choro Q"),
            ("Official Xbox Magazine Game Disc 14 (USA)", "Official Xbox Magazine Game Disc 54"),
            ("DiRT 3 (USA)", "Dirt 3"), ("DiRT (USA)", "Dirt 3"), ("Dead Island (USA)", "Dead Island"), ("Dead Island - Game of the Year Edition (USA)", "Dead Island"),
            ("Lost Golem, The (Japan) [T-En by X]", "Golem no Maigo")]),
            {"DiRT (USA)": "wrong", "Thor - God of Thunder (USA)": "language", "Tetris (USA)": "language", "Battle Rage - Mech Conflict (USA)": "vague",
             "Seek and Destroy (USA)": "check", "Official Xbox Magazine Game Disc 14 (USA)": "demo",
             "Dead Island - Game of the Year Edition (USA)": "minor", "Lost Golem, The (Japan) [T-En by X]": "minor"})

    def test_fitting_titles_are_not_listed(self):
        self.assertEqual(self.levels(ps2=[
            ("Sims 2, The - Pets (USA)", "The Sims 2: Pets"), ("Disney-Pixar Cars (USA)", "Cars"),
            ("Resident Evil Zero (USA)", "Resident Evil 0"), ("Fit in Six (USA)", "Fit in Six: Six Ways to Get in Shape"),
            ("Donkey Kong - Barrel Blast (USA)", "Donkey Kong Jet Race", "Donkey Kong Barrel Blast"),
            ("Crazy Taxi v1.004 (1999)(Sega)(US)", "Crazy Taxi"), ("Galleon (USA) (Proto)", "~Prototype~ Galleon"),
            ("KnightTyme128.tap", "Knight Tyme"), ("RunningManThe(Unique).tzx", "The Running Man")]), {})

    def test_display_title(self):
        import audit_names
        self.assertEqual(audit_names.display_title("Sims 2, The - Pets (USA) (En,Fr)"), "The Sims 2: Pets")
        self.assertEqual(audit_names.display_title("DiRT (USA)"), "DiRT")


class FixNames(unittest.TestCase):
    ROM = {"id": 7, "fs_name": "Final Fantasy XI (USA).iso", "name": "Final Fantasy XIII", "ss_id": 1}

    def test_plan(self):
        import fix_names as F
        odd = "What? (USA).iso"
        live = {7: self.ROM, 8: {"id": 8, "fs_name": odd, "name": "x"}, 9: {"id": 9, "fs_name": "b.iso", "name": "B"}}
        lists = {"p": [{"id": 7, "fs_name": self.ROM["fs_name"]}, {"id": 8, "fs_name": odd}, {"id": 9, "fs_name": "a.iso"}]}
        want = {("p", self.ROM["fs_name"]): "Final Fantasy XI", ("p", odd): "What?", ("p", "a.iso"): "A", ("p", "gone.iso"): "G"}
        todo, problems = F.plan(want, lists, live.get)
        self.assertEqual([(r["id"], t) for _, r, t in todo], [(7, "Final Fantasy XI")])
        self.assertEqual([fs for _, fs, _ in problems], [odd, "a.iso", "gone.iso"])
        self.assertEqual(F.plan({("p", self.ROM["fs_name"]): "Final Fantasy XIII"}, lists, live.get), ([], []))

    def test_write_sends_only_the_title_and_checks(self):
        import fix_names as F, os, tempfile
        sent, old = [], F.LOG
        def romm(renames):
            def call(method, path, form=None):
                if method == "PUT": sent.append((path, form)); return None
                return dict(self.ROM, name="Final Fantasy XI", **({"fs_name": "other.iso"} if renames else {}))
            return call
        try:
            F.LOG = os.path.join(tempfile.mkdtemp(), "log")
            F.write("p", self.ROM, "Final Fantasy XI", romm(False))
            self.assertEqual(sent, [("/api/roms/7", {"name": "Final Fantasy XI"})])
            self.assertRaises(SystemExit, F.write, "p", self.ROM, "Final Fantasy XI", romm(True))
        finally: F.LOG = old

    def test_ledger_last_line_wins(self):
        import fix_names as F, os, tempfile
        path = os.path.join(tempfile.mkdtemp(), "t.tsv")
        with open(path, "w") as f: f.write(F.HEADER + "\n# note\nwii\ta.rvz\tOld\t\nwii\ta.rvz\tNew\n")
        self.assertEqual(F.read_ledger(path), {("wii", "a.rvz"): "New"})


class FindMatches(unittest.TestCase):
    @staticmethod
    def rom(i, fs, slug=None, cover="c.png", **ids):
        return {"id": i, "fs_name": fs, "fs_name_no_ext": fs, "name": fs, "slug": slug, "path_cover_small": cover, "url_cover": "", **ids}

    def test_find(self):
        import find_matches as F
        dd = dict(igdb_id=1, hasheous_id=2, ra_id=3, ss_id=4)
        roms = [self.rom(1, "Mario Kart Wii (USA)", "mario-kart-double-dash", **dd, sgdb_id=9),
                self.rom(2, "Mario Kart - Double Dash!! (USA)", "mario-kart-double-dash", **dd, sgdb_id=8),
                self.rom(3, "Rock Band (USA)", None, igdb_id=5), self.rom(4, "Rock Band (Europe)", "rock-band", igdb_id=5),
                self.rom(5, "Rock Band - Metal Track Pack (USA)", None, igdb_id=5),
                self.rom(6, "Stuntman (USA)", None, igdb_id=6), self.rom(7, "Stuntman - Ignition (USA)", None, igdb_id=6),
                self.rom(8, "Muppets - Party Cruise (USA)", "jim-hensons-muppets-party-cruise", igdb_id=7),
                self.rom(9, "Jim Henson's Muppets Party Cruise (USA)", "jim-hensons-muppets-party-cruise", igdb_id=7),
                self.rom(10, "Tetris (USA)", cover=""), self.rom(11, "Pong (USA)")]
        roms[10]["url_cover"] = "https://retroachievements.org" + F.PLACEHOLDER
        got = {r["id"]: (p, c) for r, p, _, c in F.find(roms)}
        self.assertEqual(got, {1: ("wrong-match", ["igdb_id", "hasheous_id", "ra_id", "ss_id"]), 5: ("wrong-match", ["igdb_id"]),
                               6: ("shared-match", []), 7: ("shared-match", []), 10: ("no-cover", []), 11: ("no-cover", [])})

    def test_pick_needs_the_same_title_and_hides_screenscraper_links(self):
        import find_matches as F
        hits = [{"name": "Mario Kart Wii Black", "ss_id": 1}, {"name": "Mario Kart Wii", "launchbox_id": 169, "launchbox_url_cover": "lb"},
                {"name": "Mario Kart Wii", "ss_id": 8694, "ss_url_cover": "https://x?devpassword=y"}]
        self.assertEqual(F.pick("Mario Kart Wii", hits), {"name": "Mario Kart Wii", "ss_id": 8694, "launchbox_id": 169,
                                                          "covers": {"LaunchBox": "lb", "ScreenScraper": ""}})
        r = self.rom(1, "a", ss_id=5, sgdb_id=6, launchbox_id=None)
        got = F.row("p", r, "wrong-match", "b", ["igdb_id", "sgdb_id"], {"name": "a", "ss_id": 7, "sgdb_id": 6})
        self.assertEqual([got[k] for k in ("ss_id", "launchbox_id", "sgdb_id", "clear_ids")], [7, "", "keep", "igdb_id"])
        us = F.pick("Pong", [{"name": "Pong", "ss_id": 1, "ss_url_cover": "https://x?devpassword=y&media=box-2D%28us%29"}])
        self.assertEqual((us["region"], us["covers"]), ("us", {"ScreenScraper": ""}))
        self.assertIsNone(F.pick("Final Fantasy V", [{"name": "Final Fantasy 15", "ss_id": 2}]))
        self.assertEqual(F.pick("Final Fantasy VI", [{"name": "Final Fantasy 6", "ss_id": 3}])["ss_id"], 3)


class SearchTerms(unittest.TestCase):
    def test_parts_are_tried_and_silence_is_reported(self):
        import find_matches as F
        r = {"id": 1, "fs_name": "Ratchet & Clank - Size Matters (USA).iso", "fs_name_no_ext": "Ratchet & Clank - Size Matters (USA)", "name": "x"}
        self.assertEqual(F.terms(r)[:3], ["Ratchet & Clank: Size Matters", "Size Matters", "Ratchet & Clank"])
        hit = {"name": "Ratchet & Clank: Size Matters", "ss_id": 22186}
        call = lambda m, p, params: [hit] if params["search_term"] == "Size Matters" else []
        self.assertEqual(F.search(r, call), ({"name": hit["name"], "ss_id": 22186}, True))
        self.assertEqual(F.search(r, lambda m, p, params: []), (None, False))

    def test_brands_and_discs(self):
        import find_matches as F
        rom = lambda t: {"id": 1, "fs_name": t + ".iso", "fs_name_no_ext": t, "name": t}
        self.assertEqual(F.terms(rom("DreamWorks Shrek the Third (USA)"))[:2], ["DreamWorks Shrek the Third", "Shrek the Third"])
        self.assertEqual(F.terms(rom("Disney's Tarzan - Untamed (USA)"))[1], "Tarzan: Untamed")
        self.assertEqual(F.terms(rom("Walt Disney Pictures Bolt (USA)"))[0], "Bolt")
        self.assertEqual(F.title(rom("Disney Infinity (USA)")), "Disney Infinity")
        for t in ("Official Xbox Magazine Game Disc 54e (USA)", "Xbox Demo Disk Version 1.4 (USA) (EB)", "Experience Disc Version 1.5V3, The (USA)"):
            self.assertTrue(F.is_disc(rom(t)), t)
        for t in ("Demolition Racer (USA)", "Halo 2 (USA) (Demo)"):
            self.assertFalse(F.is_disc(rom(t)), t)


class FixMatches(unittest.TestCase):
    ROW = dict(approve="yes", platform="wii", file="A (USA).rvz", clear_ids="igdb_id hasheous_id", ss_id="7", launchbox_id="keep",
               sgdb_id="", cover_link="http://c", igdb_id="1", rom_id="5")
    LIVE = dict(id=5, fs_name="A (USA).rvz", name="A", platform_id=3, igdb_id=1, hasheous_id=2, ss_id=None, launchbox_id=4,
                sgdb_id=9, ra_id=6, path_cover_small="c.png", url_cover="x")

    def test_changes_and_plan(self):
        import fix_matches as X
        form = {"igdb_id": "", "hasheous_id": "", "ss_id": "7"}
        self.assertEqual(X.changes(self.ROW, self.LIVE), form)
        done = {**self.LIVE, "igdb_id": None, "hasheous_id": None, "ss_id": 7}
        self.assertEqual(X.plan([self.ROW], lambda i: done), ([], []))
        self.assertEqual(X.changes(self.ROW, {**done, "path_cover_small": ""}), {"url_cover": "http://c"})
        keeps = {**self.ROW, "ss_id": "keep"}         # nothing new to fetch, so a cover from the wrong match would stay
        igdb = {**self.LIVE, "url_cover": "https://images.igdb.com/x.jpg"}
        self.assertEqual(X.changes(keeps, igdb), {"igdb_id": "", "hasheous_id": "", "url_cover": "http://c"})
        self.assertNotIn("url_cover", X.changes(keeps, {**igdb, "url_cover": "https://media.retroachievements.org/x.png"}))
        for other in ({"fs_name": "B.rvz"}, {"igdb_id": 8}):
            todo, problems = X.plan([self.ROW], lambda i: {**self.LIVE, **other})
            self.assertEqual((len(todo), len(problems)), (0, 1))

    def test_write_backs_up_and_stops_on_surprises(self):
        import fix_matches as X, tempfile, os
        with tempfile.TemporaryDirectory() as d:
            old, X.BACKUPS, X.LOG = (X.BACKUPS, X.LOG), d + "/b", d + "/log"
            try:
                form, sent = X.changes(self.ROW, self.LIVE), []
                good = {**self.LIVE, "igdb_id": None, "hasheous_id": None, "ss_id": 7, "ss_metadata": {"a": 1}}
                def call(result):
                    def f(method, path, form=None):
                        if method == "PUT": sent.append(form); self.assertTrue(os.listdir(X.BACKUPS))
                        else: return result
                    return f
                X.write(self.ROW, self.LIVE, form, call(good))
                self.assertEqual(sent, [{"name": "A", **form}])
                for wrong in ({"name": "B"}, {"ra_id": None}, {"ss_metadata": {}}, {"path_cover_small": ""}, {"hasheous_id": 2}):
                    with self.assertRaises(SystemExit): X.write(self.ROW, self.LIVE, form, call({**good, **wrong}))
            finally: X.BACKUPS, X.LOG = old

    def test_approvals_survive_a_new_list_only_when_unchanged(self):
        import find_matches as F, csv, tempfile, os
        row = {k: "1" for k in F.FIELDS}
        path = os.path.join(tempfile.mkdtemp(), "l.csv")
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, F.FIELDS); w.writeheader(); w.writerow({**row, "approve": "yes"})
        same, moved = {**row, "approve": ""}, {**row, "approve": "", "ss_id": 2}
        F.keep_approvals([same], path); F.keep_approvals([moved], path)
        self.assertEqual((same["approve"], moved["approve"]), ("yes", ""))


class Accessory(unittest.TestCase):
    def test_cheat_discs_excluded(self):
        for name in ("Action Replay Max Pad", "GameShark v4", "Code Breaker 2"):
            self.assertTrue(M.ACCESSORY_RE.search(name), name)


class Join(unittest.TestCase):
    def test_serial_extractable_from_filename(self):
        import re
        m = re.search(r"\b([A-Z]{4}[-]?\d{5})\b", "SLUS-20547 (USA)".upper())
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1).replace("-", ""), "SLUS20547")


class ApplyGuards(unittest.TestCase):
    def test_shrink_guard(self):
        import apply as A
        self.assertTrue(A.shrink_violation(100, 10))      # fetch collapse -> abort
        self.assertFalse(A.shrink_violation(100, 90))     # normal churn
        self.assertFalse(A.shrink_violation(5, 0))        # tiny tier: not enforced
        self.assertFalse(A.shrink_violation(0, 50))

    def test_dry_run_comment_cannot_flip_gate(self):
        import apply as A, tempfile, os
        d = tempfile.mkdtemp()
        old = A.ROOT
        try:
            A.ROOT = d
            open(os.path.join(d, "config.yaml"), "w").write(
                "# dry_run: false  (documentation)\nsafety:\n  dry_run: true   # keep\n  existing_collection_ids: [3, 4]\n")
            c = A.load_cfg()
            self.assertTrue(c["dry_run"]); self.assertEqual(c["existing_collection_ids"], [3, 4])
            open(os.path.join(d, "config.yaml"), "w").write("safety:\n  dry_run: false\n")
            self.assertFalse(A.load_cfg()["dry_run"])
            open(os.path.join(d, "config.yaml"), "w").write("safety: {}\n")
            self.assertTrue(A.load_cfg()["dry_run"])      # missing => dry
        finally:
            A.ROOT = old


    def test_frozen_ids_forms(self):
        import apply as A
        k = "safety:\n  existing_collection_ids:"
        self.assertEqual(A.frozen_ids(k + " [1, 2]\n"), {1, 2})
        self.assertEqual(A.frozen_ids(k + " []\n"), set())
        self.assertEqual(A.frozen_ids(k + " [\n    1,\n    2\n  ]\n"), {1, 2})
        self.assertEqual(A.frozen_ids(k + "\n    - 1\n    - '2'\nplatforms:\n"), {1, 2})
        self.assertEqual(A.frozen_ids(k + "\n  - 1\n  - 2"), {1, 2})
        self.assertEqual(A.frozen_ids("safety: {}\n"), set())
        for bad in (k + "\n", k + " 5\n", k + " [1, x]\n", k + "\n    - abc\n", k + " [1, 2\n",
                    "safety: {existing_collection_ids: [1]}\n"):
            with self.assertRaises(SystemExit, msg=bad):
                A.frozen_ids(bad)

    def test_local_config_does_not_unprotect_ids(self):
        import apply as A, tempfile, os
        d, old = tempfile.mkdtemp(), A.ROOT
        try:
            A.ROOT = d
            with open(os.path.join(d, "config.yaml"), "w") as f:
                f.write("safety:\n  dry_run: true\n  existing_collection_ids: [3]\n")
            with open(os.path.join(d, "config.local.yaml"), "w") as f:
                f.write("safety:\n  dry_run: true\n")
            self.assertEqual(A.load_cfg()["existing_collection_ids"], [3])
        finally:
            A.ROOT = old


class Refresh(unittest.TestCase):
    def test_one_failure_does_not_stop_the_rest(self):
        import os, shutil, subprocess, tempfile
        d = tempfile.mkdtemp()
        for sub in ("scripts", "state", "fetchers", "reports"):
            os.makedirs(os.path.join(d, sub))
        shutil.copy(os.path.join(M.ROOT, "scripts", "refresh.sh"), os.path.join(d, "scripts"))
        ok = "import sys\n"
        files = {"plat_config.py": "print('src')\n", "fetchers/src.py": ok, "fetch_romm.py": ok, "apply.py": ok,
                 "report.py": ok, "match3.py": "import sys, json\np = sys.argv[1]\nif p == 'aaa': sys.exit(1)\n"
                 "json.dump({'summary': p + ' fine'}, open('reports/%s_changes.json' % p, 'w'))\n",
                 "state/aaa.json": "{}", "state/bbb.json": "{}"}
        for name, text in files.items():
            with open(os.path.join(d, name), "w") as f:
                f.write(text)
        r = subprocess.run(["sh", os.path.join(d, "scripts", "refresh.sh")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("bbb fine", r.stdout)
        self.assertIn("refresh finished with failures: aaa", r.stdout)


class SourceFormat(unittest.TestCase):
    def test_too_few_rated_entries_keeps_previous_file(self):
        import sys, os, tempfile
        sys.path.insert(0, os.path.join(M.ROOT, "fetchers"))
        import common
        old, common.ROOT = common.ROOT, tempfile.mkdtemp()
        try:
            good = [common.entry([f"g{i}"], "Playable", "playable") for i in range(3)]
            path = common.write_source("fake", good, minimum=3)
            before = open(path).read()
            untested = [common.entry([f"g{i}"], "new-word", "untested") for i in range(9)]
            for entries in ([], untested):       # empty, or status vocabulary changed
                with self.assertRaises(SystemExit):
                    common.write_source("fake", entries, minimum=3)
            self.assertEqual(open(path).read(), before)
            common.write_source("fake", [], skipped="bot wall", minimum=3)
        finally:
            common.ROOT = old

    def test_pcsx2_js_string_unescape(self):
        import json, os, sys
        sys.path.insert(0, os.path.join(M.ROOT, "fetchers"))
        import pcsx2_site
        want = [{"title": 'Guilty Gear X Plus "By Your Side"'}, {"title": "Tony Hawk's \u014ckami"}]
        js = json.dumps(want, ensure_ascii=False).replace("\\", "\\\\").replace("'", "\\'")
        self.assertEqual(json.loads(pcsx2_site.unescape_js(js)), want)

    def test_entry_normalizes_ids_and_titles(self):
        import sys, os
        sys.path.insert(0, os.path.join(M.ROOT, "fetchers"))
        import common
        e = common.entry([" Halo 3 ", "", "Halo 3"], "Playable", "playable", ids=["4d53-07e6", None])
        self.assertEqual(e["titles"], ["Halo 3"])
        self.assertEqual(e["ids"], ["4D5307E6"])

    def test_adapters_normalize_raw_samples(self):
        import sys, os
        sys.path.insert(0, os.path.join(M.ROOT, "fetchers"))
        import rpcs3_api, dolphin_wiki, yuzu_compat
        raw = {"results": {"BLUS-30001": {"status": "Ingame", "patchsets": [{"packages": [
            {"titles": [{"title": "Resistance"}]}]}]}}}
        e = rpcs3_api.normalize(raw)[0]
        self.assertEqual((e["titles"], e["ids"], e["tier"]), (["Resistance"], ["BLUS30001"], "partial"))
        d = dolphin_wiki.normalize({"Mario Kart Wii": 4, "Bar": 1, "New": 0, "Galaga (NES)": 5,
                                    "Ratatouille (GC)": 3}, {"MKWii": "Mario Kart Wii", "Nope": None})
        self.assertEqual([(x["titles"], x["tier"], x.get("platforms")) for x in d],
                         [(["Mario Kart Wii", "MKWii"], "playable", None), (["Bar"], "broken", None),
                          (["New"], "untested", None), (["Ratatouille (GC)"], "partial", ["ngc"])])
        y = yuzu_compat.normalize([{"title": "ARMS", "compatibility": 0,
                                    "releases": [{"id": "01009B500007C000"}]}])[0]
        self.assertEqual((y["ids"], y["tier"]), (["01009B500007C000"], "playable"))

    def test_dolphin_category_page_and_titles(self):
        import sys, os
        sys.path.insert(0, os.path.join(M.ROOT, "fetchers"))
        import dolphin_wiki as d
        page = ('<li><a href="/x" title="Nav">n</a></li><div id="mw-pages">out of 1,234 total.'
                '<a href="/index.php?title=C&amp;pagefrom=B#mw-pages">next page</a>'
                '<li><a href="/index.php?title=A" title="Tom &amp; Jerry">x</a></li></div>')
        self.assertEqual(d.parse_category(page), (["Tom & Jerry"], "/index.php?title=C&pagefrom=B#mw-pages", 1234))
        self.assertEqual(d.wiki_style("007 - Quantum of Solace (USA) (En,Fr)"), "007: Quantum of Solace")
        self.assertEqual(d.wiki_style("Hobbit, The - The Prelude (USA)"), "The Hobbit: The Prelude")
        self.assertEqual(d.wiki_style("Ant Bully, The (USA)"), "The Ant Bully")

    def test_platform_tagged_entries(self):
        import json, os, tempfile, plat_config
        d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, "cache"))
        ent = lambda t, tier, **k: {"titles": [t], "ids": [], "status": "", "tier": tier, **k}
        json.dump({"schema": 1, "source": "fake", "skipped": None, "entries": [
            ent("Football", "playable"), ent("Football (Wii)", "broken", platforms=["wii"])]},
            open(os.path.join(d, "cache", "source_fake.json"), "w"))
        old_root, old_src = M.ROOT, plat_config.source
        try:
            M.ROOT = d; plat_config.source = lambda p: "fake"
            tiers = lambda p: [e["tier"] for e in M.load_source(p)[0]["football"]]
            self.assertEqual((tiers("wii"), tiers("ngc")), (["broken"], ["playable"]))
        finally:
            M.ROOT = old_root; plat_config.source = old_src

    def test_load_source_reads_normalized_file(self):
        import json, os, tempfile, plat_config
        d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, "cache"))
        json.dump({"schema": 1, "source": "fake", "skipped": None, "entries": [
            {"titles": ["Halo 3"], "ids": ["4D5307E6"], "status": "Playable", "tier": "playable"}]},
            open(os.path.join(d, "cache", "source_fake.json"), "w"))
        old_root, old_src = M.ROOT, plat_config.source
        try:
            M.ROOT = d; plat_config.source = lambda p: "fake"
            by_title, by_serial, tier_of, meta = M.load_source("whatever")
            self.assertIn("halo 3", by_title)
            self.assertEqual(tier_of(by_serial["4D5307E6"]), "playable")
            os.remove(os.path.join(d, "cache", "source_fake.json"))
            with self.assertRaises(SystemExit):
                M.load_source("whatever")   # missing source is an error, not "no verdicts"
        finally:
            M.ROOT, plat_config.source = old_root, old_src


class Overrides(unittest.TestCase):
    def _write(self, text):
        import overrides, tempfile, os
        d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, "overrides"))
        open(os.path.join(d, "overrides", "x_review.tsv"), "w").write(text)
        self._old = overrides.ROOT; overrides.ROOT = d
        return overrides

    def tearDown(self):
        import overrides
        if hasattr(self, "_old"): overrides.ROOT = self._old

    def test_resolve_by_file_and_hash_and_stale(self):
        ov = self._write("# c\naction\tkey\tsrc_title\tnote\n"
                         "force\tfile:Halo (USA).iso\tHalo\n"
                         "block\tsha1:ABCDEF\n"
                         "block\tfile:Gone (USA).iso\n")
        roms = [{"id": 1, "fs_name": "Halo (USA).iso"}, {"id": 2, "fs_name": "x.iso", "sha1": "abcdef"}]
        forced, blocked, probs = ov.resolve(ov.load("x"), roms)
        self.assertEqual(forced, {1: "Halo"}); self.assertEqual(blocked, {2})
        self.assertEqual([p["kind"] for p in probs], ["stale-key"])

    def test_last_rule_wins(self):
        ov = self._write("action\tkey\tsrc_title\tnote\nforce\tid:1\tHalo\nblock\tfile:a.iso\n")
        forced, blocked, probs = ov.resolve(ov.load("x"), [{"id": 1, "fs_name": "a.iso"}])
        self.assertEqual((forced, blocked), ({}, {1}))
        self.assertEqual(probs[0]["kind"], "superseded")
        ov.append("x", "force", "file:a.iso", "Halo 2", "changed my mind")
        forced, blocked, _ = ov.resolve(ov.load("x"), [{"id": 1, "fs_name": "a.iso"}])
        self.assertEqual((forced, blocked), ({1: "Halo 2"}, set()))

    def test_append_validates_and_creates_header(self):
        ov = self._write("")
        import os
        os.remove(ov.path_for("x"))
        ov.append("x", "block", "file:b.iso")
        self.assertEqual(ov.load("x")[0]["key"], "file:b.iso")
        with self.assertRaises(ValueError):
            ov.append("x", "force", "file:b.iso", "")
        with self.assertRaises(ValueError):
            ov.append("x", "block", "file:bad\tname.iso")

    def test_old_rom_id_format_rejected(self):
        ov = self._write("block\t81087\t\n")
        with self.assertRaises(SystemExit):
            ov.load("x")


class ApplyPlan(unittest.TestCase):
    def _plan(self, live, state, frozen=(), adopt=False):
        import apply as A
        old, old_list = A.get_collection, A.list_collections
        A.list_collections = lambda: [dict(c, id=i) for i, c in live.items()]
        A.get_collection = lambda cid: live.get(cid)
        try:
            rep = {"results": [{"rom_id": 1, "tier": "playable"}, {"rom_id": 2, "tier": "playable"}]}
            return A.build_plan("xbox", rep, state, {"existing_collection_ids": list(frozen)}, adopt)
        finally:
            A.get_collection, A.list_collections = old, old_list

    def test_plan_uses_live_membership_and_reports_drift(self):
        state = {"collection_ids": {"playable": 7}, "members": {"playable": [1, 9]}}
        live = {7: {"name": "XBOX - Playable", "rom_ids": [1, 5]}}
        t = self._plan(live, state)[0]
        self.assertEqual((t["add"], t["remove"]), ([2], [5]))   # diff vs RomM, not state
        self.assertEqual((t["drift_extra"], t["drift_missing"]), ([5], [9]))

    def test_deleted_collection_is_recreated(self):
        state = {"collection_ids": {"playable": 7}, "members": {"playable": [1]}}
        t = self._plan({}, state)[0]
        self.assertIsNone(t["cid"]); self.assertEqual(t["add"], [1, 2])

    def test_renamed_collection_aborts(self):
        state = {"collection_ids": {"playable": 7}, "members": {}}
        with self.assertRaises(SystemExit):
            self._plan({7: {"name": "Someone's Favorites", "rom_ids": []}}, state)

    def test_frozen_id_aborts(self):
        state = {"collection_ids": {"playable": 7}, "members": {}}
        with self.assertRaises(SystemExit):
            self._plan({7: {"name": "XBOX - Playable", "rom_ids": []}}, state, frozen=[7])


    def test_untracked_same_name_aborts_unless_adopted(self):
        import apply as A
        empty = {"collection_ids": {}, "members": {}}
        ours = {7: {"name": "XBOX - Playable", "rom_ids": [1, 5], "description": A.DESCRIPTION}}
        with self.assertRaises(SystemExit):
            self._plan(ours, empty)
        t = self._plan(ours, empty, adopt=True)[0]
        self.assertEqual((t["cid"], t["add"], t["remove"]), (7, [2], [5]))
        with self.assertRaises(SystemExit):                       # frozen always wins
            self._plan(ours, empty, frozen=[7], adopt=True)
        theirs = {7: {"name": "XBOX - Playable", "rom_ids": [1], "description": "my list"}}
        with self.assertRaises(SystemExit):                       # human's: never adopted
            self._plan(theirs, empty, adopt=True)


class MatchPasses(unittest.TestCase):
    def test_nongame_detection(self):
        self.assertTrue(M.is_nongame("Official Xbox Magazine Game Disc 73", ""))
        self.assertTrue(M.is_nongame("Burnout", "Burnout (USA) (Trade Demo)"))
        self.assertTrue(M.is_nongame("Psychonauts", "Psychonauts (USA) (Demo).iso"))
        self.assertTrue(M.is_nongame("Electronic Gaming Monthly", ""))
        self.assertFalse(M.is_nongame("Psychonauts", "Psychonauts (USA).iso"))
        self.assertFalse(M.is_nongame("Demolition Racer", "Demolition Racer (USA).iso"))

    def test_brand_strip(self):
        self.assertEqual(M.strip_brand(M.norm_title("Disney Pixar Ratatouille")), "ratatouille")
        self.assertEqual(M.strip_brand(M.norm_title("DreamWorks Kung Fu Panda")), "kung fu panda")
        self.assertIsNone(M.strip_brand(M.norm_title("Disney")))   # nothing left
        self.assertIsNone(M.strip_brand(M.norm_title("Ratatouille")))

    def test_token_key_order_insensitive(self):
        self.assertEqual(M.token_key(M.norm_title("Dot Hack Part 1: Infection")),
                         M.token_key(M.norm_title("Dot Hack - Infection Part 1")))

    def test_shortened_alt_names_go_to_review(self):
        p = M.norm_title("Prince of Persia: Epilogue")
        self.assertTrue(M.is_shortened(M.norm_title("Prince of Persia"), p))
        # numbered shortening ("Commandos 2") is a reliable alias
        self.assertFalse(M.is_shortened(M.norm_title("Commandos 2"), M.norm_title("Commandos 2: Men of Courage")))
        # different title altogether (regional name) is not a shortening
        self.assertFalse(M.is_shortened(M.norm_title("Winning Eleven 2018"), M.norm_title("PES 2018")))


class ChangeReport(unittest.TestCase):
    def test_diff_reports(self):
        prev = {"generated_at": "t0", "results": [
            {"rom_id": 1, "title": "A", "tier": "partial"}, {"rom_id": 2, "title": "B", "tier": "playable"},
            {"rom_id": 3, "title": "C", "tier": "playable"}]}
        cur = {"platform": "x", "results": [
            {"rom_id": 1, "title": "A", "tier": "playable"}, {"rom_id": 3, "title": "C", "tier": "broken"},
            {"rom_id": 4, "title": "D", "tier": "playable"}]}
        d = M.diff_reports(prev, cur)
        self.assertEqual([x["rom_id"] for x in d["added"]], [4])
        self.assertEqual([x["rom_id"] for x in d["removed"]], [2])
        self.assertEqual([(x["rom_id"], x["was"]) for x in d["promoted"]], [(1, "partial")])
        self.assertEqual([(x["rom_id"], x["was"]) for x in d["demoted"]], [(3, "playable")])
        self.assertIn("first run", M.diff_reports(None, cur)["summary"])


class ReviewUI(unittest.TestCase):
    def test_search_and_decide_roundtrip(self):
        import json, os, tempfile, review_ui as U, overrides, plat_config
        d = tempfile.mkdtemp()
        for sub in ("cache", "reports", "overrides"): os.makedirs(os.path.join(d, sub))
        json.dump({"schema": 1, "source": "fake", "skipped": None, "entries": [
            {"titles": ["Halo 2"], "ids": [], "status": "Playable", "tier": "playable"},
            {"titles": ["Halo 3"], "ids": [], "status": "Broken", "tier": "broken"}]},
            open(os.path.join(d, "cache", "source_fake.json"), "w"))
        json.dump([{"id": 7, "name": "Halo II", "fs_name": "Halo 2 (USA).iso"}],
                  open(os.path.join(d, "cache", "roms_zz.json"), "w"))
        json.dump({"platform": "zz", "matched": 0, "results": [], "nongame": [],
                   "review_full": [{"rom_id": 7, "rom_title": "Halo II", "near": "Halo 2", "score": 0.8}],
                   "unmatched_full": []}, open(os.path.join(d, "reports", "zz_dryrun_v3.json"), "w"))
        saved = (U.ROOT, M.ROOT, overrides.ROOT, plat_config.source)
        try:
            U.ROOT = M.ROOT = overrides.ROOT = d; plat_config.source = lambda p: "fake"
            U._source_cache.clear()
            self.assertEqual(U.platforms(), ["zz"])
            self.assertEqual(U.search("zz", "halo")[0]["title"], "Halo 2")
            with self.assertRaises(ValueError):
                U.decide("zz", 7, "force", "Not A Real Title")
            U.decide("zz", 7, "force", "Halo 2")
            it = U.items("zz")["items"][0]
            self.assertEqual((it["fs_name"], it["decision"]), ("Halo 2 (USA).iso", "force: Halo 2"))
            self.assertEqual(overrides.load("zz")[0]["key"], "file:Halo 2 (USA).iso")
            with self.assertRaises(ValueError):
                U._valid_platform("../etc")
        finally:
            U.ROOT, M.ROOT, overrides.ROOT, plat_config.source = saved
            U._source_cache.clear()


if __name__ == "__main__":
    unittest.main(verbosity=2)
