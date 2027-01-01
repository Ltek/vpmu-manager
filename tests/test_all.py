import io
import json
import os
import shutil
import sqlite3
import struct
import sys
import tarfile
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import PureWindowsPath
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp(prefix="vpmu-manager-test-"))
os.environ["VPMU_MANAGER_DATA"] = str(TMP / "data")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import vm_archive as archive  # noqa: E402
import vm_catalog as catalog  # noqa: E402
import vm_common as common  # noqa: E402
import vm_dif  # noqa: E402
import vm_disk as disk  # noqa: E402
import vm_install as installer  # noqa: E402
import vm_layouts as layouts  # noqa: E402
import vm_lookin as lookin  # noqa: E402
import vm_makers as makers  # noqa: E402
import vm_vpuniverse as vpuniverse  # noqa: E402
import vm_news as whatsnew  # noqa: E402
import vm_popper as popper  # noqa: E402
import vm_scores as scores  # noqa: E402
import vm_scriptfix as scriptfix  # noqa: E402
import vm_selfupdate as selfupdate  # noqa: E402
import vm_tables as tables  # noqa: E402
import vm_vpmu as vpmu  # noqa: E402
import vm_vpx as vpx  # noqa: E402
import vm_workspace as workspace  # noqa: E402
import vm_vpx_script as vpxs  # noqa: E402
import vpmu_manager as app  # noqa: E402

SUPPORTED = catalog.parse_supported((ROOT / "snapshot" / "supported.md").read_text(encoding="utf-8"))
STERN = """<a class="x" data-url="https://f.example/godzilla_le-1_17_0.zip" href="#">Godzilla LE \u2013 v1.17.0</a>
<a data-url="https://f.example/godzilla_le-1_17_0.zip" href="#">Godzilla Premium \u2013 v1.17.0</a>
<a data-url="https://f.example/poke.zip" href="#">Pok&eacute;mon Pro v0.88.0</a>
<a data-url="https://f.example/jb.zip" href="#">James Bond 60th LE \u2013 v1.11.0</a>"""


def row(rows, name, edition=""):
    return next(r for r in rows if r["name"] == name and r["edition"] == edition)


class TableFiles(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(dir=TMP))
        self.addCleanup(archive.tidy)

    def put(self, name, text="x"):
        p = self.d / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p

    def test_companions(self):
        src, dest = self.d / "dl", self.d / "Tables" / "Mando v1"
        table = self.put("dl/Mando v1.vpx")
        self.put("dl/Mando v1.ini", "new")
        self.put("dl/dl.nix", "folder")
        other = self.put("dl/mine.nix", "other")
        self.put("dl/VPinballX.ini")
        self.put("dl/Else.vpx")
        self.put("dl/Else.nix")
        self.put("Tables/Mando v1/Mando v1.ini", "old")
        got = {x["name"]: x for x in archive.companions(table, dest, None, [], [])}
        self.assertEqual(sorted(got), ["Mando v1.ini", "dl.nix", "mine.nix"])
        self.assertEqual((got["Mando v1.ini"]["state"], got["dl.nix"]["to"], got["mine.nix"]["ticked"]),
                         ("keep", "Mando v1.nix", False))
        files = archive.companions(table, dest, None, [], ["Mando v1.ini"])
        archive.place(table, dest, None, files)
        self.assertEqual((dest / "Mando v1.ini").read_text(), "new")
        self.assertEqual((dest / "Mando v1.nix").read_text(), "folder")
        self.assertEqual(len(list(dest.glob("Mando v1.ini.bak-*"))), 1)
        self.assertTrue((dest / "Mando v1.vpx").is_file() and other.is_file())
        self.assertFalse((dest / "mine.nix").exists())

    def test_other_name_is_renamed_when_ticked(self):
        table = self.put("a/T.vpx")
        other = self.put("a/Mando.ini")
        files = archive.companions(table, self.d / "Tables" / "T", None, [str(other)], [])
        archive.place(table, self.d / "Tables" / "T", None, files)
        self.assertTrue((self.d / "Tables" / "T" / "T.ini").is_file())

    def archive_of(self, path, names, kind):
        for n in names:
            self.put("in/" + n, n)
        if kind == "zip":
            with zipfile.ZipFile(path, "w") as z:
                for n in names:
                    z.write(self.d / "in" / n, n)
        else:  # any tar reads a plain tar, whatever it is called
            with tarfile.open(path, "w") as t:
                for n in names:
                    t.add(self.d / "in" / n, n)

    def test_archives(self):
        for kind in ("zip", "7z", "rar"):
            path = self.d / f"t.{kind}"
            self.archive_of(path, ["p/A.vpx", "p/A.directb2s", "p/B.vpx", "p/B.ini", "p/music/x.mp3", "Mando.ini"], kind)
            root = archive.unpack(path)
            self.assertEqual(archive.tables_in(root), ["p/A.vpx", "p/B.vpx"])
            dest = self.d / kind / "A"
            files = archive.companions(root / "p" / "A.vpx", dest, root, [], [])
            self.assertEqual({x["name"]: x["offered"] for x in files}, {"A.directb2s": False, "Mando.ini": True})
            archive.place(root / "p" / "A.vpx", dest, root, files)
            self.assertEqual(sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()),
                             ["A.directb2s", "A.vpx", "music/x.mp3"])

    def test_bad_archives(self):
        bad = self.d / "evil.zip"
        with zipfile.ZipFile(bad, "w") as z:
            z.writestr("../evil.vpx", "x")
        with self.assertRaises(common.Blocked):
            archive.unpack(bad)
        junk = self.put("junk.7z", "not an archive")
        with self.assertRaises(common.Blocked):
            archive.unpack(junk)


class ScriptFix(unittest.TestCase):
    OLD = ('Const cGameName = "godzilla_117h"\r\nExecuteGlobal GetTextFile("controller.vbs")\r\n'
           '  LoadVPMALT "", "spike2.vbs", 3.61 \' start\r\n\' LoadVPM "x", "y.vbs", 1\r\nDim caf\xe9\r\n')

    def test_line(self):
        new = scriptfix.fix_text(self.OLD)
        self.assertIn('  ' + scriptfix.NEW + "   ' start\r\n", new)
        self.assertEqual(new.count("\r\n"), self.OLD.count("\r\n"))
        self.assertFalse(vpxs.analyse(new, {"godzilla_117h"})["old_script"])
        for bad in (self.OLD.replace("cGameName =", "other ="), self.OLD + 'LoadVPM "1", "WPC.VBS", 3\r\n',
                    self.OLD.replace("  LoadVPMALT", "  If x Then LoadVPMALT"), self.OLD.replace("controller.vbs", "x.vbs")):
            with self.assertRaises(common.Blocked):
                scriptfix.fix_text(bad)

    def test_fix_and_undo(self):
        d = Path(tempfile.mkdtemp(dir=TMP))
        table = d / "Godzilla.vpx"
        table.write_bytes(b"x")
        side = d / "Godzilla.vbs"
        side.write_bytes(self.OLD.encode("latin-1"))
        scriptfix.apply(table)
        self.assertEqual(scriptfix.status(table), "fixed")
        self.assertIn(b"Dim caf\xe9", side.read_bytes())
        table.write_bytes(b"newer table")
        self.assertEqual(scriptfix.status(table), "stale")
        scriptfix.undo(table)
        self.assertEqual(side.read_bytes(), self.OLD.encode("latin-1"))
        self.assertEqual(scriptfix.status(table), "")
        with self.assertRaises(common.Blocked):
            scriptfix.undo(table)


class VersionOverride(unittest.TestCase):
    def test_point_at(self):
        d = Path(tempfile.mkdtemp(dir=TMP))
        table = d / "Godzilla.vpx"
        table.write_bytes(b"x")
        side = d / "Godzilla.vbs"
        old = b'\' cGameName="godzilla_117h"\r\nConst cGameName = "godzilla_117h"\r\nExecuteGlobal GetTextFile("controller.vbs")\r\nLoadVPMALT "", "spike2.vbs", 3.61\r\n'
        side.write_bytes(old)
        scriptfix.apply(table)
        scriptfix.point_at(table, "godzilla_117h", "godzilla_116h")
        text = side.read_bytes()
        self.assertIn(b'Const cGameName = "godzilla_116h"', text)
        self.assertIn(b'\' cGameName="godzilla_117h"', text)
        scriptfix.undo(table)  # both changes, back to the start
        self.assertEqual(side.read_bytes(), old)
        with self.assertRaises(common.Blocked):
            scriptfix.point_at(table, "other_1", "godzilla_116h")


class LookIn(unittest.TestCase):
    def test_scan(self):
        rows = catalog.build(SUPPORTED, makers.parse_stern(STERN))
        d = Path(tempfile.mkdtemp(dir=TMP))
        (d / "sub").mkdir()
        (d / "sub" / "My Table.vpx").write_bytes(b"x")
        (d / "sub" / "My Table.vbs").write_text('cGameName = "godzilla_117h"')
        for name in ("godzilla_le-1_17_0.raw.zip", "deadpool_pro-1_16_0.raw.zip"):
            (d / name).write_bytes(b"x")
        (d / "godzilla_116h.zip").write_bytes(b"x")
        (d / "notes.txt").write_bytes(b"x")
        with mock.patch.object(lookin, "MAKER_MIN", 1):
            got = lookin.scan(str(d), "", rows)  # the one table says which game
            self.assertEqual(got["game"], "godzilla|le")
            self.assertTrue(got["pick"]["vpx"].endswith("My Table.vpx"))
            self.assertTrue(got["pick"]["rom"].endswith("godzilla_116h.zip"))
            self.assertEqual(got["pick"]["software"], "")  # a ready ROM set: no maker file needed
            (d / "godzilla_116h.zip").unlink()
            self.assertTrue(lookin.scan(str(d), "", rows)["pick"]["software"].endswith("godzilla_le-1_17_0.raw.zip"))
            (d / "sub" / "My Table.vpx").unlink()
            two = lookin.scan(str(d), "", rows)  # two games' files and no table: nothing is guessed
            self.assertEqual((two["pick"]["software"], len(two["found"]["software"])), ("", 2))
        with self.assertRaises(ValueError):
            lookin.scan(str(d / "nowhere"), "", rows)


class SpookyScreen(unittest.TestCase):
    def test_wrong_size_nix(self):
        d = Path(tempfile.mkdtemp(dir=TMP))
        table = d / "Evil.vpx"
        table.write_bytes(b"x")
        size = layouts.lcd_size("evildead_261030", "Spooky Pinball")
        self.assertEqual(size, (1280, 720))
        self.assertFalse(layouts.inspect(str(table), ["evildead_261030"], size, {}, [])["needs_nix"])  # VPX's 16:9 layout does it
        (d / "Evil.nix").write_bytes(layouts.nix_text((1360, 768)).encode())
        self.assertIn("another size", layouts.inspect(str(table), ["evildead_261030"], size, {}, [])["needs_nix"])
        layouts.write(str(table), ["evildead_261030"], size, {}, [], [])
        self.assertTrue(layouts.shows(d / "Evil.nix", size))
        self.assertEqual(len(list(d.glob("Evil.nix.bak-*"))), 1)


class Patch(unittest.TestCase):
    def apply(self, source, patch):
        out = io.BytesIO()
        vm_dif.patch_stream(io.BytesIO(source), len(source), patch, out)
        return out.getvalue()

    def test_format(self):
        e, m, i, d, q, b = (bytes((x,)) for x in (0xA7, 0xA6, 0xA5, 0xA4, 0xA3, 0xA2))
        self.assertEqual(self.apply(b"abcdefgh", e + q + bytes((2,)) + e + i + b"XY" + e + d + bytes((1,)) + e + q + bytes((2,))), b"abcXYfgh")
        self.assertEqual(self.apply(b"abcd", e + m + b"Z" + e + e + b"." + e + q + bytes((0,))), b"Z" + e + b".d")  # a doubled ESC is one
        self.assertEqual(self.apply(b"abcd", e + q + bytes((3,)) + e + b + bytes((1,)) + e + q + bytes((1,))), b"abcdcd")
        long = bytes(70000)
        self.assertEqual(self.apply(long, e + q + bytes((254,)) + len(long).to_bytes(4, "big")), long)
        with self.assertRaises(common.Blocked):
            self.apply(b"ab", e + q + bytes((9,)))  # past the end: another file

    def test_split_zip(self):
        d = Path(tempfile.mkdtemp(dir=TMP))
        self.addCleanup(archive.tidy)
        whole = io.BytesIO()
        with zipfile.ZipFile(whole, "w") as z:
            z.writestr("Table.vpx", os.urandom(3000))
        data = whole.getvalue()
        for n in range(3):
            (d / f"T.zip.00{n + 1}").write_bytes(data[n * 1100:(n + 1) * 1100])
        self.assertTrue(archive.is_archive(d / "T.zip.001"))
        self.assertEqual(archive.tables_in(archive.unpack(d / "T.zip.001")), ["Table.vpx"])
        self.assertTrue(lookin.split_holds_table(d / "T.zip.001"))
        (d / "T.zip.002").unlink()
        with self.assertRaisesRegex(common.Blocked, "T.zip.002"):
            archive.unpack(d / "T.zip.001")

    def test_install(self):
        d = Path(tempfile.mkdtemp(dir=TMP))
        (d / "dl").mkdir()
        (d / "Tables").mkdir()
        common.DATA.mkdir(parents=True, exist_ok=True)
        common.save_json("settings.json", {"download_folder": str(d / "work")})
        self.addCleanup(common.save_json, "settings.json", {})
        table = d / "dl" / "Godzilla.vpx"
        table.write_bytes(b'cGameName = "godzilla_116h"')
        (d / "dl" / "Godzilla.ini").write_text("x")
        (d / "dl" / "Godzilla.vbs").write_text('cGameName = "godzilla_116h"')
        n = len(table.read_bytes())
        (d / "dl" / "Godzilla Remix.dif").write_bytes(bytes((0xA7, 0xA3, n - 4)) + bytes((0xA7, 0xA6)) + b'7h"')
        (d / "dl" / "godzilla_117h.zip").write_bytes(b"set")
        rows = catalog.build(SUPPORTED, makers.parse_stern(STERN))
        want = {"vpx": str(table), "rom": str(d / "dl" / "godzilla_117h.zip")}
        read = lambda p: p.read_text()  # noqa: E731
        with mock.patch.object(vm_dif, "check_table"), mock.patch.object(vpxs, "read_script", read):
            off = installer.plan(dict(want, dif="none"), rows, str(d / "Tables"), "")
            self.assertEqual((off["dif"], off["ok"]), ("", False))  # unpatched, it asks for the other set
            plan = installer.plan(want, rows, str(d / "Tables"), "")
            self.assertTrue(plan["ok"], plan["problems"])
            installer.run(plan, "", lambda *a: None, threading.Event(), None, None, set(), "")
        folder = d / "Tables" / "Godzilla Remix"
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["Godzilla Remix.ini", "Godzilla Remix.vpx", "pinmame"])
        self.assertIn(b"godzilla_117h", (folder / "Godzilla Remix.vpx").read_bytes())
        self.assertIn(b"godzilla_116h", table.read_bytes())


