"""Everything the application imports from the research package is packaged.

The built application has no source tree beside it. An import that works in
development because `../src` is on the path, and is not listed in the spec,
fails only in the signed .app on somebody else's machine, which is the most
expensive place to find out. The spec is therefore checked against the
imports rather than kept in step by memory.
"""
from __future__ import annotations

import re
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
SPEC = APP / "askbase.spec"
IMPORT = re.compile(r"^(?:from|import)\s+(nl2sql_app(?:\.[\w.]+)?)", re.M)


def test_every_nl2sql_app_import_is_in_the_spec():
    spec = SPEC.read_text(encoding="utf-8")
    wanted = set()
    for src in sorted((APP / "askbase").glob("*.py")):
        for m in IMPORT.finditer(src.read_text(encoding="utf-8")):
            # `from nl2sql_app.bench.annotate import x` needs the module, and
            # PyInstaller needs each package above it to exist in the bundle.
            parts = m.group(1).split(".")
            wanted |= {".".join(parts[: i + 1]) for i in range(len(parts))}
    assert wanted, "no imports found, so this test is checking nothing"
    missing = sorted(w for w in wanted if f'"{w}"' not in spec)
    assert not missing, f"not in askbase.spec hiddenimports: {missing}"


# Версия живёт в трёх местах: pyproject десктопа, spec PyInstaller и PLIST в
# make_app.py. Разойдясь, они дают образ с одним номером в имени и другим
# внутри бандла, а имя файла берётся из Info.plist. Ошибка видна только после
# сборки, подписи и нотаризации, то есть в самом дорогом месте.
VERSION = re.compile(r'(?:^version = |version=|"CFBundleVersion": |"CFBundleShortVersionString": )"([\d.]+)"', re.M)


def test_the_application_version_is_the_same_everywhere():
    found = {}
    for name in ("pyproject.toml", "askbase.spec", "scripts/make_app.py"):
        text = (APP / name).read_text(encoding="utf-8")
        versions = set(VERSION.findall(text))
        assert versions, f"{name}: номер версии не найден"
        found[name] = versions
    everything = set().union(*found.values())
    assert len(everything) == 1, f"версии разошлись: {found}"


# В bash 3.2, который и стоит в macOS, «$PROFILE» внутри heredoc разбирается
# как имя переменной вместе с первым байтом кавычки-ёлочки, и под set -u
# сценарий падает с «PROFILE?: unbound variable». Поймали это уже на живом
# прогоне подписи. Фигурные скобки снимают неоднозначность, и правило дешевле
# проверить, чем вспомнить.
BARE_VAR_BEFORE_NON_ASCII = re.compile(r"\$[A-Za-z_][A-Za-z0-9_]*(?=[^\x00-\x7F])")


def test_shell_scripts_brace_variables_that_touch_non_ascii():
    bad = []
    for sh in sorted((APP / "scripts").glob("*.sh")):
        for m in BARE_VAR_BEFORE_NON_ASCII.finditer(sh.read_text(encoding="utf-8")):
            line = sh.read_text(encoding="utf-8")[: m.start()].count("\n") + 1
            bad.append(f"{sh.name}:{line}: {m.group(0)}")
    assert not bad, "нужны фигурные скобки, bash 3.2 съест первый байт символа: " + ", ".join(bad)
