#!/usr/bin/env python3
"""Render chezmoi templates and sanity-check the rendered output.

Checks performed per template:
- chezmoi execute-template must succeed (syntax/render errors fail the hook)
- rendered output is validated based on the target filename (suffix stripped):
  - *.yaml / *.yml: YAML parse (multi-doc)
  - *.json: JSON parse
  - *.toml: TOML parse
  - *.xml: XML parse
  - shell scripts (*.sh, bashrc/zshrc/profile, or shebang bash/sh/zsh): shell -n syntax check
  - gitconfig-like names: git config --file <tmp> --list
  - *.nu / nushell shebang: nu-check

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


def run_text(cmd: list[str], *, input_text: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, input=input_text, text=True, capture_output=True)


def render_template(path: Path) -> bytes:
    # Use stdin bytes so binary templates (e.g. pfx) are handled safely.
    proc = subprocess.run(
        ["chezmoi", "execute-template"],
        input=path.read_bytes(),
        capture_output=True,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or b"").decode("utf-8", errors="replace").strip() or (
            proc.stdout or b""
        ).decode("utf-8", errors="replace").strip()
        raise ValueError(f"chezmoi execute-template failed:\n{detail}")
    return proc.stdout or b""


def target_name(path: Path) -> str:
    name = path.name
    if name.endswith(".tmpl"):
        name = name[: -len(".tmpl")]
    return name


def shell_kind(name: str, content: str) -> str | None:
    lower = name.lower()
    base = lower
    for prefix in ("dot_", "private_", "executable_", "readonly_", "symlink_"):
        if base.startswith(prefix):
            base = base[len(prefix):]

    if base.endswith(".zsh") or base in {"zshrc", "zprofile", "zshenv", "zlogin", "zlogout"}:
        return "zsh"
    if base.endswith(".bash") or base in {"bashrc", "bash_profile", "bash_aliases", "bash_logout"}:
        return "bash"
    if base == "profile":
        return "sh"
    if lower.endswith(".sh") or ".sh." in lower:
        return "bash"

    first = content.splitlines()[:1]
    if not first:
        return None
    line = first[0]
    if not line.startswith("#!"):
        return None
    if "zsh" in line:
        return "zsh"
    if "bash" in line:
        return "bash"
    if "/sh" in line or "env sh" in line:
        return "sh"
    return None


def looks_like_shell(name: str, content: str) -> bool:
    return shell_kind(name, content) is not None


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
    for prefix in ("dot_", "private_", "executable_", "readonly_", "symlink_"):
        if base.startswith(prefix):
            base = base[len(prefix) :]
    return base in {"gitconfig", "gitconfig.tmpl"} or base.endswith("gitconfig")


def validate_yaml(path: str, content: str) -> None:
    if yaml is None:
        err(f"WARN: PyYAML not installed, skipping YAML validation for {path}")
        return
    list(yaml.safe_load_all(content))


def validate_json(path: str, content: str) -> None:
    json.loads(content)


def validate_toml(path: str, content: str) -> None:
    if tomllib is None:
        err(f"WARN: tomllib not available, skipping TOML validation for {path}")
        return
    tomllib.loads(content)


def validate_xml(path: str, content: str) -> None:
    ET.fromstring(content)


def validate_shell(path: str, content: str, *, kind: str = "bash") -> None:
    shell = shutil.which(kind) or (shutil.which("bash") if kind in {"sh", "bash"} else None)
    if not shell:
        err(f"WARN: {kind} not found, skipping shell syntax check for {path}")
        return
    flag = "-n"
    proc = run_text([shell, flag], input_text=content)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise ValueError(f"{kind} -n failed:\n{detail}")


def validate_gitconfig(path: str, content: str) -> None:
    git = shutil.which("git")
    if not git:
        err(f"WARN: git not found, skipping gitconfig validation for {path}")
        return
    with tempfile.NamedTemporaryFile("w", delete=False, suffix=".gitconfig", encoding="utf-8") as tmp:
        tmp.write(content)
        tmp_name = tmp.name
    try:
        proc = run_text([git, "config", "--list", "--file", tmp_name])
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
    with tempfile.NamedTemporaryFile("w", delete=False, suffix=".nu", encoding="utf-8") as tmp:
        tmp.write(content)
        tmp_name = tmp.name
    try:
        quoted = tmp_name.replace("'", "'\\''")
        check = run_text([nu, "-c", f"nu-check '{quoted}'"])
        if check.stdout.strip() != "true":
            debug = run_text([nu, "-c", f"nu-check --debug '{quoted}'"])
            detail = (debug.stderr or debug.stdout or check.stderr or check.stdout).strip()
            raise ValueError(f"nu-check failed:\n{detail}")
    finally:
        os.unlink(tmp_name)


def is_text_target(name: str) -> bool:
    lower = name.lower()
    base = lower
    for prefix in ("dot_", "private_", "executable_", "readonly_", "symlink_"):
        if base.startswith(prefix):
            base = base[len(prefix):]
    if lower.endswith((".yaml", ".yml", ".json", ".toml", ".xml", ".sh", ".nu", ".zsh", ".bash")):
        return True
    if ".sh." in lower:
        return True
    if base in {"zshrc", "zprofile", "zshenv", "zlogin", "zlogout", "bashrc", "bash_profile", "bash_aliases", "bash_logout", "profile"}:
        return True
    if looks_like_gitconfig(name):
        return True
    return False


def validate_rendered(path: Path, rendered: bytes) -> None:
    if not rendered.strip():
        return

    name = target_name(path)
    lower = name.lower()

    # Binary/non-text targets: render-success is the sanity check.
    if not is_text_target(name):
        # Still try shell/gitconfig detection from decoded content when possible.
        try:
            decoded = rendered.decode("utf-8")
        except UnicodeDecodeError:
            return
        kind = shell_kind(name, decoded)
        if looks_like_gitconfig(name):
            validate_gitconfig(str(path), decoded)
        elif looks_like_nushell(name, decoded):
            validate_nushell(str(path), decoded)
        elif kind:
            validate_shell(str(path), decoded, kind=kind)
        return

    try:
        content = rendered.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"rendered output is not valid UTF-8 for text target: {exc}") from exc

    if lower.endswith((".yaml", ".yml")):
        validate_yaml(str(path), content)
        return
    if lower.endswith(".json"):
        validate_json(str(path), content)
        return
    if lower.endswith(".toml"):
        validate_toml(str(path), content)
        return
    if lower.endswith(".xml"):
        validate_xml(str(path), content)
        return
    if looks_like_gitconfig(name):
        validate_gitconfig(str(path), content)
        return
    if looks_like_nushell(name, content):
        validate_nushell(str(path), content)
        return
    kind = shell_kind(name, content)
    if kind:
        validate_shell(str(path), content, kind=kind)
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
