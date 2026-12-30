#!/usr/bin/env python3
"""Render chezmoi templates and sanity-check the rendered output.

Checks performed per template:
- chezmoi execute-template must succeed (syntax/render errors fail the hook)
- rendered output is validated based on the target filename (suffix stripped):
  - *.yaml / *.yml: YAML parse (multi-doc)
  - *.json: JSON parse
  - *.toml: TOML parse
  - *.xml: XML parse
  - shell scripts (*.sh, or shebang bash/sh/zsh): bash -n syntax check
  - gitconfig-like names: git config --file <tmp> --list

The hook is intentionally local and uses the machine's chezmoi data, because
templates may depend on chezmoi variables and secret helpers.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    tomllib = None

try:
    import yaml
except ModuleNotFoundError:  # pragma: no cover
    yaml = None


def err(msg: str) -> None:
    print(msg, file=sys.stderr)


def run(cmd: list[str], *, input_text: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        input=input_text,
        text=True,
        capture_output=True,
    )


def render_template(path: Path) -> str:
    # Use stdin so we don't depend on chezmoi source-path resolution.
    proc = run(["chezmoi", "execute-template"], input_text=path.read_text(encoding="utf-8", errors="replace"))
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise ValueError(f"chezmoi execute-template failed:\n{detail}")
    return proc.stdout


def target_name(path: Path) -> str:
    name = path.name
    if name.endswith(".tmpl"):
        name = name[: -len(".tmpl")]
    return name


def looks_like_shell(name: str, content: str) -> bool:
    if name.endswith(".sh") or ".sh." in name:
        return True
    first = content.splitlines()[:1]
    if not first:
        return False
    line = first[0]
    return line.startswith("#!") and any(sh in line for sh in ("bash", "/sh", "zsh", "env sh", "env bash"))


def looks_like_nushell(name: str, content: str) -> bool:
    if name.endswith(".nu"):
        return True
    first = content.splitlines()[:1]
    if not first:
        return False
    line = first[0]
    return line.startswith("#!") and ("nu" in line)


def looks_like_gitconfig(name: str) -> bool:
    base = name
    # strip common chezmoi prefixes for matching only
    for prefix in ("dot_", "private_", "executable_", "readonly_", "symlink_"):
        if base.startswith(prefix):
            base = base[len(prefix):]
    return base in {"gitconfig", "gitconfig.tmpl"} or base.endswith("gitconfig")


def validate_yaml(path: str, content: str) -> None:
    if yaml is None:
        err(f"WARN: PyYAML not installed, skipping YAML validation for {path}")
        return
    # safe_load_all accepts multi-document files and empty documents.
    list(yaml.safe_load_all(content))


def validate_json(path: str, content: str) -> None:
    json.loads(content)


def validate_toml(path: str, content: str) -> None:
    if tomllib is None:
        err(f"WARN: tomllib not available, skipping TOML validation for {path}")
        return
    tomllib.loads(content)


def validate_xml(path: str, content: str) -> None:
    # ElementTree needs a single root; wrap if needed? No, config XML should have one root.
    ET.fromstring(content)


def validate_shell(path: str, content: str) -> None:
    bash = shutil.which("bash")
    if not bash:
        err(f"WARN: bash not found, skipping shell syntax check for {path}")
        return
    proc = run([bash, "-n"], input_text=content)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise ValueError(f"bash -n failed:\n{detail}")


def validate_gitconfig(path: str, content: str) -> None:
    git = shutil.which("git")
    if not git:
        err(f"WARN: git not found, skipping gitconfig validation for {path}")
        return
    with tempfile.NamedTemporaryFile("w", delete=False, suffix=".gitconfig", encoding="utf-8") as tmp:
        tmp.write(content)
        tmp_name = tmp.name
    try:
        proc = run([git, "config", "--list", "--file", tmp_name])
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip()
            raise ValueError(f"git config parse failed:\n{detail}")
    finally:
        os.unlink(tmp_name)


def validate_nushell(path: str, content: str) -> None:
    nu = shutil.which("nu")
    if not nu:
        err(f"WARN: nu not found, skipping nushell validation for {path}")
        return
    # nu-check prints "true"/"false" and exits 0; validate rendered content via a temp file.
    with tempfile.NamedTemporaryFile("w", delete=False, suffix=".nu", encoding="utf-8") as tmp:
        tmp.write(content)
        tmp_name = tmp.name
    try:
        quoted = tmp_name.replace("'", "'\\''")
        check = run([nu, "-c", f"nu-check '{quoted}'"])
        if check.stdout.strip() != "true":
            debug = run([nu, "-c", f"nu-check --debug '{quoted}'"])
            detail = (debug.stderr or debug.stdout or check.stderr or check.stdout).strip()
            raise ValueError(f"nu-check failed:\n{detail}")
    finally:
        os.unlink(tmp_name)


def validate_rendered(path: Path, rendered: str) -> None:
    if not rendered.strip():
        return

    name = target_name(path)
    lower = name.lower()

    if lower.endswith((".yaml", ".yml")):
        validate_yaml(str(path), rendered)
        return
    if lower.endswith(".json"):
        validate_json(str(path), rendered)
        return
    if lower.endswith(".toml"):
        validate_toml(str(path), rendered)
        return
    if lower.endswith(".xml"):
        validate_xml(str(path), rendered)
        return
    if looks_like_gitconfig(name):
        validate_gitconfig(str(path), rendered)
        return
    if looks_like_nushell(name, rendered):
        validate_nushell(str(path), rendered)
        return
    if looks_like_shell(name, rendered):
        validate_shell(str(path), rendered)
        return


def main(argv: list[str]) -> int:
    if shutil.which("chezmoi") is None:
        err("ERROR: chezmoi not found in PATH; cannot validate templates")
        return 1

    failed = False
    for arg in argv:
        path = Path(arg)
        try:
            rendered = render_template(path)
            validate_rendered(path, rendered)
        except Exception as exc:  # noqa: BLE001 - hook should report all validation failures
            err(f"Template validation failed for {path}:")
            err(f"  {exc}")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
