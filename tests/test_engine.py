#!/usr/bin/env python3
"""Prove del motore su una cartella Ports finta (nessuna console, nessun port vero): rilevamento, fix e undo."""
import hashlib, http.server, json, os, subprocess, sys, tempfile, threading, unittest, urllib.parse

ENGINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fixmaster", "fixmaster.py")
HEAD = '#!/bin/bash\nsource $controlfolder/control.txt\nGAMEDIR="/$directory/ports/%s"\ncd $GAMEDIR\n'
CAVE = HEAD % "cave" + '[ "$ANALOG_STICKS" = "0" ] && GPTK_FILE="cave.gptk.0"\nGPTK_FILE="cave.gptk"\n'


def run(ports, *args):
    r = subprocess.run([sys.executable, "-I", ENGINE, *args, "--ports", ports, "--lang", "en"], capture_output=True, text=True)
    return r.returncode, r.stdout


def findings(ports, *args):
    return [l.split("\t") for l in run(ports, *args, "--tsv")[1].splitlines()]


class Engine(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.p = self.t.name
        os.makedirs(os.path.join(self.p, "foo")); os.makedirs(os.path.join(self.p, "cave"))
        open(os.path.join(self.p, "Foo.sh"), "w").write(HEAD % "foo")
        json.dump({"version": 2, "attr": {"title": "x"}}, open(os.path.join(self.p, "foo", "port.json"), "w"))
        open(os.path.join(self.p, "Cave.sh"), "w").write(CAVE)
        # .gptk: with ANALOG_STICKS the d-pad is left to the game; .gptk.0 maps arrows
        open(os.path.join(self.p, "cave", "cave.gptk"), "w").write('up = "\ndown = "\nleft = "\nright = "\n')
        open(os.path.join(self.p, "cave", "cave.gptk.0"), "w").write("up = up\ndown = down\nleft = left\nright = right\n")
        open(os.path.join(self.p, "._Foo.sh"), "w").write("x")

    def tearDown(self): self.t.cleanup()

    def ids(self, *args): return {(f[1], f[2]) for f in findings(self.p, *args)}

    def test_detects_known_problems(self):
        ids = self.ids("scan")
        self.assertIn(("Foo", "pj_runtime"), ids)
        self.assertIn(("Cave", "gptk_hat"), ids)
        self.assertIn(("*", "junk_appledouble"), ids)

    def test_symptom_filters(self):
        ids = self.ids("port", "Cave", "--symptom", "no-input")
        self.assertIn(("Cave", "gptk_hat"), ids)
        self.assertNotIn(("Foo", "pj_runtime"), ids)
        self.assertTrue(all(i[1] != "gptk_hat" for i in self.ids("port", "Cave", "--symptom", "black-audio")))

    def test_fix_and_undo_restore_bytes(self):
        before = {n: open(os.path.join(self.p, n), "rb").read() for n in ("Cave.sh", "foo/port.json")}
        for fix, port in (("gptk_force_arrows", "Cave"), ("pj_add_runtime", "Foo")):
            self.assertEqual(run(self.p, "fix", fix, port)[0], 0)
        self.assertEqual(run(self.p, "fix", "junk_move")[0], 0)
        self.assertNotIn(("Cave", "gptk_hat"), self.ids("scan"))
        self.assertFalse(os.path.exists(os.path.join(self.p, "._Foo.sh")))
        for _ in range(2): self.assertEqual(run(self.p, "undo")[0], 0)   # the trash fix has nothing to undo
        self.assertNotEqual(run(self.p, "undo")[0], 0)   # nothing left to undo
        for n, b in before.items(): self.assertEqual(open(os.path.join(self.p, n), "rb").read(), b)
        self.assertFalse(os.path.exists(os.path.join(self.p, "._Foo.sh")))   # trash stays deleted

    def test_issue_url_is_short_and_has_title_port_and_codes(self):
        # QR report: short on purpose (a long URL gives a dense QR phones cannot read); no log lines, no console paths
        with open(os.path.join(self.p, "cave", "log.txt"), "w") as f:
            f.write("error while loading shared libraries: libfoo.so: cannot open shared object file\n")
            f.write("error: started %s/cave/game\n" % self.p)
        rc, out = run(self.p, "issue-url", "Cave", "--symptom", "no-input")
        self.assertEqual(rc, 0, out)
        url = out.strip()
        self.assertLessEqual(len(url), 270)
        self.assertIn("libfoo.so", urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["logs"][0])   # the library FixMaster found is passed on
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        self.assertEqual(q["title"], ["Cave - Game started, no controls"])
        self.assertEqual(q["port"], ["Cave"])
        self.assertNotIn("symptom", q)
        self.assertTrue(q["logs"][0].startswith("FixMaster "))
        self.assertNotIn(self.p, url); self.assertNotIn("shared libraries", url)
        rc, _ = run(self.p, "issue-url", "Nonexistent")
        self.assertNotEqual(rc, 0)

    def test_scan_never_changes_files(self):
        snap = lambda: sorted((d, f, os.path.getmtime(os.path.join(d, f))) for d, _, fs in os.walk(self.p) for f in fs)
        a = snap(); run(self.p, "scan"); run(self.p, "port", "Foo"); self.assertEqual(a, snap())


class Runtimes(unittest.TestCase):
    """Download of a missing runtime from a local server: md5 check, progress lines, undo."""
    PAYLOAD = b"squashfs-fake" * 50000

    @classmethod
    def setUpClass(cls):
        payload = cls.PAYLOAD
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                data = payload if self.path == "/rt.squashfs" else b"x" * len(payload)
                self.send_response(200); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
            def log_message(self, *a): pass
        cls.srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls): cls.srv.shutdown()

    def make(self, md5=None):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); p = t.name
        os.makedirs(os.path.join(p, "g", "")); os.makedirs(os.path.join(p, "PortMaster", "config"))
        open(os.path.join(p, "G.sh"), "w").write(HEAD % "g")
        json.dump({"version": 3, "attr": {"runtime": ["rt"], "arch": ["aarch64"]}}, open(os.path.join(p, "g", "port.json"), "w"))
        md5 = md5 or hashlib.md5(self.PAYLOAD).hexdigest()
        rem = {"aarch64": {"url": "http://127.0.0.1:%d/rt.squashfs" % self.srv.server_port, "md5": md5, "size": len(self.PAYLOAD)}}
        json.dump({"rt.squashfs": {"remote": rem}}, open(os.path.join(p, "PortMaster", "config", "runtimes.json"), "w"))
        return p

    def test_download_then_undo(self):
        p = self.make(); lib = os.path.join(p, "PortMaster", "libs", "rt.squashfs")
        f = [x for x in findings(p, "scan") if x[2] == "rt_missing_users"]
        self.assertEqual(len(f), 1); self.assertEqual(f[0][1], "*"); self.assertEqual(f[0][3], "rt_download_one")   # one row per library
        self.assertIn("G", f[0][5]); self.assertEqual(f[0][6], "rt")                                              # lists the port that uses it; arg = runtime name
        rc, out = run(p, "fix", "rt_download_one", "rt")
        self.assertEqual(rc, 0, out); self.assertIn("P\trt\t", out)
        self.assertEqual(open(lib, "rb").read(), self.PAYLOAD)
        self.assertEqual([x for x in findings(p, "scan") if x[2] in ("rt_missing", "rt_missing_users")], [])
        self.assertEqual(run(p, "undo")[0], 0); self.assertFalse(os.path.exists(lib))

    def test_one_row_lists_all_ports_using_the_library(self):
        p = self.make()
        os.makedirs(os.path.join(p, "h")); open(os.path.join(p, "H.sh"), "w").write(HEAD % "h")
        json.dump({"version": 3, "attr": {"runtime": ["rt"], "arch": ["aarch64"]}}, open(os.path.join(p, "h", "port.json"), "w"))
        f = [x for x in findings(p, "scan") if x[2] == "rt_missing_users"]
        self.assertEqual(len(f), 1); self.assertIn("G, H", f[0][5])
        self.assertEqual(len([x for x in findings(p, "port", "G") if x[2] == "rt_missing_users"]), 1)   # a single port: same row, lists only that port
        self.assertNotIn("H", [x for x in findings(p, "port", "G") if x[2] == "rt_missing_users"][0][5].replace("rt_", ""))
        self.assertNotEqual(run(p, "fix", "rt_download_one", "../etc/passwd")[0], 0)                    # only known runtime names

    def test_bad_md5_is_discarded(self):
        p = self.make(md5="0" * 32)
        self.assertNotEqual(run(p, "fix", "rt_download_one", "rt")[0], 0)
        libs = os.path.join(p, "PortMaster", "libs")
        self.assertFalse(os.path.isdir(libs) and os.listdir(libs))

    def test_program_named_runtime_is_not_a_library(self):
        # Songo5: runtime="sbc_4_3_rcv12" is an executable inside the port, never mounted as .squashfs
        p = self.make(); json.dump({"version": 3, "attr": {"runtime": [], "arch": ["aarch64"]}}, open(os.path.join(p, "g", "port.json"), "w"))
        open(os.path.join(p, "G.sh"), "w").write(HEAD % "g" + 'runtime="sbc_4_3_rcv12"\n#godot_file="runtime/${runtime}.squashfs"\n"$GAMEDIR/runtime/$runtime" --main-pack x.pck\n')
        self.assertEqual([x for x in findings(p, "scan") if x[2].startswith("rt_")], [])

    def test_script_runtime_beats_outdated_port_json(self):
        # Hijinx: port.json says "godot-3.2.3", the script uses frt_3.2.3 and that one is installed
        p = self.make(); os.makedirs(os.path.join(p, "PortMaster", "libs"))
        open(os.path.join(p, "PortMaster", "libs", "frt_3.2.3.squashfs"), "wb").write(b"x")
        json.dump({"version": 3, "attr": {"runtime": ["godot-3.2.3"], "arch": ["aarch64"]}}, open(os.path.join(p, "g", "port.json"), "w"))
        open(os.path.join(p, "G.sh"), "w").write(HEAD % "g" + 'runtime="frt_3.2.3"\nif [ ! -f "$controlfolder/libs/${runtime}.squashfs" ]; then echo x; fi\n')
        self.assertEqual([x for x in findings(p, "scan") if x[2].startswith("rt_")], [])
        os.remove(os.path.join(p, "PortMaster", "libs", "frt_3.2.3.squashfs"))      # not installed: the script's name is the one reported
        f = [x for x in findings(p, "scan") if x[2].startswith("rt_")]
        self.assertTrue(f and "frt_3.2.3" in " ".join(f[0]) and "godot-3.2.3" not in " ".join(f[0]), f)

    def test_unknown_runtime_has_no_fix(self):
        p = self.make(); os.remove(os.path.join(p, "PortMaster", "config", "runtimes.json"))
        f = [x for x in findings(p, "scan") if x[2] == "rt_unknown"]
        self.assertTrue(f and f[0][3] == "")


