"""Yayın kapısı web testlerini PR'daki Web CI ile AYNI ortamda koşmalı (24.12: kapıda paketler kurulu değildi)."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from esham import report_gate

REPO = Path(__file__).resolve().parents[2]
REPORT = "web/content/reports/a.json"


@pytest.fixture
def npm(tmp_path, monkeypatch):
    """Sahte npm: çağrıları kaydeder; başarılı ``ci`` gerçek npm gibi kurulum işaretini yazar."""
    (tmp_path / REPORT).parent.mkdir(parents=True)
    (tmp_path / REPORT).write_text('{"slug": "a"}', encoding="utf-8")
    calls: list[str] = []
    codes = {"ci": 0, "test": 0}
    output = {"ci": "", "test": ""}

    def run(cmd, cwd, **_):
        assert Path(cwd) == tmp_path / "web"
        calls.append(" ".join(["npm", *cmd[1:]]))
        verb = cmd[1]
        if verb == "ci":
            (tmp_path / "web/node_modules").mkdir(exist_ok=True)
            if codes["ci"] == 0:
                (tmp_path / "web/node_modules/.package-lock.json").write_text("{}")
        return subprocess.CompletedProcess(cmd, codes[verb], output[verb], "")

    monkeypatch.setattr(report_gate.subprocess, "run", run)
    return tmp_path, calls, codes, output


def _gate(root):
    return report_gate.run_gate(root, changed=[REPORT], head_content=lambda rel: None)


def test_gate_installs_deps_once_before_tests(npm):
    root, calls, _, _ = npm
    assert _gate(root).status == "passed"
    assert calls == ["npm ci", "npm test"]
    assert _gate(root).status == "passed"
    assert calls == ["npm ci", "npm test", "npm test"]


def test_failed_install_blames_neither_code_nor_report(npm):
    root, calls, codes, _ = npm
    codes["ci"] = 1
    for _ in range(2):  # yarım kalan node_modules ikinci denemede kurulu sayılmaz
        with pytest.raises(RuntimeError, match="npm ci"):
            _gate(root)
    assert calls == ["npm ci", "npm ci"]
    assert (root / REPORT).exists()


def test_log_names_failed_test_even_when_output_is_long(npm, caplog):
    root, _, codes, output = npm
    codes["test"] = 1
    output["test"] = "not ok 23 - source-labels.test.mjs\n" + "ok\n" * 100
    with caplog.at_level("WARNING"):
        assert report_gate.npm_test(root) is False
    assert "source-labels.test.mjs" in caplog.text


def test_gate_runs_same_commands_as_web_ci(npm):
    root, calls, _, _ = npm
    _gate(root)
    web_ci = (REPO / ".github/workflows/web-ci.yml").read_text(encoding="utf-8")
    steps = re.findall(r"^\s+run: (npm (?:ci|test).*)$", web_ci, re.M)
    assert [s.strip() for s in steps] == calls