class Catalog(unittest.TestCase):
    def test_supported_snapshot(self):
        self.assertEqual(len(SUPPORTED), 115)  # VPMU 1.4.6's list

    def test_vpuniverse_word_and_tag_page_fallback(self):
        """vpuniverse_query_word is kept for its longest-word logic but no longer builds a search link: a plain
        word search on VPUniverse brought in unrelated tables (confirmed live: searching "Knight" matched
        "Scooby-Doo" because its own description happens to mention "Black Knight"). A supported row with no real
        tag-page match instead gets a link to VPUniverse's own vpmu-tagged list, to look it up by hand; a game
        VPMU does not support gets no link at all."""
        self.assertEqual(catalog.vpuniverse_query_word("Hot Wheels"), "Wheels")
        self.assertEqual(catalog.vpuniverse_query_word("Galactic Tank Force"), "Galactic")
        self.assertEqual(catalog.vpuniverse_query_word("Oktoberfest"), "Oktoberfest")
        self.assertFalse(hasattr(catalog, "vpuniverse_search_url"))
        rows = catalog.build(SUPPORTED, makers.parse_stern(STERN))
        hw = row(rows, "Hot Wheels")
        self.assertTrue(hw["support"])
        self.assertEqual(hw["vpuniverse_tag_page"], "https://vpuniverse.com/tags/vpmu/")
        self.assertFalse(row(rows, "Pok\u00e9mon", "Pro")["vpuniverse_tag_page"])  # not supported: no link offered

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
        self.assertEqual(len(row(rows, "Jurassic Park", "LE")["mods"]), 2)  # 1.4.6 added jpark_116hc
        self.assertEqual(row(rows, "Jurassic Park", "Pro")["mods"], [])
        sets = sum(len(r["sets"]) + sum(len(m["sets"]) for m in r["mods"]) for r in rows)
        self.assertEqual(sets, 115)

    def test_maker_pages(self):
        spooky = makers.parse_spooky('<a href="https://spookypinball.s3.us-east-2.amazonaws.com/looneytoons/software_versions/v26.11.30/2026.11.24.looney">'
                                     ' "https://spookypinball.s3.us-east-2.amazonaws.com/rick_and_morty/base_image/x.iso"')
        self.assertEqual([(e["name"], e["version"]) for e in spooky], [("Looney Tunes", "2026.11.24")])
        chicago = makers.parse_chicago('V2.0.1 RELEASE NOTES V3.0.0 RELEASE NOTES <a href="/coinop/medieval-madness/update/latest">', "medieval-madness")[0]
        self.assertEqual(chicago["version"], "3.0.0")
        self.assertEqual(chicago["url"], "https://www.chicago-gaming.com/coinop/medieval-madness/update/latest")
        self.assertEqual(makers.parse_chicago("", "cactus-canyon")[0]["url"], "")
        article = ('Attack from Mars <b>v1.0.0</b> .7z, 1.7 GB <a x="1" href="https://www.chicago-gaming.com/coinop/attack-from-mars/update/latest">Download</a>'
                   ' Pulp Fiction v1.0.4 .zip, 3.0 GB <a href="https://drive.usercontent.google.com/download?id=p&amp;export=download">Download</a>'
                   ' Cactus Canyon Remake v1.0.1 .7z, 1.4 GB <a href="https://drive.usercontent.google.com/download?id=o">Download</a>'
                   ' Lyman Sheats v1.1.7 .zip, 0.5 GB <a href="https://drive.usercontent.google.com/download?id=l">Download</a>'
                   ' Monster Bash v9.9.9 .7z, 2.0 GB <a href="https://evil.example/x.7z">Download</a>')
        got = {e["name"]: e for e in makers.parse_chicago_all(article)}
        self.assertEqual({n: e["version"] for n, e in got.items()}, {"Attack From Mars": "1.0.0", "Pulp Fiction": "1.04", "Cactus Canyon": "1.1.7"})
        self.assertTrue(got["Pulp Fiction"]["url"].endswith("id=p&export=download"))
        asked = []
        makers.read_all(lambda u: asked.append(u) or (article if u == makers.CHICAGO_ALL else ""))[:2]
        self.assertEqual([u.split("/")[-2] for u in asked if "/coinop/" in u], ["medieval-madness", "monster-bash"])  # the rest came from the article
        rows = catalog.build(SUPPORTED, list(got.values()))
        self.assertEqual([row(rows, n)["maker_version"] for n in ("Attack From Mars", "Pulp Fiction", "Cactus Canyon")], ["1.0", "1.04", "1.1.7"])
        head = mock.MagicMock()
        head.__enter__.return_value.headers = {"Content-Disposition": 'attachment; filename="Lyman_Sheats_1.1.7.zip"'}
        with mock.patch("urllib.request.urlopen", return_value=head):
            self.assertEqual(common.final_name(got["Cactus Canyon"]["url"]), "CactusCanyon_Lyman_Sheats_1.1.7.zip")
        # fetch, download and final_name all pass an SSL context (Windows' own store on top of the defaults,
        # for when security software adds a root certificate there that Python's embeddable build does not see)
        seen = {}
        reply = mock.MagicMock()
        reply.__enter__.return_value.read.return_value = b"hi"
        reply.__enter__.return_value.headers = {}
        def spy(req, timeout=30, context=None):
            seen["context"] = context
            return reply
        with mock.patch.object(common.urllib.request, "urlopen", spy):
            common.fetch("https://example.test/")
        self.assertIsInstance(seen["context"], __import__("ssl").SSLContext)
        # the Windows-only certificate store path (ssl.enum_certificates does not exist off Windows: mocked)
        import ssl as ssl_mod
        with mock.patch.object(common.os, "name", "nt"), mock.patch.object(common, "log") as logged:
            enum = mock.MagicMock(return_value=[(b"not a real cert", "x509_asn1", True)])
            with mock.patch.object(common.ssl, "enum_certificates", enum, create=True):
                ctx = common.https_context()
            self.assertIsInstance(ctx, ssl_mod.SSLContext)  # a store full of junk certs: no crash, still a context
            logged.assert_not_called()  # none of them could be loaded, so nothing to report as added
        # a real certificate (a throwaway self-signed one, made for this test) is loaded and counted
        real_der = (Path(__file__).parent / "fixtures" / "test-cert.der").read_bytes()
        with mock.patch.object(common.os, "name", "nt"), mock.patch.object(common, "log") as logged:
            enum = mock.MagicMock(side_effect=lambda store: [(real_der, "x509_asn1", True)] if store == "ROOT" else [])
            with mock.patch.object(common.ssl, "enum_certificates", enum, create=True):
                common.https_context()
            logged.assert_called_once()
            self.assertIn("Loaded 1 certificate", logged.call_args[0][0])
        bof = makers.parse_bof('<p>Version: 2026.11.10</p><a href="https://www.dropbox.com/scl/x/BOF_WMH_20261112.zip?a=1&#038;dl=0">',
                               "winchester")[0]
        self.assertTrue(bof["url"].endswith("a=1&dl=1"))
        self.assertEqual((bof["name"], bof["version"]), ("Winchester Mystery House", "2026.11.12"))
        entries, failed, read_ok = makers.read_all(mock.Mock(side_effect=OSError("offline")))
        self.assertEqual(read_ok, [])
        self.assertEqual(entries, [])
        self.assertTrue(failed)


class Tables(unittest.TestCase):
    def test_script(self):
        code = 'Const cGameName = "godzilla_117h"\n\' cGameName = "aero_115"\nLoadVPMALT "", "spike2.vbs", 3.61\n'
        self.assertEqual(vpxs.analyse(code, {"godzilla_117h", "aero_115"}), {"sets": ["godzilla_117h"], "old_script": True})
        raw = code.encode()
        data = struct.pack("<i4si", 8, b"LEFT", 0) + struct.pack("<i4si", 4, b"CODE", len(raw)) + raw
        self.assertEqual(vpxs.script_from_gamedata(data), code)

    def test_two_folders_that_are_the_same_place_give_one_table(self):
        """Two Tables folders configured under different names (one local, one a network path to the same cabinet)
        that are really one folder must not count a table twice, as Galactic Tank Force did when VPX's own
        C:\\...\\Tables and \\\\ARCADE-PIN\\...\\Tables (the same machine, seen over the network) were both known."""
        local = Path(tempfile.mkdtemp(dir=TMP)) / "Tables"
        remote = Path(tempfile.mkdtemp(dir=TMP)) / "SameTables"  # stands in for the network spelling of `local`
        for base in (local, remote):  # the identical table really is reachable through both paths
            folder = base / "Galactic Tank Force"
            folder.mkdir(parents=True)
            (folder / "Galactic Tank Force.vpx").write_bytes(b"x")
            (folder / "Galactic Tank Force.vbs").write_text('cGameName = "tank_260727b"\n')

        def fake_forms(path):
            # only this test's own two folders are "the same place", everything else behaves as on a real machine
            low = common.norm_path(path)
            out = [low]
            local_n, remote_n = common.norm_path(str(local)), common.norm_path(str(remote))
            if low.startswith(local_n):
                out.append(common.norm_path(str(remote) + low[len(local_n):]))
            elif low.startswith(remote_n):
                out.append(common.norm_path(str(local) + low[len(remote_n):]))
            return out

        with mock.patch.object(common, "path_forms", side_effect=fake_forms):
            found = tables.find_tables([local, remote], {"tank_260727b"})
        self.assertEqual(len(found), 1, found)  # not 2: the same table seen twice, under two folder names

    def test_under_recognises_the_same_place_by_two_names(self):
        """vpx.under(), used to decide whether an installed table's folder is already inside a known Tables folder
        (and so whether to remember it as a new, separate one under Folders and options): the same bug as above,
        at its root. A table installed by its network path must be recognised as already inside the local Tables
        folder VPX uses, not treated as somewhere new."""
        local = r"C:\vPinball\VPinballX\Tables"
        remote = r"\\ARCADE-PIN\vPinball\VPinballX\Tables"
        table = remote + r"\Galactic Tank Force"

        def fake_forms(path):
            low = common.norm_path(path)
            out = [low]
            local_n, remote_n = common.norm_path(local), common.norm_path(remote)
            if low.startswith(local_n):
                out.append(common.norm_path(remote + low[len(local_n):]))
            elif low.startswith(remote_n):
                out.append(common.norm_path(local + low[len(remote_n):]))
            return out

        with mock.patch.object(common, "path_forms", side_effect=fake_forms):
            self.assertTrue(vpx.under(table, local))  # the network path's table is inside the local Tables folder
            self.assertTrue(vpx.under(local, local))
            self.assertFalse(vpx.under(r"D:\Elsewhere\Tables\Other", local))

    def test_path_forms_resolves_a_share_on_this_computer(self):
        """The real path_forms(), not a stand-in: a table chosen by this machine's own hostname share
        (\\\\ARCADE-PIN\\vPinball\\...) must resolve to the same local path NetShareGetInfo gives for that share,
        exactly what the cabinet needed and a drive-letter-only fix (2026.12.31.65/66) did not cover. The two
        Windows-only lookups (_is_this_computer, _local_share_path) are mocked; everything around them is real."""
        remote = r"\\ARCADE-PIN\vPinball\VPinballX\Tables\Galactic Tank Force"
        with mock.patch.object(common, "os") as os_mock, \
             mock.patch.object(common, "_is_this_computer", return_value=True) as is_mine, \
             mock.patch.object(common, "_local_share_path", return_value=r"C:\vPinball") as share_path:
            os_mock.name = "nt"
            os_mock.environ = {}
            os_mock.path = os.path  # norm_path still needs the real os.path underneath
            forms = common.path_forms(remote)
        is_mine.assert_called_once_with("arcade-pin")
        share_path.assert_called_once_with("vpinball")
        self.assertIn(common.norm_path(r"C:\vPinball\VPinballX\Tables\Galactic Tank Force"), forms)

    def test_path_forms_leaves_a_genuinely_remote_share_alone(self):
        remote = r"\\nas\Archive\Pinball"
        with mock.patch.object(common, "os") as os_mock, mock.patch.object(common, "_is_this_computer", return_value=False):
            os_mock.name = "nt"
            os_mock.environ = {}
            os_mock.path = os.path
            forms = common.path_forms(remote)
        self.assertEqual(forms, [common.norm_path(remote)])  # nothing added: nas is not this computer

    def test_is_this_computer_honours_the_manual_setting(self):
        """"This computer's own network name" under Folders and options: a user-typed name the automatic guess
        (the real COMPUTERNAME / hostname) missed."""
        common.set_setting("this_computer_name", "")
        self.addCleanup(common.set_setting, "this_computer_name", "")
        self.assertFalse(common._is_this_computer("CUSTOM-NAME"))
        common.set_setting("this_computer_name", "Custom-Name")
        self.assertTrue(common._is_this_computer("CUSTOM-NAME"))  # case does not matter either way
        self.assertFalse(common._is_this_computer("SOME-OTHER-HOST"))

    def test_prune_removes_a_table_folder_that_is_really_already_known(self):
        """A stale table_folders entry saved before vpx.under() recognised the network spelling (the exact bad
        state a real cabinet was in: a game's network-path folder saved as its own entry, duplicating the table
        already found under its local Tables folder) is removed once the fix sees it is redundant."""
        local = r"C:\vPinball\VPinballX\Tables"
        remote = r"\\ARCADE-PIN\vPinball\VPinballX\Tables"
        stale = remote + r"\Galactic Tank Force"
        genuinely_other = r"D:\SeparateGames\Tables"

        def fake_forms(path):
            low = common.norm_path(path)
            out = [low]
            local_n, remote_n = common.norm_path(local), common.norm_path(remote)
            if low.startswith(local_n):
                out.append(common.norm_path(remote + low[len(local_n):]))
            elif low.startswith(remote_n):
                out.append(common.norm_path(local + low[len(remote_n):]))
            return out

        common.set_setting("table_folders", [stale, genuinely_other])
        self.addCleanup(common.set_setting, "table_folders", [])
        with mock.patch.object(common, "path_forms", side_effect=fake_forms):
            kept = app.prune_redundant_table_folders([{"kind": "Tables", "path": local}])
        self.assertEqual(kept, [genuinely_other])  # the redundant network-path entry is gone, the real extra kept
        self.assertEqual(common.settings()["table_folders"], [genuinely_other])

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
        self.assertEqual(flags(have, {"godzilla.vpx"}), ["installed", "update"])
        newest = {"godzilla_117h": {"status": "Ready", "where": ""}, **have}
        self.assertEqual(flags(newest, None), ["installed"])
        self.assertEqual(flags({"godzilla_117h": {"status": "3 ROMs wrong", "where": ""}}, None), ["problem"])
        rid = row(rows, "Godzilla", "LE")["id"]
        self.assertEqual(flags(have, marks={rid: {"dnt": True, "hidden": True}}), ["dnt", "hidden"])
        self.assertEqual(flags(have, {"godzilla.vpx"}, {rid: {"hidden": True}}), ["hidden", "installed", "update"])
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


class Https(unittest.TestCase):
    """fetch() and tls_diagnosis() against a real local TLS server whose certificate the client does not trust: the
    only way to genuinely exercise the SSL error path, since mocking urlopen never raises a real ssl.SSLError."""

    @classmethod
    def setUpClass(cls):
        import http.server
        import ssl as ssl_mod
        import threading
        cert = Path(__file__).parent / "fixtures" / "local-https-test-cert.pem"
        key = Path(__file__).parent / "fixtures" / "local-https-test-key.pem"
        if not cert.is_file() or not key.is_file():
            raise unittest.SkipTest("no local test certificate in tests/fixtures")
        ctx = ssl_mod.SSLContext(ssl_mod.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(str(cert), str(key))
        handler = http.server.BaseHTTPRequestHandler

        class Quiet(handler):
            def log_message(self, *a):
                pass

            def do_GET(self):  # noqa: N802 - http.server's own naming
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"hello")

        cls.server = http.server.HTTPServer(("127.0.0.1", 0), Quiet)
        cls.server.socket = ctx.wrap_socket(cls.server.socket, server_side=True)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "server"):
            cls.server.shutdown()

    def test_fetch_names_the_host_and_adds_a_diagnosis(self):
        with self.assertRaises(OSError) as ctx:
            common.fetch(f"https://127.0.0.1:{self.port}/")
        self.assertIn("127.0.0.1", str(ctx.exception))
        self.assertTrue("certificate" in str(ctx.exception).lower())

    def test_tls_diagnosis_reaches_the_server(self):
        said = common.tls_diagnosis("127.0.0.1", self.port)
        self.assertIn("connection and the handshake itself work", said)

    def test_tls_diagnosis_on_a_closed_port(self):
        said = common.tls_diagnosis("127.0.0.1", 1)  # nothing listens there
        self.assertIn("could not even connect", said)


