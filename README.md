# update-all-clis

> One script to discover and update every CLI and package manager on your system.

`update-all-clis` scans `~/.local/bin`, `~/.cargo/bin`, `~/.bun/bin`, npm global bins (including `~/.npm-global/bin`, `pnpm`, `yarn`, and nvm-installed packages), Homebrew Cellar, gem bins, Go tool bins, dotnet tools, krew plugins, mise shims, pipx venvs, `~/bin`, Wasmtime/Wasmer runtimes, macOS Python user installs (`~/Library/Python/3.x/bin`), Volta, asdf, proto, Rye, Foundry, aqua, Mason (Neovim LSP), and **all user-writable directories on `$PATH`** — plus single-CLI managers detected by presence alone (rustup, gcloud, mas, tlmgr) — then runs the right update command for each. Nothing is hardcoded about *what* you have installed.

Ships with [`update_all_clis.sh`](update_all_clis.sh), [`tool_config.json`](tool_config.json), [`lib_update_all_clis.py`](lib_update_all_clis.py) (merge, validation, and command planning), and [`tui_update_all_clis.py`](tui_update_all_clis.py) (the update executor and its live dashboard — see below).

> **Prefer something thinner?** See [`migration/`](migration/) for a Topgrade + residual-script setup that covers the same managers and AI self-updaters without the discovery engine. The full stack above remains the default.

## Supported update mechanisms

### Bulk (package-manager-level)

| Origin / Manager | Update command |
|---|---|
| npm global packages | Checks the active prefix, user prefixes, Homebrew and system prefixes, and installed nvm runtimes. After each update it verifies the package version in the prefix that owns it. |
| pnpm global packages | `pnpm update -g` |
| Headlong | Fast-forwards the clean, dedicated Headlong checkout from its configured upstream. Its linked commands share this update. |
| Entire, Gemini API CLI, Superwhisper CLI | Checks standalone macOS installs against the vendor release. Verifies the archive checksum before replacing a binary. Entire preserves its release channel and updates its bundled Git helper. |
| Jevgram | Checks the Git source recorded in its dedicated Python environment and updates both launchers together. |
| Unsloth Studio | Checks releases compatible with Studio’s own Python and runs the vendor updater when Studio and its training workloads are idle. |
| Standalone Open Interpreter | Uses the native `interpreter update` command for current installs and `interpreter update now` for the legacy layout. One update covers the release and its launchers. |
| Yarn global packages | `yarn global upgrade` |
| Homebrew (macOS) | Upgrade installed formulae and versioned casks, including casks with built-in auto-updaters. Running apps can defer a cask upgrade. |
| Ruby Gems | Install the newest release compatible with the active Ruby and RubyGems for each gem in the user gem directory. |
| Cargo (Rust) | `cargo install-update --all --git` for registry and Git installs. Install the helper once with `cargo install cargo-update --locked`. |
| Conda | `conda update --all` |
| uv (Python) | Upgrade standalone uv, apply available patch releases to uv-managed CPython, and run `uv tool upgrade <tool>` for each installed tool with an available source. |
| Go tools | Each configured tool uses `go install` with its module path. |
| .NET tools | `dotnet tool update --global --all` |
| Krew (kubectl plugins) | `kubectl krew upgrade` |
| Mise (version manager) | `mise self-update` |
| fnm (Node) | `fnm update` |
| Bun | `bun upgrade` for the vendor-installed runtime and `bun update -g` when the global store contains packages. Package managers upgrade their own copies of Bun. |
| Deno | `deno upgrade` |
| pyenv | `pyenv update` |
| rbenv | `brew upgrade rbenv ruby-build` (no-op if not installed via Homebrew; see below) |
| SDKMAN | `sdk selfupdate` (via `sdkman-init.sh`) |
| pipx (Python) | `pipx upgrade-all` |
| rustup (Rust toolchains) | `rustup update` |
| gcloud (Google Cloud SDK) | `gcloud components update --quiet` |
| mas (Mac App Store CLI) | `mas upgrade` |
| tlmgr (TeX Live) | `tlmgr update --self --all` |
| pip user installs | Resolve pip-managed registry packages together in each installed user site with its matching interpreter. Direct-source installs keep their versions. Sites without a usable interpreter or with PEP 668 protection are deferred. |
| asdf (version manager) | `asdf update` |
| proto (version manager) | `proto update` |
| Volta (Node) | `volta update` |
| Rye (Python) | `rye self update` |
| Foundry (Ethereum) | `foundryup` |
| aqua (CLI installer) | `aqua update` |
| Mason (Neovim LSP) | headless `nvim` registry refresh + `MasonInstall` of installed packages (guarded; see caveats) |

### Known tools (exceptions only)

Base `tool_config.json` ships a **residual-shaped** `known` list (~35 entries): self-updaters (`claude update`, `hermes update`, …), explicit `go install` module paths, vendor reinstallers (`curl | bash`), and policy overrides bulk cannot express (`lildax` with a custom npm prefix). Manager-covered tools (`brew upgrade fd`, `npm update -g cline`, `cargo install eza`, …) belong in **`bulk`** only — discovery + bulk is the catalog.

| Tool | Update command |
|------|---------------|
| Cursor Agent | `agent update` |
| Amp | `amp update` |
| Atuin | `atuin update` |
| Bumblebee | `go install github.com/perplexityai/bumblebee/cmd/bumblebee@latest` |
| Claude Code | `claude update` |
| Composio | `composio upgrade` |
| Devin | `script -q /dev/null devin update` (needs a TTY) |
| ESPN PP CLI | `go install …/espn/cmd/espn-pp-cli@latest` |
| FireConnect | `fireconnect upgrade` |
| Flight Goat PP CLI | `go install …/flight-goat/cmd/flight-goat-pp-cli@latest` |
| Flora | `go install github.com/florafauna-ai/flora-cli/cmd/flora@latest` |
| Goimports | `go install golang.org/x/tools/cmd/goimports@latest` |
| gopls | `go install golang.org/x/tools/gopls@latest` |
| Goose | Checks the stable release tag before downloading on standalone macOS installs. Uses `goose update` and, if its Sigstore provider fails to initialize, verifies the exact release workflow and tag with `gh attestation verify` before replacing the binary. |
| Raft Computer | Checks the saved channel's active release and uses Raft’s unattended upgrade option. Older clients approve the exact target returned by Raft and verify the resulting version. |
| herdr | `herdr update` |
| Herdr Core | Checks the active standalone macOS bundle against the vendor release, installs the signed bundle when needed, and verifies the active launcher. Other layouts use `herdr-core update`. |
| Hermes | `hermes update` |
| Kimi | `kimi update` |
| lildax | `npm update -g @opencode-ai/cli --prefix ~/.local` (policy override) |
| MiMo Code (mimo) | Checks the standalone install against the vendor's stable release version, then runs `mimo upgrade` when needed. |
| Movie Goat PP CLI | `go install …/movie-goat/cmd/movie-goat-pp-cli@latest` |
| Muse Code | `MUSE_LAUNCHER_INSTALL=1 muse` |
| ntn | `ntn update` |
| Oh My Pi (omp) | `omp update` |
| 1Password CLI (op) | `op update` |
| Pi | `pi update --all --no-approve` |
| Pool | `pool update` |
| pplx | `pplx update` |
| Prime Agent | `prime-agent update` |
| Printing Press | `go install github.com/mvanhorn/cli-printing-press/v4/cmd/printing-press@latest` |
| Qwen Code | `qwen update` |
| Recipe Goat PP CLI | `go install …/recipe-goat/cmd/recipe-goat-pp-cli@latest` |
| Starship | `starship self-update` |
| Warp | `warp-cli update` |
| zoxide | `zoxide update` / `zoxide self-update` |

