"""Regression tests. GVFS is faked: no server, mount, or keyring is touched."""
import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader(
    "smb_mapper", str(Path(__file__).resolve().parent.parent / "bin/smb-mapper"))
m = importlib.util.module_from_spec(importlib.util.spec_from_loader("smb_mapper", loader))
loader.exec_module(m)

RECORD = {"id": "abc", "label": "NAS", "host": "nas.local", "share": "media",
          "username": "alex", "domain": "", "port": 445, "guest": False, "automount": True}


class GLibError(Exception):
    message = "failed"


def fake_gi(asks, succeeds, hang=False):
    """GVFS that asks for a password `asks` times unless the prompt is aborted."""
    log = {"replies": [], "passwords": [], "cancelled": False}
    state = {"mounted": False, "done": None, "timeout": None}

    class Operation:
        def connect(self, _name, callback): self.callback = callback
        def set_username(self, _v): pass
        def set_domain(self, _v): pass
        def set_anonymous(self, _v): pass
        def set_password_save(self, _v): pass
        def set_password(self, value): log["passwords"].append(value)
        def reply(self, value): log["replies"].append(value)

    class File:
        def find_enclosing_mount(self, _c):
            if not state["mounted"]:
                raise GLibError()
            root = types.SimpleNamespace(get_path=lambda: str(m.gvfs_root() / "x"))
            return types.SimpleNamespace(get_root=lambda: root)

        def mount_enclosing_volume(self, _flags, op, _cancel, done):
            state.update(op=op, done=done)

        def mount_enclosing_volume_finish(self, _result):
            if not succeeds:
                raise GLibError()
            state["mounted"] = True

    class Loop:
        def quit(self): pass
        def run(self):
            for _ in range(asks):
                state["op"].callback(state["op"], "", "", "", 0)
                if log["replies"][-1] == "ABORTED":
                    break
            state["timeout"]() if hang else state["done"](File(), None)

    def timeout_add(_seconds, callback):
        state["timeout"] = callback
        return 1

    gio = types.SimpleNamespace(
        File=types.SimpleNamespace(new_for_uri=lambda _u: File()), MountOperation=Operation,
        PasswordSave=types.SimpleNamespace(NEVER=0),
        MountOperationResult=types.SimpleNamespace(HANDLED="HANDLED", ABORTED="ABORTED"),
        MountMountFlags=types.SimpleNamespace(NONE=0),
        Cancellable=lambda: types.SimpleNamespace(cancel=lambda: log.update(cancelled=True)))
    glib = types.SimpleNamespace(Error=GLibError, MainLoop=Loop,
                                 timeout_add_seconds=timeout_add, source_remove=lambda _i: None)
    repo = types.ModuleType("gi.repository")
    repo.Gio, repo.GLib = gio, glib
    gi = types.ModuleType("gi")
    gi.require_version, gi.repository = lambda *_: None, repo
    return {"gi": gi, "gi.repository": repo}, log


class Fixes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = {"XDG_RUNTIME_DIR": tmp.name, "OMARCHY_SMB_TEST": "",
               "OMARCHY_SMB_CONFIG_DIR": tmp.name + "/config",
               "OMARCHY_SMB_SHARES_DIR": tmp.name + "/Shares",
               "OMARCHY_SMB_RUNTIME_DIR": tmp.name + "/runtime"}
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        (self.root / "gvfs").mkdir()

    def matches(self, name, **changes):
        folder = self.root / "gvfs" / name
        folder.mkdir()
        try:
            return m.gvfs_path_for({**RECORD, **changes}) == str(folder)
        finally:
            folder.rmdir()

    def test_only_the_exact_share_matches(self):
        base = "smb-share:server=nas.local,share=media,user=alex"
        self.assertTrue(self.matches(base))
        self.assertTrue(self.matches("smb-share:server=nas.local,share=my%20files,user=alex", share="My Files"))
        self.assertTrue(self.matches("smb-share:port=1445,server=nas.local,share=media,user=alex", port=1445))
        self.assertTrue(self.matches("smb-share:server=nas.local,share=media", username="", guest=True))
        self.assertFalse(self.matches("smb-share:server=nas.local,share=media2,user=alex"))
        self.assertFalse(self.matches("smb-share:server=192.168.1.50,share=media,user=alex", host="192.168.1.5"))
        self.assertFalse(self.matches("smb-share:server=nas.local,share=media,user=alice"))
        self.assertFalse(self.matches(base, port=1445))

    def attempt(self, **kwargs):
        modules, log = fake_gi(**kwargs)
        with mock.patch.dict(sys.modules, modules):
            try:
                return m.gio_mount(RECORD, "pw"), log
            except m.HelperError as exc:
                return exc, log

    def test_refused_password_is_sent_once(self):
        result, log = self.attempt(asks=50, succeeds=False)
        self.assertIsInstance(result, m.CredentialsRejected)
        self.assertEqual(log["passwords"], ["pw"])
        self.assertEqual(log["replies"], ["HANDLED", "ABORTED"])

    def test_good_password_mounts(self):
        result, log = self.attempt(asks=1, succeeds=True)
        self.assertEqual(result, str(self.root / "gvfs/x"))
        self.assertEqual(log["passwords"], ["pw"])

    def test_offline_server_times_out_without_a_login_failure(self):
        result, log = self.attempt(asks=0, succeeds=False, hang=True)
        self.assertIsInstance(result, m.HelperError)
        self.assertNotIsInstance(result, m.CredentialsRejected)
        self.assertTrue(log["cancelled"])

    def call(self, command, *args):
        with mock.patch.object(m, "emit") as emit, \
                mock.patch.object(m, "read_stdin_object", return_value={}):
            command(list(args))
        return emit.call_args.args[0]

    def test_disconnect_and_refused_login_pause_automount(self):
        os.environ["OMARCHY_SMB_TEST"] = "1"
        m.save_store({"version": 1, "shares": [dict(RECORD)]})
        m.write_private_json(m.secret_map_file(), {"abc": "pw"})
        self.assertEqual(len(self.call(m.cmd_automount)["mounted"]), 1)
        self.call(m.cmd_unmount, "abc")
        self.assertEqual(self.call(m.cmd_automount)["mounted"], [])
        self.call(m.cmd_mount, "abc")
        self.assertEqual(m.pause_reason("abc"), "")
        m.gio_unmount(RECORD)
        with mock.patch.object(m, "gio_mount", side_effect=m.CredentialsRejected("no")) as attempt:
            self.assertTrue(self.call(m.cmd_automount)["errors"][0]["paused"])
            self.call(m.cmd_automount)
            self.assertEqual(attempt.call_count, 1)

    def test_offline_server_is_retried(self):
        os.environ["OMARCHY_SMB_TEST"] = "1"
        m.save_store({"version": 1, "shares": [dict(RECORD)]})
        m.write_private_json(m.secret_map_file(), {"abc": "pw"})
        with mock.patch.object(m, "gio_mount", side_effect=m.HelperError("offline")) as attempt:
            self.call(m.cmd_automount)
            self.call(m.cmd_automount)
            self.assertEqual(attempt.call_count, 2)

    def test_file_manager_choice(self):
        with mock.patch.object(m, "command_which", side_effect=lambda n: n in {"folio", "uwsm-app"}):
            self.assertEqual(m.file_manager_command("/p", "smb://u"), ["uwsm-app", "--", "folio", "/p"])
        with mock.patch.object(m, "command_which", side_effect=lambda n: n == "nautilus"):
            self.assertEqual(m.file_manager_command("/p", "smb://u"), ["nautilus", "--new-window", "smb://u"])


if __name__ == "__main__":
    unittest.main()