class Https(unittest.TestCase):
    """fetch() and tls_diagnosis() against real TLS servers: the only way to genuinely exercise the SSL error path
    and the missing-intermediate recovery, since mocking urlopen never raises a real ssl.SSLError."""

    def _incomplete_chain_server(self, body: bytes = b"the page", content_type: str = "text/plain"):
        """A real local HTTPS server that, like americanpinball.com, sends only its own leaf certificate and names
        the missing intermediate at a fixed port (baked into the fixture's Authority Information Access extension
        when it was made). Returns (port, trust_context_factory, stop); the caller must call stop() when done, and
        patch common.https_context with the returned factory while it makes its real request."""
        fx = Path(__file__).parent / "fixtures"
        inter_port = 48173  # baked into chain-leaf-cert.pem's Authority Information Access URL: must match
        import http.server
        import ssl as ssl_mod
        import threading

        leaf_ctx = ssl_mod.SSLContext(ssl_mod.PROTOCOL_TLS_SERVER)
        leaf_ctx.load_cert_chain(str(fx / "chain-leaf-cert.pem"), str(fx / "chain-leaf-key.pem"))

        class LeafHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):  # noqa: N802
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_HEAD(self):  # noqa: N802 - final_name() uses HEAD
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()

        leaf_srv = http.server.HTTPServer(("127.0.0.1", 0), LeafHandler)
        leaf_srv.socket = leaf_ctx.wrap_socket(leaf_srv.socket, server_side=True)
        leaf_port = leaf_srv.server_address[1]
        threading.Thread(target=leaf_srv.serve_forever, daemon=True).start()

        inter_der = ssl_mod.PEM_cert_to_DER_cert((fx / "chain-intermediate.pem").read_text())

        class InterHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):  # noqa: N802
                self.send_response(200)
                self.send_header("Content-Type", "application/pkix-cert")
                self.end_headers()
                self.wfile.write(inter_der)

        inter_srv = http.server.HTTPServer(("127.0.0.1", inter_port), InterHandler)
        threading.Thread(target=inter_srv.serve_forever, daemon=True).start()

        def test_context():
            # only this test's own throwaway root is trusted, standing in for a real root in the OS/default store
            c = ssl_mod.create_default_context()
            c.load_verify_locations(str(fx / "chain-root.pem"))
            return c

        def stop():
            leaf_srv.shutdown()
            inter_srv.shutdown()

        return leaf_port, test_context, stop

    @classmethod
    def setUpClass(cls):
        import http.server
        import ssl as ssl_mod
        import threading
        cert = Path(__file__).parent / "fixtures" / "local-https-test-cert.pem"
        key = Path(__file__).parent / "fixtures" / "local-https-test-key.pem"
        if not cert.is_file() or not key.is_file():
            raise unittest.SkipTest("no local test certificate in tests/fixtures")
        ctx = ssl_mod.SSLContext(ssl_mod.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(str(cert), str(key))

        class Quiet(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):  # noqa: N802 - http.server's own naming
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"hello")

        cls.server = http.server.HTTPServer(("127.0.0.1", 0), Quiet)
        cls.server.socket = ctx.wrap_socket(cls.server.socket, server_side=True)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "server"):
            cls.server.shutdown()

    def test_fetch_names_the_host_and_adds_a_diagnosis(self):
        with self.assertRaises(OSError) as ctx:
            common.fetch(f"https://127.0.0.1:{self.port}/")
        self.assertIn("127.0.0.1", str(ctx.exception))
        self.assertTrue("certificate" in str(ctx.exception).lower())

    def test_tls_diagnosis_reaches_the_server(self):
        said = common.tls_diagnosis("127.0.0.1", self.port)
        self.assertIn("connection and the handshake itself work", said)

    def test_tls_diagnosis_on_a_closed_port(self):
        said = common.tls_diagnosis("127.0.0.1", 1)  # nothing listens there
        self.assertIn("could not even connect", said)

    def test_ca_issuer_url_from_a_real_certificate(self):
        # a real leaf certificate (americanpinball.com's, saved when this was written) that names its own issuer
        der = (Path(__file__).parent / "fixtures" / "amp_leaf.der").read_bytes()
        self.assertEqual(common.ca_issuer_url(der), "http://cert.ssl.com/SSL.com-TLS-I-RSA-R1.cer")
        self.assertEqual(common.ca_issuer_url(b"not a certificate"), "")

    def test_fetch_recovers_a_server_that_does_not_send_its_intermediate(self):
        """A full, offline certificate chain (root, intermediate, leaf) built for this test: the server below sends
        only its leaf certificate, signed by an intermediate it is trusted under but does not send itself, as
        americanpinball.com does; its leaf names a URL for that intermediate (its own AIA extension, baked in at a
        fixed port when the fixture was made). fetch() has to notice, fetch the intermediate from that URL, and
        verify the completed chain -- the same recovery a browser does -- against a root this app is told to trust
        only for this test, standing in for a real one in Windows' or the defaults' store."""
        leaf_port, test_context, stop = self._incomplete_chain_server()
        try:
            with mock.patch.object(common, "https_context", test_context):
                got = common.fetch(f"https://127.0.0.1:{leaf_port}/")
            self.assertEqual(got, "the page")
        finally:
            stop()

    def test_download_recovers_a_server_that_does_not_send_its_intermediate(self):
        """download() must recover the same way fetch() does: it is a separate code path (its own urlopen call),
        and a build once fixed only fetch() while download() -- what an install actually uses -- still failed."""
        body = b"X" * 5000
        leaf_port, test_context, stop = self._incomplete_chain_server(body=body, content_type="application/octet-stream")
        dest = Path(tempfile.mkdtemp(dir=TMP)) / "got.bin"
        try:
            with mock.patch.object(common, "https_context", test_context):
                common.download(f"https://127.0.0.1:{leaf_port}/file.bin", dest)
            self.assertEqual(dest.read_bytes(), body)
        finally:
            stop()

    def test_final_name_recovers_a_server_that_does_not_send_its_intermediate(self):
        leaf_port, test_context, stop = self._incomplete_chain_server()
        try:
            with mock.patch.object(common, "https_context", test_context):
                name = common.final_name(f"https://127.0.0.1:{leaf_port}/some/path.zip")
            self.assertEqual(name, "path.zip")
        finally:
            stop()

    def test_fetch_recovers_a_chain_missing_two_links(self):
        """As above, but the server's issuer is itself not directly under the trusted root: the chain is missing
        two links (as americanpinball.com's genuinely is -- its intermediate's own issuer, the real root, was also
        not already trusted here when this was found), so fetch() has to walk up twice, not just once."""
        fx = Path(__file__).parent / "fixtures"
        leaf_port, inter2_port = 48176, 48175  # baked into chain2-leaf-cert.pem's and chain2-intermediate2.pem's AIA
        import http.server
        import ssl as ssl_mod
        import threading

        leaf_ctx = ssl_mod.SSLContext(ssl_mod.PROTOCOL_TLS_SERVER)
        leaf_ctx.load_cert_chain(str(fx / "chain2-leaf-cert.pem"), str(fx / "chain2-leaf-key.pem"))

        class LeafHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):  # noqa: N802
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"the deeper page")

        leaf_srv = http.server.HTTPServer(("127.0.0.1", 0), LeafHandler)
        leaf_srv.socket = leaf_ctx.wrap_socket(leaf_srv.socket, server_side=True)
        bound_port = leaf_srv.server_address[1]
        leaf_thread = threading.Thread(target=leaf_srv.serve_forever, daemon=True)
        leaf_thread.start()

        inter2_der = ssl_mod.PEM_cert_to_DER_cert((fx / "chain2-intermediate2.pem").read_text())
        inter1_der = ssl_mod.PEM_cert_to_DER_cert((fx / "chain2-intermediate1.pem").read_text())

        def served(path_to_der):
            class Handler(http.server.BaseHTTPRequestHandler):
                def log_message(self, *a):
                    pass

                def do_GET(self):  # noqa: N802
                    name = self.path.rsplit("/", 1)[-1]
                    self.send_response(200)
                    self.send_header("Content-Type", "application/pkix-cert")
                    self.end_headers()
                    self.wfile.write(path_to_der[name])

            return Handler

        inter2_srv = http.server.HTTPServer(("127.0.0.1", leaf_port), served({"inter2.cer": inter2_der}))
        inter1_srv = http.server.HTTPServer(("127.0.0.1", inter2_port), served({"inter1.cer": inter1_der}))
        for srv in (inter2_srv, inter1_srv):
            threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            def test_context():
                c = ssl_mod.create_default_context()
                c.load_verify_locations(str(fx / "chain2-root.pem"))
                return c

            with mock.patch.object(common, "https_context", test_context):
                got = common.fetch(f"https://127.0.0.1:{bound_port}/")
            self.assertEqual(got, "the deeper page")
        finally:
            leaf_srv.shutdown()
            inter2_srv.shutdown()
            inter1_srv.shutdown()


class VPUniverse(unittest.TestCase):
    def test_parses_the_real_tag_page(self):
        """A saved copy of vpuniverse.com/tags/vpmu/, as rendered for a logged-in member (double-quoted
        attributes, lower-case data-linktype). Confirms real titles and links are read, and non-table
        VPMU-tagged items (PuP-Packs, colourisations, ...) are left out."""
        page = (Path(__file__).parent / "fixtures" / "vpuniverse-vpmu-tag.html").read_text(encoding="utf-8", errors="replace")
        found = vpuniverse.parse_tag_page(page)
        self.assertEqual(len(found), 14, [f["title"] for f in found])
        by_id = {f["id"]: f for f in found}
        self.assertEqual(by_id["34157"]["title"], "Black Knight Sword of Rage LE (Stern 2019) VR TFC MOD VPMU")
        self.assertTrue(by_id["34157"]["url"].startswith("https://vpuniverse.com/files/file/34157-"))
        self.assertEqual(by_id["34177"]["title"], "HotWheels (American Pinball 2021)")
        self.assertEqual(by_id["34052"]["title"], "Galactic Tank Force")
        # decoded, not left as HTML entities
        self.assertIn("&", by_id["34110"]["title"])
        self.assertNotIn("&amp;", by_id["34110"]["title"])

    def test_parses_the_real_tag_page_as_rendered_for_a_guest(self):
        """The real bug found live: VPMU Manager fetches with no VPUniverse login, so it gets the guest rendering
        of the tag page, not the member one above -- single-quoted attributes, ``data-linkType`` (capital T)
        instead of ``data-linktype``, and a bare ``data-searchable`` with no ``=""``. The fetch itself succeeds
        (real HTML, correct title, no exception), so nothing failed loudly: parse_tag_page used to find zero
        entries in it, and every row silently fell back to "no match", which is what the user saw: a missing
        VPUniverse link on real installed games, and Elvira's link pointing at the bare tag page instead of her
        own file. Confirmed by fetching the live page directly and comparing its markup to the saved member copy."""
        page = (Path(__file__).parent / "fixtures" / "vpuniverse-vpmu-tag-guest.html").read_text(encoding="utf-8", errors="replace")
        found = vpuniverse.parse_tag_page(page)
        self.assertEqual(len(found), 14, [f["title"] for f in found])
        by_id = {f["id"]: f for f in found}
        self.assertIn("33940", by_id)  # Elvira's House of Horrors: the exact game the user reported as wrong
        self.assertIn("Elvira", by_id["33940"]["title"])
        self.assertTrue(by_id["33940"]["url"].startswith("https://vpuniverse.com/files/file/33940-"))
        self.assertTrue(by_id["33940"]["version"])
        self.assertTrue(by_id["33940"]["posted"])

    def test_match_rows_against_the_real_page(self):
        page = (Path(__file__).parent / "fixtures" / "vpuniverse-vpmu-tag.html").read_text(encoding="utf-8", errors="replace")
        found = vpuniverse.parse_tag_page(page)
        rows = catalog.build(SUPPORTED + catalog.SPIKE1, [])  # SPIKE 1 holds Avengers The Pin
        vpuniverse.match_rows(found, rows)
        self.assertEqual(row(rows, "Hot Wheels")["vpuniverse_title"], "HotWheels (American Pinball 2021)")
        self.assertEqual(row(rows, "Galactic Tank Force")["vpuniverse_title"], "Galactic Tank Force")
        bk = row(rows, "Black Knight: Sword of Rage", "LE")
        self.assertEqual(bk["vpuniverse_title"], "Black Knight Sword of Rage LE (Stern 2019) VR TFC MOD VPMU")
        self.assertEqual(bk["vpuniverse_version"], "0.98")
        self.assertEqual(bk["vpuniverse_posted"], "2026-12-30T00:32:32Z")
        self.assertNotIn("vpuniverse_url", row(rows, "Avengers The Pin"))  # Infinity Quest's file is not its
        self.assertIn("33928-", row(rows, "Avengers: Infinity Quest", "LE")["vpuniverse_url"])
        unsupported = {"name": "Nightmare Before Pinball", "edition": "", "support": False, "mods": []}
        vpuniverse.match_rows(found, [unsupported])
        self.assertNotIn("vpuniverse_url", unsupported)  # not supported: never matched, even if a title were close

    def test_a_file_goes_only_on_the_row_of_its_own_edition(self):
        """The user's report: Pro rows showed the LE file's link and version (many Pro tables are not on VPUniverse,
        the LE is, and the user has the LE). From the real sources: each file goes on its own edition's row only; a
        file that does not say its edition goes on each edition marked "unknown"; a Premium file (Stern's Premium and
        LE share the software) on the LE row, marked, when VPMU lists no Premium."""
        rows = catalog.build(SUPPORTED + catalog.SPIKE1, [])
        entries = vpuniverse.merge(vpuniverse.bundled(), vpuniverse.parse_vps((Path(__file__).parent / "fixtures" / "vpsdb-vpmu.json").read_text(encoding="utf-8")),
                                   vpuniverse.parse_rss((Path(__file__).parent / "fixtures" / "vpuniverse-rss.xml").read_text(encoding="utf-8")))
        vpuniverse.match_rows(entries, rows)
        for name in ("Black Knight: Sword of Rage", "Avengers: Infinity Quest", "Rush", "The Mandalorian", "Jurassic Park", "Star Wars"):
            self.assertIn(row(rows, name, "LE")["vpuniverse_fit"], ("yes", "set"), name)
            pro = row(rows, name, "Pro")  # the LE file is not the Pro's; a Pro file of its own is (Black Knight's VR mod)
            self.assertTrue("vpuniverse_url" not in pro or pro["vpuniverse_url"] != row(rows, name, "LE")["vpuniverse_url"], name)
        self.assertNotIn("vpuniverse_url", row(rows, "Star Wars", "Home Edition"))
        self.assertIn("33917-godzilla-pro", row(rows, "Godzilla", "Pro")["vpuniverse_url"])
        self.assertNotIn("vpuniverse_url", row(rows, "Godzilla", "LE"))
        self.assertEqual(row(rows, "Deadpool", "Pro")["vpuniverse_fit"], "unknown")  # its file does not say
        self.assertEqual(row(rows, "King Kong: Myth of Terror Island", "LE")["vpuniverse_fit"], "set")  # its page names kkong_101h
        self.assertNotIn("vpuniverse_url", row(rows, "James Bond 007 60th Anniversary", "LE"))  # James Bond 007 LE's file
        self.assertEqual(vpuniverse.file_edition({"title": "Batman '66 Super Limited Edition - (Stern 2016)"}), "LE")
        self.assertEqual(vpuniverse.file_edition({"title": "Deadpool (Stern 2018)", "url": "https://vpuniverse.com/files/file/1-deadpool-pro-vpmu/"}), "Pro")
        self.assertEqual(vpuniverse.file_edition({"title": "Galactic Tank Force"}), "")
        self.assertEqual(vpuniverse.edition_fit("", "", {""}), "yes")  # one table, no editions: any file fits

    def test_a_file_whose_page_names_its_rom_set_goes_on_that_sets_row(self):
        """King Kong's file is titled "Premium" but its page says it runs kkong_101h, VPMU's LE 1.01.0 set (the
        user asked about it; read from the real page). A named set decides the row, over the title: LE here, never
        Pro, and the file is not also matched by its title elsewhere."""
        page = '''<h2>About This File</h2><p>King Kong: Myth of Terror Island (Premium / LE) for Stern Spike 2, running the
        kkong_101h game code through VPMU.</p><p>See also not_a_set and KKONG_101H.</p>'''
        known = {s["set"].lower() for s in SUPPORTED}
        self.assertEqual(vpuniverse.page_sets(page, known), ["kkong_101h"])
        rows = catalog.build(SUPPORTED + catalog.SPIKE1, [])
        kk = {"id": "33980", "url": "https://vpuniverse.com/files/file/33980-king-kong-premium-vr-vpmu-v10/",
              "title": "King Kong Premium VR (VPMU) v1.0", "version": "1.1.0", "posted": "2026-12-25T14:11:15Z", "sets": ["kkong_101h"]}
        vpuniverse.match_rows([kk], rows)
        le = row(rows, "King Kong: Myth of Terror Island", "LE")
        self.assertEqual((le["vpuniverse_url"], le["vpuniverse_fit"]), (kk["url"], "set"))
        self.assertNotIn("vpuniverse_url", row(rows, "King Kong: Myth of Terror Island", "Pro"))
        bundled = {e["id"]: e for e in vpuniverse.bundled()}
        self.assertEqual(bundled["33980"]["sets"], ["kkong_101h"])  # in the list shipped with the release

    def test_score_does_not_confuse_a_substring_for_a_word(self):
        """The real bug found: "dead" is a substring of "deadpool", so a plain substring check (the one
        vm_lookin._score uses for a squashed-together file name, which has no spaces to tell words apart) wrongly
        matched Evil Dead to someone else's Deadpool listing. Whole words are compared instead; a title that runs
        the game's own name together with no space ("HotWheels" for "Hot Wheels") is still found, by squashing the
        game's own name the same way rather than checking each of its words alone against the squashed title."""
        self.assertEqual(vpuniverse._score("Deadpool (Stern 2018) (VPMU) JP's Deadpool", "Evil Dead", ""), 0)
        self.assertGreater(vpuniverse._score("HotWheels (American Pinball 2021)", "Hot Wheels", ""), 0)
        # VPMU names the game with its subtitle, VPUniverse without it
        self.assertGreater(vpuniverse._score("Scooby-Doo", "Scooby-Doo, Where Are You!", ""), 0)
        full = vpuniverse._score("Black Knight Sword of Rage LE (Stern 2019)", "Black Knight: Sword of Rage", "LE")
        self.assertGreater(full, vpuniverse._score("Black Knight 2000 (Williams 1989) VPMU", "Black Knight: Sword of Rage", "LE"))
        self.assertGreater(vpuniverse._score("Galactic Tank Force", "Galactic Tank Force", ""), 0)
        self.assertEqual(vpuniverse._score("Some Unrelated Table", "Hot Wheels", ""), 0)


class NotInPopper(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(dir=TMP))
        self.tables = self.root / "Tables"
        self.tables.mkdir(parents=True, exist_ok=True)
        for stem, rom in (("Have (X 2020)", ""), ("New One (Z 2021)", "newone_1"), ("No Rom (Y 2019)", "")):
            d = self.tables / stem
            d.mkdir()
            (d / f"{stem}.vpx").write_bytes(b"V")
            if rom:
                (d / f"{stem}.vbs").write_text(f'cGameName = "{rom}"')
        self.db = self.root / "PUPDatabase.db"
        con = sqlite3.connect(self.db)
        con.execute("CREATE TABLE Emulators (EMUID INTEGER PRIMARY KEY, EmuName TEXT, EmuLaunchDir TEXT, DirGames TEXT, Extra TEXT NOT NULL)")
        con.execute("CREATE TABLE Games (GameID INTEGER PRIMARY KEY, EMUID INTEGER, GameName TEXT, GameDisplay TEXT, GameFileName TEXT, ROM TEXT, "
                    "Visible INTEGER, DateAdded TEXT, DateUpdated TEXT, Extra TEXT NOT NULL)")
        con.execute("INSERT INTO Emulators VALUES (7, 'Visual Pinball X 10.9', ?, ?, '')", (str(self.root), str(self.tables)))
        con.execute("INSERT INTO Emulators VALUES (1, 'Visual Pinball X (10.8)', 'C:\\VP108', 'C:\\VP108\\Tables', '')")
        con.executemany("INSERT INTO Games VALUES (?, ?, ?, ?, ?, ?, 1, '', '', '')", [
            (10, 7, "Have (X 2020)", "Have (X 2020)", r"Have (X 2020)\Have (X 2020).vpx", ""),
            (11, 1, "No Rom", "No Rom", "No Rom (Y 2019).vpx", ""),
            (12, 7, "New One (Z 2021)", "x", r"Elsewhere\x.vpx", "")])
        con.commit()
        con.close()

    def test_scan_statuses(self):
        p = popper.not_in_popper(self.db, str(self.root))
        self.assertTrue(p["ok"], p.get("reason"))
        st = {r["stem"]: r["status"] for r in p["tables"]}
        self.assertEqual(st, {"Have (X 2020)": "in_popper", "No Rom (Y 2019)": "other_emulator", "New One (Z 2021)": "name_taken"})
        self.assertEqual(p["counts"]["missing"], 0)

    def test_add_missing(self):
        # drop the name clash so "New One (Z 2021)" is really missing, and give it a ROM from its own script
        con = sqlite3.connect(self.db)
        con.execute("DELETE FROM Games WHERE GameID = 12")
        con.commit()
        con.close()
        p = popper.not_in_popper(self.db, str(self.root))
        self.assertEqual({r["stem"]: r["status"] for r in p["tables"] if r["status"] == "missing"}, {"New One (Z 2021)": "missing"})
        with mock.patch.object(common, "popper_running", return_value=False):
            with self.assertRaises(common.Blocked):
                popper.add_missing(self.db, str(self.root), ["Have (X 2020)"])  # already in Popper: nothing to add
            msg = popper.add_missing(self.db, str(self.root), ["New One (Z 2021)"], {"New One (Z 2021)": "newone_1"})
            self.assertIn("Added 1 table", msg)
            con = sqlite3.connect(self.db)
            row = con.execute("SELECT EMUID, GameFileName, ROM FROM Games WHERE GameName = 'New One (Z 2021)'").fetchone()
            con.close()
            self.assertEqual(row, (7, r"New One (Z 2021)\New One (Z 2021).vpx", "newone_1"))
        with mock.patch.object(common, "popper_running", return_value=True):
            with self.assertRaises(common.Blocked):
                popper.add_missing(self.db, str(self.root), ["No Rom (Y 2019)"])

    def test_no_emulator(self):
        empty = TMP / "noemu.db"
        con = sqlite3.connect(empty)
        con.execute("CREATE TABLE Emulators (EMUID INTEGER PRIMARY KEY, EmuName TEXT, EmuLaunchDir TEXT, DirGames TEXT, Extra TEXT NOT NULL)")
        con.execute("CREATE TABLE Games (GameID INTEGER PRIMARY KEY, EMUID INTEGER, GameName TEXT, GameFileName TEXT, Extra TEXT NOT NULL)")
        con.commit()
        con.close()
        p = popper.not_in_popper(empty, "C:\\NoSuchVPX")
        self.assertFalse(p["ok"])
        self.assertIn("no Visual Pinball X 10.9 emulator", p["reason"])


