import json
import os
import shutil
import sqlite3
import struct
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp(prefix="vpmu-manager-test-"))
os.environ["VPMU_MANAGER_DATA"] = str(TMP / "data")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import vm_catalog as catalog  # noqa: E402
import vm_common as common  # noqa: E402
import vm_makers as makers  # noqa: E402
import vm_popper as popper  # noqa: E402
import vm_selfupdate as selfupdate  # noqa: E402
import vm_tables as tables  # noqa: E402
import vm_vpmu as vpmu  # noqa: E402
import vm_vpx as vpx  # noqa: E402
import vm_vpx_script as vpxs  # noqa: E402
import vpmu_manager as app  # noqa: E402

SUPPORTED = catalog.parse_supported((ROOT / "snapshot" / "supported.md").read_text(encoding="utf-8"))
STERN = """<a class="x" data-url="https://f.example/godzilla_le-1_17_0.zip" href="#">Godzilla LE \u2013 v1.17.0</a>
<a data-url="https://f.example/godzilla_le-1_17_0.zip" href="#">Godzilla Premium \u2013 v1.17.0</a>
<a data-url="https://f.example/poke.zip" href="#">Pok&eacute;mon Pro v0.88.0</a>
<a data-url="https://f.example/jb.zip" href="#">James Bond 60th LE \u2013 v1.11.0</a>"""


def row(rows, name, edition=""):
    return next(r for r in rows if r["name"] == name and r["edition"] == edition)


class Catalog(unittest.TestCase):
    def test_supported_snapshot(self):
        self.assertEqual(len(SUPPORTED), 106)

    def test_rows(self):
        rows = catalog.build(SUPPORTED, makers.parse_stern(STERN))
        gz = row(rows, "Godzilla", "LE")
        self.assertEqual((gz["vpmu_version"], gz["maker_version"], len(gz["sets"])), ("1.17.0", "1.17.0", 4))
        premium = row(rows, "Godzilla", "Premium")
        self.assertFalse(premium["support"])
        self.assertIn("Same software as Godzilla LE", premium["note"])
        self.assertFalse(row(rows, "Pok\u00e9mon", "Pro")["support"])
        self.assertEqual(row(rows, "James Bond 007 60th Anniversary", "LE")["maker_version"], "1.11.0")
        # a MOD with its own name is a row of its own; a MOD of the same game sits under it
        self.assertIn("MOD of Iron Maiden", row(rows, "Beastie Boys", "LE")["note"])
        self.assertEqual(len(row(rows, "Jurassic Park", "LE")["mods"]), 1)
        self.assertEqual(row(rows, "Jurassic Park", "Pro")["mods"], [])
        sets = sum(len(r["sets"]) + sum(len(m["sets"]) for m in r["mods"]) for r in rows)
        self.assertEqual(sets, 106)

    def test_maker_pages(self):
        spooky = makers.parse_spooky('<a href="https://spookypinball.s3.us-east-2.amazonaws.com/looneytoons/software_versions/v26.11.30/2026.11.24.looney">'
                                     ' "https://spookypinball.s3.us-east-2.amazonaws.com/rick_and_morty/base_image/x.iso"')
        self.assertEqual([(e["name"], e["version"]) for e in spooky], [("Looney Tunes", "2026.11.24")])
        chicago = makers.parse_chicago('V2.0.1 RELEASE NOTES V3.0.0 RELEASE NOTES <a href="/coinop/medieval-madness/update/latest">', "medieval-madness")[0]
        self.assertEqual(chicago["version"], "3.0.0")
        self.assertEqual(chicago["url"], "https://www.chicago-gaming.com/coinop/medieval-madness/update/latest")
        self.assertEqual(makers.parse_chicago("", "cactus-canyon")[0]["url"], "")
        bof = makers.parse_bof_labyrinth('<p>Version: 2026.01.30</p><a href="https://www.dropbox.com/scl/x/BOF_LAB_1.zip?a=1&#038;dl=0">')[0]
        self.assertTrue(bof["url"].endswith("a=1&dl=1"))
        entries, failed = makers.read_all(mock.Mock(side_effect=OSError("offline")))
        self.assertEqual(entries, [])
        self.assertTrue(failed)