Optional overlay pack [`packs/ai-clis.json`](packs/ai-clis.json) carries the same exception set for `merge-pack` into `config.local.json` without forking the repo.

Tools not found on your system are silently skipped. Unknown tools are skipped silently. The script never updates things it can't update. (For that reason there is no `ollama` entry: `ollama` has no update subcommand — the macOS app updates itself, and a Homebrew-cask install is already covered by the `brew` bulk.)

A tool being in `known` never suppresses its origin's bulk update: e.g. if you add `cline` to `known` with `npm update -g cline`, the origin's `npm update -g` bulk line **still runs once** to cover every *other* npm global that isn't individually tracked. (An earlier version of this script had a bug where the first `known` tool seen for an origin marked that origin's bulk update as already handled, so it silently never ran for origins — npm chief among them — that almost always have at least one `known` tool. Fixed; see the regression test `test_known_tool_does_not_suppress_origin_bulk`.)

### Origins with limited or environment-specific updates

- **rbenv** — Bulk update uses Homebrew when `rbenv` / `ruby-build` are installed as formulas. If you installed rbenv only from git, run `git -C "$(rbenv root)" pull` yourself when needed.
- **SDKMAN** — Runs `sdk selfupdate` (SDKMAN itself). Candidate SDK upgrades are not bulk-updated automatically.
- **pipx** — Discovered via `~/.local/pipx/venvs/*/bin`; bulk update is `pipx upgrade-all`. No-op (both discovery and bulk command) if pipx isn't installed.
- **rustup** — Rust *toolchains*, distinct from Cargo-installed binaries (which are handled by the existing `cargo` origin/bulk entry above). `rustup` itself isn't discovered from a bin directory; its presence is detected with `command -v rustup` and registered as a single synthetic tool, same as `fnm`. No-op if `rustup` isn't installed.
- **gcloud** — `gcloud components update --quiet`, detected the same way as `rustup` (`command -v gcloud`). **Caveat, not machine-verified**: if your `gcloud` was installed via a Homebrew cask or another package manager (rather than the Google-provided installer), `gcloud components update` typically errors out because that installation method doesn't own its own component manifest. That failure is reported in the run summary and `history.jsonl` like any other failed job; the rest of the run continues. If this applies to you, update `gcloud` via your package manager instead (e.g. `brew upgrade google-cloud-sdk`) and consider adding a `known` override in `config.local.json` for the `gcloud` binary name pointing at that.
- **mas** — Mac App Store CLI; `mas upgrade`, detected via `command -v mas`. No-op if not installed.
- **tlmgr** — TeX Live package manager; `tlmgr update --self --all`, detected via `command -v tlmgr`. **Caveat, not machine-verified**: on a typical system-wide TeX Live install, `tlmgr` needs `sudo` to write to the system tree. This script **never invokes `sudo`** (and never will), so on such installs this bulk command will fail with a permissions error rather than silently doing nothing — the failure is visible in the run summary/history like any other failed job. If your TeX Live install needs elevated permissions, run `sudo tlmgr update --self --all` yourself, or reinstall TeX Live to a user-writable prefix.
- **`path`** — **Enabled by default**. Binaries found under `$PATH` directories (excluding system dirs like `/usr/bin`, `/bin`, `/sbin`) get origin `path`. There is no default bulk update for `path`; add a `"path"` entry under `bulk` in [`config.local.json`](#configuration-merge-and-overrides) if you want a single command for all of them, or list tools under `known`. Use `--no-scan-path` to disable PATH scanning.

None of pipx, rustup, gcloud, mas, tlmgr, or nvim/Mason were installed on the machine this was built on; every entry above is guarded to be a silent no-op in both discovery and the update command when the corresponding tool isn't present, but only `pipx` (pre-existing) had its wiring exercised end-to-end there. The **mason** bulk command (headless `nvim` registry refresh + `MasonInstall` of installed packages, blocking in headless mode by Mason's own docs) is likewise **not machine-verified**. If `nvim` is missing or the headless command fails, the job fails visibly in the run summary; Mason's own package-level failures may still not reach `nvim`'s exit code — check `nvim +Mason` itself if you suspect trouble. `check` pre-check commands and `repos` changelog slugs were deliberately **not** added for gcloud/tlmgr (no reliable/verifiable check command; no meaningful public-release-notes repo for gcloud, and TeX Live isn't a single-repo GitHub project). `rustup` (`rust-lang/rustup`) and `mas` (`mas-cli/mas`) do have verified `repos` slugs for the changelog digest.

## Installation

```bash
git clone https://github.com/sethsaler/updater.git
cd updater
./install.sh
```

Or download the updater and its helpers into the current directory:

```bash
for file in update_all_clis.sh tool_config.json lib_update_all_clis.py tui_update_all_clis.py \
            scripts/update_packages.sh scripts/update_uv.py scripts/update_npm_globals.py \
            scripts/update_user_packages.py scripts/update_goose.py scripts/update_raft.py \
            scripts/update_entire.py scripts/update_herdr_core.py scripts/update_jevgram.py scripts/update_unsloth.py \
            scripts/update_standalone_release.py; do
  curl -fsSL --create-dirs "https://raw.githubusercontent.com/sethsaler/updater/main/$file" -o "$file" || exit 1
done
chmod +x update_all_clis.sh
```

Override paths with `CONFIG_FILE`, `LIB_SCRIPT`, or `CONFIG_LOCAL_FILE` if you keep files elsewhere.

## Usage

```bash
./update_all_clis.sh --version
./update_all_clis.sh                 # discover (if needed) + update everything
./update_all_clis.sh --list          # show discovered tools and exit
./update_all_clis.sh --json          # JSON list of tools (implies --list)
./update_all_clis.sh --rescan        # force fresh discovery scan (default behavior)
./update_all_clis.sh --dry-run       # show what would be updated
./update_all_clis.sh --no-scan       # use cached discovery only (skip scanning)
./update_all_clis.sh --json-summary  # after run, print one JSON line: {"ok":N,"failed":M}
./update_all_clis.sh --trace         # bash -x when running each update command
./update_all_clis.sh --no-scan-path  # skip scanning directories on $PATH
./update_all_clis.sh --parallel=8    # run up to 8 updates at once (default 8)
./update_all_clis.sh --job-timeout=900  # kill any single update stuck longer than N seconds (default 900; 0 disables)
./update_all_clis.sh --retries=2      # retry a failed update up to N times (default 1; 0 disables)
./update_all_clis.sh --retry-delay=30 # seconds between retries (default 10)
./update_all_clis.sh --no-fix         # don't attempt the one-shot repair after retries are exhausted
./update_all_clis.sh --notify       # show the non-blocking desktop summary dialog
./update_all_clis.sh --only-origins=brew,npm
./update_all_clis.sh --skip-origins=gem
./update_all_clis.sh --validate-cache  # validate cache structure and show diagnostics (JSON)
./update_all_clis.sh --debug-cache     # show human-readable cache validation report
./update_all_clis.sh --suggest-known       # list known entries redundant with bulk (prune hygiene)
./update_all_clis.sh --suggest-known-add   # legacy: bulk-covered tools missing from known
./update_all_clis.sh --history         # show the last 3 runs (ok/fail, version changes, failures)
./update_all_clis.sh --history=10      # show the last 10 runs
./update_all_clis.sh --insights        # history analytics: slowest jobs, chronic failers, churn leaders
./update_all_clis.sh --summary=failures  # collapse the up-to-date list; lead with failures
./update_all_clis.sh --notify=on-failure # desktop dialog only when at least one update failed
./update_all_clis.sh --no-precheck    # always run every bulk update (skip outdated pre-checks)
./update_all_clis.sh --hold=claude,brew     # pin tools/origins (persists in config.local.json) and exit
./update_all_clis.sh --unhold=claude        # un-pin and exit
HOLD=claude ./update_all_clis.sh            # one-run ad hoc hold (not persisted)
./update_all_clis.sh --doctor         # read-only diagnostics report
./update_all_clis.sh --doctor --json  # same, as JSON
./update_all_clis.sh --changelog      # after a real run, best-effort release-notes digest
./update_all_clis.sh --self-update    # git pull --ff-only this checkout before planning, then re-exec once
SKIP=hermes,uv ./update_all_clis.sh
./update_all_clis.sh --skip=hermes,uv
QUIET=1 ./update_all_clis.sh
./update_all_clis.sh --no-tui      # plain log output even on an interactive terminal
./update_all_clis.sh --tui         # force the live dashboard on
UAC_EXECUTOR=bash ./update_all_clis.sh   # legacy in-shell executor (escape hatch, one release)
```

### Retries and auto-fix (repair after failure)

A failed update is no longer a dead end — and no longer invisible: known-tool commands in `tool_config.json` used to end in `|| true`, which masked every real failure as success; those masks are removed so failures actually surface. Both executors (shell and TUI) apply the same policy:

1. **Retry** — a real command failure (non-zero exit) is retried up to **`--retries=N`** times (`UAC_RETRIES`, default **1**, `0` disables), waiting **`--retry-delay=N`** seconds between attempts (`UAC_RETRY_DELAY`, default **10**).
2. **Fix** — if every retry fails and the job has a *fix command*, that repair runs **once**. If it exits 0, the job counts as **ok** (`✓ tool (fixed via: ...)`); otherwise it stays failed. Disable with **`--no-fix`** / `UAC_FIX=0`.

**Timeouts are never retried or fixed** — a job killed by the watchdog was probably waiting on something (an open app blocking a cask, a prompt); rerunning it would just burn another timeout.

Where fix commands come from:

- **Auto-derived** for known tools whose update command matches a recognized manager — the repair is a force-reinstall at latest:

  | Update command | Auto-derived fix |
  |---|---|
  | `npm update -g pkg` / `npm install -g pkg` | `npm install -g pkg@latest --force` |
  | `brew upgrade pkg` | `brew reinstall pkg` |
  | `uv tool upgrade pkg` | `uv tool install pkg --force --reinstall` |
  | `pipx upgrade pkg` | `pipx reinstall pkg` |
  | `cargo install pkg` | `cargo install pkg --locked --force` |
  | `gem update pkg` | `gem install pkg --user-install` |

  `go install ...` gets no separate fix — it already *is* a from-scratch reinstall. Anything unrecognized gets no auto-fix: a tool's own self-updater (`claude update`), a command with an unrecognized flag that might take a value (`--registry https://x`), or one with more than one package argument — deriving a wrong reinstall would be worse than not repairing.
- **Explicit** via an optional top-level **`"fix"`** object in `tool_config.json` or `config.local.json`, keyed by tool or origin name — this always wins over auto-derivation, and is the only way a **bulk** origin gets a fix (whole-manager sweeps have no single package to reinstall, so they're never auto-fixed):

  ```json
  "fix": {
    "mytool": "npm install -g mytool@latest --force",
    "brew": "brew doctor && brew update-reset"
  }
  ```

`--dry-run` shows the repair that would run: `[dry-run]   (on failure, after 1 retries: ...)`.

### The update executor (and its live TUI dashboard)

Since 0.11.0 there is **one** update executor: the stdlib-only Python runner `tui_update_all_clis.py`. On an interactive terminal it renders a live dashboard — one row per job with a spinner, per-job elapsed time, and its latest output line, plus a progress bar with ok/fail tallies — and `Ctrl+C` aborts cleanly (running updates' whole process trees are killed and the terminal is restored). Everywhere else it prints the same plain log lines the legacy bash executor produced. Retry policy, the per-job watchdog, process-tree kills, per-origin lock serialization, and exit-code conventions now live in exactly one implementation instead of being mirrored across two languages; `tests/executor_parity.sh` gates the remaining equivalence in CI.

- **Dashboard on by default** when stdout is a TTY. Force with `--tui`, disable with `--no-tui` or `UAC_TUI=0`.
- **Automatically plain output** (identical lines to the old bash executor) for non-terminals (LaunchAgent, systemd, CI, pipes), `NO_COLOR`, `TERM=dumb`, and very small terminals. `--quiet` is full executor silence everywhere.
- The legacy bash executor remains only for `--dry-run` (prints "would run" lines), `--trace` (`bash -x` is shell-only), and the `UAC_EXECUTOR=bash` escape hatch — it is slated for removal next release. If `tui_update_all_clis.py` is missing next to the script, the bash executor is used automatically.
- Run history, summaries, notify dialogs, and changelog digests are unaffected: the executor reports results in the exact format the shell's post-run steps consume.

### Performance

The updater includes several performance optimizations:

- **Parallel execution** — runs 8 concurrent update jobs by default (adjustable with `--parallel=N`)
- **Rate limiting** — minimal delay between subprocess calls (0.01s default, configurable via `UAC_RATE_LIMIT_DELAY`)
- **Parallel version probing** — uses 16 workers for concurrent version checks
- **Fast failure detection** — 5-second timeout for unresponsive tools during version probing
- **Outdated pre-checks** — a bulk origin with a configured `check` command (see below) skips its update entirely when the check says nothing's outdated, and a known tool already at the latest version (npm/brew/uv/cargo signals) is skipped the same way
- **Incremental discovery scan** — directories are only re-listed when their mtime changed since the last scan (see below); `--rescan` forces a full walk
- **Single-instance updates** — a short-lived helper locks a file descriptor held by the shell for the run. The Python executor serializes jobs for the same package manager in-process. Dry-run jobs skip per-manager locks.

Measured on this machine (warmed cache, `--no-scan`, ~96 planned jobs):

| | Before | After |
|---|---|---|
| `--dry-run` wall clock | ~11.7s | ~1.3s |
| `--dry-run` `python3` invocations | ~104 | ~7 |
| `--list` (repeat, warm cache) | ~1.7s | ~1.7s (unchanged — `--list` was already cheap; its `python3` calls are the incremental-scan/list-json ones, not per-job locks) |

The `--dry-run` numbers are the ones that moved: removing the per-job lock spawn (dry-run never locks now) and replacing the two remaining Python-coprocess locks with `mkdir` accounts for essentially all of it. `--list`'s call count (6-7) is unrelated to job locking and was already small.

Use `--validate-cache` and `--debug-cache` to diagnose cache health and performance.

#### Outdated pre-checks (`check`)

`tool_config.json` supports an optional top-level `"check"` object, mapping a **bulk origin** to a read-only shell command whose stdout decides whether that origin's (often expensive) bulk update is actually needed:

```json
"check": {
  "npm": "npm outdated -g --parseable",
  "brew": "brew update >/dev/null 2>&1 && brew outdated --quiet"
}
```

Semantics: the check command runs; if it **exits 0** and its stdout (after trimming whitespace) is **empty**, `[]`, or `{}`, the origin is treated as up to date and its bulk update is skipped this run. Any other outcome — non-zero exit, real output, a missing command, or an error — fails open and the update runs exactly as before. Skipped origins print `✓ <origin>: already up to date (pre-check)`, count as `ok` in the run summary, and are recorded in `history.jsonl` with `status: "ok"` and the check's own duration.

Checks run **concurrently**, before the plan executes, and only for **bulk origins**. `--dry-run` never executes checks (some, like brew's, refresh manager metadata as a side effect) — it only reports which origins would have been checked. Disable pre-checks entirely with `--no-precheck` or `UAC_NO_PRECHECK=1`.

Only `npm` and `brew` ship with a `check` command — both were verified by hand on a real machine. `gem outdated` was tried and rejected: it always prints noisy `Ignoring ...` lines and a long list of un-upgradable system gems, so its stdout is never actually empty even when every user-installed gem is current. `cargo` (needs the `cargo-install-update` subcommand, not installed here), `dotnet`, and `krew` were not verified (missing/not installed) and were left out rather than guessed at — a good next step for whoever picks this up on a machine that has them.

#### Known-tool up-to-date checks (v2)

Known tools are pre-checked too (the v1 limitation above is gone): a known tool already at the latest version is skipped as a synthetic `uptodate` job — on a real machine this eliminates ~45% of known-tool jobs per run. Every signal is **fail-open**: if it can't be computed or trusted, the update runs exactly as before.

| Manager | How "already current" is decided |
|---|---|
| npm | package absent from the bulk npm check's `npm outdated -g --parseable` output (no extra network calls) |
| brew | formula/cask absent from the bulk brew check's `brew outdated --quiet` output |
| uv | `uv tool list` installed version == PyPI JSON API latest |
| cargo | `cargo install --list` installed version == crates.io API latest |

Rules and notes:

- The npm/brew lists are **only trusted when the bulk check produced a usable signal this run** (origin confirmed up to date, or a non-empty outdated list). A failed check (offline, `brew update` error) means an untrusted list — not a wrongly empty one.
- Registry lookups (PyPI/crates.io) are concurrent and TTL-cached for 6h (`UAC_KNOWN_LATEST_TTL`, cache at `~/.config/update-all-clis/known_latest_cache.json`). Failures are cached as nulls so a git-installed tool doesn't cost a request every run; nulls never satisfy the equality check.
- `--skip`ed tools are never candidates (a skipped tool can't surface as an up-to-date ok). Held tools keep their status — that transform wins over the pre-check replacement.
- Only update commands of the exact shapes `npm update/install -g <pkg>`, `brew upgrade <pkg>`, `uv tool upgrade <pkg>`, `cargo install <pkg>` are checked (same tokenization discipline as fix derivation). Self-updaters and everything else run unconditionally.
- gem/dotnet/krew and the remaining managers have no known-tool check either — same verify-don't-guess rule as above.

#### Incremental discovery scan

`full_scan()` used to re-walk 20+ directories on every run. It now persists each scanned directory's mtime in the cache (`dir_mtimes`); on the next run, a directory whose mtime hasn't changed reuses its previously-cached tools instead of being re-listed (adding/removing a file changes a directory's own mtime on APFS and most other filesystems, so new installs are still always picked up). Directories whose source disappeared have their cached tools pruned. `--rescan` ignores stored mtimes and forces a full walk, refreshing every stored mtime.

Two scan modes: a plain directory listing (most bin dirs), and a "tree" mode for one level of `*/bin` subdirectories (Homebrew's `opt/`, mise's `installs/`, uv's shared venvs) — for those, only the top-level directory's mtime is tracked, so an in-place upgrade that doesn't add/remove a top-level entry (formula symlink, install dir) won't retrigger a walk. That's an accepted trade-off: existing binary *names* don't change on an in-place upgrade either way, and `--rescan` remains available. `npm ls -g --json` (used to discover extra per-package `.bin` directories) still runs on every scan — gating it reliably needs its own signal, which was out of scope for this pass — but the actual filesystem walking it feeds into is gated the same as everything else.

### Configuration merge and overrides

- **`~/.config/update-all-clis/config.local.json`** (override path with `CONFIG_LOCAL_FILE`) — optional. If present, its `known`, `bulk`, `check`, `repos`, and `fix` objects are **merged on top of** `tool_config.json` (local wins on key conflicts), its `hold` array is **added to** (not replaced by) the base list, and its `scan_dirs` entries **extend discovery** (local row wins on the same `dir`) — so you can add or override commands, and add your own scan directories, without editing the repo file.
- **`CACHE_TTL_HOURS`** — cache freshness in hours (default **0**, i.e. every run does a fresh discovery scan so new installs are always picked up). Set to e.g. `24` to reuse a cache newer than 24h (unless `--rescan`).
- **`ONLY_ORIGINS`** — comma-separated origins (and known tool names) to **restrict** what runs. When set, bulk updates run only for listed origins; known tools run only if their `origin` or `name` is listed.
- **`SKIP_ORIGINS`** — comma-separated origins to skip for bulk updates; known tools whose `origin` is listed are skipped.
- **`UPDATE_ALL_CLIS_HISTORY_FILE`** — path to the run-history JSONL file (default `~/.config/update-all-clis/history.jsonl`). See [Run history](#run-history).
- **`UAC_NO_PRECHECK`** — set to `1` to skip outdated pre-checks entirely (same as `--no-precheck`).
- **`UAC_RETRIES`** — how many times a failed update is retried (default **1**; `0` disables; same as `--retries=N`).
- **`UAC_RETRY_DELAY`** — seconds between retries (default **10**; same as `--retry-delay=N`).
- **`UAC_FIX`** — set to `0` to disable the one-shot fix after retries are exhausted (same as `--no-fix`).
- **`HOLD`** — comma-separated one-run ad hoc hold (same as `--hold=` but non-persistent; see [Pin/hold tools](#pinhold-tools)).
- **`UPDATE_ALL_CLIS_CHANGELOG`** — set to `1` to enable the changelog digest (same as `--changelog`).

### Run summary (per-package before → after table)

After every real run the terminal prints a run summary where **each package gets a row with its version before and after the update**, grouped by outcome:

```
✓ Updated (3):
  node       22.11.0  →  23.1.0  [MAJOR UPGRADE]
  uv          0.5.4   →  0.5.9

✗ Failed (1):
  tlmgr          ?    →  ?

✓ Up to date (28):
  cargo      1.82.0
  deno       2.1.4

⏭ Held (2):
  python
```

On an interactive terminal with color enabled the table is colored (green ✓/red ✗/yellow ⏭, dimmed before-versions); with `--no-color`/`NO_COLOR`/`TERM=dumb` — and everywhere the summary is consumed as a file (`UPDATE_ALL_CLIS_SUMMARY_FILE`, email, desktop dialog) — the original plain-text format is used unchanged. Versions are best effort (`--version` probes); tools that can't report one show `?`. In the colored table a job that failed is listed under **Failed**, never under Up to date; the plain full format shows failures only in the `Steps: N ok, M failed` count (use `--summary=failures` to lead with the failed names there). `--summary=failures` collapses the up-to-date list to a count and leads with the failures.

### Desktop summary dialog (opt-in, non-blocking)

On **macOS** (or Linux via `notify-send`), after a real update run (not `--dry-run`), the script can show a **summary** with ok/fail counts, known tools' versions before → after (best effort), and bulk origins' manager versions before → after.

The dialog is **opt-in and never blocks the terminal** — it is spawned fully detached, so your prompt returns instantly whether or not you've dismissed it. (Earlier versions popped a blocking modal after every interactive run, which hung the terminal; that no longer happens.)

- **Default:** no dialog.
- **`--notify`** or **`UPDATE_ALL_CLIS_NOTIFY=1`** — show the dialog (non-blocking).
- **`--notify=on-failure`** or **`UPDATE_ALL_CLIS_NOTIFY=on-failure`** — show it only when at least one update step failed (good for scheduled runs).
- **`UPDATE_ALL_CLIS_NOTIFY=0`** or **`UPDATE_ALL_CLIS_NO_NOTIFY=1`** — never show it (set automatically for **LaunchAgent**/**systemd** schedules).

The same summary text goes to the terminal and to `UPDATE_ALL_CLIS_SUMMARY_FILE` (for the email integration below). **`--summary=failures`** / **`UPDATE_ALL_CLIS_SUMMARY_MODE=failures`** makes it failure-focused everywhere: a leading **Failed** section (job names), the Upgraded list with `[MAJOR UPGRADE]` flags kept, and the long up-to-date name list collapsed to a count. `full` (the default) is unchanged.

### Run history

Every real (non-`--dry-run`) run appends one JSON line per executed job to **`~/.config/update-all-clis/history.jsonl`** (override with `UPDATE_ALL_CLIS_HISTORY_FILE`). Each record captures the run id, timestamp, job kind (`known`/`bulk`/`uptodate`), name, command, duration, `ok`/`fail` status, and the version before/after (best effort). A pre-check skip (see [Outdated pre-checks](#outdated-pre-checks-check)) is recorded with kind `uptodate`, `status: "ok"`, and the check's own duration rather than a near-zero one. The file is pruned to the most recent ~2000 lines on every append, so it won't grow unbounded. `--dry-run` never writes to it.

```bash
./update_all_clis.sh --history        # last 3 runs: ok/fail counts, version changes, failures
./update_all_clis.sh --history=10     # last 10 runs
python3 lib_update_all_clis.py history ~/.config/update-all-clis/history.jsonl 5
```

**`--insights`** turns the same file into analytics — slowest jobs by mean duration, chronic failure rates (3+ appearances), most-frequently-updated tools, and actionable suggestions — and exits (`lib` also has `insights --json`):

```bash
./update_all_clis.sh --insights
```

**Slowest-first scheduling** — when building the parallel-run plan, jobs are ordered by their historical mean duration (last ~10 runs per job), descending, so the long pole (usually `brew`) kicks off first instead of last. Jobs with no history yet run after the known-slow ones, in their otherwise-stable original order.

**Failure handling** — failed jobs are retried up to `UAC_RETRIES` times, then receive a one-shot fix attempt when a fix command is available. If they still fail, they're reported as failed in the run summary and history so you can investigate and fix them manually.

### Pin/hold tools

`tool_config.json` (and `config.local.json`) support an optional top-level **`"hold"`** array — known tool names and/or bulk origins that are pinned: skipped on every run until removed. Local `config.local.json` entries **add to** (never replace) the base list.

```json
"hold": ["claude", "brew"]
```

An entry may also be written `"name:major"` (e.g. `"claude:major"`) — a **semver-aware hold** that blocks only major upgrades. Before planning, a resolve stage compares the tool's installed version against the manager's latest (npm's captured outdated list or `npm view`, `brew info`, PyPI, crates.io — concurrent, and only for the handful of pinned tools). Three outcomes:

- **Major jump pending** → the tool stays held, saying what's coming: `held (major upgrade to 3.0.0 blocked): cline — remove the ":major" hold to allow, or upgrade manually`.
- **Minor/patch/no jump** → the update runs normally (you get safe upgrades without unholding).
- **Unverifiable** (self-updaters like `claude update` with no registry, failed lookups, unparseable versions) → stays held, fail-safe: `held (:major pin, latest version unverified) — staying held; --unhold to force`.

Works for `HOLD=name:major` ad hoc holds too, and a plain `"name"` hold on the same tool always wins. Independently, **major-jump flagging in the run summary** marks any tool whose leading version component actually bumped (e.g. `1.9.0 → 2.0.0`) with `[MAJOR UPGRADE]` in the summary output, so you notice big jumps after the fact as well.

Two ways to manage the persistent hold list:

```bash
./update_all_clis.sh --hold=claude,brew   # add to hold (writes config.local.json) and exit
./update_all_clis.sh --unhold=brew        # remove from hold and exit
```

For a one-run, non-persistent hold, use `HOLD=` (like `SKIP=`, but visibly reported rather than silently skipped):

```bash
HOLD=claude ./update_all_clis.sh
```

**Hold vs. `SKIP`/`SKIP_ORIGINS`:** `SKIP` is a per-run, silent exclusion — it never appears in the run summary and isn't persisted. A held job is **persistent** (via config, until you `--unhold`) or explicitly one-run (`HOLD=`), and always shows up: the shell prints `!! held (config): <name> — remove from "hold" to resume updates` (or `!! held (env HOLD=): <name> — …` for the ad hoc form), a held job is recorded in `history.jsonl` with `status: "held"` and `"held": true`, and it appears in its own "Held" section of the run summary.

### Doctor

`--doctor` runs a read-only diagnostics pass over the existing cache, history, and config — no updates are executed:

```bash
./update_all_clis.sh --doctor         # human-readable report
./update_all_clis.sh --doctor --json  # machine-readable report
```

Checks (each is independent — one crashing doesn't prevent the rest from reporting):

1. **Broken symlinks** — dead symlinks in every scanned bin directory (from the cache) plus every user-serviceable directory on `$PATH` (SIP/system dirs like `/usr/bin` and `/usr/sbin` are excluded — findings there wouldn't be actionable).
2. **Shadowed duplicates** — a binary name whose cache entries resolve (via realpath) to **2+ genuinely different files**, so which copy runs depends on `$PATH` order. The same file discovered through several origins (e.g. an npm global seen by both the npm query and the `$PATH` scan) is *not* reported. Intentional shadows — e.g. a wrapper shim in `~/.local/bin` that sets env vars and `exec`s the managed copy — can be acknowledged with a top-level **`"doctor_ignore"`** array (usually in `config.local.json`); ignored names are listed informationally and don't affect the exit code.
3. **Chronic failures** — jobs with 3+ failures in their last 10 `history.jsonl` records, surfaced so you can investigate and fix them.
4. **Config issues** — `hold` entries matching nothing; `check` entries for an origin with no corresponding `bulk` command. (`known` entries for tools that aren't installed are **informational only** — the config deliberately catalogs tools you might install, and absent ones are skipped.)
5. **Cache health** — reuses `validate_cache()` (same as `--validate-cache`) rather than duplicating that logic. Cache *warnings* are informational; only cache errors count as findings.
6. **Prune suggestions (informational)** — `known` entries whose binary is neither on `$PATH` nor in the latest discovery scan, i.e. tracked-but-nowhere tools worth reviewing for pruning. Like `not_installed`, these never affect the exit status.
7. **Redundant with bulk (informational)** — `known` entries whose update command duplicates a non-empty bulk origin (e.g. `brew upgrade fd` when `brew` bulk already runs). Remove these from `known`; bulk already updates them. Also available via `--suggest-known`.

Exit code is **0** with no findings, **1** if any check surfaced something actionable.

### Changelog digest

`tool_config.json` supports an optional top-level **`"repos"`** object mapping a tool or bulk-origin name to a GitHub `owner/repo` slug:

```json
"repos": {
  "gh": "cli/cli",
  "fzf": "junegunn/fzf"
}
```

With **`--changelog`** (or `UPDATE_ALL_CLIS_CHANGELOG=1`) on a **real** run (never `--dry-run`), after the update finishes the script fetches best-effort release notes for every tool whose version actually changed and has a `repos` mapping, matching releases whose tag falls in `(version_before, version_after]` (tolerant of a leading `v` on tags). Prefers `gh api` when the `gh` CLI is available (works with your existing auth, higher rate limit); otherwise falls back to an unauthenticated `https://api.github.com` request (60 req/hour limit) — capped at **5 tools per run** either way, noting when the cap was hit. Each release body is truncated to ~400 characters. The whole digest is capped at a **~10s** wall-clock budget; any single tool's failure (offline, rate-limited, no matching tag) just omits that tool rather than aborting the digest.

Output is appended as a "Changelog highlights" section to stdout and to `UPDATE_ALL_CLIS_SUMMARY_FILE` (if set) — **never** to the macOS dialog, since release notes can run to several KB.

Only tools with a **verified** repo slug ship in `tool_config.json` by default (`gh`, `fzf`, `rg`→ripgrep, `starship`, `uv`, `deno`, `bun`, `zoxide`, `eza`, `bat`, `fd`, `just`, `lazygit`, `yazi`, `atuin`, `mise`, `gemini`, `opencode`). Add more in `config.local.json`'s `"repos"` — local entries merge on top of (and can override) the base mapping.

### Self-update

`--self-update` (or `UPDATE_ALL_CLIS_SELF_UPDATE=1`) makes the script update its own checkout before planning anything:

```bash
./update_all_clis.sh --self-update
```

If `SCRIPT_DIR` (wherever `update_all_clis.sh` lives) is a git checkout with an `origin` remote, it runs `git -C "$SCRIPT_DIR" pull --ff-only` (capped at 15s — no `flock`/`gtimeout` dependency; a backgrounded pull is watched and killed if it overruns). If that changes `HEAD`, the script re-execs itself once with the same arguments, so the run that follows uses the freshly-pulled code, config, and library. A `UAC_SELF_UPDATED=1` marker prevents a re-exec loop.

**Off by default**, and fail-open in every way that matters — none of the following ever fails the run, they just print a one-line warning (or, for the boring "nothing to pull" case, nothing at all) and continue on the current checkout:

- no `git` binary
- `SCRIPT_DIR` isn't a git checkout
- no `origin` remote configured
- `git pull --ff-only` fails for **any** reason — a dirty working tree with conflicting local changes, no network, or diverged history all surface as a non-zero exit from `git pull`, which is treated identically: warn and continue. **The script never runs `git stash`, `git reset`, `git checkout --`, or anything else that could discard uncommitted local changes** — if `--ff-only` can't fast-forward cleanly, it simply doesn't, and neither does this wrapper.
- pull takes longer than the timeout — killed and treated as a failure, same fail-open path

### Suggest command for unknown tools

After a discovery run, use the `suggest` command to find tools that were discovered but have no update command configured:

```bash
python3 lib_update_all_clis.py suggest ~/.config/update-all-clis/cache.json
```

This outputs a ready-to-paste `config.local.json` snippet with every discovered tool that isn't yet covered by `known` or `bulk` entries. Fill in the update commands and save to `~/.config/update-all-clis/config.local.json`.

### Suggest-known: prune redundant entries

By default, `suggest-known` lists **`known` entries that duplicate bulk coverage** — the hygiene check for the exceptions-only model. Remove them from `tool_config.json` or `config.local.json`; bulk already updates those tools.

```bash
python3 lib_update_all_clis.py suggest-known
# or: suggest-known-prune

./update_all_clis.sh --suggest-known
```

**Legacy add mode** (bulk-covered tools missing from `known`, for users who still want per-tool tracking) is behind `--add` / `--suggest-known-add`:

```bash
python3 lib_update_all_clis.py suggest-known --add ~/.config/update-all-clis/cache.json
./update_all_clis.sh --suggest-known-add
```

After each real run, an auto-tip appears when redundant `known` entries are present.

### Overlay packs

Optional named packs under `packs/` layer exception-only `known` entries onto `config.local.json` without editing the repo:

```bash
python3 lib_update_all_clis.py merge-pack packs/ai-clis.json ~/.config/update-all-clis/config.local.json
```

Local `known` keys always win on clash. Packs must not reintroduce bulk-covered brew/npm/uv duplicates.

### Email via Agent Mail CLI

You do not need another agent: install the [Agent Mail CLI](https://www.npmjs.com/package/agentmail-cli), set `AGENTMAIL_API_KEY` and an inbox id, then after each run send the digest with [`scripts/agentmail_send_update_summary.sh`](scripts/agentmail_send_update_summary.sh). Cron-friendly examples are in [`scripts/agentmail_daily_example.sh`](scripts/agentmail_daily_example.sh).

**What to email**

- **Structured summary (recommended)** — set **`UPDATE_ALL_CLIS_SUMMARY_FILE`** so each real run writes a **full plain-text summary** (known tools + bulk origins, before → after; same idea as the macOS dialog, not truncated):

```bash
export UPDATE_ALL_CLIS_SUMMARY_FILE="$HOME/.config/update-all-clis/last-run-summary.txt"
./update_all_clis.sh
# then: scripts/agentmail_send_update_summary.sh
```

- **Raw log** — if you redirect stdout/stderr to `~/.config/update-all-clis/logs/update-all-clis.log`, point the mailer at that file:

```bash
export UPDATE_ALL_CLIS_AGENTMAIL_TEXT_FILE="$HOME/.config/update-all-clis/logs/update-all-clis.log"
scripts/agentmail_send_update_summary.sh
```

Version lines are **best effort**; some tools do not expose a parseable version or may report `?`.

### Exit status

- **0** — all executed update steps succeeded, or **`--dry-run`** (always success).
- **1** — at least one update step failed, or invalid arguments, or missing `tool_config.json` / `lib_update_all_clis.py`.

## How it works

1. **Discovery scan** — walks the directories in the merged config's **`scan_dirs`** section (30+ static manager dirs: `~/.local/bin`, `~/.cargo/bin`, `~/.bun/bin`, `~/.npm-global/bin`, mise, krew, aqua, …) plus the manager-derived directories the script computes itself (npm prefix and per-package `.bin` dirs, `brew --prefix`, `GOPATH`/`GOBIN`, nvm/pipx globs, `gem env home`, sdkman candidates, pnpm's defaults or `$PNPM_HOME`, macOS `~/Library/Python/3.x/bin`), **and** scans user-writable directories on `$PATH` (skipping system dirs like `/usr/bin`, `/bin`, and anything already registered as a scan row — the exclusion list is derived from the rows, not a second hardcoded copy). Results go to `~/.config/update-all-clis/cache.json`; a scan that fails or produces nothing **preserves the previous cache** instead of clobbering it. Extend discovery with your own directories via `scan_dirs` in `config.local.json` (see [Configuration merge](#configuration-merge-and-overrides)):

   ```json
   "scan_dirs": [{"dir": "$HOME/my-tools/bin", "origin": "manual", "mode": "dir"}]
   ```
2. **Version history** — real update runs probe the active tools and package managers before and after execution. This captures changes made between runs and upgrades behind an unchanged launcher. The discovery cache stores the last observed versions for inspection.
3. **Symlink inference** — if a binary in a generic directory (e.g., `~/.local/bin`) is a symlink into a package manager tree (e.g., `node_modules`), it's routed to that manager's bulk update. This includes binaries scanned under uv-ish origins (`uv`, `uv/pip`, `uv/venv`): when the npm global prefix is `~/.local`, npm CLIs land in `~/.local/bin` alongside uv tools, and a `node_modules` symlink target reroutes them to the npm bulk update so they're never misattributed to uv. Target-path inference recognizes the install trees of uv, pipx, Homebrew, bun, deno, Volta, mise, pnpm/Yarn/npm (`node_modules`), Cargo, and dotnet.
4. **Cache** — by default every run performs a fresh discovery scan (**`CACHE_TTL_HOURS=0`**) so newly installed tools are always found. Set `CACHE_TTL_HOURS=N` to reuse a cache newer than N hours. A normal run performs **at most one** full scan.
5. **`--no-scan`** — uses the existing cache when possible (see main script help for edge cases).
6. **Deduplication** — one bulk command per origin (e.g. one `npm update -g` for all npm globals). Known tools get their own command when listed in merged config.
7. **Execution** — the Python executor (see [The update executor](#the-update-executor-and-its-live-tui-dashboard)) runs the plan in parallel by default (8 concurrent jobs); **`--parallel=N`** adjusts concurrency. Every update command runs with **stdin redirected to `/dev/null`** (a command that tries to prompt reads EOF instead of waiting forever) and under a **per-job watchdog** (`--job-timeout=N` / `UAC_JOB_TIMEOUT`, default 900s, 0 disables): a job still running past the timeout has its whole process tree killed and is counted as failed — e.g. a `brew upgrade` cask waiting on an open app can't stall the rest of the run. Jobs sharing a manager lock group serialize in-process, so a wedged sibling is bounded by the same watchdog. A real command failure is retried and can trigger a one-shot repair (see [Retries and auto-fix](#retries-and-auto-fix-repair-after-failure)); a timeout is neither retried nor fixed.
8. **Concurrency safety** — the kernel holds the single-instance lock while the updater scans or updates packages. An overlapping invocation reports that a run is active. The kernel releases the lock when the owner exits, including after a crash. On Ctrl+C the executor stops its update jobs.

## Adding a new tool (or a new scan directory)

Edit [`tool_config.json`](tool_config.json) or your **`config.local.json`**:

- **`known`** — tool name → command to run for that binary. Base config is **exceptions only** (self-updaters, `go install` paths, vendor reinstallers, policy overrides). Manager-covered tools belong in `bulk`.
- **`bulk`** — origin label → one command per run for that origin.
- **`scan_dirs`** — `{"dir": ..., "origin": ..., "mode": "dir"|"tree"}` entries for discovery. `$HOME` is expanded (a leading token only, never eval'd); `mode` defaults to `dir` (plain listing; `tree` walks one level of `*/bin` subdirs). `config.local.json` rows merge on top (local wins on the same `dir`), and registered dirs are automatically excluded from the generic `$PATH` scan — no second list to keep in sync.

`lib_update_all_clis.py` validates every section (`known`/`bulk` command strings, `scan_dirs` row shapes) and the JSON schema covers them too.

**Vendor install scripts work too.** `known`/`bulk` commands are executed via `bash -c`, so any vendor installer is a valid update command for tools with vendor-supported unattended installers. This covers tools that ship no self-update subcommand. Do **not** append `|| true` to mask real failures — the executor retries, may run a one-shot fix, and records failed jobs in the run summary and `history.jsonl` while the rest of the run continues. You may redirect noisy stderr with `2>/dev/null` when the exit code still reflects success vs failure. Prefer installers that are non-interactive (all updates run with stdin closed — a prompt reads EOF instead of hanging).

After a discovery scan, run the **suggest** command to see which discovered tools aren't yet covered:

```bash
python3 lib_update_all_clis.py suggest ~/.config/update-all-clis/cache.json
```

## CLI version status

See [`CLI_LAST_UPDATED.md`](CLI_LAST_UPDATED.md) for per-tool versions (regenerate with `python3 scripts/generate_cli_report.py`) — that file is the current source of truth, not the table below.

<details>
<summary>⚠️ Stale snapshot — do not treat as current. Kept only for history; see <code>CLI_LAST_UPDATED.md</code> above instead.</summary>

| CLI | Last Modified | Version |
|-----|---------------|---------|
| agent | 2026-05-09 15:34:16 | 2026.05.09-0afadcc |
| atuin | not installed |  |
| bat | not installed |  |
| bb | 2026-03-20 13:37:52 | 0.5.7 |
| browse | 2026-03-20 13:37:52 | 0.6.0 |
| claude | 2026-05-11 19:12:44 | 2.1.139 (Claude Code) |
| cline | 2026-05-13 13:52:21 | 3.0.2 |
| codex | 2026-05-13 13:52:21 | codex-cli 0.130.0 |
| codex-cli | not installed |  |
| composio | 2026-05-13 13:52:33 | 0.2.22 |
| dev-browser | 2026-05-13 13:52:21 | ? |
| devin | 2026-05-12 18:06:50 | devin 2026.5.6-7 (fb272f6) |
| elevenlabs | 2026-05-13 13:52:21 | 0.5.2 |
| espn-pp-cli | 2026-05-08 11:53:58 | espn-pp-cli 1.0.0 |
| expect-cli | 2026-05-13 13:52:24 | 0.1.3 |
| eza | not installed |  |
| fd | not installed |  |
| fieldtheory | 2026-05-13 13:52:25 | 1.3.19 |
| firecrawl | 2026-05-13 13:53:03 | 1.16.2 |
| flight-goat-pp-cli | 2026-05-08 11:54:04 | flight-goat-pp-cli 1.0.0 |
| fzf | 2026-04-26 05:04:37 | 0.72.0 (Homebrew) |
| gemini | 2026-05-13 13:52:33 | 0.42.0 |
| genspark | 2026-05-13 13:52:22 | 1.0.15 |
| gh | 2026-04-28 06:16:54 | gh version 2.92.0 (2026-04-28) |
| goose | 2025-01-28 00:19:13 | 1.0.0 |
| hermes | 2026-05-13 13:53:07 | Hermes Agent v0.13.0 (2026.5.7) |
| just | not installed |  |
| kanban | 2026-05-13 13:52:28 | 0.1.68 |
| kimi | 2026-05-13 13:54:28 | kimi, version 1.43.0 |
| kimi-cli | 2026-05-13 13:54:28 | kimi, version 1.43.0 |
| lazygit | not installed |  |
| mcp-remote | 2026-05-13 13:52:23 | ? |
| mem0 | 2026-05-13 13:52:23 | ◆ Mem0 CLI v0.2.4 |
| mise | not installed |  |
| mmx | 2026-05-13 13:53:06 | mmx 1.0.13 |
| mmx-cli | not installed |  |
| movie-goat-pp-cli | 2026-05-08 11:54:10 | movie-goat-pp-cli 1.0.0 |
| ntn | 2026-05-13 13:45:31 | ntn 0.13.2 |
| ollama | not installed |  |
| op | 2026-04-16 17:24:41 | 2.34.0 |
| openclaw | 2026-05-13 13:52:37 | OpenClaw 2026.5.7 (eeef486) |
| opencode | 2026-05-10 21:47:45 | 1.14.48 |
| printing-press | 2026-05-08 11:55:00 | printing-press 4.0.6 |
| readwise | 2026-05-13 13:52:22 | 0.5.6 |
| recipe-goat-pp-cli | 2026-05-08 11:54:15 | recipe-goat-pp-cli 1.0.0 |
| rg | 2026-02-26 13:19:47 | ripgrep 15.1.0 |
| starship | not installed |  |
| tinyfish | 2026-05-13 13:52:23 | 0.1.6 |
| uv | 2026-05-12 13:40:40 | uv 0.11.14 (3fdfdc7d4 2026-05-12 aarch64-apple-darwin) |
| warp | not installed |  |
| yazi | not installed |  |
| zoxide | not installed |  |

Last modified is the file timestamp of the binary on disk (when it was last installed or updated). Regenerate with `python3 scripts/generate_cli_report.py`.

</details>

## Requirements

- Bash 3.2+ (macOS default bash works)
- Python 3.11+ (the update executor uses `asyncio.timeout`; the library itself needs only 3.9+)
- Git

## Testing

Run all checks with one command (Bash 3.2+, Python 3.11+, Git, ShellCheck, and Ruff must be on `PATH`):

```bash
# macOS prerequisites: brew install python shellcheck ruff
# Ubuntu prerequisites: sudo apt-get install python3 shellcheck
# Then install Ruff in your preferred Python environment: python3 -m pip install ruff
bash scripts/verify.sh
```

This runs ShellCheck on every shell script, Ruff's existing E9,F rules, the lightweight configuration-shape check, all unit tests, executor parity, and CLI fixture smoke tests. On macOS it also runs the native discovery dry-run with isolated cache/config state. It never executes real tool updates. On Linux the command reports that native macOS discovery was not run; use a Mac or the manual workflow for that coverage. No formatter or separate type checker is configured in this repository.

Individual checks are also available:

```bash
python3 -m unittest discover -s tests -p 'test_*.py'   # 300+ unit tests
bash tests/executor_parity.sh                          # bash↔python executor equivalence gate
bash scripts/ci_fixture.sh                             # both of the above + CLI smoke tests
bash scripts/verify.sh shellcheck                      # or ruff, config-schema, unit, fixture, native
```

Tests cover: configuration loading and merging, validation, version caching, discovery path handling, cache operations, emit/plan generation (holds, prechecks, :major pins), the known-tool up-to-date machinery, doctor, history, the changelog digest, and the executor (watchdog kills, retry/fix, lock-group serialization, renderers). The parity gate runs identical fake-job plans through the Python executor and the legacy bash executor and requires identical result records, tallies, lock-serialization witnesses, and — at `--parallel 1` — byte-identical stdout.

Automatic CI on pull requests and pushes to `main` runs fast Linux unit tests, ShellCheck, Ruff, and configuration checks. The existing `fixture` check name is preserved, but it runs only unit tests for automatic events. Documentation-only changes to the README, changelog, CLI report, migration README, or Markdown under `docs/` skip those jobs through a job-level gate; the workflow still runs and keeps the existing check names, so path-filtered required checks are not left pending. Unknown paths and changes to code, configuration, tests, or workflows run all automatic checks.

For full cross-platform verification, open **Actions → CI → Run workflow** and select the branch to test. Manual dispatch always runs lint/config checks, the full Linux fixture/unit/parity suite, and the native macOS fixture and discovery dry-run, even for docs-only changes. This option becomes available on the default branch after the workflow change is merged and Actions is enabled for the repository. Manual GitHub runs still consume Actions minutes; local checks do not. These workflow changes do not enable Actions or cancel any existing work, and newer runs never cancel older running or queued runs.

All tests should pass before making changes to the core logic.

## Scheduling

### macOS LaunchAgent

```bash
./install.sh --launchd
```

The first install defaults to 8:00 a.m. daily, with six-hour, twelve-hour and weekly schedules available. Press Enter on reinstall to keep the existing schedule and its package-manager PATH. An unattended reinstall with `./install.sh --launchd </dev/null` uses the same defaults. The installer verifies that launchd loaded the job.

Scheduled runs write `last-run-summary.txt`, per-job `history.jsonl`, and the raw logs under `~/.config/update-all-clis/`. Run `./update_all_clis.sh --history=3` to inspect the three latest recorded runs.

The summary and history list packages deferred by individual managers, including the reason. If macOS denies a scheduled Herdr Core bundle replacement, run `~/update-all-clis/update_all_clis.sh --only-origins=herdr-core` from a terminal that has permission to update the app. The next scheduled run checks the active launcher against the vendor release again.

### Linux systemd user timer

```bash
./install.sh --systemd
```

The persistent timer runs daily at 8:00 a.m. and catches up on a missed run when the user manager starts. Check the next scheduled run with `systemctl --user list-timers update-all-clis.timer`.

### Linux (cron)

```bash
0 8 * * * /path/to/update_all_clis.sh >> ~/.config/update-all-clis/logs/update-all-clis.log 2>&1
```

## License

MIT