class Spike1(unittest.TestCase):
    def test_rows_and_makers(self):
        stern = makers.parse_stern('<a data-url="https://x/KISS_LE-1_41_0.iso.zip" href="#">KISS LE \u2013 v1.41.0</a>'
                                   '<a data-url="https://x/fallout_pro-0_83_0_spike3.Release.raw.zip" href="#">Fallout Pro v0.83.0</a>'
                                   '<a data-url="https://x/WWE-1_35.iso.zip" href="#">WWE Pro \u2013 V1.35.0</a>')
        rows = catalog.build(SUPPORTED + catalog.SPIKE1, stern, makers.PAGES)
        kiss = row(rows, "KISS", "LE")
        self.assertEqual((kiss["maker"], kiss["support"], kiss["maker_version"]), ("Stern SPIKE 1", True, "1.41.0"))
        self.assertEqual(row(rows, "Fallout", "Pro")["maker"], "Stern SPIKE 3")
        self.assertEqual(row(rows, "WWE WrestleMania", "Pro")["maker_version"], "1.35.0")
        self.assertEqual(sum(len(r["sets"]) for r in rows if r["maker"] == "Stern SPIKE 1"), 18)
        names = {r["name"] for r in rows if r["maker"] == "Stern SPIKE 1"}
        self.assertEqual(len(names), 12, sorted(names))


class Layouts(unittest.TestCase):
    NIX = ("- ScoreView\n\tWidth: 1360\n\tHeight: 768\n\tVisuals:\n\t\t- Screen:\n\t\t\tRect: [0, 0, 1360, 768]\n"
           "\t\t\tSize: [1360, 768]\n\t\t\tSrc: ctrl://VPMU/display?id=0\n")

    def test_what_a_table_needs(self):
        d = TMP / "layouts" / "Deadpool"
        d.mkdir(parents=True, exist_ok=True)
        table = d / "Deadpool.vpx"
        table.write_bytes(b"x")
        look = lambda ini={}: layouts.inspect(str(table), ["dpool_116"], layouts.SPIKE2, ini, [])  # noqa: E731
        got = look()
        self.assertIn("1360x768", got["needs_nix"])
        self.assertEqual((got["nix"], got["ini"], got["needs_ini"]), (False, False, ""))
        self.assertEqual(look({"scoreview": {"scoreviewoutput": "0"}})["needs_nix"], "")  # no DMD screen
        (d / "Deadpool.nix").write_text(self.NIX)
        self.assertEqual((look()["nix"], look()["needs_nix"]), (True, ""))
        self.assertIn("switched off", look({"plugin.nixie": {"enable": "0"}})["needs_ini"])
        (d / "medias").mkdir(exist_ok=True)
        (d / "medias" / "(ScoreView) Deadpool.mp4").write_bytes(b"x")
        wizard = {"plugin.medialoop": {"enable": "1"}, "scoreview": {"priority.medialoop": "35"}}
        # MediaLoop above Nixie is what puts a FullDMD video behind an ordinary DMD; from 2027.01.01.9 it leaves a
        # table's own .nix alone, so for a VPMU game's screen it is no problem to report
        self.assertEqual(look(wizard)["needs_ini"], "")
        (d / "Deadpool.ini").write_text("[ScoreView]\nPriority.Nixie = 50\n")
        self.assertEqual((look(wizard)["ini"], look(wizard)["needs_ini"]), (True, ""))
        self.assertIsNone(layouts.lcd_size("acnc_1105", "Spooky Pinball"))  # not known


class Write(unittest.TestCase):
    def test_nix_and_ini(self):
        d = TMP / "write" / "Deadpool"
        d.mkdir(parents=True, exist_ok=True)
        table = d / "Deadpool.vpx"
        table.write_bytes(b"x")
        (d / "Deadpool.nix").write_text("- ScoreView\nbroken\n")
        (d / "Deadpool.ini").write_bytes(b"[Player]\r\nFoo = 1\r\n\r\n[ScoreView]\r\nScoreViewWidth = 10\r\n")
        (d / "Deadpool.directb2s").write_bytes(b"x")
        app_ini = TMP / "write" / "VPinballX.ini"
        app_ini.write_bytes(b"[Plugin.Nixie]\r\nEnable = 0\r\n")
        globals_ = {"plugin.nixie": {"enable": "0"}}
        said = layouts.write(str(table), ["dpool_116"], layouts.SPIKE2, globals_, [], [str(app_ini)])
        self.assertEqual(len(said), 3, said)
        self.assertTrue(layouts.shows(d / "Deadpool.nix", layouts.SPIKE2))
        self.assertEqual(len(list(d.glob("Deadpool.nix.bak-*"))), 1)
        ini = (d / "Deadpool.ini").read_bytes()
        self.assertIn(b"Foo = 1\r\n", ini)
        self.assertIn(b"ScoreViewWidth = 10", ini)
        self.assertIn(b"[Plugin.Nixie]\r\nEnable = 1", ini)
        self.assertIn(b"Enable = 1", app_ini.read_bytes())
        after = layouts.inspect(str(table), ["dpool_116"], layouts.SPIKE2, {}, [])
        self.assertEqual((after["needs_nix"], after["needs_ini"]), ("", ""))
        self.assertEqual(layouts.write(str(table), ["dpool_116"], layouts.SPIKE2, {}, [], []), [])

    def test_batman_66_sle_nixie_above_medialoop_and_its_pup_priority(self):
        """The user's Batman 66 SLE: its .nix shows the game's 1360x768 screen, but MediaLoop (switched on, 35, playing
        a video from outside the table's folder) and the table's own Priority.PUP = 40 outranked Nixie (30), so the
        screen was drawn small in MediaLoop's DMD box. The table's .ini must give Nixie the top priority, as the
        user's tables that work have (Priority.Nixie = 50)."""
        d = TMP / "write3" / "Batman 66 SLE (Stern2016)"
        d.mkdir(parents=True, exist_ok=True)
        table = d / "Batman66_1.2.24.vpx"
        table.write_bytes(b"x")
        (d / "Batman66_1.2.24.nix").write_bytes(layouts.nix_text(layouts.SPIKE2).encode())
        (d / "Batman66_1.2.24.ini").write_bytes(b"; Prioritize PuP-Pack videos on ScoreView\r\n[ScoreView]\r\nPriority.PUP = 40\r\n"
                                                b"ScoreViewFullScreen = 1\r\n[Plugin.MediaLoop]\r\nScoreView.DMD = 78,318,1770,444\r\n")
        cabinet = {"plugin.medialoop": {"enable": "1"}, "scoreview": {"priority.medialoop": "35"}}  # no medias folder
        got = layouts.inspect(str(table), ["bm66_114s"], layouts.SPIKE2, cabinet, [])
        self.assertEqual(got["needs_ini"], "Nixie's priority is too low: it is 30, and the PuP pack (40) would draw on the "
                         "DMD screen instead. Set Priority.Nixie = 50 under [ScoreView] in Batman66_1.2.24.ini so the "
                         "game's own screen fills the DMD screen (Write the screen files does it).")
        layouts.write(str(table), ["bm66_114s"], layouts.SPIKE2, cabinet, [], [])
        ini = (d / "Batman66_1.2.24.ini").read_bytes()
        self.assertIn(b"Priority.Nixie = 50", ini)
        self.assertIn(b"Priority.PUP = 40", ini)  # the rest is left as it was
        self.assertEqual(layouts.inspect(str(table), ["bm66_114s"], layouts.SPIKE2, cabinet, [])["needs_ini"], "")

    def test_outranked_by_a_backglass(self):
        d = TMP / "write2"
        d.mkdir(parents=True, exist_ok=True)
        (d / "a.vpx").write_bytes(b"x")
        (d / "a.directb2s").write_bytes(b"x")
        high = {"scoreview": {"priority.b2s": "40"}}
        layouts.write(str(d / "a.vpx"), ["dpool_116"], layouts.SPIKE2, high, [], [])
        self.assertIn(b"Priority.Nixie = 50", (d / "a.ini").read_bytes())


class Start(unittest.TestCase):
    def test_offline_unless_asked(self):
        self.addCleanup(common.save_json, "settings.json", {})
        st = app.State()
        st.data = {"rows": [1]}
        with mock.patch.object(app, "check") as check, mock.patch.object(vpmu, "installed", return_value={"version": "1"}), \
                mock.patch.object(app, "update_app") as update, mock.patch.object(selfupdate, "staged", return_value=False):
            common.save_json("settings.json", {"start_delay": "0"})
            app.start_work(st, 1, True)
            self.assertFalse(check.call_args[1]["install"])
            update.assert_not_called()
            common.save_json("settings.json", {"check_at_start": "yes", "start_delay": "0"})
            app.start_work(st, 1, True)
            self.assertTrue(check.call_args[1]["install"])
            update.assert_called_once()
            common.save_json("settings.json", {"start_delay": "0"})
            with mock.patch.object(vpmu, "installed", return_value={}):  # first run: VPMU still gets installed
                app.start_work(st, 1, True)
            self.assertTrue(check.call_args[1]["install"])

    def test_local_check_stays_off_the_internet(self):
        st = app.State()
        common.save_json("makers.json", {"entries": makers.parse_stern(STERN)})
        common.save_json("vpuniverse.json", {"entries": [], "parser": vpuniverse.PARSER})  # this parser's empty read: kept offline
        st.vpu_fresh = True  # already read once since this start
        empty = {"installs": [], "loose_inis": [], "popper": []}
        with mock.patch.object(vpx, "cached_scan", return_value=empty), mock.patch.object(common, "fetch", side_effect=AssertionError("online")), \
                mock.patch.object(vpmu, "latest_release", side_effect=AssertionError("online")), mock.patch.object(popper, "find_database", return_value=None):
            app.check(st, install=False)
        self.assertEqual(row(st.data["rows"], "Godzilla", "LE")["maker_version"], "1.17.0")

    FIX = Path(__file__).parent / "fixtures"

    def _vpu_check(self, st, fetch, cache=None):
        common.save_json("makers.json", {"entries": makers.parse_stern(STERN)})
        common.save_json("vpuniverse.json", cache if cache is not None else {})
        empty = {"installs": [], "loose_inis": [], "popper": []}
        with mock.patch.object(vpx, "cached_scan", return_value=empty), mock.patch.object(common, "fetch", side_effect=fetch) as f, \
                mock.patch.object(vpmu, "latest_release", return_value={}), mock.patch.object(popper, "find_database", return_value=None):
            app.check(st, install=False)
        return f

    def test_the_users_cabinet_feed_read_pages_refused(self):
        """What the user's cabinet gets (confirmed there with PowerShell): the RSS feed answers 200, both pages are a
        Cloudflare challenge (HTTP 403). Links still reach the grid for every table: the newest from the feed, the
        rest (Elvira LE, posted before the feed's 25 newest) from the list bundled with the release, with its
        version. The refused pages are a note, not a problem, because the feed worked."""
        rss = (self.FIX / "vpuniverse-rss.xml").read_text(encoding="utf-8")
        vps = (self.FIX / "vpsdb-vpmu.json").read_text(encoding="utf-8")

        def fetch(url, timeout=30, gzip=False):
            if url == vpuniverse.RSS:
                return rss
            if url == vpuniverse.VPS:
                return vps
            raise urllib.error.HTTPError(url, 403, "Forbidden", {}, None)
        st = app.State()
        self._vpu_check(st, fetch, {"entries": [], "when": "2026-12-31 10:00"})  # the stale, empty one
        rows = app.audited(st)
        elvira = row(rows, "Elvira's House of Horrors", "LE")
        self.assertTrue(elvira["vpuniverse_url"].startswith("https://vpuniverse.com/files/file/33940-"), elvira.get("vpuniverse_url"))
        self.assertEqual(elvira["vpuniverse_version"], "1.4")  # the bundled page's 1.4 beats VPS's 1.3, dated later
        beatles = row(rows, "The Beatles")
        self.assertIn("33981-the-beatles-vpmu", beatles["vpuniverse_url"])  # known only from VPS
        self.assertEqual(beatles["vpuniverse_source"], "the Virtual Pinball Spreadsheet")
        scooby = next(e for e in common.load_json("vpuniverse.json", {})["entries"] if e["id"] == "34270")
        kept = next(e for e in vpuniverse.bundled() if e["id"] == "34270")["version"]  # refreshed before each release
        self.assertEqual((scooby["posted"], scooby["version"]), ("2026-12-31T21:57:16Z", kept))  # feed date, bundled version kept
        self.assertTrue(row(rows, "Galactic Tank Force")["vpuniverse_posted"])
        self.assertEqual(st.data["vpuniverse"]["problems"], [])
        self.assertEqual(len(st.data["vpuniverse"]["notes"]), 2)
        self.assertFalse([p for p in st.data["problems"] if "VPUniverse" in p])

    def test_the_feed_is_not_a_tag_filter_so_only_files_naming_vpmu_count(self):
        found = vpuniverse.parse_rss((self.FIX / "vpuniverse-rss.xml").read_text(encoding="utf-8"))
        titles = {e["title"] for e in found}
        self.assertIn("Scooby-Doo", titles)
        self.assertNotIn("GTA VI 6 Vice City", titles)  # a table that does not name VPMU
        self.assertTrue(all(e["version"] == "" and e["posted"].endswith("Z") for e in found))
        self.assertEqual(vpuniverse.parse_rss("not xml"), [])

    def test_vpuniverse_is_read_again_on_each_start_and_a_failed_read_keeps_what_was_known(self):
        """The user's choice: each start reads VPUniverse again. Only the first check after a start does, and a
        read that fails keeps what was known."""
        good = {"entries": [{"id": "34052", "url": "https://vpuniverse.com/files/file/34052-galactic-tank-force/", "title": "Galactic Tank Force",
                             "version": "9.9", "posted": "2027-01-01T00:00:00Z"}], "parser": vpuniverse.PARSER, "when": "before"}
        st = app.State()
        f = self._vpu_check(st, OSError("offline"), good)
        self.assertEqual(f.call_count, 2 + len(vpuniverse.PAGES))  # feed, VPS, both pages: tried, though offline
        self.assertEqual(row(st.data["rows"], "Galactic Tank Force")["vpuniverse_version"], "9.9")
        self.assertEqual(common.load_json("vpuniverse.json", {})["when"], "before")
        with mock.patch.object(common, "fetch", side_effect=AssertionError("read twice")), \
                mock.patch.object(vpx, "cached_scan", return_value={"installs": [], "loose_inis": [], "popper": []}), \
                mock.patch.object(popper, "find_database", return_value=None):
            app.check(st, install=False)  # a later check in the same run: no second read

    def test_pages_read_only_until_one_has_tables(self):
        guest = (self.FIX / "vpuniverse-vpmu-tag-guest.html").read_text(encoding="utf-8", errors="replace")
        asked = []
        found, problems, notes = vpuniverse.read_all(lambda url, **kw: asked.append(url) or (guest if url not in (vpuniverse.RSS, vpuniverse.VPS) else "[]" if url == vpuniverse.VPS else "<rss/>"))
        self.assertEqual(asked, [vpuniverse.RSS, vpuniverse.VPS, vpuniverse.SEARCH_PAGE])
        self.assertEqual(len(found), 14)
        self.assertEqual(notes, [])
        self.assertEqual(len(problems), 2)  # the feed and VPS gave nothing: problems to show
        stop = threading.Event(); stop.set()
        self.assertEqual(vpuniverse.read_all(lambda url, **kw: "<rss/>", stop)[0], [])

    def test_the_newest_release_of_a_file_wins_whatever_its_source(self):
        """The user's rule: the newest entry wins and is what is shown. A higher version wins over a later date
        (VPS dates an edit of its listing); with no version on one side (the feed), the later date wins; the
        same version twice keeps the better source and VPUniverse's own title."""
        page = {"id": "1", "url": "u", "title": "Elvira LE (Stern 2019) VPMU", "version": "1.4", "posted": "2026-12-24T02:54:23Z", "source": "page"}
        vps = {**page, "title": "Elvira's House of Horrors LE (Stern 2019)", "version": "1.3", "posted": "2026-12-30T07:04:58Z", "source": "vps"}
        self.assertEqual(vpuniverse.merge([vps], [page])[0]["version"], "1.4")
        self.assertEqual(vpuniverse.merge([page], [vps])[0]["version"], "1.4")  # the order read does not matter
        vps15 = {**vps, "version": "1.5"}
        won = vpuniverse.merge([page], [vps15])[0]
        self.assertEqual((won["version"], won["source"], won["title"]), ("1.5", "vps", page["title"]))
        feed = {**page, "version": "", "posted": "2027-01-02T00:00:00Z", "source": "rss"}
        self.assertEqual(vpuniverse.merge([page], [feed])[0]["posted"], "2027-01-02T00:00:00Z")
        same = {**page, "posted": "2027-01-03T00:00:00Z", "source": "vps"}  # same 1.4, a listing edit
        self.assertEqual(vpuniverse.merge([page], [same])[0]["source"], "page")
        self.assertEqual(vpuniverse.merge([page], [{**page, "version": "1.4.0", "source": "vps"}])[0]["source"], "page")

    def test_vps_database_keeps_only_vpmu_table_files_on_vpuniverse(self):
        found = vpuniverse.parse_vps((self.FIX / "vpsdb-vpmu.json").read_text(encoding="utf-8"))
        by_id = {e["id"]: e for e in found}
        self.assertEqual(by_id["33940"]["version"], "1.3")
        self.assertTrue(by_id["33940"]["title"].startswith("Elvira's House of Horrors LE"))
        self.assertTrue(all(e["url"].startswith("https://vpuniverse.com/files/file/") for e in found))
        self.assertFalse([e for e in found if "Medieval Madness" in e["title"]])
        self.assertEqual(vpuniverse.parse_vps("not json"), [])

    def test_a_vpuniverse_read_that_hangs_never_holds_up_the_check(self):
        release = threading.Event()
        st = app.State()
        began = time.time()
        with mock.patch.object(common, "fetch", side_effect=lambda url, timeout=30: release.wait(30) and ""):
            found, problems, notes = app.read_vpuniverse(st, limit=1)
        release.set()
        self.assertLess(time.time() - began, 5)
        self.assertEqual(found, [])
        self.assertIn("took longer than", problems[0])

    def test_vpuniverse_page_read_ok_but_unrecognised_is_a_problem_not_silence(self):
        """The real bug found live: VPUniverse's tag page fetched fine (real HTML, no exception) but
        parse_tag_page recognised nothing in it, because the page was rendered for a guest, not a member, with
        different markup. Nothing failed loudly: every row silently fell back to "no match". check() must say so
        when a real-looking page yields zero entries, not stay silent the way a genuinely empty tag list would."""
        st = app.State()
        common.save_json("makers.json", {"entries": makers.parse_stern(STERN)})
        common.save_json("vpuniverse.json", {})  # never read yet: install=False still fetches once for this
        empty = {"installs": [], "loose_inis": [], "popper": []}
        unrecognised_page = "<html><body><div class='ipsStreamItem_container'>nothing this parser knows</div></body></html>"
        with mock.patch.object(vpx, "cached_scan", return_value=empty), mock.patch.object(common, "fetch", return_value=unrecognised_page), \
                mock.patch.object(vpmu, "latest_release", return_value={}), mock.patch.object(popper, "find_database", return_value=None):
            app.check(st, install=False)
        self.assertTrue(any("VPUniverse" in p and "no tables were recognised" in p for p in st.data["problems"]), st.data["problems"])