class Tables(unittest.TestCase):
    def test_script(self):
        code = 'Const cGameName = "godzilla_117h"\n\' cGameName = "aero_115"\nLoadVPMALT "", "spike2.vbs", 3.61\n'
        self.assertEqual(vpxs.analyse(code, {"godzilla_117h", "aero_115"}), {"sets": ["godzilla_117h"], "old_script": True})
        raw = code.encode()
        data = struct.pack("<i4si", 8, b"LEFT", 0) + struct.pack("<i4si", 4, b"CODE", len(raw)) + raw
        self.assertEqual(vpxs.script_from_gamedata(data), code)

    def test_find_and_audit(self):
        folder = TMP / "Tables" / "Godzilla"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "Godzilla.vpx").write_bytes(b"not a real table")
        (folder / "Godzilla.vbs").write_text('cGameName = "godzilla_116h"\n')
        rows = catalog.build(SUPPORTED, makers.parse_stern(STERN))
        found = tables.find_tables([TMP / "Tables"], {s["set"] for s in SUPPORTED})
        self.assertEqual(found[0]["sets"], ["godzilla_116h"])

        def flags(sets, popper_games=frozenset(), marks=None):
            out = tables.audit(rows, found, sets, None if popper_games is None else set(popper_games), marks or {})
            return row(out, "Godzilla", "LE")["flags"]

        self.assertEqual(flags({}), ["needs_rom", "not_popper"])
        have = {"godzilla_116h": {"status": "Ready", "where": "roms folder"}}
        self.assertEqual(flags(have, {"godzilla.vpx"}), ["update"])
        newest = {"godzilla_117h": {"status": "Ready", "where": ""}, **have}
        self.assertEqual(flags(newest, None), ["ready"])
        self.assertEqual(flags({"godzilla_117h": {"status": "3 ROMs wrong", "where": ""}}, None), ["problem"])
        rid = row(rows, "Godzilla", "LE")["id"]
        self.assertEqual(flags(have, marks={rid: {"dnt": True, "hidden": True}}), ["dnt", "hidden"])
        self.assertEqual(flags(have, {"godzilla.vpx"}, {rid: {"hidden": True}}), ["hidden", "update"])
        bare = tables.audit(rows, [], {}, None, {})
        self.assertEqual(row(bare, "Godzilla", "LE")["flags"], ["not_installed"])
        self.assertEqual(row(bare, "Godzilla", "Premium")["flags"], ["nosupport"])


def emulator_db(path):
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE Emulators (EMUID INTEGER PRIMARY KEY AUTOINCREMENT, EmuName TEXT, EmuDisplay TEXT, EmuLaunchDir TEXT, "
                "DirGames TEXT, DirRoms TEXT, DirMedia TEXT, LaunchScript TEXT, Description TEXT)")
    con.execute("INSERT INTO Emulators (EmuName, EmuDisplay, EmuLaunchDir, DirGames, LaunchScript) VALUES "
                "('Visual Pinball X', 'VPX', 'C:\\VP108', 'C:\\VP108\\Tables', "
                "'START \"\" \"[DIREMU]\\VPinballX64.exe\" -minimized -play \"[GAMEFULLNAME]\"')")
    con.execute("CREATE TABLE Games (GameID INTEGER PRIMARY KEY, EMUID INTEGER, GameName TEXT, GameDisplay TEXT, "
                "GameFileName TEXT, ROM TEXT, Visible INTEGER, Extra TEXT NOT NULL)")
    con.commit()
    con.close()


class Popper(unittest.TestCase):
    def test_emulator_then_game(self):
        """The Wizard's way: clone the VPX emulator, launch script and all, then add the table to it."""
        db = TMP / "PUPDatabase.db"
        emulator_db(db)
        root = TMP / "VPX"
        root.mkdir(exist_ok=True)
        (root / "VPinballX_BGFX64.exe").write_bytes(b"x")
        inst = {"dir": str(root), "version": "10.9.0", "targets": [{"user": str(root / "Settings" / "10.9"), "why": "-PrefPath (Unified layout)", "inis": []}]}
        layout = popper.layout_for(inst, "")
        self.assertEqual(layout.kind, "unified")
        with mock.patch.object(common, "processes", return_value=set()):
            before = popper.emulator_status(db, layout)
            self.assertTrue(before["can_add"], before)
            self.assertIn("Added", popper.add_emulator(db, layout))
            after = popper.emulator_status(db, layout)
            self.assertEqual((after["name"], after["issues"], after["can_add"]), ("Visual Pinball X 10.9", [], False))
            con = sqlite3.connect(db)
            script = con.execute("SELECT LaunchScript FROM Emulators WHERE EmuName = 'Visual Pinball X 10.9'").fetchone()[0]
            games_dir = con.execute("SELECT DirGames FROM Emulators WHERE EmuName = 'Visual Pinball X 10.9'").fetchone()[0]
            con.close()
            self.assertIn("-PrefPath", script)
            table = games_dir + "\\Jaws\\Jaws.vpx"
            self.assertIn("Added Jaws", popper.add_game(db, table, "jaws_102", str(root)))
            self.assertIn("already", popper.add_game(db, table, "jaws_102", str(root)))
            self.assertEqual(popper.games(db), {"jaws.vpx"})
            with self.assertRaises(common.Blocked):
                popper.add_game(db, "D:\\Other\\Jaws.vpx", "jaws_102", str(root))