class History(unittest.TestCase):
    """Installed fixes list and removing any one of them (like Windows updates)."""

    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.addCleanup(self.t.cleanup); self.p = self.t.name
        os.makedirs(os.path.join(self.p, "cave")); open(os.path.join(self.p, "Cave.sh"), "w").write(CAVE)
        os.makedirs(os.path.join(self.p, "foo")); open(os.path.join(self.p, "Foo.sh"), "w").write(HEAD % "foo")
        json.dump({"version": 2, "attr": {"title": "x"}}, open(os.path.join(self.p, "foo", "port.json"), "w"))
        open(os.path.join(self.p, "._junk"), "w").write("x")

    def hist(self):
        return [l.split("\t") for l in run(self.p, "history", "--tsv")[1].splitlines()]

    def test_list_titles_and_remove_a_middle_one(self):
        self.assertEqual(self.hist(), [])
        self.assertEqual(run(self.p, "fix", "gptk_force_arrows", "Cave")[0], 0)
        self.assertEqual(run(self.p, "fix", "pj_add_runtime", "Foo")[0], 0)
        h = self.hist()
        self.assertEqual(len(h), 2)
        self.assertIn("Foo", h[0][2]); self.assertIn("Cave", h[1][2])                      # newest first, titled with the port
        self.assertTrue(all(x[4] == "" for x in h))                                          # independent files: nothing blocks
        self.assertNotEqual(open(os.path.join(self.p, "Cave.sh")).read(), CAVE)             # the fix changed the script
        self.assertEqual(run(self.p, "undo", h[1][0])[0], 0)                                # remove the OLDER one, not the last
        self.assertEqual(open(os.path.join(self.p, "Cave.sh")).read(), CAVE)                # and the script is byte-identical to the original
        self.assertEqual(len(self.hist()), 1); self.assertIn("Foo", self.hist()[0][2])      # the other stays installed
        self.assertIn("runtime", json.load(open(os.path.join(self.p, "foo", "port.json")))["attr"])   # Foo's change still in place

    def test_later_fix_on_same_file_blocks(self):
        run(self.p, "fix", "gptk_force_arrows", "Cave")
        first = self.hist()[0][0]
        # a second session that touches the same file
        run(self.p, "fix", "junk_move")                      # different file, unrelated
        sess2 = os.path.join(self.p, ".fixmaster-backup", "99999999-999999"); os.makedirs(os.path.join(sess2, "files"))
        json.dump([{"type": "restore", "file": "Cave.sh"}], open(os.path.join(sess2, "actions.json"), "w"))
        shutil_copy = __import__("shutil").copy2; shutil_copy(os.path.join(self.p, "Cave.sh"), os.path.join(sess2, "files", "Cave.sh"))
        rc, out = run(self.p, "undo", first)
        self.assertNotEqual(rc, 0); self.assertIn("Remove first", out)
        h = {x[0]: x for x in self.hist()}
        self.assertEqual(h[first][4], "99999999-999999")                                     # the list says what blocks it

    def test_junk_and_unknown(self):
        open(os.path.join(self.p, ".DS_Store"), "w").write("x"); os.makedirs(os.path.join(self.p, "__MACOSX"))
        self.assertEqual(run(self.p, "fix", "junk_move")[0], 0)
        self.assertEqual(self.hist(), [])                    # trash: no backup, no entry
        for n in ("._junk", ".DS_Store", "__MACOSX"): self.assertFalse(os.path.exists(os.path.join(self.p, n)), n)
        self.assertFalse(os.path.isdir(os.path.join(self.p, ".fixmaster-backup")) and os.listdir(os.path.join(self.p, ".fixmaster-backup")))
        self.assertNotEqual(run(self.p, "undo", "20000101-000000")[0], 0)


