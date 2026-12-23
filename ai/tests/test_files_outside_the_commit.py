"""Files that git fetches separately are missing from the archive a build starts from."""

from __future__ import annotations

from cloudpilot_ai.contracts import Finding, Severity

from tests.test_selective_policy import PolicyParams, run_policy

APP = {"requirements.txt": "fastapi==0.115.0\n", "main.py": "from fastapi import FastAPI\n"}


def warnings(files: dict[str, str]) -> dict[str, Finding]:
    return {w.code: w for w in run_policy(APP | files, None, PolicyParams()).report.warnings}


def test_submodules_are_named() -> None:
    text = '[submodule "ui"]\n\tpath = vendor/ui\n\turl = https://github.com/acme/ui.git\n'
    found = warnings({".gitmodules": text})["GIT_SUBMODULES"]
    assert "vendor/ui" in found.message
    assert found.evidence[0].file_path == ".gitmodules"
    assert found.severity is Severity.INFO  # CloudPilot adds it to the build


def test_a_submodule_from_another_host_is_a_warning() -> None:
    text = '[submodule "ui"]\n\tpath = ui\n\turl = https://git.acme.dev/ui.git\n'
    assert warnings({".gitmodules": text})["GIT_SUBMODULES"].severity is Severity.WARNING


def test_large_files_are_named_and_other_attributes_are_not() -> None:
    text = "* text=auto\n# *.zip filter=lfs\n*.onnx filter=lfs diff=lfs merge=lfs -text\n"
    found = warnings({".gitattributes": text})["GIT_LARGE_FILES"]
    assert "*.onnx" in found.message
    assert "*.zip" not in found.message


def test_an_ordinary_repository_gets_neither() -> None:
    codes = warnings({".gitattributes": "* text=auto eol=lf\n", ".gitmodules": ""})
    assert not {"GIT_SUBMODULES", "GIT_LARGE_FILES"} & set(codes)