class Names(unittest.TestCase):
    def test_name_after_redirect(self):
        reply = mock.MagicMock()
        reply.__enter__.return_value.geturl.return_value = "https://x.example/files/AFMInstall100.7z"
        with mock.patch.object(common.urllib.request, "urlopen", return_value=reply):
            self.assertEqual(common.final_name("https://x.example/update/latest"), "AFMInstall100.7z")


class Check(unittest.TestCase):
    def test_blocked_still_shows_the_latest_release(self):
        st = app.State()
        release = {"tag": "v9.9.9", "version": "9.9.9", "notes": "n", "published": "p", "assets": {}}
        empty = {"installs": [], "loose_inis": [], "popper": []}
        (common.DATA).mkdir(parents=True, exist_ok=True)
        with mock.patch.object(vpx, "cached_scan", return_value=None), mock.patch.object(vpx, "scan", return_value=empty), \
                mock.patch.object(vpmu, "latest_release", return_value=release), mock.patch.object(vpmu, "supported", return_value=SUPPORTED), \
                mock.patch.object(makers, "read_all", return_value=([], [])):
            with self.assertRaisesRegex(common.Blocked, "No Visual Pinball X"):
                app.check(st)
        self.assertEqual(st.data["vpmu"]["latest"], "9.9.9")
        self.assertEqual(len(st.data["rows"]) > 70, True)


class Spaces(unittest.TestCase):
    def test_path_with_spaces(self):
        layout = popper.lay.layout_from_values("C:\\My Pinball", "APPDATA", "C:\\My Pinball\\Tables")
        script = 'START "" "C:\\My Pinball\\VPinballX_BGFX64.exe" -minimized -play "[GAMEFULLNAME]"'
        self.assertEqual(popper.wizard.script_issues(script, layout), [])
        self.assertEqual(popper.wizard.rewrite_script(script, layout), (script, True))


class Vpmu(unittest.TestCase):
    release = {"tag": "v1.4.3", "version": "1.4.3", "notes": "", "published": "2026-12-26", "assets": {}}

    def test_parse(self):
        games = vpmu.parse_games("jaws_102\tReady\tJAWS (Pro 1.02.0)\troms folder\n\tx.bin: wrong\naero_115\tMissing\tAerosmith\n")
        self.assertEqual(games["jaws_102"]["status"], "Ready")
        self.assertEqual(len(games), 2)
        report = vpmu.parse_report("Visual Pinball X: C:\\VPX (10.9.0)\n\nChecks:\n[ OK ] vpx: Visual Pinball X: fine\n[PROBLEM] enable: VPMU turned on: off\n")
        self.assertEqual([c["id"] for c in report["checks"]], ["vpx", "enable"])

    def test_ensure_every_settings_folder(self):
        base = TMP / "ensure"
        targets = []
        for name in ("appdata", "unified"):
            (base / name).mkdir(parents=True, exist_ok=True)
            ini = base / name / "VPinballX.ini"
            ini.write_text("[Player]\n")
            targets.append({"app": str(base / "app"), "user": str(base / name), "inis": [str(ini)], "why": ""})
        run = mock.Mock(return_value=(0, ""))
        progress = lambda *a: None  # noqa: E731
        with mock.patch.object(vpmu, "latest_release", return_value=self.release), \
                mock.patch.object(vpmu, "_verified", return_value=TMP / "setup.exe"), mock.patch.object(common, "run", run):
            with self.assertRaisesRegex(common.Blocked, "No Visual Pinball X"):
                vpmu.ensure([], progress)
            with mock.patch.object(common, "vpx_running", return_value=True):
                with self.assertRaisesRegex(common.Blocked, "running"):
                    vpmu.ensure(targets, progress)
            run.assert_not_called()
            vpmu.ensure(targets, progress)
            self.assertEqual(run.call_count, 2)
            args = run.call_args_list[1][0][0]
            self.assertIn(f"/VPXUSER={base / 'unified'}", args)
            self.assertIn(f"/VPXINI={base / 'unified' / 'VPinballX.ini'}", args)
            # installed and on everywhere: nothing is run
            for t in targets:
                plugin = Path(t["user"]) / "plugins" / "vpmu"
                plugin.mkdir(parents=True)
                (plugin / "plugin.cfg").write_text('id = "VPMU"\nversion = "1.4.3"\n')
                Path(t["inis"][0]).write_text("[Plugin.VPMU]\nEnable = 1\n")
            run.reset_mock()
            self.assertIn("up to date", vpmu.ensure(targets, progress)["done"])
            run.assert_not_called()

    def test_bad_hash(self):
        url = vpmu.DOWNLOAD + "v1/"
        release = {"version": "1", "assets": {n: {"browser_download_url": url + n} for n in ("a.exe", "SHA256SUMS.txt")}}
        target = TMP / "a.exe"

        def fake(*a, **k):
            target.write_bytes(b"evil")
            return target

        with mock.patch.object(common, "fetch", return_value="00" * 32 + "  a.exe\n"), mock.patch.object(common, "download", fake):
            with self.assertRaisesRegex(OSError, "SHA-256"):
                vpmu._verified(release, "a.exe", None)
        self.assertFalse(target.exists())