class GameFiles(unittest.TestCase):
    def test_log_says_game_files_are_missing(self):
        with tempfile.TemporaryDirectory() as p:
            os.makedirs(os.path.join(p, "ax")); open(os.path.join(p, "Ax.sh"), "w").write(HEAD % "ax")
            open(os.path.join(p, "ax", "log.txt"), "w").write("Cannot open assembly 'AxiomVerge.exe': No such file or directory.\n")
            f = [x for x in findings(p, "scan") if x[2] == "log_game_file"]
            self.assertTrue(f and f[0][0] == "info" and "AxiomVerge.exe" in f[0][5])
            open(os.path.join(p, "ax", "log.txt"), "w").write("Unable to find game!!: /x/saves/game.droid\n")
            self.assertIn("game.droid", [x for x in findings(p, "scan") if x[2] == "log_game_file"][0][5])
            open(os.path.join(p, "ax", "log.txt"), "w").write("ERROR: Unable to find startup scene file!\n")
            self.assertTrue([x for x in findings(p, "scan") if x[2] == "log_game_nofile"])


class Libraries(unittest.TestCase):
    def test_libs_are_listed_apart_and_can_be_removed(self):
        with tempfile.TemporaryDirectory() as p:
            libs = os.path.join(p, "PortMaster", "libs"); os.makedirs(libs)
            open(os.path.join(libs, "mono-1.squashfs"), "wb").write(b"x" * 3000000)
            open(os.path.join(libs, "other.squashfs"), "wb").write(b"y")
            os.makedirs(os.path.join(p, "ax")); open(os.path.join(p, "Ax.sh"), "w").write(HEAD % "ax")
            json.dump({"attr": {"runtime": ["mono-1.squashfs"]}}, open(os.path.join(p, "ax", "port.json"), "w"))
            # a download session made by FixMaster for mono-1
            sess = os.path.join(p, ".fixmaster-backup", "20260101-000000"); os.makedirs(sess)
            json.dump([{"type": "delete_new", "file": "PortMaster/libs/mono-1.squashfs"}], open(os.path.join(sess, "actions.json"), "w"))
            L = [l.split("\t") for l in run(p, "libs", "--tsv")[1].splitlines()]
            self.assertEqual([(x[0], x[2], x[3]) for x in L], [("mono-1", "Ax", "1"), ("other", "", "0")])
            self.assertEqual(run(p, "history", "--tsv")[1].strip(), "")   # a library is not a correction
            self.assertEqual(run(p, "libremove", "../x")[0], 1)
            self.assertEqual(run(p, "libremove", "mono-1")[0], 0)
            self.assertFalse(os.path.exists(os.path.join(libs, "mono-1.squashfs")))
            self.assertTrue(os.path.exists(os.path.join(libs, "other.squashfs")))
            self.assertTrue(os.path.isdir(sess + ".undone"))
            self.assertEqual(run(p, "libremove", "mono-1")[0], 1)


class ArmhfAlternatives(unittest.TestCase):
    def elf(self, path, cls, machine):
        b = bytearray(64); b[0:4] = b"\x7fELF"; b[4] = cls; b[5] = 1; b[6] = 1; b[18:20] = machine.to_bytes(2, "little")
        open(path, "wb").write(bytes(b)); os.chmod(path, 0o755)

    def test_armhf_copy_next_to_aarch64_is_not_a_problem(self):
        with tempfile.TemporaryDirectory() as p:
            os.makedirs(os.path.join(p, "nb")); open(os.path.join(p, "Nb.sh"), "w").write(HEAD % "nb" + "./bounce.${DEVICE_ARCH}\n")
            json.dump({"attr": {"arch": ["aarch64"]}}, open(os.path.join(p, "nb", "port.json"), "w"))
            self.elf(os.path.join(p, "nb", "bounce.aarch64"), 2, 183); self.elf(os.path.join(p, "nb", "bounce.armhf"), 1, 40)
            self.assertNotIn("wrong_arch", [x[2] for x in findings(p, "scan")])


class FolderNames(unittest.TestCase):
    def test_folder_found_when_variable_is_not_gamedir(self):
        with tempfile.TemporaryDirectory() as p:
            os.makedirs(os.path.join(p, "hu")); open(os.path.join(p, "Hu.sh"), "w").write('#!/bin/bash\nsource $controlfolder/control.txt\nCONFIGFOLDER="/$directory/ports/hu"\ncd $CONFIGFOLDER\n')
            open(os.path.join(p, "hu", "log.txt"), "w").write("what():  filesystem error: directory iterator cannot open directory: No such file or directory [./lang]\n")
            self.assertIn("log_game_file", [x[2] for x in findings(p, "scan")])


