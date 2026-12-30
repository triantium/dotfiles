# systemd (user)

- Docs: https://www.freedesktop.org/software/systemd/man/systemd.unit.html
- Config: user units under `user/` and setup scripts.

## Local notes
- Units are installed to `~/.config/systemd/user/` by chezmoi.
- After changes: `systemctl --user daemon-reload`
- Start oneshot service: `systemctl --user start <name>`
- Enable timer: `systemctl --user enable --now <name>.timer`
- Logs: `journalctl --user-unit <name>`
- List timers: `systemctl --user list-timers --all`
- Pre-commit runs `systemd-analyze verify --man=no` on `user/*` units (syntax-focused; env-only missing-exec warnings are non-fatal).