class Vpx(unittest.TestCase):
    def test_drive_search_finds_every_layout(self):
        drive = TMP / "drive"
        unified, plain = drive / "vPinball" / "custom place", drive / "Games" / "VPX"
        appdata = TMP / "appdata" / "VPinballX" / "10.9"
        pref = drive / "elsewhere" / "settings"
        for d in (unified / "Settings" / "10.9", plain, appdata, pref, drive / "backup" / "_previous", drive / "AppData" / "Local" / "Temp" / "vpx", drive / "scripts"):
            d.mkdir(parents=True, exist_ok=True)
        for exe in (unified, plain, drive / "backup" / "_previous", drive / "AppData" / "Local" / "Temp" / "vpx"):
            (exe / "VPinballX_BGFX64.exe").write_bytes(b"MZ" + b"\0" * 58 + (64).to_bytes(4, "little") + b"PE\0\0\x64\x86")
        for ini in (unified / "Settings" / "10.9", appdata, pref):
            (ini / "VPinballX.ini").write_text(f"[Frontend]\nTableFolders = {drive / 'mytables'}\n")
        (drive / "mytables").mkdir(exist_ok=True)
        (drive / "stray").mkdir(exist_ok=True)
        (drive / "stray" / "VPinballX.ini").write_text("")
        (drive / "scripts" / "start.bat").write_text('start "" "C:\\x\\VPinballX_BGFX64.exe" -PrefPath "C:\\x\\p"')
        args = [{"opt": "prefpath", "value": str(pref), "exe": str(plain / "VPinballX_BGFX64.exe")}]
        with mock.patch.dict(os.environ, {"APPDATA": str(TMP / "appdata")}), mock.patch.object(vpx, "script_args", return_value=args):
            found = vpx.scan(roots=[drive])
        installs = {Path(i["dir"]).name: i for i in found["installs"]}
        self.assertEqual(set(installs), {"custom place", "VPX"})  # not the copies in _previous and Temp
        users = {Path(t["user"]) for t in installs["custom place"]["targets"]}
        self.assertEqual(users, {unified / "Settings" / "10.9", appdata})
        self.assertIn(pref, {Path(t["user"]) for t in installs["VPX"]["targets"]})
        self.assertEqual(found["loose_inis"], [str(drive / "stray" / "VPinballX.ini")])
        targets = vpx.targets(found["installs"])
        self.assertEqual({Path(t["user"]) for t in targets}, {unified / "Settings" / "10.9", appdata, pref})
        self.assertIn(("Tables", "mytables"), {(f["kind"], Path(f["path"]).name) for f in vpx.folders(targets)})

    def test_start_options(self):
        got = vpx.args_in('start "" "%~dp0VPinballX_BGFX64.exe" -PrefPath "%~dp0Settings\\10.9" %*', "D:\\VPX")
        self.assertEqual(got, [{"opt": "prefpath", "value": "D:\\VPX\\Settings\\10.9", "exe": "D:\\VPX\\VPinballX_BGFX64.exe"}])
        got = vpx.args_in('"C:\\V\\VPinballX_GL64.exe" -Ini "C:\\V\\my.ini" -play "x"', "C:\\V")
        self.assertEqual(got[0]["opt"], "ini")