class MoreGameFiles(unittest.TestCase):
    def one(self, log):
        with tempfile.TemporaryDirectory() as p:
            os.makedirs(os.path.join(p, "pp")); open(os.path.join(p, "Pp.sh"), "w").write(HEAD % "pp")
            open(os.path.join(p, "pp", "log.txt"), "w").write(log)
            return [(x[0], x[2], x[5]) for x in findings(p, "scan") if x[2].startswith("log_")]

    def test_missing_system_library_says_where_to_put_it(self):
        with tempfile.TemporaryDirectory() as p:
            os.makedirs(os.path.join(p, "pp", "libs.aarch64")); open(os.path.join(p, "Pp.sh"), "w").write(HEAD % "pp")
            open(os.path.join(p, "pp", "log.txt"), "w").write("./game: error while loading shared libraries: libfoo.so.3: cannot open shared object file\n")
            f = [x for x in findings(p, "scan") if x[2] == "log_missing_lib"][0]
        self.assertIn("libfoo.so.3", f[5]); self.assertIn("pp/libs.aarch64", f[5])

    def test_fontconfig_error_is_reported_and_config_is_set(self):
        self.assertIn("log_fontconfig", [x[1] for x in self.one("Fontconfig error: Cannot load default config file\n")])

    def test_installer_and_setup_log_messages(self):
        self.assertIn("log_game_nofile", [x[1] for x in self.one("No data, no installer... nothing to do :(\n")])
        with tempfile.TemporaryDirectory() as p:      # Hotline Miami: no log.txt, only setup_log.txt
            os.makedirs(os.path.join(p, "pp")); open(os.path.join(p, "Pp.sh"), "w").write(HEAD % "pp")
            open(os.path.join(p, "pp", "setup_log.txt"), "w").write("SETUP FAILED: no game files in gamedata/: put the GOG Linux installer there.\n")
            ids = [x[2] for x in findings(p, "scan") if x[2].startswith("log_")]
        self.assertIn("log_game_file", ids)

    def test_papers_please_says_files_not_library(self):
        r = self.one("Error: libGL.so.1: cannot open shared object file: No such file or directory\nSystem does not have libGL, using included Mesa libs for Weston\n"
                     "chmod: /roms/ports/pp/gamedata/PapersPlease: No such file or directory\n[BOX64] Error: File is not found. (./PapersPlease)\n")
        ids = [x[1] for x in r]
        self.assertNotIn("log_missing_lib", ids)
        self.assertIn("log_game_file", ids)
        self.assertIn("PapersPlease", [x[2] for x in r if x[1] == "log_game_file"][0])

    def test_optional_probe_is_not_a_missing_library(self):
        # KOReader logs this on every start and carries on
        self.assertEqual([x for x in self.one("has monolibtic? no (libs/libkoreader-monolibtic.so: cannot open shared object file: No such file or directory)\nlib_search_path: libs/?\n") if x[1] == "log_missing_lib"], [])

    def test_missing_game_files_are_info_not_error(self):
        for log in ("Cannot open assembly 'AxiomVerge.exe'.\n", "Unable to find startup scene file\n", "No data, no installer\n"):
            r = [x for x in self.one(log) if x[1].startswith("log_game_")]
            self.assertTrue(r and r[0][0] == "info", (log, r))

    def test_chmod_on_port_tools_is_not_a_missing_game(self):
        self.assertEqual([x for x in self.one("chmod: /roms/ports/pullchain/tools/patchscript: No such file or directory\nTexture #3 512,512\n") if x[1] == "log_game_file"], [])

    def test_a_real_missing_library_is_still_reported(self):
        self.assertIn("log_missing_lib", [x[1] for x in self.one("Error: libGL.so.1: cannot open shared object file: No such file or directory\n")])

    def test_other_ways_logs_say_game_missing(self):
        for log, name in (("Looking for /x/bin32/Chowdren\nError: file is not found (check BOX86_PATH)\n", "Chowdren"),
                          ("gmloader/main.cpp:185: Failure opening APK '/x/loophero.port': No such file\n", "loophero.port"),
                          ("what():  filesystem error: directory iterator cannot open directory: No such file or directory [./lang]\n", "./lang")):
            r = [x for x in self.one(log) if x[1] == "log_game_file"]
            self.assertTrue(r and name in r[0][2], (log, r))


class OtherArch(unittest.TestCase):
    def test_x86_binary_in_a_port_does_not_crash_the_scan(self):
        """Many ports ship files for other architectures (x86_64): the scan ignores them instead of failing."""
        with tempfile.TemporaryDirectory() as p:
            os.makedirs(os.path.join(p, "gm"))
            open(os.path.join(p, "Gm.sh"), "w").write(HEAD % "gm")
            elf = bytearray(64); elf[0:4] = b"\x7fELF"; elf[4] = 2; elf[5] = 1; elf[6] = 1; elf[18:20] = (62).to_bytes(2, "little")   # EM_X86_64
            for n in ("gm/tool.x86_64", "gm/tool"):
                open(os.path.join(p, n), "wb").write(bytes(elf)); os.chmod(os.path.join(p, n), 0o755)
            rc, out = run(p, "scan")
            self.assertEqual(rc, 0, out)

    def test_x86_is_flagged_only_when_run_directly(self):
        with tempfile.TemporaryDirectory() as p:
            os.makedirs(os.path.join(p, "gm"))
            json.dump({"version": 2, "attr": {"title": "gm", "arch": ["aarch64"], "rtr": True, "runtime": []}}, open(os.path.join(p, "gm", "port.json"), "w"))
            elf = bytearray(64); elf[0:4] = b"\x7fELF"; elf[4] = 2; elf[5] = 1; elf[6] = 1; elf[18:20] = (62).to_bytes(2, "little")
            open(os.path.join(p, "gm", "game-linux"), "wb").write(bytes(elf)); os.chmod(os.path.join(p, "gm", "game-linux"), 0o755)
            open(os.path.join(p, "Gm.sh"), "w").write(HEAD % "gm" + "./game-linux\n")
            self.assertIn("wrong_arch", run(p, "scan", "--tsv")[1])           # run directly: it cannot work
            open(os.path.join(p, "Gm.sh"), "w").write(HEAD % "gm" + "$GAMEDIR/box64/box64 ./game-linux\n")
            self.assertNotIn("wrong_arch", run(p, "scan", "--tsv")[1])        # through box64: fine
            open(os.path.join(p, "Gm.sh"), "w").write(HEAD % "gm" + "echo hi\n")
            self.assertNotIn("wrong_arch", run(p, "scan", "--tsv")[1])        # shipped but never run: ignore


