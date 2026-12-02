#!/usr/bin/env python3
"""Offline regression tests for k8s-incident-analysis scripts."""

import datetime as dt
import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent


def load_module(filename: str):
    path = SCRIPTS_DIR / filename
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class GatusRuntimeSnapshotTests(unittest.TestCase):
    def test_empty_results_reported_as_unknown_and_cross_tz_rfc3339nano_sorting(self) -> None:
        sample = [
            {"group": "g", "name": "empty", "key": "g_empty", "results": []},
            {
                "group": "g",
                "name": "ok-plus8",
                "key": "g_ok_plus8",
                "results": [{"timestamp": "2026-12-02T09:00:00.9+08:00", "success": True}],
            },
            {
                "group": "g",
                "name": "ok-utc-nano",
                "key": "g_ok_utc_nano",
                "results": [{"timestamp": "2026-12-02T01:00:00.123456789Z", "success": True}],
            },
            {
                "group": "g",
                "name": "fail",
                "key": "g_fail",
                "results": [{"timestamp": "2026-12-02T01:01:00.000000001Z", "success": False}],
            },
        ]
        with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as f:
            json.dump(sample, f)
            tmp_path = Path(f.name)
        try:
            json_out = subprocess.check_output(
                [sys.executable, str(SCRIPTS_DIR / "gatus-runtime-snapshot.py"), "--raw-file", str(tmp_path), "--json"],
                text=True,
            )
            data = json.loads(json_out)
            self.assertEqual(data["summary"]["current_failed"], 1)
            self.assertEqual(data["summary"]["current_unknown"], 1)
            self.assertEqual([e["key"] for e in data["current_unknown"]], ["g_empty"])
            self.assertEqual(data["summary"]["window_start"], "2026-12-02T01:00:00.123456789Z")
            self.assertEqual(data["summary"]["window_end"], "2026-12-02T01:01:00.000000001Z")

            text_out = subprocess.check_output(
                [sys.executable, str(SCRIPTS_DIR / "gatus-runtime-snapshot.py"), "--raw-file", str(tmp_path)],
                text=True,
            )
            self.assertIn("current unknown (no results yet): 1", text_out)
            self.assertIn("g/empty key=g_empty", text_out)
        finally:
            tmp_path.unlink(missing_ok=True)


class MonitoringLogReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mlr = load_module("monitoring-log-report.py")

    def test_vl_query_keeps_container_outside_stream(self) -> None:
        start = dt.datetime(2026, 12, 2, 1, 0, tzinfo=dt.timezone.utc)
        end = dt.datetime(2026, 12, 2, 2, 0, tzinfo=dt.timezone.utc)
        section = self.mlr.VLSection("gatus", "observability", "gatus.*", "app")
        query = self.mlr.vl_query(section, start, end)
        self.assertIn('_stream:{k_namespace_name="observability",k_pod_name=~"gatus.*"} k_container_name:="app"', query)

    def test_skip_kubectl_rejects_zero_active_sections(self) -> None:
        args = self.mlr.build_parser().parse_args(
            ["--kubectl-section", "name=am,namespace=obs,pod=p,container=c", "--skip-kubectl"]
        )
        with self.assertRaises(ValueError):
            self.mlr.build_sections(args)

    def test_end_cutoff_precision_including_nanoseconds(self) -> None:
        end = dt.datetime(2026, 12, 2, 2, 0, 0, tzinfo=dt.timezone.utc)
        lines = [
            "2026-12-02T01:59:59.999999999Z before-end",
            "2026-12-02T02:00:00.000000000Z exact-end",
            "2026-12-02T02:00:00.000000001Z one-ns-past-end",
            "2026-12-02T02:00:01Z one-sec-past-end",
            "continuation line without timestamp",
        ]
        kept = self.mlr.filter_lines_before_end(lines, end)
        self.assertEqual(
            kept,
            [
                "2026-12-02T01:59:59.999999999Z before-end",
                "2026-12-02T02:00:00.000000000Z exact-end",
                "continuation line without timestamp",
            ],
        )


class RouterNetworkSnapshotTests(unittest.TestCase):
    def test_remote_script_handles_empty_optional_vars_and_busybox_nslookup_portable(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            bin_dir = Path(tmpdir)
            uptime_file = bin_dir / "fake_uptime"
            uptime_file.write_text("100.00 100.00\n", encoding="utf-8")

            def write_shim(name: str, body: str) -> None:
                p = bin_dir / name
                p.write_text(body, encoding="utf-8")
                p.chmod(p.stat().st_mode | stat.S_IXUSR)

            # Shim ssh: replace /proc/uptime with a local fixture so test runs identically on macOS and Linux.
            write_shim(
                "ssh",
                "#!/usr/bin/env python3\n"
                "import subprocess, sys\n"
                "script = sys.stdin.read().replace('/proc/uptime', " + repr(str(uptime_file)) + ")\n"
                "proc = subprocess.run(['/bin/sh', '-s'], input=script, text=True)\n"
                "raise SystemExit(proc.returncode)\n",
            )
            write_shim(
                "nslookup",
                "#!/usr/bin/env sh\n"
                "printf 'Server:\\t\\t127.0.0.1\\nAddress:\\t127.0.0.1:53\\n\\n"
                "Name:\\t%s\\nAddress 1: 104.18.32.47\\n' \"$1\"\n",
            )
            for noop in ("ip", "birdc", "ubus", "netstat", "uci", "ping", "logread", "free"):
                write_shim(noop, "#!/usr/bin/env sh\nexit 0\n")

            env = {
                "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
                "HOME": tmpdir,
            }
            proc = subprocess.run(
                [str(SCRIPTS_DIR / "router-network-snapshot.sh"), "router-mine"],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}")
            self.assertNotIn("parameter not set", proc.stderr)
            self.assertIn("sample=Address 1: 104.18.32.47", proc.stdout)
            self.assertNotIn("127.0.0.1:53", proc.stdout)


if __name__ == "__main__":
    unittest.main()
