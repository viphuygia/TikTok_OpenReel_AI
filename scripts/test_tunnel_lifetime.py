import os
from pathlib import Path
import secrets
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

import psutil
from webapp.tunnel_lifetime import HEADER, TunnelJob, retire_orphans


class OwnershipTests(unittest.TestCase):
    def test_only_this_install_without_parent(self):
        exe = Path("install/tunnel-client.exe")
        args = [str(exe), "run", "--control-plane.tunnel-id", "test",
                "--health.listen-addr", "127.0.0.1:3333", "--mcp.server-url",
                "http://127.0.0.1:8000/api/chatgpt/mcp", "--mcp.extra-headers", HEADER]
        def client():
            p = Mock()
            p.info = {"name":exe.name}
            p.exe.return_value = str(exe)
            p.cmdline.return_value = list(args)
            p.parent.return_value = None
            return p
        other, manual, tunnel, stale, live = [client() for i in range(5)]
        other.exe.return_value = "other/tunnel-client.exe"
        manual.cmdline.return_value[-1] = "unrelated"
        tunnel.cmdline.return_value[3] = "different"
        with patch.object(psutil, "process_iter", return_value=[manual, tunnel, stale]):
            self.assertEqual(retire_orphans(exe, "test"), 1)
        stale.terminate.assert_called_once()
        live.parent.return_value = Mock()
        for conflict in (live, other):
            with patch.object(psutil, "process_iter", return_value=[conflict]):
                with self.assertRaises(ValueError):
                    retire_orphans(exe, "test")
        for p in [other, manual, tunnel, live]:
            p.terminate.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows")
    def test_exclusive_and_released(self):
        name = secrets.token_hex()
        job = TunnelJob(name)
        try:
            with self.assertRaises(ValueError):
                TunnelJob(name)
            TunnelJob(name + "2").close()
        finally:
            job.close()
        TunnelJob(name).close()

    @unittest.skipUnless(os.name == "nt", "Windows")
    def test_abrupt_server_exit(self):
        script = """
import os, subprocess, sys
from webapp.tunnel_lifetime import TunnelJob
job = TunnelJob(sys.argv[1])
child = subprocess.Popen([sys.executable, '-c', 'import time;time.sleep(15)'],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
job.attach(child)
print(child.pid, flush=True)
sys.stdin.readline()
os._exit(17)
"""
        with subprocess.Popen([sys.executable, "-c", script, secrets.token_hex()],
                              cwd=Path(__file__).parent, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              text=True, creationflags=subprocess.CREATE_NO_WINDOW) as owner:
            child = psutil.Process(int(owner.stdout.readline()))
            self.assertTrue(child.is_running())
            owner.communicate("exit\n", timeout=5)
            self.assertEqual(owner.returncode, 17)
            child.wait(timeout=4)
            self.assertFalse(child.is_running())