class JobErrors(unittest.TestCase):
    def test_a_crash_in_a_job_leaves_its_trace_in_the_history(self):
        """The app runs without a console: a crash's trace went nowhere (a MemoryError while installing Scooby-Doo,
        "Installing the table failed: MemoryError:", with nothing else). It is in the history now, so Save report
        has it."""
        st = app.State()

        def boom() -> str:
            def deep_inside() -> None:
                raise MemoryError()
            deep_inside()
            return ""
        with mock.patch.object(app.traceback, "print_exc"):
            self.assertTrue(st.start("Installing the table", boom))
            for _ in range(50):
                if not st.job["running"]:
                    break
                time.sleep(0.05)
        self.assertEqual(st.job["error"], "Installing the table failed: MemoryError: ")
        said = [h["text"] for h in common.load_json("history.json", []) if "failed, where:" in h["text"]]
        self.assertTrue(said and "deep_inside" in said[-1] and "MemoryError" in said[-1], said)


class Play(unittest.TestCase):
    def test_starts_vpx_like_popper(self):
        root = TMP / "playvpx"
        table = root / "Tables" / "Deadpool" / "Deadpool.vpx"
        table.parent.mkdir(parents=True, exist_ok=True)
        table.write_bytes(b"x")
        st = app.State()
        st.data = {"tables": [{"path": str(table)}], "targets": [],
                   "installs": [{"dir": str(root), "exe": "VPinballX_BGFX64.exe", "version": "10.9.0",
                                 "targets": [{"user": str(root / "Settings" / "10.9"), "why": "-PrefPath (Unified layout)", "inis": []}]}]}
        with mock.patch.object(common, "vpx_running", return_value=False), mock.patch.object(app.subprocess, "Popen") as run:
            app.play(st, str(table))
            self.assertEqual(run.call_args[0][0], [str(root / "VPinballX_BGFX64.exe"), "-PrefPath", str(root / "Settings" / "10.9"),
                                                   "-minimized", "-play", str(table)])
            with self.assertRaises(ValueError):
                app.play(st, "C:/Windows/notepad.exe")
        with mock.patch.object(common, "vpx_running", return_value=True):
            with self.assertRaisesRegex(ValueError, "already running"):
                app.play(st, str(table))


class Premium(unittest.TestCase):
    def test_note_when_listed_before_le(self):
        entries = [{"maker": "Stern SPIKE 2", "name": "Godzilla", "edition": e, "version": "1.17.0",
                    "url": "https://x/le.zip", "page": "p"} for e in ("Premium", "LE")]
        self.assertIn("Same software", row(catalog.build(SUPPORTED, entries), "Godzilla", "Premium")["note"])


class Network(unittest.TestCase):
    def test_paths(self):
        self.assertEqual(installer.normal('"//nas/Archive/VPMU/STERN/"'), r"\\nas\Archive\VPMU\STERN")
        self.assertEqual(installer.unc_parts(r"\\nas\Archive\_new"), ["nas", "Archive", "_new"])
        self.assertEqual(installer.unc_parent(r"\\nas\Archive\_new"), r"\\nas\Archive")
        self.assertEqual(installer.unc_parent(r"\\nas\Archive"), r"\\nas")
        self.assertEqual(installer.unc_parent(r"\\nas"), "")
        with mock.patch.object(installer, "server_shares", return_value=["Archive"]):
            got = installer.browse(r"\\nas", [])
        self.assertEqual(got["dirs"], [{"name": "Archive", "path": r"\\nas\Archive"}])
        self.assertIn("cannot be opened", installer.browse(r"\\nas\nothing\here", [])["error"])

    def test_database_address(self):
        unc = __import__("pathlib").PureWindowsPath(r"\\nas\Pin Ball\PUPDatabase.db")
        self.assertEqual(common.sqlite_uri(unc, "ro"), "file:////nas/Pin%20Ball/PUPDatabase.db?mode=ro")
        sqlite3.connect(common.sqlite_uri(TMP / "uri test.db", "rwc"), uri=True).close()
        self.assertTrue((TMP / "uri test.db").is_file())


class Expected(unittest.TestCase):
    def test_own_copies_are_not_a_problem(self):
        checks = [{"id": "shadow"}, {"id": "enable"}]
        same = [{"version": "1.4.3"}, {"version": "1.4.3"}]
        self.assertEqual(app.expected_removed(checks, same), [{"id": "enable"}])
        self.assertEqual(app.expected_removed(checks, [{"version": "1.4.3"}, {"version": "1.4.2"}]), checks)
        self.assertEqual(app.expected_removed(checks, same[:1]), checks)


class Folders(unittest.TestCase):
    def test_downloads_are_not_in_data(self):
        self.assertEqual(common.DOWNLOADS, common.DATA.parent / "downloads")
        old = common.DATA / "downloads"
        for f in ("software/big.raw.zip", "software/ready/jaws_102/jaws_102.zip", "vpmu/setup.exe"):
            (old / f).parent.mkdir(parents=True, exist_ok=True)
            (old / f).write_bytes(b"x")
        common.tidy_old_downloads()
        self.assertTrue((common.DOWNLOADS / "big.raw.zip").is_file())
        self.assertTrue((common.ROMS / "jaws_102" / "jaws_102.zip").is_file())
        self.assertFalse(old.exists())


class FindPopper(unittest.TestCase):
    def test_the_database_in_use_is_found(self):
        live, backup, old = TMP / "a" / "PinUPSystem", TMP / "b" / "backup", TMP / "c" / "PinUPSystem"
        for n, d in enumerate((old, live, backup)):
            d.mkdir(parents=True, exist_ok=True)
            (d / "PUPDatabase.db").write_bytes(b"x")
            os.utime(d / "PUPDatabase.db", (1000 + n * 100, 1000 + n * 100))
        paths = [str(d / "PUPDatabase.db") for d in (backup, old, live)]
        self.assertEqual(popper.find_database(paths), live / "PUPDatabase.db")
        self.assertIsNone(popper.find_database([]))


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
                mock.patch.object(makers, "read_all", return_value=([], [], [])):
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
        # Haggis Pinball (Fathom Revisited, new in VPMU 1.4.6) has no maker page known to the app yet
        self.assertEqual([r["name"] for r in rows if not r["page"]], ["Fathom Revisited"])


class MakerFiles(unittest.TestCase):
    def test_each_maker_shows_only_its_files(self):
        self.assertEqual(makers.maker_files("Barrels of Fun"), [".fun", ".zip"])
        self.assertEqual(makers.maker_files("American Pinball"), [".pkg"])
        self.assertEqual(makers.maker_files("A maker nobody lists"), ["*"])
        d = Path(tempfile.mkdtemp(dir=TMP))
        for n in ("winchester.fun", "BOF_WMH_20261112.zip", "notes.txt", "Winchester.vpx", "pic.png"):
            (d / n).write_bytes(b"x")
        (d / "sub").mkdir()
        got = installer.browse(str(d), makers.maker_files("Barrels of Fun"))
        self.assertEqual(sorted(f["name"] for f in got["files"]), ["BOF_WMH_20261112.zip", "winchester.fun"])
        self.assertEqual([x["name"] for x in got["dirs"]], ["sub"])  # folders are always listed
        self.assertEqual(len(installer.browse(str(d), ["*"])["files"]), 5)
        self.assertTrue(makers.has_ending("hpa14.IMG.GZ", [".img.gz"]) and not makers.has_ending("a.txt", [".fun"]))

    def test_plan_refuses_a_picture_as_software(self):
        d = Path(tempfile.mkdtemp(dir=TMP))
        pic = d / "winchester.png"
        pic.write_bytes(b"x")
        rows = [{"id": "w", "mark_id": "w", "maker": "Barrels of Fun", "name": "Winchester Mystery House", "edition": "",
                 "sets": [{"set": "winchester_261112", "version": "2026.11.12"}], "mods": [], "keys": 0}]
        plan = installer.plan({"game": "w", "software": str(pic)}, rows, str(d / "Tables"), "")
        self.assertTrue(any("not Barrels of Fun's software" in x for x in plan["problems"]), plan["problems"])


class ResultLines(unittest.TestCase):
    def test_each_item_says_success_or_failed(self):
        d = Path(tempfile.mkdtemp(dir=TMP))
        folder = d / "T"
        (folder).mkdir()
        table = folder / "T.vpx"
        table.write_bytes(b"x")
        built = d / "built"
        p = {"ok": True, "folder": str(folder), "table": str(table), "root": "", "base": str(table), "software": [], "download": "",
             "set": "abc_1", "sets": ["abc_1"], "wanted": "", "rom": "", "popper": True, "game": "Game", "files": [], "name": "T",
             "anyway": False, "foreign": False}
        zipfile.ZipFile(d / "abc_1.zip", "w").close()
        p["rom"] = str(d / "abc_1.zip")
        with mock.patch.object(popper, "add_game", side_effect=common.Blocked("Popper has no games folder for it")):
            out = installer.run(p, "", lambda *a: None, threading.Event(), None, d / "x.db", set(), "", None, [])
        lines = out.split("\n")
        self.assertEqual(lines[0], "Game:")
        self.assertTrue(all(x.startswith(("SUCCESS: ", "FAILED: ")) for x in lines[1:]), lines)
        self.assertTrue(any(x.startswith("SUCCESS: ") and "ROM set" in x for x in lines), lines)
        self.assertTrue(any(x.startswith("FAILED: Not added to Popper") for x in lines), lines)


class PopperFolders(unittest.TestCase):
    def test_inside_and_message(self):
        self.assertEqual(popper._inside("C:\\Pin\\Tables\\Jaws\\Jaws.vpx", "c:\\pin\\tables"), "Jaws\\Jaws.vpx")
        self.assertEqual(popper._inside("D:\\Other\\Jaws.vpx", "C:\\Pin\\Tables"), "")
        db = TMP / "PUPDatabase-msg.db"
        emulator_db(db)
        con = sqlite3.connect(db)
        con.execute("UPDATE Emulators SET DirGames = 'C:\\Pin\\Tables'")
        con.commit()
        with self.assertRaises(common.Blocked) as ctx:
            popper.emulator_for(con, "\\\\nas\\Archive\\T\\T.vpx", "")
        con.close()
        self.assertIn("is not inside any games folder", str(ctx.exception))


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


class Restart(unittest.TestCase):
    def test_button(self):
        script = selfupdate.restart_script(Path("C:/My Apps/vpmu"), 1234, 5555)
        self.assertIn('run_manager.bat" --no-browser --port 5555', script)
        self.assertIn('PID eq 1234', script)
        st = app.State()
        with mock.patch.object(selfupdate, "run", return_value="up to date"), mock.patch.object(selfupdate, "restart") as go:
            with mock.patch.object(selfupdate, "staged", return_value=False):
                self.assertEqual(app.update_app(st, 1), "up to date")
            go.assert_not_called()
            with mock.patch.object(selfupdate, "staged", return_value=True), mock.patch.object(common, "WINDOWS", True), \
                    mock.patch.object(app.threading, "Timer"):
                self.assertIn("restarts", app.update_app(st, 1))
            go.assert_called_once_with(1)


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

class CancelAndStartDelay(unittest.TestCase):
    """The user's report: Cancel did nothing during the check at start. A check stops at its next step, keeping what
    the last check found; the start waits a few seconds first (a setting), and Cancel then skips the check."""

    def setUp(self):
        common.DATA.mkdir(parents=True, exist_ok=True)
        self.addCleanup(common.save_json, "settings.json", {})

    def wait(self, st):
        for _ in range(200):
            if not st.job["running"]:
                return
            time.sleep(0.02)
        self.fail("the job did not stop")

    def test_cancel_stops_a_check_at_its_next_step(self):
        st = app.State()
        st.data = {"rows": ["kept"]}
        reached = threading.Event()

        def scan(progress):
            reached.set()
            for _ in range(500):
                progress("Searching the drives", -1)
                time.sleep(0.01)
            return {"installs": [], "loose_inis": [], "popper": []}

        with mock.patch.object(vpx, "cached_scan", return_value=None), mock.patch.object(vpx, "scan", scan):
            st.start("Checking", lambda: app.check(st, install=False))
            reached.wait(2)
            st.cancel.set()
            self.wait(st)
        self.assertEqual(st.job["error"], "")
        self.assertIn("Cancelled", st.job["done"])
        self.assertEqual(st.data, {"rows": ["kept"]})  # nothing half done replaces the last check

    def test_the_start_waits_and_cancel_skips_the_check(self):
        common.save_json("settings.json", {"start_delay": "1"})
        st = app.State()
        with mock.patch.object(app, "check") as check:
            st.start("Checking", lambda: app.start_work(st, 0, False))
            time.sleep(0.3)
            self.assertIn("Starting the check in", st.job["text"])
            st.cancel.set()
            self.wait(st)
        check.assert_not_called()
        self.assertIn("Cancelled", st.job["done"])
        common.save_json("settings.json", {"start_delay": "0"})
        with mock.patch.object(app, "check", return_value="") as check, mock.patch.object(vpmu, "installed", return_value=True):
            began = time.time()
            app.start_work(app.State(), 0, False)
        check.assert_called_once()
        self.assertLess(time.time() - began, 0.5)


class WorkspaceFolder(unittest.TestCase):
    """The user's rule: Setup flags the workspace only for a problem with the folder itself (not there, not readable),
    never for what its files are for (that is a table matter, listed on What's new)."""

    def test_only_the_folder_itself_is_flagged(self):
        self.addCleanup(common.save_json, "settings.json", {})
        common.save_json("settings.json", {})
        self.assertEqual(app.workspace_state()["problem"], "")  # none set: nothing to flag
        folder = Path(tempfile.mkdtemp(dir=TMP))
        (folder / "james_bond_le-1_06_0.raw.zip").write_bytes(b"x")
        common.save_json("settings.json", {"workspace": str(folder)})
        self.assertEqual(app.workspace_state(), {"path": str(folder), "problem": ""})
        common.save_json("settings.json", {"workspace": str(folder / "gone")})
        self.assertIn("cannot be reached", app.workspace_state()["problem"])