SHIM = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fixmaster", "retroarch-diatom.sh")
RA = HEAD % "ra" + '$GPTOKEYB "retroarch" &\n/usr/bin/retroarch -L $GAMEDIR/x_libretro.so\n'


class Retroarch(unittest.TestCase):
    """RetroArch -> diatom: the function turns retroarch's command line into diatom's, per display mode; the fix adds one guarded line."""

    def tree(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); sd = t.name
        ports = os.path.join(sd, "Roms", "Ports"); zy = os.path.join(sd, "ZyperOS")
        os.makedirs(os.path.join(ports, "ra")); os.makedirs(os.path.join(ports, "fixmaster")); os.makedirs(os.path.join(zy, "portmaster"))
        open(os.path.join(ports, "Ra.sh"), "w").write(RA)
        open(os.path.join(ports, "ra", "x_libretro.so"), "w").write("core")
        open(os.path.join(zy, "diatom"), "w").write('#!/bin/sh\necho "$@" > "$OUT"\n'); os.chmod(os.path.join(zy, "diatom"), 0o755)
        open(os.path.join(zy, "portmaster", "mod_ZyperOS.txt"), "w").write("#!/bin/bash\n# original\n")
        import shutil; shutil.copy(SHIM, os.path.join(ports, "fixmaster", "retroarch-diatom.sh"))
        shutil.copy(os.path.join(os.path.dirname(SHIM), "zy-esudo"), os.path.join(ports, "fixmaster", "zy-esudo"))
        return sd, ports, zy

    def test_shared_libs_folder_goes_last_in_library_path(self):
        sd, ports, zy = self.tree(); os.makedirs(os.path.join(ports, "fixmaster", "libs"))
        out = subprocess.run(["bash", "-c", 'export LD_LIBRARY_PATH=/a:/b; . "$1"; . "$1"; echo "$LD_LIBRARY_PATH"', "x", os.path.join(ports, "fixmaster", "retroarch-diatom.sh")],
                             capture_output=True, text=True).stdout.strip()
        self.assertTrue(out.startswith("/a:/b:") and out.endswith("/fixmaster/libs") and out.count("/fixmaster/libs") == 1, out)   # once, and last

    def test_fontconfig_file_is_set_when_system_has_none(self):
        sd, ports, zy = self.tree(); open(os.path.join(ports, "fixmaster", "fonts.conf"), "w").write("<fontconfig/>")
        run = lambda extra: subprocess.run(["bash", "-c", extra + '; . "$1"; echo "[${FONTCONFIG_FILE:-}]"', "x", os.path.join(ports, "fixmaster", "retroarch-diatom.sh")],
                                             capture_output=True, text=True).stdout.strip()
        self.assertTrue(run("true").endswith("fixmaster/fonts.conf]"))
        self.assertEqual(run("export FONTCONFIG_FILE=/mia.conf"), "[/mia.conf]")      # already set: left alone

    def test_crusty_libudev_is_set_only_when_needed(self):
        sd, ports, zy = self.tree(); real = os.path.join(sd, "libudev.so.1"); open(real, "w").write("x")
        run = lambda env, ext="": subprocess.run(["bash", "-c", '. "$1"; echo "[${CRUSTY_LIBUDEV:-}]"', "x", os.path.join(ports, "fixmaster", "retroarch-diatom.sh")],
                                                   env={**os.environ, "FM_LIBUDEV": real, **env}, capture_output=True, text=True).stdout.strip()
        self.assertEqual(run({}), "[%s]" % real)                               # not set: we set it
        self.assertEqual(run({"CRUSTY_LIBUDEV": "/mine.so"}), "[/mine.so]")    # already set: left alone
        self.assertEqual(run({"FM_LIBUDEV": "/nope"}), "[]")                   # no libudev on the system: nothing

    def test_splash_is_skipped_for_every_port_and_other_commands_pass(self):
        sd, ports, zy = self.tree(); d = os.path.join(sd, "game"); os.makedirs(os.path.join(d, "tools"))
        open(os.path.join(d, "tools", "splash"), "w").write("#!/bin/sh\necho x > %s/splash.out\n" % d); os.chmod(os.path.join(d, "tools", "splash"), 0o755)
        script = ('ESUDO=""; . "$1"; cd "$2"; $ESUDO ./tools/splash a 2000 & wait; $ESUDO splash a 2000; $ESUDO "$2/tools/splash"; '
                  'sleep 30 & P=$!; $ESUDO kill $P && echo KILL; $ESUDO env FOO=1 sh -c "echo env-\\$FOO"; $ESUDO chmod 600 tools/splash && echo CHMOD')
        r = subprocess.run(["bash", "-c", script, "x", os.path.join(ports, "fixmaster", "retroarch-diatom.sh"), d], capture_output=True, text=True, timeout=20)
        self.assertFalse(os.path.exists(os.path.join(d, "splash.out")), r.stderr)
        self.assertEqual(r.stdout.split(), ["KILL", "env-1", "CHMOD"])

    def test_splash_is_reported_and_fixed(self):
        sd, ports, zy = self.tree(); env = dict(os.environ, ZY_SD=sd)
        open(os.path.join(ports, "Sp.sh"), "w").write(RA.replace("retroarch", "echo") + '\n$ESUDO ./tools/splash "screenshot.png" 2000 &\n')
        scan = lambda: subprocess.run([sys.executable, "-I", ENGINE, "scan", "--ports", ports, "--tsv"], env=env, capture_output=True, text=True).stdout
        self.assertIn("script_splash", scan())
        self.assertEqual(subprocess.run([sys.executable, "-I", ENGINE, "fix", "retroarch_diatom", "Sp", "--ports", ports], env=env, capture_output=True).returncode, 0)
        self.assertNotIn("script_splash", scan())

    def test_bare_splash_command_is_reported(self):
        sd, ports, zy = self.tree(); env = dict(os.environ, ZY_SD=sd)
        open(os.path.join(ports, "Bare.sh"), "w").write(RA.replace("retroarch", "echo") + '\n$ESUDO splash "splash.png" 10000 &\n')
        open(os.path.join(ports, "NoSp.sh"), "w").write(RA.replace("retroarch", "echo") + '\n# $ESUDO splash qui e un commento\n')
        out = subprocess.run([sys.executable, "-I", ENGINE, "scan", "--ports", ports, "--tsv"], env=env, capture_output=True, text=True).stdout
        self.assertEqual([l for l in out.splitlines() if "script_splash" in l and "Bare" in l].__len__(), 1)
        self.assertFalse([l for l in out.splitlines() if "script_splash" in l and "NoSp" in l])

    def test_weston_ports_are_flagged_without_a_fix(self):
        sd, ports, zy = self.tree(); env = dict(os.environ, ZY_SD=sd)
        open(os.path.join(ports, "Wst.sh"), "w").write(RA.replace("retroarch", "echo") + '\nweston_runtime="weston_pkg_0.2"\n$ESUDO ./westonwrap.sh drm gl kiosk system\n')
        open(os.path.join(ports, "Ok.sh"), "w").write(RA.replace("retroarch", "echo") + '\n# westonwrap.sh si usa solo altrove\n')
        out = subprocess.run([sys.executable, "-I", ENGINE, "scan", "--ports", ports, "--tsv"], env=env, capture_output=True, text=True).stdout.splitlines()
        hits = [l for l in out if "script_weston" in l]
        self.assertEqual(len(hits), 1); self.assertIn("Wst", hits[0])

    def call(self, zy, ports, mode, *args):
        ud = os.path.join(os.path.dirname(zy), "ud"); os.makedirs(os.path.join(ud, "fixmaster"), exist_ok=True)
        if mode: open(os.path.join(ud, "fixmaster", "display-mode"), "w").write(mode + "\n")
        out = os.path.join(ud, "args.txt")
        env = dict(os.environ, OUT=out, ZYPEROS_DIR=zy, USERDATA_PATH=ud)
        r = subprocess.run(["bash", "-c", '. "$1"; shift; /usr/bin/retroarch "$@"', "x", os.path.join(ports, "fixmaster", "retroarch-diatom.sh"), *args], env=env, capture_output=True, text=True)
        return r.returncode, open(out).read().strip() if os.path.exists(out) else ""

    def test_modes(self):
        sd, ports, zy = self.tree(); core = os.path.join(ports, "ra", "x_libretro.so")
        self.assertEqual(self.call(zy, ports, None, "-L", core), (0, "--core %s --display square --border blur" % core))
        self.assertEqual(self.call(zy, ports, "bars", "--config", "c.cfg", "-L", core, "game.rom"), (0, "--core %s --display square --rom game.rom" % core))
        self.assertEqual(self.call(zy, ports, "stretch", "-L", core)[1], "--core %s --display stretch" % core)
        self.assertEqual(self.call(zy, ports, "blur", "-L", "/nope.so")[0], 1)

    def test_real_retroarch_wins(self):
        sd, ports, zy = self.tree(); fake = os.path.join(sd, "realra"); open(fake, "w").write("#!/bin/sh\n"); os.chmod(fake, 0o755)
        r = subprocess.run(["bash", "-c", '. "$1"; declare -F /usr/bin/retroarch >/dev/null && echo DEFINED || echo none', "x", os.path.join(ports, "fixmaster", "retroarch-diatom.sh")],
                           env=dict(os.environ, FM_RETROARCH=fake), capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "none")

    def test_fix_adds_one_guarded_line_and_undo(self):
        sd, ports, zy = self.tree(); mod = os.path.join(zy, "portmaster", "mod_ZyperOS.txt"); orig = open(mod).read()
        env = dict(os.environ, ZY_SD=sd)
        self.assertIn(("Ra", "script_retroarch"), {(f[1], f[2]) for f in [l.split("\t") for l in subprocess.run([sys.executable, "-I", ENGINE, "scan", "--ports", ports, "--tsv", "--lang", "en"], env=env, capture_output=True, text=True).stdout.splitlines()]})
        r = subprocess.run([sys.executable, "-I", ENGINE, "fix", "retroarch_diatom", "Ra", "--ports", ports], env=env, capture_output=True, text=True); self.assertEqual(r.returncode, 0, r.stdout)
        text = open(mod).read(); self.assertEqual(text.count("retroarch-diatom.sh"), 3)  # comment + test + source (one guarded line)
        self.assertEqual(subprocess.run(["bash", "-n", mod]).returncode, 0)
        out = subprocess.run([sys.executable, "-I", ENGINE, "scan", "--ports", ports, "--tsv"], env=env, capture_output=True, text=True).stdout
        self.assertNotIn("script_retroarch", out)
        self.assertEqual(subprocess.run([sys.executable, "-I", ENGINE, "fix", "retroarch_diatom", "Ra", "--ports", ports], env=env, capture_output=True).returncode, 1)  # already there
        self.assertEqual(subprocess.run([sys.executable, "-I", ENGINE, "undo", "--ports", ports], env=env, capture_output=True).returncode, 0)
        self.assertEqual(open(mod).read(), orig)