class Makers(unittest.TestCase):
    def test_new_makers(self):
        d = makers.parse_dutch('<a href="https://dutchpinball.com/tbl/software/1.15/x/TBL-v1.15.zip">'
                               '<a href="https://dutchpinball.com/tbl/software/1.00/y/TBL-v1.00.zip">', "the-big-lebowski")[0]
        self.assertEqual((d["version"], d["url"].rsplit("/", 1)[1]), ("1.15", "TBL-v1.15.zip"))
        pb = makers.parse_pb(">Alien - Delta Game UPDATE  4.1.4</a> >Alien - Delta Game UPDATE 4.1</a> >FIRMWARE UPDATE 9.9<", "80000525388")[0]
        self.assertEqual(pb["version"], "4.1.4")
        totan = makers.parse_totan("how-to-update-game-code-from-0-97-0-982 how-to-update-game-code-from-0-982-0-992")[0]
        self.assertEqual(totan["version"], "0.9.92")
        rows = catalog.build(SUPPORTED, [], makers.PAGES)
        self.assertEqual([r["name"] for r in rows if not r["page"]], [])


class Update(unittest.TestCase):
    def test_stage(self):
        z = TMP / "u.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("vpmumanager/vpmu_manager.py", "x")
        self.assertTrue((selfupdate.stage(z, TMP / "app") / "vpmu_manager.py").is_file())
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("vpmumanager/../../evil", "x")
        with self.assertRaises(OSError):
            selfupdate.stage(z, TMP / "app")
        listing = [{"name": f"vpmu-manager-v2099.01.01.{n}-win64-portable.zip", "download_url": selfupdate.PREFIX + str(n), "sha": ""}
                   for n in (9, 10)] + [{"name": "vpmu-manager-latest.zip", "download_url": selfupdate.PREFIX + "l"}]
        self.assertEqual(selfupdate.newest(listing)["version"], "2099.01.01.10")


class Server(unittest.TestCase):
    def test_server(self):
        st = app.State()
        httpd = app.ThreadingHTTPServer(("127.0.0.1", 0), app.make_handler(st))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        url = f"http://127.0.0.1:{httpd.server_address[1]}"
        self.assertIn(st.token, urllib.request.urlopen(url + "/").read().decode())

        def post(path, body, **headers):
            req = urllib.request.Request(url + path, data=json.dumps(body).encode(), headers=headers)
            return json.loads(urllib.request.urlopen(req).read())

        for headers in ({}, {"X-Token": "no"}, {"X-Token": st.token, "Host": "evil.example"}):
            with self.assertRaises(urllib.error.HTTPError):
                post("/api/state", {}, **headers)
        ok = {"X-Token": st.token}
        post("/api/mark", {"id": "jaws|pro", "dnt": True}, **ok)
        self.assertTrue(common.load_json("marks.json", {})["jaws|pro"]["dnt"])
        self.assertIn("rows", post("/api/state", {}, **ok))
        with self.assertRaises(urllib.error.HTTPError):
            post("/api/fix-everything", {}, **ok)

    def test_add_several(self):
        st = app.State()
        st.data = {"rows": catalog.build(SUPPORTED, makers.parse_stern(STERN))}
        ids = [row(st.data["rows"], "Godzilla", "LE")["id"], row(st.data["rows"], "Jurassic Park", "LE")["id"]]
        with mock.patch.object(app, "build_rom") as build, mock.patch.object(app, "check"):
            build.side_effect = [None, common.Blocked("no download")]
            said = app.add_tables(st, ids, "", "", False)
        self.assertIn("ROM set added", said)
        self.assertIn("no download", said)

    def test_add_rom_refuses_another_version(self):
        st = app.State()
        st.data = {"rows": catalog.build(SUPPORTED, [{"maker": "Spooky Pinball", "name": "Looney Tunes", "edition": "",
                                                      "version": "2026.11.24", "url": "https://x/y.looney", "page": "p"}])}
        rid = row(st.data["rows"], "Looney Tunes")["id"]
        with mock.patch.object(common, "download") as download:
            with self.assertRaisesRegex(common.Blocked, "would not run"):
                app.build_rom(st, app.find_row(st, rid), "", "", False)
        download.assert_not_called()


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