class OverTheNetwork(unittest.TestCase):
    """The user's report: started from the cabinet's folder on another PC, the app showed the cabinet's VPX twice
    (C:\\vPinball\\VPinballX and \\\\ARCADE-PIN\\vPinball\\VPinballX) and called Popper's correct launch script
    wrong. Two settings name the cabinet's folder on the cabinet and over the network."""

    def setUp(self):
        common.DATA.mkdir(parents=True, exist_ok=True)
        common.save_json("settings.json", {"cabinet_local": "C:\\vPinball", "cabinet_network": "\\\\ARCADE-PIN\\vPinball\\"})
        self.addCleanup(common.save_json, "settings.json", {})

    def at(self, app_dir):
        patch = mock.patch.object(common, "APP_DIR", PureWindowsPath(app_dir))
        patch.start()
        self.addCleanup(patch.stop)

    def test_where_it_runs_and_the_two_forms(self):
        self.at("C:\\vPinball\\vpmumanager")
        self.assertFalse(common.on_network())
        self.assertEqual(common.to_here("C:\\vPinball\\VPinballX"), "C:\\vPinball\\VPinballX")
        self.assertEqual(common.mode_file("scan.json"), "scan.json")
        self.at("\\\\arcade-pin\\VPINBALL\\vpmumanager")
        self.assertTrue(common.on_network())
        self.assertEqual(common.to_here("C:\\vPinball\\VPinballX\\Tables"), "\\\\ARCADE-PIN\\vPinball\\VPinballX\\Tables")
        self.assertEqual(common.to_cabinet("\\\\ARCADE-PIN\\vPinball\\VPinballX\\VPinballX_BGFX64.exe"),
                         "C:\\vPinball\\VPinballX\\VPinballX_BGFX64.exe")
        self.assertEqual(common.to_here("D:\\Other"), "D:\\Other")
        self.assertEqual(common.mode_file("last-check.json"), "last-check-network.json")
        self.assertTrue(common.same_place("C:\\vPinball\\VPinballX", "\\\\ARCADE-PIN\\vPinball\\VPinballX"))
        self.assertFalse(common.same_place("C:\\vPinballX", "\\\\ARCADE-PIN\\vPinball"))
        self.assertEqual(vpx._key("C:\\vPinball\\VPinballX"), vpx._key("\\\\ARCADE-PIN\\vPinball\\VPinballX"))
        with self.assertRaises(ValueError):
            app.play(app.State(), "x")
        common.save_json("settings.json", {})  # not filled in: always on the cabinet, as before
        self.assertFalse(common.on_network())

    def test_popper_gets_the_cabinets_paths(self):
        self.at("\\\\ARCADE-PIN\\vPinball\\vpmumanager")
        inst = {"dir": "\\\\ARCADE-PIN\\vPinball\\VPinballX", "targets": [
            {"user": "\\\\ARCADE-PIN\\vPinball\\VPinballX\\Settings\\10.9", "why": "-PrefPath (Unified layout)", "inis": []}]}
        layout = popper.layout_for(inst, "\\\\ARCADE-PIN\\vPinball\\VPinballX\\Tables")
        self.assertEqual((layout.root, layout.pref_path, layout.tables),
                         ("C:\\vPinball\\VPinballX", "C:\\vPinball\\VPinballX\\Settings\\10.9", "C:\\vPinball\\VPinballX\\Tables"))