class WestonAllegro(unittest.TestCase):
    """Weston ports whose game is Allegro 4: run directly with FixMaster's SDL2 build of Allegro (no per-port patch)."""
    def elf(self, path, needed):
        """Minimal little-endian ELF64 with a DT_NEEDED list."""
        import struct
        strtab = b"\0" + b"".join(n.encode() + b"\0" for n in needed)
        offs, o = [], 1
        for n in needed:
            offs.append(o); o += len(n) + 1
        dyn = b"".join(struct.pack("<qQ", 1, x) for x in offs) + struct.pack("<qQ", 0, 0)
        body_off = 64
        dyn_off = body_off; str_off = dyn_off + len(dyn); sh_off = (str_off + len(strtab) + 7) & ~7
        h = bytearray(64); h[0:4] = b"\x7fELF"; h[4] = 2; h[5] = 1; h[6] = 1
        struct.pack_into("<Q", h, 0x28, sh_off); struct.pack_into("<HH", h, 0x3A, 64, 3)
        sh = struct.pack("<IIQQQQIIQQ", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
        sh += struct.pack("<IIQQQQIIQQ", 0, 6, 0, 0, dyn_off, len(dyn), 2, 0, 8, 16)      # .dynamic, link -> section 2
        sh += struct.pack("<IIQQQQIIQQ", 0, 3, 0, 0, str_off, len(strtab), 0, 0, 1, 0)    # .dynstr
        data = bytes(h) + dyn + strtab
        data += b"\0" * (sh_off - len(data)) + sh
        open(path, "wb").write(data); os.chmod(path, 0o755)

    WESTON = 'weston_dir=/tmp/weston\n$ESUDO env WRAPPED_LIBRARY_PATH=$game_libs weston_preload=x \\\n$weston_dir/westonwrap.sh drm gl kiosk system \\\nULTRADIR=$GAMEDIR XDG_DATA_HOME=$CONFDIR $GAMEDIR/$BINARY\n'

    def make(self, needed, with_lib=True):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); p = t.name
        os.makedirs(os.path.join(p, "al", "libs.aarch64"))
        open(os.path.join(p, "Al.sh"), "w").write(HEAD % "al" + self.WESTON)
        self.elf(os.path.join(p, "al", "game.aarch64"), needed)
        if "liballeg.so.4.4" in needed:
            open(os.path.join(p, "al", "libs.aarch64", "liballeg.so.4.4"), "wb").write(b"x")
        if with_lib:
            os.makedirs(os.path.join(p, "fixmaster", "libs", "allegro-sdl2"))
            open(os.path.join(p, "fixmaster", "libs", "allegro-sdl2", "liballeg.so.4.4"), "wb").write(b"x")
        # the engine copy the shim calls lives next to the library
        import shutil
        os.makedirs(os.path.join(p, "fixmaster"), exist_ok=True)
        shutil.copy(ENGINE, os.path.join(p, "fixmaster", "fixmaster.py"))
        return p

    def weston_run(self, p, *args, **env):
        r = subprocess.run([sys.executable, "-I", os.path.join(p, "fixmaster", "fixmaster.py"), "weston-run", *args],
                           env=dict(os.environ, FIXMASTER_DRYRUN="1", **env), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def args(self, p):
        g = os.path.join(p, "al", "game.aarch64")
        return ["env", "WRAPPED_LIBRARY_PATH=%s/al/libs.aarch64:/x" % p, "weston_preload=/w/libegl.so", "/tmp/weston/westonwrap.sh", "drm", "gl", "kiosk", "system",
                "ULTRADIR=/u", "XDG_DATA_HOME=/c/", g, "--opt"]

    def test_allegro_game_runs_directly_with_the_sdl2_library_first(self):
        p = self.make(["liballeg.so.4.4", "libc.so.6"])
        r = self.weston_run(p, *self.args(p), LD_LIBRARY_PATH="/sys")
        self.assertEqual(r["mode"], "direct")
        self.assertEqual(r["cmd"], [os.path.join(p, "al", "game.aarch64"), "--opt"])
        parts = r["ld"].split(":")
        self.assertEqual(parts[0], os.path.join(p, "fixmaster", "libs", "allegro-sdl2"))        # ours before the port's own (X11) copy
        self.assertEqual(parts[1], os.path.join(p, "al", "libs.aarch64")); self.assertEqual(parts[-1], "/sys")
        self.assertEqual(r["env"], {"ULTRADIR": "/u", "XDG_DATA_HOME": "/c/"})

    def test_other_games_and_missing_library_run_as_the_script_asked(self):
        p = self.make(["libSDL2-2.0.so.0", "libc.so.6"])
        self.assertEqual(self.weston_run(p, *self.args(p))["mode"], "as-is")                      # not Allegro: untouched
        p = self.make(["liballeg.so.4.4"], with_lib=False)
        self.assertEqual(self.weston_run(p, *self.args(p))["mode"], "as-is")                      # library not installed: untouched
        p = self.make(["liballeg.so.4.4"])
        self.assertEqual(self.weston_run(p, "/tmp/weston/westonwrap.sh", "cleanup")["mode"], "as-is")

    def test_scan_offers_the_fix_for_allegro_only(self):
        p = self.make(["liballeg.so.4.4"], with_lib=False)
        f = [x for x in findings(p, "scan") if x[2].startswith("script_weston")]
        self.assertEqual([(x[2], x[3]) for x in f], [("script_weston_allegro", "allegro_sdl2")])
        p = self.make(["libSDL2-2.0.so.0"], with_lib=False)
        self.assertEqual([(x[2], x[3]) for x in findings(p, "scan") if x[2].startswith("script_weston")], [("script_weston", "")])

    def test_headless_crusty_weston_ports_are_not_flagged(self):
        # Search and Rescue II / Fire Madness / Crop and Claw 2 start fine on ZyperOS
        p = self.make(["libSDL2-2.0.so.0"], with_lib=False)
        open(os.path.join(p, "Al.sh"), "w").write(HEAD % "al" + '$ESUDO env X=1 $weston_dir/westonwrap.sh headless noop kiosk crusty_x11egl \\\nA=b $GAMEDIR/$BINARY\n')
        self.assertEqual([x for x in findings(p, "scan") if x[2].startswith("script_weston")], [])

    def test_put_game_files_here_means_game_files_missing_not_error(self):
        p = self.make(["libSDL2-2.0.so.0"], with_lib=False)
        os.makedirs(os.path.join(p, "al", "gamedata")); open(os.path.join(p, "al", "gamedata", "Put game files here"), "w").write("")
        f = [x for x in findings(p, "scan") if x[2] == "log_game_file"]
        self.assertEqual([x[0] for x in f], ["info"])
        open(os.path.join(p, "al", "gamedata", "game.bin"), "w").write("x")
        self.assertEqual([x for x in findings(p, "scan") if x[2] == "log_game_file"], [])

    def test_empty_data_folders_explain_a_crash(self):
        p = self.make(["libSDL2-2.0.so.0"], with_lib=False)
        for d in ("data", "gfx"):
            os.makedirs(os.path.join(p, "al", d)); open(os.path.join(p, "al", d, ".gitkeep"), "w").write("")
        open(os.path.join(p, "al", "log.txt"), "w").write("./run.sh: line 3: 12 Segmentation fault  box64 ./prog\n")
        ids = {x[2]: x[0] for x in findings(p, "scan")}
        self.assertEqual(ids.get("log_game_file"), "info"); self.assertNotIn("log_segv", ids)

    def test_scan_progress_lines_are_opt_in_and_end_at_the_total(self):
        p = self.make(["libSDL2-2.0.so.0"], with_lib=False)
        run = lambda *a: subprocess.run([sys.executable, "-I", ENGINE, "scan", "--ports", p, "--tsv", *a], capture_output=True, text=True).stdout.splitlines()
        self.assertFalse([l for l in run() if l.startswith("P\t")])
        pl = [l.split("\t") for l in run("--progress") if l.startswith("P\t")]
        self.assertEqual(pl[0][1:], ["Al", "0", "1"]); self.assertEqual(pl[-1][1:], ["", "1", "1"])
        self.assertEqual([l for l in run("--progress") if not l.startswith("P\t")], run())      # the result itself is unchanged

    def test_fix_downloads_the_library_into_its_own_folder(self):
        url = LibDownload.serve(self)
        p = self.make(["liballeg.so.4.4"], with_lib=False)
        r = subprocess.run([sys.executable, "-I", ENGINE, "fix", "allegro_sdl2", "Al", "--ports", p, "--json"],
                           env=dict(os.environ, FIXMASTER_LIBS_URL=url, FIXMASTER_SYSLIBS="/nonexistent"), capture_output=True, text=True)
        self.assertTrue(json.loads(r.stdout.strip().splitlines()[-1])["ok"], r.stdout)
        self.assertTrue(os.path.getsize(os.path.join(p, "fixmaster", "libs", "allegro-sdl2", "liballeg.so.4.4")) > 100000)
        self.assertNotIn("liballeg.so.4.4", os.listdir(os.path.join(p, "fixmaster", "libs")))      # not on the shared path: only the shim uses it


class LibDownload(unittest.TestCase):
    """The single-library download: a local server stands in for GitHub."""
    def serve(self, tamper=None):
        import http.server, threading, functools
        root = os.path.join(os.path.dirname(os.path.abspath(ENGINE)), "..", "libs", "aarch64")
        class H(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_GET(self):
                if tamper and self.path.endswith(tamper):
                    self.send_response(200); self.end_headers(); self.wfile.write(b"not the library"); return
                super().do_GET()
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=root))
        threading.Thread(target=srv.serve_forever, daemon=True).start(); self.addCleanup(srv.shutdown)
        return "http://127.0.0.1:%d" % srv.server_address[1]

    def setup_port(self, p, log):
        os.makedirs(os.path.join(p, "pp")); open(os.path.join(p, "Pp.sh"), "w").write(HEAD % "pp")
        open(os.path.join(p, "pp", "log.txt"), "w").write(log)

    def run_fix(self, p, url):
        env = dict(os.environ, FIXMASTER_LIBS_URL=url, FIXMASTER_SYSLIBS="/nonexistent")
        r = subprocess.run([sys.executable, "-I", ENGINE, "fix", "lib_download", "Pp", "--ports", p, "--json"], env=env, capture_output=True, text=True)
        return json.loads(r.stdout.strip().splitlines()[-1])

    LOG = "./g: error while loading shared libraries: libcairo.so.2: cannot open shared object file\n"

    def test_scan_offers_the_download_for_a_known_library_only(self):
        with tempfile.TemporaryDirectory() as p:
            self.setup_port(p, self.LOG)
            f = [x for x in findings(p, "scan")]
            self.assertIn("log_missing_lib_dl", [x[2] for x in f])
        with tempfile.TemporaryDirectory() as p:
            self.setup_port(p, self.LOG.replace("libcairo.so.2", "libnothing.so.9"))
            self.assertIn("log_missing_lib", [x[2] for x in findings(p, "scan")])

    def test_one_finding_per_missing_library(self):
        with tempfile.TemporaryDirectory() as p:
            self.setup_port(p, "./g: error while loading shared libraries: libopusfile.so.0: cannot open shared object file: No such file or directory\n")
            ids = [x[2] for x in findings(p, "scan") if x[2].startswith("log_missing_lib")]
            self.assertEqual(ids, ["log_missing_lib_dl"])

    def test_download_brings_the_library_and_its_missing_dependencies(self):
        url = self.serve()
        with tempfile.TemporaryDirectory() as p:
            self.setup_port(p, self.LOG)
            r = self.run_fix(p, url)
            self.assertTrue(r["ok"], r)
            got = set(os.listdir(os.path.join(p, "fixmaster", "libs")))
            self.assertIn("libcairo.so.2", got); self.assertIn("libpixman-1.so.0", got); self.assertIn("libxcb.so.1", got)
            self.assertFalse([g for g in got if g.endswith("-part")])
            self.assertFalse([x for x in findings(p, "scan") if x[2].startswith("log_missing_lib")])   # installed: neither offered nor reported (the log is old)

    def test_bundled_gpu_driver_named_wayland_egl_is_replaced_and_undoable(self):
        url = self.serve()
        with tempfile.TemporaryDirectory() as p:
            self.setup_port(p, "")
            os.makedirs(os.path.join(p, "pp", "libs"))
            big = os.path.join(p, "pp", "libs", "libwayland-egl.so"); open(big, "wb").write(b"M" * (2 << 20))
            ids = {x[2]: x for x in findings(p, "scan")}
            self.assertEqual(ids["lib_gpu_blob"][0], "error"); self.assertEqual(ids["lib_gpu_blob"][3], "wayland_egl_stub")
            env = dict(os.environ, FIXMASTER_LIBS_URL=url, FIXMASTER_SYSLIBS="/nonexistent")
            r = subprocess.run([sys.executable, "-I", ENGINE, "fix", "wayland_egl_stub", "Pp", "--ports", p, "--json"], env=env, capture_output=True, text=True)
            self.assertTrue(json.loads(r.stdout.strip().splitlines()[-1])["ok"], r.stdout)
            self.assertFalse(os.path.exists(big))
            self.assertTrue(os.path.getsize(os.path.join(p, "fixmaster", "libs", "libwayland-egl.so")) < 100000)
            self.assertNotIn("lib_gpu_blob", [x[2] for x in findings(p, "scan")])
            self.assertEqual(subprocess.run([sys.executable, "-I", ENGINE, "undo", "--ports", p], env=env, capture_output=True).returncode, 0)
            self.assertEqual(os.path.getsize(big), 2 << 20)

    def test_small_real_wayland_egl_is_left_alone(self):
        with tempfile.TemporaryDirectory() as p:
            self.setup_port(p, ""); os.makedirs(os.path.join(p, "pp", "libs"))
            open(os.path.join(p, "pp", "libs", "libwayland-egl.so.1"), "wb").write(b"x" * 10000)
            self.assertNotIn("lib_gpu_blob", [x[2] for x in findings(p, "scan")])

    def test_wrong_checksum_is_discarded(self):
        url = self.serve(tamper="libcairo.so.2")
        with tempfile.TemporaryDirectory() as p:
            self.setup_port(p, self.LOG)
            r = self.run_fix(p, url)
            self.assertFalse(r["ok"]); self.assertIn("sha256", r["msg"])
            self.assertFalse(os.path.exists(os.path.join(p, "fixmaster", "libs", "libcairo.so.2")))

    def test_server_down_says_what_to_do_by_hand(self):
        with tempfile.TemporaryDirectory() as p:
            self.setup_port(p, self.LOG)
            r = self.run_fix(p, "http://127.0.0.1:9")
            self.assertFalse(r["ok"]); self.assertIn("libcairo.so.2", r["msg"]); self.assertIn("fixmaster/libs", r["msg"])


if __name__ == "__main__":
    unittest.main()
