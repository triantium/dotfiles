# AGENTS.md

## Repo context
- This is a chezmoi **source** directory (not the target `~`). Source naming maps to targets: `dot_` -> `.`, `private_`, `executable_`, `run_onchange_`/`run_once_`, `symlink_`, `*.tmpl` suffix. Use `chezmoi target-path <src>` / `chezmoi source-path <target>` when mapping is unclear.
- `*.tmpl` files are Go templates rendered by chezmoi; rendering depends on local machine data (`.chezmoi.yaml.tmpl`) and may invoke secret helpers (`pass`/`gopass`).
- `run_onchange_*` scripts execute during `chezmoi apply` when their content/hash trigger changes (often via `{{ include ... | sha256sum }}` comments).

## Verification
- Main gate: `pre-commit run --all-files` (source of truth: `.pre-commit-config.yaml`).
- Local hooks in `.pre-commit-scripts/`: `validate_templates.py` renders each `*.tmpl` with `chezmoi execute-template` and validates rendered output by target type (YAML/JSON/TOML/XML parse; `bash`/`sh`/`zsh -n`; `git config --list --file`; `nu-check`); `validate_systemd_units.sh` runs `systemd-analyze verify --man=no` (fails on syntax/bad-key/parse errors, ignores env-only missing-exec warnings); `validate_nushell.sh` runs `nu-check`.
- Other local/tool checks: `leftwm-check` for `dot_config/leftwm/config.ron`; shell scripts are linted by `shellcheck` (templates excluded from shellcheck, validated via render hook instead).
- Full pre-commit runs can be slow / secret-dependent because template rendering may call `pass`/`gopass`.

## Gotchas
- `check-shebang-scripts-are-executable` inspects the **git index** exec bit; `chmod +x` alone is not enough until the mode is staged.
- Keep chezmoi `executable_` prefix consistent with script intent. Do not treat RON `#![...]` attributes as shell shebangs (`dot_config/leftwm/themes/polybar/theme.ron` is excluded intentionally).
- Intentional validator exclusions: `dot_config/meli/private_config.toml` is meli config with `include()` (not pure TOML); `*.tmpl` are excluded from shellcheck.
- No CI workflows in this repo; pre-commit config is the authoritative check.