def zipped(path):
    """A real (tiny) ROM set ZIP at ``path``."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("rom.bin", b"set")
    return path


class Install(unittest.TestCase):
    """Install a new table: the plan for what the user has, then the run (VPMU's builder stood in for)."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(dir=TMP))
        self.root = self.dir / "Tables"
        self.root.mkdir()
        self.rows = catalog.build(SUPPORTED, makers.parse_stern(STERN))
        common.DATA.mkdir(parents=True, exist_ok=True)
        common.save_json("settings.json", {"download_folder": str(self.dir / "dl")})
        self.addCleanup(common.save_json, "settings.json", {})
        self.gz = row(self.rows, "Godzilla", "LE")["id"]
        # each test has its own app roms folder: a set one test keeps there is not a "built before" set for the next
        patch = mock.patch.object(common, "ROMS", self.dir / "approms")
        patch.start()
        self.addCleanup(patch.stop)

    def table(self, folder, name="Godzilla (Stern 2021)", rom="godzilla_117h"):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{name}.vpx").write_bytes(b"x")
        (folder / f"{name}.vbs").write_text(f'cGameName = "{rom}"')
        return folder / f"{name}.vpx"

    def plan(self, **want):
        return installer.plan(want, self.rows, str(self.root), "")

    def go(self, p, made="godzilla_117h"):
        def build(sources, key, parts, progress, cancel, target, out):
            (out / f"{made}.zip").write_bytes(b"set")

        with mock.patch.object(vpmu, "build_set", build):
            return installer.run(p, "", lambda *a: None, threading.Event(), None, None, set(), "")

    def test_folder_must_be_a_known_tables_folder(self):
        vpx_file = self.table(self.dir / "Downloads")
        other = self.dir / "elsewhere"
        p = installer.plan({"vpx": str(vpx_file), "target": str(other)}, self.rows, str(self.root), "",
                           known_tables=[str(self.root)])
        self.assertFalse(p["ok"])
        self.assertIn("is not inside a Tables folder VPX uses", p["problems"][0])
        # inside the known folder: fine; and with no known_tables given, nothing is checked (old callers)
        inside = self.root / "Godzilla (Stern 2021)"
        p = installer.plan({"vpx": str(vpx_file), "target": str(inside)}, self.rows, str(self.root), "",
                           known_tables=[str(self.root)])
        self.assertTrue(p["ok"], p["problems"])
        p = installer.plan({"vpx": str(vpx_file), "target": str(other)}, self.rows, str(self.root), "")
        self.assertTrue(p["ok"], p["problems"])

    def test_barrels_of_fun_zip_is_unpacked(self):
        archive_ = self.dir / "BOF_WMH_20261112.zip"
        with zipfile.ZipFile(archive_, "w") as z:
            z.writestr("winchester.fun", b"game")
        out = installer.bof_update(archive_, self.dir / "out")
        self.assertEqual((out.name, out.read_bytes()), ("winchester.fun", b"game"))
        self.assertIsNone(installer.bof_update(self.dir / "gz.raw.zip", self.dir / "out"))

    def test_a_chosen_table_name(self):
        vpx_file = self.table(self.dir / "Downloads")
        software = self.dir / "gz.raw.zip"
        software.write_bytes(b"x")
        p = self.plan(vpx=str(vpx_file), software=str(software))
        self.assertEqual(p["name"], "Godzilla (Stern 2021)")  # suggested
        p = self.plan(vpx=str(vpx_file), software=str(software), name="Godzilla Premium.vpx")
        folder = self.root / "Godzilla Premium"
        self.assertEqual((p["ok"], p["name"], p["folder"]), (True, "Godzilla Premium", str(folder)), p["problems"])
        self.assertIn("Add the table to PinUP Popper as Godzilla Premium",
                      installer.plan(dict(vpx=str(vpx_file), software=str(software), name="Godzilla Premium"),
                                     self.rows, str(self.root), "popper.db")["steps"])
        self.go(p)
        self.assertEqual(sorted(f.name for f in folder.iterdir() if f.is_file()),
                         ["Godzilla Premium.vbs", "Godzilla Premium.vpx"])
        self.assertTrue(vpx_file.is_file())
        # already in its folder: nothing is renamed there
        p = self.plan(vpx=str(folder / "Godzilla Premium.vpx"), software=str(software), name="Other")
        self.assertEqual((p["folder"], p["file"], p["name"]), (str(folder), "Godzilla Premium.vpx", "Other"))
        for bad in ("a/b", "x?", "CON", "dot."):
            self.assertFalse(self.plan(vpx=str(vpx_file), software=str(software), name=bad)["ok"], bad)

    def test_from_a_table_file_and_a_download(self):
        vpx_file = self.table(self.dir / "Downloads")
        software = self.dir / "gz.raw.zip"
        software.write_bytes(b"x")
        p = self.plan(vpx=str(vpx_file), software=str(software))
        self.assertTrue(p["ok"], p["problems"])
        folder = self.root / "Godzilla (Stern 2021)"
        self.assertEqual((p["folder"], p["set"]), (str(folder), "godzilla_117h"))
        self.go(p)
        self.assertTrue((folder / "pinmame" / "roms" / "godzilla_117h.zip").is_file())
        self.assertTrue((folder / "Godzilla (Stern 2021).vbs").is_file())
        self.assertTrue(vpx_file.is_file() and software.is_file())  # copied, never moved or removed

    def test_no_download_starts_without_room_for_it_and_the_build(self):
        """The user's report: Batman 66's 7.5 GB card image was downloaded onto C:, then VPMU's builder stopped: "The
        set needs 5843 MB; C:\\ has 5307 MB free". The user's rule: before any download, the drive needs room for the
        download and what is unpacked and built from it, with at least 10% to spare."""
        vpx_file = self.table(self.dir / "Downloads")
        p = {**self.plan(vpx=str(vpx_file), game=self.gz), "download": "https://example.com/gz.raw.zip"}
        size = 7_500_000_000
        free = lambda gb_free: mock.patch.object(common, "free_space", return_value=(int(gb_free * 1e9), "C:\\"))  # noqa: E731
        fetched = mock.Mock()
        with mock.patch.object(common, "final_name", return_value="gz.raw.zip"), \
                mock.patch.object(common, "remote_size", return_value=size), mock.patch.object(common, "download", fetched):
            with free(16.4), self.assertRaises(common.Blocked) as said:  # 15 GB needed, 16.5 with 10% to spare
                self.go(p)
            fetched.assert_not_called()  # nothing fetched
            self.assertIn("Not enough free space on C:\\", str(said.exception))
            self.assertIn("16.5 GB with 10% to spare", str(said.exception))
            self.assertIn("Maker downloads", str(said.exception))  # what to do about it
        # the download already there (the user's second try): building from it still needs its room
        dl = installer.download_folder() / "gz.raw.zip"
        dl.parent.mkdir(parents=True, exist_ok=True)
        dl.write_bytes(b"x" * 1000)
        with mock.patch.object(common, "final_name", return_value="gz.raw.zip"), free(0.000001), \
                self.assertRaises(common.Blocked) as said:
            self.go(p)
        self.assertIn("building", str(said.exception))
        self.assertIn("not downloaded again", str(said.exception))
        with mock.patch.object(common, "final_name", return_value="gz.raw.zip"):
            self.go(p)  # with the room there, it goes on
        self.assertTrue((self.root / "Godzilla (Stern 2021)" / "pinmame" / "roms" / "godzilla_117h.zip").is_file())

    def test_download_itself_stops_before_writing_when_the_server_gave_no_size_early(self):
        """A server that answers no size to the early question (remote_size 0): download() reads it from the
        download's own first answer and stops before a byte is written, counting the unpacking too."""
        class Answer(io.BytesIO):
            headers = {"Content-Length": "7500000000", "Content-Type": "application/zip"}
            status = 200
            def geturl(self): return "https://example.com/big.zip"
        dest = self.dir / "dl" / "big.zip"
        with mock.patch.object(common.urllib.request, "urlopen", return_value=Answer(b"")), \
                mock.patch.object(common, "verified_context", return_value=None), \
                mock.patch.object(common, "free_space", return_value=(10_000_000_000, "C:\\")), \
                self.assertRaises(common.Blocked) as said:
            common.download("https://example.com/big.zip", dest, unpacked=1.0)
        self.assertIn("and unpacking it", str(said.exception))
        self.assertFalse(dest.exists() or dest.with_name("big.zip.part").exists())

    def test_batman_66_sle_table_plays_from_the_le_set(self):
        """The user's report: a Batman 66 SLE table asks for bm66_114s; VPMU's builder makes bm66_114h from Stern's card,
        and the install stopped ("The files gave bm66_114h, and this table needs bm66_114s"). VPMU 1.4.6 plays the SLE
        from the LE's files (spike2.c: "#define rom_bm66_114s rom_bm66_114h", spike2_find_set takes the parent's zip
        or folder, and bm66_114h_tv), so the LE's set goes in as it is: no rename, no script change, no tick box."""
        folder = self.root / "Batman 66 SLE (Stern2016)"
        vpx_file = self.table(folder, "Batman66_1.2.24", rom="bm66_114s")
        software = self.dir / "batman-1_14_0.Release.8G.sdcard.raw.zip"
        software.write_bytes(b"x")
        p = self.plan(vpx=str(vpx_file), software=str(software), folder=str(folder))
        self.assertTrue(p["ok"], p["problems"])
        self.assertEqual(p["wanted"], "bm66_114s")
        self.assertTrue(any("Build the ROM set bm66_114h" in s and "bm66_114s" in s for s in p["steps"]), p["steps"])
        self.assertFalse(any("Change the table's script" in s for s in p["steps"]))

        def build(sources, key, parts, progress, cancel, target, out):
            (out / "bm66_114h.zip").write_bytes(b"set")
            (out / "bm66_114h_tv").mkdir()
        with mock.patch.object(vpmu, "build_set", build):
            said = installer.run(p, "", lambda *a: None, threading.Event(), None, None, set(), "")
        roms = folder / "pinmame" / "roms"
        self.assertTrue((roms / "bm66_114h.zip").is_file() and (roms / "bm66_114h_tv").is_dir())
        self.assertFalse((roms / "bm66_114s.zip").exists())  # not renamed: VPMU finds the LE's
        self.assertFalse((folder / "Batman66_1.2.24.vbs").read_text().count("bm66_114h"))  # script untouched
        self.assertIn("plays from bm66_114h's files", said)
        # on Tables: the table counts as installed, not "needs the ROM set" or "asks for a set you do not have"
        found = tables.find_tables([self.root], {s["set"] for s in SUPPORTED})
        out = tables.audit(self.rows, found, {}, None, {})
        flags = row(out, "Batman 66", "LE")["flags"]
        self.assertIn("installed", flags)
        self.assertNotIn("problem", flags)
        self.assertNotIn("needs_rom", flags)
        # VPMU's own check listing only the LE's set: the same
        self.assertIn("installed", row(tables.audit(self.rows, found, {"bm66_114h": {"status": "Ready", "where": "roms folder"}}, None, {}), "Batman 66", "LE")["flags"])

    def test_check_space_wants_ten_percent_more(self):
        with mock.patch.object(common, "free_space", return_value=(1100, "D:\\")):
            common.check_space(Path("x"), 1000, "a file")  # exactly 10% more: fine
            self.assertRaises(common.Blocked, common.check_space, Path("x"), 1001, "a file")
        self.assertEqual(common.free_space(TMP / "not" / "made" / "yet")[0], shutil.disk_usage(TMP).free)

    def test_extra_download(self):
        rows = catalog.build(SUPPORTED, [])
        game = next(r for r in rows if r["name"] == "Evil Dead")["id"]
        (self.dir / "x.ed").write_bytes(b"x")
        want = {"game": game, "software": str(self.dir / "x.ed")}
        p = installer.plan(want, rows, str(self.root), "")
        self.assertEqual((p["ok"], p["part_allowed"]), (False, False), p["problems"])
        self.assertIn("2022.3.6f1", p["part"])
        common.set_setting("fetch_parts", "yes")
        p = installer.plan(want, rows, str(self.root), "")
        self.assertTrue(p["ok"], p["problems"])
        self.assertTrue(any("VPMU downloads Unity" in s for s in p["steps"]))

    def test_another_version_anyway(self):
        folder = self.root / "Godzilla"
        self.table(folder, "Godzilla")
        (self.dir / "gz.zip").write_bytes(b"x")
        (self.dir / "gz2.zip").write_bytes(b"x")
        two = self.plan(folder=str(folder), software=f"{self.dir / 'gz.zip'};{self.dir / 'gz2.zip'}")
        self.assertIn("built from one file", " ".join(two["problems"]))
        p = self.plan(folder=str(folder), software=str(self.dir / "gz.zip"), anyway="yes")
        said = self.go(p, made="godzilla_116h")
        self.assertIn("now uses godzilla_116h", said)
        self.assertIn('cGameName = "godzilla_116h"', (folder / "Godzilla.vbs").read_text())
        self.assertTrue((folder / "pinmame" / "roms" / "godzilla_116h.zip").is_file())

    def test_wrong_version_built_is_not_put_in(self):
        folder = self.root / "Godzilla"
        self.table(folder, "Godzilla")
        (self.dir / "gz.zip").write_bytes(b"x")
        p = self.plan(folder=str(folder), software=str(self.dir / "gz.zip"))
        with self.assertRaisesRegex(common.Blocked, "needs godzilla_117h"):
            self.go(p, "godzilla_116h")
        self.assertEqual(installer.sets_in(folder / "pinmame" / "roms"), [])

    def test_from_a_zip_and_a_set(self):
        zipped = self.dir / "Godzilla pack.zip"
        with zipfile.ZipFile(zipped, "w") as z:
            z.writestr("Pack/Godzilla.vpx", b"x")
            z.writestr("Pack/Godzilla.vbs", 'cGameName = "godzilla_117h"')
            z.writestr("Pack/Godzilla.directb2s", b"b")
        rom = self.dir / "godzilla_116h.zip"
        rom.write_bytes(b"x")
        wrong = self.plan(vpx=str(zipped), rom=str(rom))
        self.assertIn("asks for godzilla_117h", " ".join(wrong["problems"]))
        rom = rom.rename(self.dir / "godzilla_117h.zip")
        p = self.plan(vpx=str(zipped), rom=str(rom))
        self.assertTrue(p["ok"], p["problems"])
        self.go(p)
        folder = self.root / "Godzilla"
        self.assertTrue((folder / "Godzilla.directb2s").is_file() and (folder / "pinmame" / "roms" / rom.name).is_file())

    def test_the_table_decides_the_edition(self):
        folder = self.root / "Deadpool"
        self.table(folder, "Deadpool", "dpool_116")
        le = row(self.rows, "Deadpool", "LE")["id"]
        pro = row(self.rows, "Deadpool", "Pro")["id"]
        p = self.plan(game=le, folder=str(folder))
        self.assertEqual((p["game_id"], p["set"]), (pro, "dpool_116"), p["problems"])
        self.assertIn("runs Deadpool Pro (dpool_116), not Deadpool LE", p["steps"][0])
        self.assertNotIn("not Deadpool", " ".join(p["problems"]))

    def test_edited_folder_and_no_popper(self):
        vpx_file = self.table(self.dir / "Downloads")
        other = self.dir / "Elsewhere" / "My Godzilla"
        rom = self.dir / "godzilla_117h.zip"
        rom.write_bytes(b"x")
        p = installer.plan({"vpx": str(vpx_file), "rom": str(rom), "target": str(other), "popper": "no"}, self.rows,
                           str(self.root), "C:/PUPDatabase.db")
        self.assertEqual((p["folder"], p["popper"]), (str(other), False))
        self.assertNotIn("Add the table to PinUP Popper", p["steps"])
        with mock.patch.object(installer.popper, "add_game") as add:
            installer.run(p, "", lambda *a: None, threading.Event(), None, Path("db"), set(), "")
        add.assert_not_called()
        self.assertTrue((other / "pinmame" / "roms" / "godzilla_117h.zip").is_file())
        self.assertTrue((other / vpx_file.name).is_file())
        yes = installer.plan({"vpx": str(vpx_file), "rom": str(rom)}, self.rows, str(self.root), "C:/PUPDatabase.db")
        self.assertTrue(yes["popper"] and any(s.startswith("Add the table to PinUP Popper") for s in yes["steps"]))

    def test_an_existing_folder_is_kept(self):
        folder = self.root / "Ghostbusters LE (Stern 2016)"
        vpx_file = self.table(folder, "Ghostbusters LE (Stern 2016) VPW 1.0", "gbust_117h")
        rows = catalog.build(SUPPORTED + catalog.SPIKE1, [])
        rom = self.dir / "gbust_117h.zip"
        rom.write_bytes(b"x")
        look = lambda f: installer.plan({"vpx": str(f), "rom": str(rom)}, rows, str(self.root), "")  # noqa: E731
        self.assertEqual(look(vpx_file)["folder"], str(folder))  # the table file is in its folder already
        copy = self.table(self.dir / "Downloads", "Ghostbusters LE (Stern 2016) VPW 1.0", "gbust_117h")
        self.assertEqual(look(copy)["folder"], str(folder))  # a downloaded copy of a table that has a folder

    def test_what_stands_in_the_way(self):
        self.assertIn("Choose the game", " ".join(self.plan()["problems"]))
        other = self.table(self.dir / "o", "Other", "mm_109c")
        self.assertIn("not a VPMU table", " ".join(self.plan(vpx=str(other))["problems"]))
        halloween = row(self.rows, "Halloween")["id"]
        (self.dir / "h.pkg").write_bytes(b"x")
        said = " ".join(self.plan(game=halloween, software=str(self.dir / "h.pkg"))["problems"])
        self.assertIn("key", said)
        self.assertIn("Unity", said)
        looney = self.plan(game=row(self.rows, "Looney Tunes")["id"])
        self.assertIn("no direct download", " ".join(looney["problems"]))
        # a maker's page that could not be read just now says that, not that the maker has no download at all
        unread_rows = catalog.build(SUPPORTED, [], unread=["Spooky Pinball"])
        said = " ".join(installer.plan({"game": row(unread_rows, "Looney Tunes")["id"]}, unread_rows, str(self.root), "")["problems"])
        self.assertIn("could not be read just now", said)
        self.assertIn("Refresh All", said)

    def test_a_set_built_before_is_found(self):
        """The user's report: everything looked done, but the built set never reached the table's folder. A set left
        in the download folder's ready folder or kept in the app's roms folder is found; a .part is not."""
        ready = self.dir / "dl" / "ready" / "godzilla_117h"
        ready.mkdir(parents=True)
        zipped(ready / "godzilla_117h.zip")
        (self.dir / "dl" / "ready" / "dpool_116.zip.part").write_bytes(b"half")
        (self.dir / "dl" / "ready" / "ehoh_113h.zip").write_bytes(b"not a zip: a build that stopped half way")
        folder_set = common.ROMS / "jpark_116h" / "jpark_116h"  # a set kept as a folder of ROM files
        folder_set.mkdir(parents=True)
        (folder_set / "jp.bin").write_bytes(b"r")
        index = installer.built_index()
        self.assertEqual(installer.built_set(["godzilla_117h"], index), ready / "godzilla_117h.zip")
        self.assertEqual(installer.built_set(["jpark_116h"], index), folder_set)
        self.assertIsNone(installer.built_set(["dpool_116"], index))
        self.assertIsNone(installer.built_set(["ehoh_113h"], index))  # a broken set is not offered
        zipped(self.dir / "dl" / "bm66_114h.zip")  # the same card: bm66_114s plays from it
        self.assertEqual(installer.built_set(["bm66_114s"]).name, "bm66_114h.zip")

    def test_the_plan_uses_a_set_built_before_and_moves_it_in(self):
        folder = self.root / "Godzilla (Stern 2021)"
        self.table(folder)
        ready = self.dir / "dl" / "ready" / "godzilla_117h"
        ready.mkdir(parents=True)
        zipped(ready / "godzilla_117h.zip")
        p = self.plan(game=self.gz, folder=str(folder))
        self.assertTrue(p["ok"], p["problems"])
        self.assertEqual((p["rom"], p["download"], p["software"]), (str(ready / "godzilla_117h.zip"), "", []))
        self.assertTrue(any("already built" in s for s in p["steps"]), p["steps"])
        again = self.plan(game=self.gz, folder=str(folder), rebuild="yes")  # Rebuild the ROM set: not the built one
        self.assertEqual(again["rom"], "")
        self.assertFalse(any("already built" in s for s in again["steps"]), again["steps"])
        said = self.go(p)
        self.assertTrue((folder / "pinmame" / "roms" / "godzilla_117h.zip").is_file(), said)
        self.assertFalse((self.dir / "dl" / "ready" / "godzilla_117h").exists())  # the leftover is cleared
        common.save_json("settings.json", {"download_folder": str(self.dir / "dl"), "look_for_built": "no"})
        ready.mkdir(parents=True)
        zipped(ready / "godzilla_117h.zip")
        shutil.rmtree(folder / "pinmame")
        self.assertEqual(self.plan(game=self.gz, folder=str(folder))["rom"], "")  # switched off: not used

    def test_tables_say_a_set_was_built_before_and_put_it_in(self):
        folder = self.root / "Godzilla (Stern 2021)"
        self.table(folder)
        (folder / "pinmame" / "roms").mkdir(parents=True)
        kept = common.ROMS / "godzilla_117h"
        kept.mkdir(parents=True)
        zipped(kept / "godzilla_117h.zip")
        st = app.State()
        st.data = {"rows": self.rows, "tables": tables.find_tables([self.root], {s["set"] for s in SUPPORTED}),
                   "sets": {}, "folders": [], "files": []}
        gz = row(app.audited(st), "Godzilla", "LE")
        self.assertIn("rom_built", gz["flags"])
        self.assertNotIn("needs_rom", gz["flags"])  # one chip
        self.assertEqual(gz["leftover"][0]["source"], str(kept / "godzilla_117h.zip"))
        self.assertTrue(any("already built" in i for i in gz["issues"]), gz["issues"])
        self.assertFalse(any(i.startswith("The table needs the ROM set") for i in gz["issues"]))
        with mock.patch.object(app, "check", lambda *a, **k: ""), mock.patch.object(app, "primary", lambda st: None):
            said = app.use_built(st, self.gz)
        self.assertTrue((folder / "pinmame" / "roms" / "godzilla_117h.zip").is_file(), said)
        self.assertTrue((kept / "godzilla_117h.zip").is_file())  # the app's own roms folder keeps its copy
        st.data["tables"] = tables.find_tables([self.root], {s["set"] for s in SUPPORTED})
        self.assertNotIn("leftover", row(app.audited(st), "Godzilla", "LE"))

    def test_no_table_yet_keeps_the_set(self):
        p = self.plan(game=self.gz)
        self.assertTrue(p["ok"], p["problems"])
        self.assertEqual(p["folder"], "")
        with mock.patch.object(common, "final_name", return_value="gz.raw.zip"), \
                mock.patch.object(common, "download", side_effect=lambda u, d, *a, **kw: (d.parent.mkdir(parents=True, exist_ok=True), d.write_bytes(b"x"), d)[-1]):
            said = self.go(p)
        self.assertIn("kept in", said)
        self.assertFalse((self.dir / "dl" / "gz.raw.zip").exists())  # its own download is removed once built
        self.assertTrue((common.ROMS / "godzilla_117h" / "godzilla_117h.zip").is_file())

    def test_set_where_vpmu_does_not_look(self):
        folder = self.root / "Godzilla"
        self.table(folder, "Godzilla")
        (folder / "pinmame" / "roms").mkdir(parents=True)
        found = tables.find_tables([self.root], {s["set"] for s in SUPPORTED})
        have = {"godzilla_117h": {"status": "Ready", "where": "roms folder"}}
        item = row(tables.audit(self.rows, found, have, None, {}), "Godzilla", "LE")
        self.assertIn("problem", item["flags"])
        self.assertEqual(item["misplaced"][0]["set"], "godzilla_117h")
        (folder / "pinmame" / "roms" / "godzilla_117h.zip").write_bytes(b"x")
        found = tables.find_tables([self.root], {s["set"] for s in SUPPORTED})
        self.assertEqual(row(tables.audit(self.rows, found, {}, None, {}), "Godzilla", "LE")["flags"], ["installed"])

    def test_browse(self):
        self.table(self.root / "A")
        got = installer.browse(str(self.root / "A"), [".vpx"])
        self.assertEqual(([f["name"] for f in got["files"]], got["parent"]), (["Godzilla (Stern 2021).vpx"], str(self.root)))
        self.assertEqual(installer.browse(str(self.root / "gone"), [])["path"], str(self.root))


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class SharedRoms(unittest.TestCase):
    def test_a_table_without_its_own_folder_does_not_see_another_tables_set(self):
        rows = [{"id": "x", "name": "Game", "maker": "Stern", "sets": [{"set": "g_100", "version": "1.00"}],
                 "maker_version": "", "support": True, "url": "", "mods": []}]
        tables_ = [{"path": "/T/A/A.vpx", "name": "A", "sets": ["g_100"], "old_script": False, "local": ["g_100"]},
                   {"path": "/T/B/B.vpx", "name": "B", "sets": ["g_100"], "old_script": False, "local": None}]
        for where, flagged in (("A", True), ("A, roms folder", False)):
            row = tables.audit(rows, tables_, {"g_100": {"status": "Ready", "where": where}}, None, {})[0]
            self.assertEqual(flagged, [m["table"] for m in row["misplaced"]] == ["/T/B/B.vpx"], where)
            self.assertEqual(flagged, "installed" not in row["flags"], where)

    def test_saved_scores_follow_the_table_and_a_second_copy_takes_no_space(self):
        with tempfile.TemporaryDirectory() as td:
            shared, own = Path(td) / "VPinMAME", Path(td) / "B" / "pinmame"
            for p in ("roms/g_100.zip", "nvram/g_100.nv", "nvram/g_100/state.bin", "nvram/other.nv", "cfg/g_100.cfg", "alias.txt"):
                (shared / p).parent.mkdir(parents=True, exist_ok=True)
                (shared / p).write_text(p)
            said = installer.carry_saved((shared, shared / "nvram"), own, ["g_100"])
            self.assertEqual(sorted(p.relative_to(own).as_posix() for p in own.rglob("*") if p.is_file()),
                             ["alias.txt", "cfg/g_100.cfg", "nvram/g_100.nv", "nvram/g_100/state.bin"])
            self.assertEqual(len(said), 2)
            (own / "roms").mkdir()
            download = Path(td) / "g_100.zip"
            download.write_bytes((shared / "roms" / "g_100.zip").read_bytes())
            self.assertIn("linked", installer.put_set(download, own / "roms" / "g_100.zip", [shared / "roms"]))
            self.assertTrue(os.path.samefile(own / "roms" / "g_100.zip", shared / "roms" / "g_100.zip"))
            self.assertEqual(installer.put_set(download, own / "roms" / "g_100.zip", []), "")

class News(unittest.TestCase):
    def test_what_changed_since_seen(self):
        def game(mid, name, vpmu_v, maker_v, flags, mine=True):
            return {"mark_id": mid, "name": name, "edition": "LE", "vpmu_version": vpmu_v, "maker_version": maker_v,
                    "your_version": "1.00" if mine else "", "tables": ["/T/x.vpx"] if mine else [], "flags": flags,
                    "issues": ["The table needs the ROM set."], "sets": [{"set": mid + "_" + vpmu_v, "version": vpmu_v}], "mods": []}
        before = [game("a", "Alpha", "1.00", "1.00", ["installed"]), game("b", "Beta", "1.00", "1.00", ["installed"])]
        supported = [{"set": "a_1.00", "title": "Alpha 1.00"}, {"set": "b_1.00", "title": "Beta 1.00"}]
        seen = whatsnew.snapshot(before, supported, "1.4.0")
        self.assertEqual(whatsnew.news(seen, before, supported, "1.4.0", ""), [])
        self.assertEqual(whatsnew.news({}, before, supported, "1.4.0", ""), [])
        after = [game("a", "Alpha", "1.10", "1.20", ["update", "maker_newer"]), before[1], game("c", "Gamma", "1.00", "", [], False)]
        got = whatsnew.news(seen, after, [{"set": "a_1.10", "title": "Alpha 1.10"}, {"set": "a_1.00", "title": "Alpha 1.00"},
                                          {"set": "c_1.00", "title": "Gamma 1.00"}], "1.4.1", "- Alpha: sound fixed\n- Other")
        said = {s["title"]: [i["text"] for i in s["items"]] for s in got}
        self.assertEqual(said["Your tables"], ["Alpha LE: VPMU now supports 1.10 (you have 1.00)",
                                               "Alpha LE: the maker released 1.20; VPMU does not support it yet"])
        self.assertEqual(said["Stopped working"], ["Alpha LE: The table needs the ROM set."])
        self.assertEqual(said["New in VPMU"], ["Alpha 1.10", "Gamma 1.00"])
        owned = {i["text"]: i["owned"] for s in got if s["title"] == "New in VPMU" for i in s["items"]}
        self.assertEqual(owned, {"Alpha 1.10": True, "Gamma 1.00": False})  # a chip on the page, not in the text
        self.assertEqual(said["No longer supported"], ["Beta 1.00"])
        self.assertEqual(said["VPMU"], ["VPMU 1.4.0 is now 1.4.1", "Alpha: sound fixed"])

    def test_mark_read_hides_only_the_ticked_items(self):
        def game(mid, vpmu_v):
            return {"mark_id": mid, "name": mid, "edition": "", "vpmu_version": vpmu_v, "maker_version": "1.00",
                    "your_version": "1.00", "tables": ["/T/x.vpx"], "flags": ["installed"], "issues": [],
                    "sets": [{"set": mid + "_" + vpmu_v, "version": vpmu_v}], "mods": []}
        sup = [{"set": "a_1.00", "title": "A 1.00"}, {"set": "b_1.00", "title": "B 1.00"}]
        seen = whatsnew.snapshot([game("a", "1.00"), game("b", "1.00")], sup, "1.4.0")
        now = [game("a", "1.10"), game("b", "1.10")]
        got = whatsnew.news(seen, now, sup, "1.4.0", "")
        keys = [i["key"] for s in got for i in s["items"]]
        self.assertEqual(keys, ["vpmu:a:1.10", "vpmu:b:1.10"])
        seen = whatsnew.mark_read(seen, ["vpmu:a:1.10", "vpmu:old:9"], got)
        self.assertEqual(seen["read"], ["vpmu:a:1.10"])  # a key not shown any more is dropped
        left = [i["text"] for s in whatsnew.news(seen, now, sup, "1.4.0", "") for i in s["items"]]
        self.assertEqual(left, ["b: VPMU now supports 1.10 (you have 1.00)"])
        newer = [game("a", "1.20"), game("b", "1.10")]  # a newer change to a read item shows again
        self.assertIn("vpmu:a:1.20", [i["key"] for s in whatsnew.news(seen, newer, sup, "1.4.0", "") for i in s["items"]])

    def test_a_table_newly_found_on_vpuniverse(self):
        def game(mid, name, has_vpu, mine):
            return {"mark_id": mid, "name": name, "edition": "", "vpmu_version": "1.00", "maker_version": "1.00",
                    "your_version": "1.00" if mine else "", "tables": ["/T/x.vpx"] if mine else [], "flags": [],
                    "issues": [], "sets": [{"set": mid + "_1.00", "version": "1.00"}], "mods": [],
                    **({"vpuniverse_url": "https://vpuniverse.com/files/file/1-x/", "vpuniverse_title": "X Table"} if has_vpu else {})}
        supported = [{"set": "a_1.00", "title": "A 1.00"}, {"set": "b_1.00", "title": "B 1.00"}]
        before = [game("a", "Alpha", has_vpu=False, mine=False), game("b", "Beta", has_vpu=True, mine=False)]
        seen = whatsnew.snapshot(before, supported, "1.4.0")
        self.assertEqual(seen["vpuniverse"], ["b"])  # Beta already had one; Alpha did not
        self.assertEqual(whatsnew.news(seen, before, supported, "1.4.0", ""), [])  # nothing changed yet
        after_new = [game("a", "Alpha", has_vpu=True, mine=False), before[1]]  # Alpha newly found there
        got = {s["title"]: [i["text"] for i in s["items"]] for s in whatsnew.news(seen, after_new, supported, "1.4.0", "")}
        self.assertEqual(got["On VPUniverse"], ["Alpha: now on VPUniverse (X Table)"])
        after_owned = [game("a", "Alpha", has_vpu=True, mine=True), before[1]]  # already have it: not news
        self.assertNotIn("On VPUniverse", {s["title"] for s in whatsnew.news(seen, after_owned, supported, "1.4.0", "")})

    def test_a_vpuniverse_file_already_matched_gets_updated(self):
        """The VPUniverse tag page carries each file's own version string and post timestamp (confirmed from a
        real saved page); either one changing since last seen means the maker uploaded a new build or edited the
        post, which is exactly what should be flagged -- for a game the user already has installed (most
        actionable) and for one not yet installed (so they know before they ever fetch it)."""
        def game(mid, name, version, posted, mine):
            return {"mark_id": mid, "name": name, "edition": "", "vpmu_version": "1.00", "maker_version": "1.00",
                    "your_version": "1.00" if mine else "", "tables": ["/T/x.vpx"] if mine else [], "flags": [],
                    "issues": [], "sets": [{"set": mid + "_1.00", "version": "1.00"}], "mods": [],
                    "vpuniverse_url": "https://vpuniverse.com/files/file/1-x/", "vpuniverse_title": "X Table",
                    "vpuniverse_version": version, "vpuniverse_posted": posted}
        supported = [{"set": "a_1.00", "title": "A 1.00"}, {"set": "b_1.00", "title": "B 1.00"}]
        before = [game("a", "Alpha", "1.0", "2026-12-01T00:00:00Z", mine=True),
                  game("b", "Beta", "2.0", "2026-12-01T00:00:00Z", mine=False)]
        seen = whatsnew.snapshot(before, supported, "1.4.0")
        self.assertEqual(seen["vpuniverse_files"]["a"], {"version": "1.0", "posted": "2026-12-01T00:00:00Z"})
        self.assertEqual(whatsnew.news(seen, before, supported, "1.4.0", ""), [])  # nothing changed yet

        after = [game("a", "Alpha", "1.1", "2026-12-05T00:00:00Z", mine=True),  # a new version posted
                 game("b", "Beta", "2.0", "2026-12-09T00:00:00Z", mine=False)]  # same version, listing edited
        got = {s["title"]: [i["text"] for i in s["items"]] for s in whatsnew.news(seen, after, supported, "1.4.0", "")}
        # the same version with a later date is an edited listing (VPS's updatedAt), not a new file: no alert
        self.assertEqual(got["VPUniverse file updated"], ["Alpha: the VPUniverse file was updated to 1.1"])
        no_version = [game("a", "Alpha", "", "2026-12-06T00:00:00Z", mine=True), before[1]]  # the feed: a date only
        got = {s["title"]: [i["text"] for i in s["items"]] for s in whatsnew.news(seen, no_version, supported, "1.4.0", "")}
        self.assertEqual(got["VPUniverse file updated"], ["Alpha: the VPUniverse file was updated"])

        unchanged = [game("a", "Alpha", "1.0", "2026-12-01T00:00:00Z", mine=True), before[1]]
        self.assertNotIn("VPUniverse file updated", {s["title"] for s in whatsnew.news(seen, unchanged, supported, "1.4.0", "")})


class DiskAndScores(unittest.TestCase):
    def test_duplicates_old_versions_and_what_may_be_deleted(self):
        with tempfile.TemporaryDirectory() as td:
            a, b = Path(td) / "a", Path(td) / "b"
            for p, data in ((a / "g_100.zip", "old"), (a / "g_110.zip", "newer"), (b / "g_110.zip", "newer"), (a / "pinmame_rom.zip", "x")):
                p.parent.mkdir(exist_ok=True)
                p.write_text(data)
            games = [{"label": "Game", "sets": [{"set": "g_100", "version": "1.00"}, {"set": "g_110", "version": "1.10"}]}]
            found = disk.report([a, b], games, {"g_110"})
            files = {f["path"]: f for f in found["games"][0]["files"]}
            self.assertEqual(found["total"], 13)
            self.assertTrue(files[str(a / "g_100.zip")]["old"])
            with mock.patch.object(common, "vpx_running", return_value=False):
                self.assertRaises(common.Blocked, disk.delete, str(a / "g_110.zip"), found)
                self.assertRaises(common.Blocked, disk.delete, str(a / "pinmame_rom.zip"), found)
                self.assertIn("freed", disk.link(str(b / "g_110.zip"), found))
                self.assertTrue(os.path.samefile(a / "g_110.zip", b / "g_110.zip"))
                disk.delete(str(a / "g_100.zip"), found)
            self.assertEqual(disk.report([a, b], games, {"g_110"})["total"], 5)

    def test_scores_go_back_where_they_came_from(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "VPinMAME"
            table = Path(td) / "T" / "T.vpx"
            own = table.parent / "pinmame" / "nvram" / "g_100.nv"
            common_one = home / "nvram" / "g_100" / "state.bin"
            for p in (own, common_one, home / "nvram" / "other.nv"):
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("first " + p.name)
            shared = (home, home / "nvram")
            made = scores.backup("g|mod", [str(table)], shared, ["g_100"])
            own.write_text("changed")
            common_one.unlink()
            with mock.patch.object(common, "vpx_running", return_value=False):
                self.assertIn("2 file", scores.restore("g|mod", made.name, [str(table)], shared))
                self.assertRaises(common.Blocked, scores.restore, "g|mod", "../x.zip", [str(table)], shared)
                self.assertRaises(common.Blocked, scores.restore, "g|mod", made.name, [], (None, None))
            self.assertEqual((own.read_text(), common_one.read_text()), ("first g_100.nv", "first state.bin"))
            self.assertEqual(len(scores.listing("g|mod")), 2)  # the backup and the one taken before restoring
            self.assertIsNone(scores.backup("none", [str(table)], shared, ["zz"]))

class UpdatePlan(unittest.TestCase):
    def test_an_update_fetches_the_newest_set_though_the_old_one_is_there(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td) / "Godzilla"
            (folder / "pinmame" / "roms").mkdir(parents=True)
            (folder / "pinmame" / "roms" / "godzilla_116h.zip").write_bytes(b"x")
            (folder / "Godzilla.vpx").write_bytes(b"x")
            (folder / "Godzilla.vbs").write_text('cGameName = "godzilla_116h"')
            rows = [{"id": "g", "name": "Godzilla", "edition": "LE", "url": "https://example.com/g.zip", "maker_version": "1.17.0",
                     "page": "", "mods": [], "sets": [{"set": "godzilla_116h", "version": "1.16.0"}, {"set": "godzilla_117h", "version": "1.17.0"}]}]
            want = {"game": "g", "folder": str(folder)}
            with mock.patch.object(installer.vpxs, "read_script", return_value='cGameName = "godzilla_116h"'):
                self.assertEqual(installer.plan(want, rows, td, "")["set"], "godzilla_116h")
                got = installer.plan({**want, "newest": "yes", "anyway": "yes"}, rows, td, "")
            self.assertEqual((got["set"], got["download"], got["problems"]), ("godzilla_117h", "https://example.com/g.zip", []))
            self.assertIn("Change the table's script to use godzilla_117h", " ".join(got["steps"]))

class American(unittest.TestCase):
    def test_versions_and_downloads_by_file_name(self):
        link = '<a href="https://x.b-cdn.net/{}-gamecode_{}.pkg">Download</a>'
        page = "".join(link.format(*g) for g in (("tank", "26.07.27B"), ("houdini", "21.10.25"), ("tank", "25.08.28"), ("new", "1.0")))
        rows = catalog.build(SUPPORTED, makers.parse_american(page))
        tank = row(rows, "Galactic Tank Force")
        self.assertEqual((tank["maker_version"], tank["support"]), ("26.07.27B", True))
        self.assertTrue(tank["url"].endswith("tank-gamecode_26.07.27B.pkg"))
        self.assertEqual(row(rows, "Houdini")["maker_version"], "21.10.25")

    def test_real_page(self):
        """A saved copy of americanpinball.com/support/updates/ (the live page could not be read when this was
        written: see vm_common.https_context)."""
        page = (Path(__file__).parent / "fixtures" / "american.html").read_text(encoding="utf-8", errors="replace")
        found = makers.parse_american(page)
        rows = catalog.build(SUPPORTED, found)
        self.assertEqual(row(rows, "Hot Wheels")["maker_version"], "21.10.24")
        self.assertTrue(row(rows, "Hot Wheels")["url"].endswith("hotwheels-gamecode_21.10.24.pkg"))
        tank = row(rows, "Galactic Tank Force")
        self.assertEqual(tank["maker_version"], "26.07.27B")  # the newer of the two versions on the page
        for name, version in (("Legends of Valhalla", "25.08.27"), ("Oktoberfest", "22.09.19"),
                              ("Barry O's BBQ Challenge", "24.07.04"), ("Houdini", "21.10.25")):
            self.assertEqual(row(rows, name)["maker_version"], version, name)


class Keys(unittest.TestCase):
    def test_which_games_need_keys(self):
        for name, keys in (("dune_261117", 2), ("winchester_261112", 2), ("tank_260727b", 1), ("houdini_211025", 1),
                           ("godzilla_117h", 0), ("evildead_261030", 0)):
            self.assertEqual(installer.keys_needed(name), keys, name)

class Workspace(unittest.TestCase):
    def test_files_are_matched_and_remembered(self):
        def game(mid, name, sets, tables_=(), flags=(), url=""):
            return {"mark_id": mid, "name": name, "edition": "", "url": url, "tables": list(tables_), "flags": list(flags),
                    "your_version": "", "sets": [{"set": s, "version": "1.00"} for s in sets], "mods": []}
        rows = [game("g", "Godzilla", ["godzilla_100"], ["/T/g.vpx"], ["update"]), game("h", "Houdini", ["houdini_211025"]),
                game("t", "Galactic Tank Force", ["tank_100"], url="https://x/tank-gamecode_26.07.27B.pkg")]
        known = {"godzilla_100", "houdini_211025", "tank_100"}
        with tempfile.TemporaryDirectory() as td, mock.patch.object(lookin, "MAKER_MIN", 1):
            for name in ("godzilla_100.zip", "houdini-gamecode_21.10.25.pkg", "tank-gamecode_26.07.27B.pkg", "mystery.bin", "notes.txt"):
                (Path(td) / name).write_bytes(name.encode())
            (common.DATA / workspace.STORE).unlink(missing_ok=True)
            def look(have=frozenset()):
                return {f["name"]: f for f in workspace.view(workspace.scan([td, td], known), rows, [], set(have))}
            got = look()
            self.assertEqual({n: (f["game"], f["state"], f["new"]) for n, f in got.items()}, {
                "godzilla_100.zip": ("g", "update", True), "houdini-gamecode_21.10.25.pkg": ("h", "new_game", True),
                "tank-gamecode_26.07.27B.pkg": ("t", "new_game", True), "mystery.bin": ("", "unknown", True)})
            workspace.used([str(Path(td) / "houdini-gamecode_21.10.25.pkg")], "h")
            workspace.mark_seen(workspace.scan([td], known))
            (Path(td) / "later.bin").write_bytes(b"later one")
            got = look({"godzilla_100"})
            self.assertEqual(got["houdini-gamecode_21.10.25.pkg"]["state"], "installed")
            self.assertEqual(got["godzilla_100.zip"]["state"], "have")
            self.assertEqual([n for n, f in got.items() if f["new"]], ["later.bin"])

class ReadyToUpdate(unittest.TestCase):
    def test_ready_only_with_the_newest_files_at_hand(self):
        x = {"mark_id": "g", "name": "Godzilla", "edition": "LE", "url": "https://x/gz.zip", "maker_version": "1.16.0", "mods": [],
             "sets": [{"set": "godzilla_116h", "version": "1.16.0"}, {"set": "godzilla_117h", "version": "1.17.0"}]}
        def file(name, kind, sets=()):
            return {"name": name, "path": "/w/" + name, "kind": kind, "sets": list(sets)}
        self.assertFalse(workspace.can_update(x, [], [x]))
        self.assertFalse(workspace.can_update(x, [file("godzilla_le-1_16_0.raw.zip", "software"), file("godzilla_116h.zip", "rom", ["godzilla_116h"])], [x]))
        self.assertTrue(workspace.can_update(x, [file("godzilla_le-1_17_0.raw.zip", "software")], [x]))
        self.assertTrue(workspace.can_update(x, [file("godzilla_117h.zip", "rom", ["godzilla_117h"])], [x]))
        self.assertTrue(workspace.can_update({**x, "maker_version": "1.17.0"}, [], [x]))

class WrongSet(unittest.TestCase):
    def test_the_refusal_names_what_the_script_asks_for(self):
        rows = [{"id": "t", "name": "Galactic Tank Force", "edition": "", "mods": [], "sets": [{"set": "tank_260727b", "version": "26.07.27B"}]}]
        with tempfile.TemporaryDirectory() as td:
            vpx_file = Path(td) / "T.vpx"
            vpx_file.write_bytes(b"x")
            for script, said in (('Const cGameName = "GTF" \' cGameName = "tank_260727b"', 'asks for "GTF"'), ("Sub a\nEnd Sub", "names no ROM set")):
                with mock.patch.object(installer.vpxs, "read_script", return_value=script):
                    got = installer.plan({"game": "t", "vpx": str(vpx_file)}, rows, td, "")["problems"][0]
                self.assertIn(said, got)
                self.assertIn("tank_260727b", got)
                maker = Path(td) / "tank-gamecode.pkg"
                maker.write_bytes(b"x")
                with mock.patch.object(installer.vpxs, "read_script", return_value=script), \
                        mock.patch.object(common, "settings", return_value={"fetch_parts": "yes"}):
                    got = installer.plan({"game": "t", "vpx": str(vpx_file), "software": str(maker), "key": "k", "anyway": "yes"},
                                         rows, td, "")
                self.assertEqual((got["ok"], got["set"], got["foreign"]), (True, "tank_260727b", True), got["problems"])
                self.assertIn("Build the ROM set tank_260727b with VPMU", got["steps"])
                self.assertNotIn("Change the table's script", " ".join(got["steps"]))

class MakerNames(unittest.TestCase):
    def test_the_chosen_game_finds_a_file_that_does_not_name_it(self):
        rows = [{"id": "t", "name": "Galactic Tank Force", "edition": "", "mods": [], "sets": [{"set": "tank_260727b", "version": "26.07.27B"}]},
                {"id": "h", "name": "Houdini", "edition": "", "mods": [], "sets": [{"set": "houdini_211025", "version": "21.10.25"}]}]
        with tempfile.TemporaryDirectory() as td, mock.patch.object(lookin, "MAKER_MIN", 1):
            for name in ("tank-gamecode_26.07.27B.pkg", "houdini-gamecode_21.10.25.pkg"):
                (Path(td) / name).write_bytes(b"xx")
            for game, name in (("t", "tank-gamecode_26.07.27B.pkg"), ("h", "houdini-gamecode_21.10.25.pkg")):
                self.assertEqual(Path(lookin.scan(td, game, rows)["pick"]["software"]).name, name)

class OtherNames(unittest.TestCase):
    def test_set_under_another_variable_or_an_alias(self):
        known = {"tank_260727b"}
        def sets(script, alias=None):
            return installer.vpxs.analyse(script, known, alias)["sets"]
        self.assertEqual(sets('Const cGameName = "gtf_ap"\nConst cRom = "tank_260727b"'), ["tank_260727b"])
        self.assertEqual(sets('Const cGameName = "gtf_ap" \' was "tank_260727b"'), [])
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "pinmame").mkdir()
            (Path(td) / "pinmame" / "alias.txt").write_text("# names\ngtf_ap,tank_260727b\n")
            self.assertEqual(sets('Const cGameName = "GTF_AP"', installer.vpxs.aliases(Path(td), None)), ["tank_260727b"])

class DefaultWorkspace(unittest.TestCase):
    def test_a_folder_for_now_and_back_to_the_default(self):
        import vpmu_manager as app
        with tempfile.TemporaryDirectory() as td:
            a, b = Path(td) / "a", Path(td) / "b"
            a.mkdir()
            b.mkdir()
            common.set_setting("workspace", "")
            common.set_setting("workspace_now", "")
            st = app.State()
            with mock.patch.object(st, "start", return_value=True), mock.patch.object(installer, "remember_place"):
                for what, value, now, default in (("workspace_now", a, a, a), ("workspace_now", b, b, a), ("workspace_now", "", a, a),
                                                  ("workspace_now", b, b, a), ("workspace_now", a, a, a), ("workspace", b, b, b)):
                    app.handle(st, "/api/setting", {"what": what, "value": str(value)})
                    self.assertEqual((app.workspace_folder(), common.settings().get("workspace")), (str(now), str(default)), what)
            common.set_setting("workspace", "")


class PageHtml(unittest.TestCase):
    """page.html itself: regressions that only show up visually, not in any Python call."""

    def setUp(self):
        self.page = (Path(__file__).resolve().parent.parent / "page.html").read_text(encoding="utf-8")

    def test_vpuniverse_mark_is_visible_text_not_an_emoji_glyph(self):
        """The link used to be the bare link emoji (&#128279;): on the user's cabinet it rendered as an empty
        box, invisible, because that font has no emoji glyph -- confirmed from a real screenshot. It must be
        ordinary text so it always renders, in a browser with no emoji font at all."""
        self.assertNotIn("128279", self.page)  # the old decimal entity, in &#...; or any other escaping
        self.assertIn("vpuCell=x=>x.vpuniverse_url?", self.page)
        self.assertIn("${rowInstall(x)}", self.page)  # Install / Update / Repair on the row itself, not only when opened
        # the installer opened for a game whose table was found fills in that table's folder, and says so
        self.assertIn("W.have.folder=true;W.path.folder=parent(x.tables[0])", self.page)
        self.assertIn("Found by the app: the table for this game is in this folder", self.page)
        self.assertIn("<th>VPUniverse</th>", self.page)  # its own column in the grid, not hidden in the open row
        self.assertIn("<th>Table</th><th>Features</th>", self.page)  # NIX / INI chips in their own column

    def test_no_leftover_vpuniverse_search_fallback(self):
        """The word-guessing search link (vpuniverse_search) was removed: it is not scoped to a real table, and a
        search for a common word in a game's name can match an unrelated listing (confirmed live: "Knight" found
        "Scooby-Doo", whose own description happens to mention "Black Knight")."""
        self.assertNotIn("vpuniverse_search", self.page)
        self.assertIn("vpuniverse_tag_page", self.page)

    def test_makers_and_status_pills_do_not_lie_about_a_quick_filter(self):
        """A quick filter bypasses Makers and Status entirely (shown()'s own early return), but the pills used to
        keep showing their last active/inactive state regardless -- confirmed live: turning a maker and a status
        chip off, then picking a quick filter, left both still drawn as off, implying they still narrowed the
        list further when they did not. They must now go dim and plain while a quick filter is picked, and
        picking a maker, a status chip, or typing a search must clear the quick filter so the pills are live
        again."""
        self.assertIn('quick?\' <span class="muted small">(not applied while a quick filter is picked)', self.page)
        self.assertIn("function quitQuick()", self.page)
        for marker in ("d.maker){quitQuick()", "d.makers){quitQuick()", "d.chips){quitQuick()", "d.chip){quitQuick()"):
            self.assertIn(marker, self.page)
        self.assertIn("id==='search'){quitQuick()", self.page)

if __name__ == "__main__":
    unittest.main()
