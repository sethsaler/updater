#!/usr/bin/env python3
"""Unit tests for lib_update_all_clis.py."""
import json, os, sys, tempfile, unittest
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)
from lib_update_all_clis import (
    EMIT_SEP, _parse_csv, collect_emit_lines, create_backup,
    list_backups, load_merge, lock_group_for, log_unknowns,
    parse_npm_globals_json, restore_backup,
    convert_tools_array_to_json, update_cache_versions, validate,
    validate_cache,
    format_history, group_history_by_run, historical_mean_durations,
    history_append, load_history_by_name, load_history_records,
    _stdout_signals_uptodate, precheck_candidate_origins, run_prechecks,
    run_known_prechecks, known_precheck_candidates,
    _known_pkg_from_cmd, _npm_outdated_names, _brew_outdated_names,
    _norm_version, _pypi_latest_versions, normalize_hold_entries_major,
    scan_dirs_config_rows, cache_tool_names, format_tool_list, lines_to_json,
    unknown_log_summary, build_insights, format_insights,
    doctor_prune_suggestions,
    incremental_scan_merge, parse_scan_rows, _scan_dir_entries,
    normalize_hold_entries, edit_local_hold, format_run_summary,
    format_run_summary_table,
    is_major_upgrade, leading_major,
    doctor_broken_symlinks, doctor_shadowed_duplicates,
    doctor_chronic_failures, doctor_config_issues, doctor_not_installed, doctor_report,
    doctor_has_findings, format_doctor_report,
    known_bulk_redundant, known_bulk_redundant_entries, merge_pack_into_local,
    suggest_known_prune,
    tag_in_range, tag_to_version, truncate_changelog_body,
    format_changelog_section, changed_tools_with_repos, build_changelog_digest,
)

class TestParseCSV(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(_parse_csv(None), set())
        self.assertEqual(_parse_csv(""), set())
        self.assertEqual(_parse_csv("   "), set())
    
    def test_simple(self):
        self.assertEqual(_parse_csv("a,b,c"), {"a", "b", "c"})
        self.assertEqual(_parse_csv("a, b , c"), {"a", "b", "c"})
        self.assertEqual(_parse_csv("a,,b"), {"a", "b"})

class TestLockGroup(unittest.TestCase):
    def test_uv_variants(self):
        self.assertEqual(lock_group_for("uv", "", "x"), "uv")
        self.assertEqual(lock_group_for("uv/pip", "", "x"), "uv")
        self.assertEqual(lock_group_for("uv/venv", "", "x"), "uv")
    
    def test_package_managers(self):
        self.assertEqual(lock_group_for("npm", "", "x"), "npm")
        self.assertEqual(lock_group_for("brew", "", "x"), "brew")
        self.assertEqual(lock_group_for("cargo", "", "x"), "cargo")
    
    def test_inference_from_command(self):
        self.assertEqual(lock_group_for("manual", "npm install", "tool"), "npm")
        self.assertEqual(lock_group_for("manual", "brew install", "tool"), "brew")
        self.assertEqual(lock_group_for("manual", "cargo install", "tool"), "cargo")
    
    def test_fallback_to_name(self):
        self.assertEqual(lock_group_for("manual", "unknown command", "toolname"), "toolname")

class TestInferOriginFromSymlink(unittest.TestCase):
    """npm globals installed under an npm prefix of ~/.local land in
    ~/.local/bin (scanned as origin uv/pip); their symlinks resolve into
    node_modules, so they must be rerouted to the npm bulk update."""

    def setUp(self):
        import lib_update_all_clis as m
        self.m = m
        self.tmp = tempfile.mkdtemp()
        self.bin_dir = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin_dir)
        self._old_path = os.environ.get("PATH", "")
        os.environ["PATH"] = self.bin_dir

    def tearDown(self):
        os.environ["PATH"] = self._old_path
        import shutil as _sh
        _sh.rmtree(self.tmp, ignore_errors=True)

    def _make_symlink_tool(self, name, target_rel):
        target = os.path.join(self.tmp, target_rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w") as f:
            f.write("#!/bin/sh\n")
        os.chmod(target, 0o755)
        link = os.path.join(self.bin_dir, name)
        os.symlink(target, link)
        os.chmod(link, 0o755)
        return link

    def test_uv_pip_origin_node_modules_symlink_reroutes_to_npm(self):
        self._make_symlink_tool("pi", "lib/node_modules/@scope/pi/dist/cli.js")
        self.assertEqual(self.m._infer_origin_from_symlink("pi", "uv/pip"), "npm")

    def test_uv_origin_non_node_modules_symlink_stays(self):
        self._make_symlink_tool("realuv", "share/uv/tools/realuv/bin/realuv")
        self.assertIsNone(self.m._infer_origin_from_symlink("realuv", "uv/pip"))

    def test_uv_origin_regular_file_stays(self):
        p = os.path.join(self.bin_dir, "plainbin")
        with open(p, "w") as f:
            f.write("#!/bin/sh\n")
        os.chmod(p, 0o755)
        self.assertIsNone(self.m._infer_origin_from_symlink("plainbin", "uv"))

    def test_path_origin_node_modules_symlink_reroutes_to_npm(self):
        self._make_symlink_tool("qwen", "lib/node_modules/@qwen/qwen/cli.js")
        self.assertEqual(self.m._infer_origin_from_symlink("qwen", "path"), "npm")

    def test_known_pm_origin_untouched(self):
        self.assertIsNone(self.m._infer_origin_from_symlink("anything", "brew"))

    def test_unreadable_symlink_returns_none(self):
        self._make_symlink_tool("locked", "opt/locked")

        def deny(_path):
            raise PermissionError(13, "Permission denied")

        orig = self.m.os.path.realpath
        self.m.os.path.realpath = deny
        try:
            self.assertIsNone(self.m._infer_origin_from_symlink("locked", "path"))
        finally:
            self.m.os.path.realpath = orig


class TestEmitReroutesNpmSymlinkFromUvDir(unittest.TestCase):
    """End-to-end through collect_emit_lines: a cache entry with origin
    uv/pip whose on-disk binary is a node_modules symlink emits the npm
    bulk line (not just uv), so new npm CLIs like pi/qwen get updated."""

    def setUp(self):
        import lib_update_all_clis as m
        self.m = m
        self.tmp = tempfile.mkdtemp()
        self.bin_dir = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin_dir)
        target = os.path.join(self.tmp, "lib/node_modules/@scope/pi/cli.js")
        os.makedirs(os.path.dirname(target))
        with open(target, "w") as f:
            f.write("#!/bin/sh\n")
        os.chmod(target, 0o755)
        link = os.path.join(self.bin_dir, "pi")
        os.symlink(target, link)
        self._old_path = os.environ.get("PATH", "")
        os.environ["PATH"] = self.bin_dir
        self.cache_path = os.path.join(self.tmp, "cache.json")
        with open(self.cache_path, "w") as f:
            json.dump([{"name": "pi", "origin": "uv/pip", "dir": self.bin_dir}], f)

    def tearDown(self):
        os.environ["PATH"] = self._old_path
        import shutil as _sh
        _sh.rmtree(self.tmp, ignore_errors=True)

    def test_bulk_npm_emitted_for_uv_pip_node_symlink(self):
        cfg = {
            "known": {},
            "bulk": {"npm": "npm update -g", "uv/pip": "uv tool upgrade --all"},
        }
        lines = collect_emit_lines(self.cache_path, cfg, None, None)
        kinds = [(l.split(EMIT_SEP)[0], l.split(EMIT_SEP)[1]) for l in lines]
        self.assertIn(("bulk", "npm"), kinds)


class TestLoadMerge(unittest.TestCase):
    def setUp(self):
        self.base_path = tempfile.mktemp(suffix=".json")
        self.local_path = tempfile.mktemp(suffix=".json")
    
    def tearDown(self):
        if os.path.isfile(self.base_path): os.unlink(self.base_path)
        if os.path.isfile(self.local_path): os.unlink(self.local_path)
    
    def test_base_only(self):
        with open(self.base_path, "w") as f:
            json.dump({"known": {"tool1": "cmd1"}, "bulk": {"npm": "npm update"}}, f)
        result = load_merge(self.base_path, None)
        self.assertEqual(result["known"]["tool1"], "cmd1")
        self.assertEqual(result["bulk"]["npm"], "npm update")
    
    def test_merge_override(self):
        with open(self.base_path, "w") as f:
            json.dump({"known": {"tool1": "cmd1"}, "bulk": {"npm": "npm update"}}, f)
        with open(self.local_path, "w") as f:
            json.dump({"known": {"tool1": "cmd2", "tool2": "cmd2"}}, f)
        result = load_merge(self.base_path, self.local_path)
        self.assertEqual(result["known"]["tool1"], "cmd2")  # Overridden
        self.assertEqual(result["known"]["tool2"], "cmd2")  # Added
    
    def test_file_not_found(self):
        with self.assertRaises(ValueError) as ctx:
            load_merge("/nonexistent.json", None)
        self.assertIn("not found", str(ctx.exception))
    
    def test_invalid_json(self):
        with open(self.base_path, "w") as f:
            f.write("{invalid json")
        with self.assertRaises(ValueError) as ctx:
            load_merge(self.base_path, None)
        self.assertIn("Invalid JSON", str(ctx.exception))

class TestValidate(unittest.TestCase):
    def test_valid(self):
        cfg = {"known": {"tool1": "cmd1"}, "bulk": {"npm": "npm update"}}
        validate(cfg)  # Should not raise
    
    def test_missing_sections(self):
        cfg = {"known": {"tool1": "cmd1"}}
        with self.assertRaises(ValueError) as ctx:
            validate(cfg)
        self.assertIn("must contain 'known' and 'bulk'", str(ctx.exception))
    
    def test_invalid_command_type(self):
        cfg = {"known": {"tool1": 123}, "bulk": {"npm": "npm update"}}
        with self.assertRaises(ValueError) as ctx:
            validate(cfg)
        self.assertIn("must be a string command", str(ctx.exception))

class TestParseNpmGlobalsJson(unittest.TestCase):
    def test_valid_json(self):
        json_str = '{"dependencies": {"pkg1": {"resolved": "/path1"}, "pkg2": {"path": "/path2"}}}'
        result = parse_npm_globals_json(json_str)
        self.assertIn("/path1", result)
        self.assertIn("/path2", result)
    
    def test_invalid_json(self):
        result = parse_npm_globals_json("{invalid")
        self.assertEqual(result, "")

class TestConvertToolsArrayToJson(unittest.TestCase):
    def test_basic_conversion(self):
        tools_input = "tool1|npm\ntool2|cargo\n"
        result = convert_tools_array_to_json(tools_input, "2026-06-02T12:00:00Z")
        data = json.loads(result)
        tools = [t for t in data if "name" in t]
        self.assertEqual(len(tools), 2)
        self.assertEqual(tools[0]["name"], "tool1")
        self.assertEqual(tools[0]["origin"], "npm")
    
    def test_version_preservation(self):
        """Test that existing versions are preserved from cache."""
        # Create an existing cache with versions
        existing_cache_path = tempfile.mktemp(suffix=".json")
        with open(existing_cache_path, "w") as f:
            json.dump([
                {"name": "tool1", "origin": "npm", "version": "1.0.0"},
                {"name": "tool2", "origin": "cargo", "version": "2.0.0"},
                {"scanned_at": "2026-06-01T00:00:00Z", "count": 2},
            ], f)
        
        tools_input = "tool1|npm\ntool2|cargo\ntool3|brew\n"
        result = convert_tools_array_to_json(tools_input, "2026-06-02T12:00:00Z", existing_cache_path)
        data = json.loads(result)
        tools = [t for t in data if "name" in t]
        
        # Check that versions are preserved for existing tools
        tool1 = next(t for t in tools if t["name"] == "tool1")
        tool2 = next(t for t in tools if t["name"] == "tool2")
        tool3 = next(t for t in tools if t["name"] == "tool3")
        
        self.assertEqual(tool1["version"], "1.0.0")
        self.assertEqual(tool2["version"], "2.0.0")
        self.assertNotIn("version", tool3)  # New tool shouldn't have version
        
        os.unlink(existing_cache_path)
    
    def test_no_existing_cache(self):
        """Test that conversion works without existing cache."""
        tools_input = "tool1|npm\n"
        result = convert_tools_array_to_json(tools_input, "2026-06-02T12:00:00Z", None)
        data = json.loads(result)
        tools = [t for t in data if "name" in t]
        self.assertEqual(len(tools), 1)
        self.assertNotIn("version", tools[0])  # No version without cache

class TestEmitLines(unittest.TestCase):
    def setUp(self):
        self.cfg = {"known": {"foo": "echo foo", "bar": "npm update -g bar || true"},
                    "bulk": {"npm": "npm update -g || true", "go": ""}}
        self.cache_path = tempfile.mktemp(suffix=".json")
        with open(self.cache_path, "w") as f:
            json.dump([
                {"name": "foo", "origin": "manual"},
                {"name": "bar", "origin": "npm"},
                {"name": "baz", "origin": "npm"},
                {"name": "orphan", "origin": "go"},
                {"scanned_at": "2026-01-01T00:00:00Z", "count": 4},
            ], f)
    def tearDown(self):
        if os.path.isfile(self.cache_path): os.unlink(self.cache_path)
    def parts(self, line): return line.split(EMIT_SEP)
    def test_dedup_bulk_npm(self):
        cfg = {"known": {"foo": "echo foo"}, "bulk": {"npm": "npm update -g || true", "go": ""}}
        lines = collect_emit_lines(self.cache_path, cfg, None, None)
        bulk = [l for l in lines if self.parts(l)[0] == "bulk" and self.parts(l)[1] == "npm"]
        self.assertEqual(len(bulk), 1)
    def test_manager_binary_and_its_packages_get_separate_jobs(self):
        with open(self.cache_path, "w") as cache:
            json.dump([{"name": "npm", "origin": "brew"},
                       {"name": "npm", "origin": "npm"}], cache)
        config = {"known": {}, "bulk": {"brew": "brew upgrade", "npm": "npm update -g"}}
        jobs = collect_emit_lines(self.cache_path, config, None, None)
        self.assertEqual([self.parts(job)[1] for job in jobs], ["brew", "npm"])

    def test_skip_orphan_go(self):
        lines = collect_emit_lines(self.cache_path, self.cfg, None, None)
        self.assertTrue(any(self.parts(l)[0] == "skip" and self.parts(l)[1] == "orphan" for l in lines))
    def test_lock_bar(self):
        lines = collect_emit_lines(self.cache_path, self.cfg, None, None)
        bar = next(l for l in lines if self.parts(l)[1] == "bar")
        self.assertEqual(self.parts(bar)[3], "npm")
    def test_known_tool_does_not_suppress_origin_bulk(self):
        # Regression: "bar" is a known npm tool with its own command, but
        # "baz" (origin npm, not in "known") should still trigger the npm
        # bulk update — a known tool sharing an origin must not silently
        # suppress that origin's bulk line for the rest of its globals.
        lines = collect_emit_lines(self.cache_path, self.cfg, None, None)
        bulk_npm = [l for l in lines if self.parts(l)[0] == "bulk" and self.parts(l)[1] == "npm"]
        self.assertEqual(len(bulk_npm), 1)

    def test_all_binaries_known_still_sweeps_manager_libraries(self):
        with open(self.cache_path, "w") as cache:
            json.dump([{"name": "bar", "origin": "npm"}], cache)
        def jobs(only=None, skip=None, **kwargs):
            lines = collect_emit_lines(self.cache_path, self.cfg, only, skip, **kwargs)
            return [self.parts(line)[:2] for line in lines]
        self.assertEqual(jobs(), [["known", "bar"], ["bulk", "npm"]])
        self.assertEqual(jobs(only="bar"), [["known", "bar"]])
        self.assertEqual(jobs(skip="npm"), [])
        self.assertEqual(jobs(held_config={"npm"}), [["known", "bar"], ["held", "npm"]])
        self.assertEqual(jobs(held_config={"bar"}), [["held", "bar"]])
        from unittest.mock import patch
        with patch.dict(os.environ, SKIP="bar"):
            self.assertEqual(jobs(), [["known", "bar"]])

class TestDeriveFixCommand(unittest.TestCase):
    def d(self, cmd, kind="known", name="tool", fix_cfg=None):
        from lib_update_all_clis import derive_fix_command
        return derive_fix_command(kind, name, cmd, fix_cfg)

    def test_npm_update(self):
        self.assertEqual(self.d("npm update -g @google/gemini-cli"),
                         "npm install -g @google/gemini-cli@latest --force")

    def test_npm_with_shell_suffix(self):
        self.assertEqual(self.d("npm update -g cline 2>/dev/null || true"),
                         "npm install -g cline@latest --force")

    def test_npm_pinned_tag_not_doubled(self):
        self.assertEqual(self.d("npm update -g foo@latest"),
                         "npm install -g foo@latest --force")

    def test_brew_upgrade(self):
        self.assertEqual(self.d("brew upgrade bat"), "brew reinstall bat")

    def test_brew_with_flags(self):
        self.assertEqual(self.d("brew upgrade --cask obsidian 2>/dev/null || true"),
                         "brew reinstall obsidian")

    def test_uv_tool_upgrade(self):
        self.assertEqual(self.d("uv tool upgrade agy 2>/dev/null || true"),
                         "uv tool install agy --force --reinstall")

    def test_pipx_upgrade(self):
        self.assertEqual(self.d("pipx upgrade httpie"), "pipx reinstall httpie")

    def test_cargo_install_forced(self):
        self.assertEqual(self.d("cargo install eza --locked"),
                         "cargo install eza --locked --force")

    def test_gem_update(self):
        self.assertEqual(self.d("gem update foo"),
                         "gem install foo --user-install")

    def test_go_install_is_self_healing(self):
        self.assertEqual(self.d("go install example.com/x/tool@latest"), "")

    def test_self_updater_has_no_fix(self):
        self.assertEqual(self.d("claude update"), "")

    def test_flag_not_captured_as_package(self):
        # `gem update --user-install` is a whole-manager sweep, not a package.
        self.assertEqual(self.d("gem update --user-install"), "")

    def test_bulk_gets_no_auto_fix(self):
        self.assertEqual(self.d("npm update -g foo", kind="bulk", name="npm"), "")

    def test_config_fix_wins(self):
        self.assertEqual(
            self.d("brew upgrade bat", fix_cfg={"tool": "my custom fix"}),
            "my custom fix")

    def test_config_fix_applies_to_bulk(self):
        self.assertEqual(
            self.d("npm update -g", kind="bulk", name="npm",
                   fix_cfg={"npm": "npm cache clean --force && npm update -g"}),
            "npm cache clean --force && npm update -g")

    def test_config_fix_identical_to_cmd_suppressed(self):
        # A configured fix that just reruns the failing command is a
        # disguised extra retry, not a repair.
        self.assertEqual(
            self.d("brew upgrade bat", fix_cfg={"tool": "brew  upgrade  bat"}),
            "")

    def test_unknown_value_taking_flag_bails(self):
        # `--registry` consumes the next token; deriving would reinstall
        # the flag's value as a "package".
        self.assertEqual(
            self.d("npm update -g --registry https://registry.example pkg"),
            "")
        self.assertEqual(self.d("cargo install --version 1.2.3 foo"), "")

    def test_self_contained_flag_value_ok(self):
        self.assertEqual(
            self.d("npm update -g --loglevel=silent pkg"),
            "npm install -g pkg@latest --force")

    def test_multiple_packages_bail(self):
        self.assertEqual(self.d("brew upgrade rbenv ruby-build"), "")

    def test_derived_fix_identical_to_cmd_suppressed(self):
        self.assertEqual(self.d("cargo install eza --locked --force"), "")

    def test_npm_without_global_flag_bails(self):
        self.assertEqual(self.d("npm update pkg"), "")


class TestEmitLinesFixField(unittest.TestCase):
    def setUp(self):
        self.cache_path = tempfile.mktemp(suffix=".json")
        with open(self.cache_path, "w") as f:
            json.dump([
                {"name": "bar", "origin": "npm"},
                {"scanned_at": "2026-01-01T00:00:00Z", "count": 1},
            ], f)

    def tearDown(self):
        if os.path.isfile(self.cache_path):
            os.unlink(self.cache_path)

    def test_known_line_carries_fix(self):
        cfg = {"known": {"bar": "npm update -g bar || true"},
               "bulk": {"npm": "npm update -g || true"}}
        lines = collect_emit_lines(self.cache_path, cfg, None, None)
        bar = next(l for l in lines if l.split(EMIT_SEP)[1] == "bar")
        self.assertEqual(bar.split(EMIT_SEP)[4],
                         "npm install -g bar@latest --force")

    def test_bulk_line_has_empty_fix_without_config(self):
        cfg = {"known": {}, "bulk": {"npm": "npm update -g || true"}}
        lines = collect_emit_lines(self.cache_path, cfg, None, None)
        bulk = next(l for l in lines if l.split(EMIT_SEP)[0] == "bulk")
        self.assertEqual(bulk.split(EMIT_SEP)[4], "")

    def test_config_fix_reaches_emit_line(self):
        cfg = {"known": {"bar": "bar self-update"},
               "bulk": {"npm": "npm update -g || true"},
               "fix": {"bar": "npm install -g bar --force"}}
        lines = collect_emit_lines(self.cache_path, cfg, None, None)
        bar = next(l for l in lines if l.split(EMIT_SEP)[1] == "bar")
        self.assertEqual(bar.split(EMIT_SEP)[4], "npm install -g bar --force")


class TestOriginFromTargetPath(unittest.TestCase):
    def t(self, target):
        from lib_update_all_clis import _origin_from_target_path
        return _origin_from_target_path(target)

    def test_uv_tools(self):
        self.assertEqual(
            self.t("/Users/u/.local/share/uv/tools/httpie/bin/http"), "uv")

    def test_pipx_venvs(self):
        self.assertEqual(
            self.t("/Users/u/.local/share/pipx/venvs/x/bin/x"), "pipx")

    def test_homebrew_cellar(self):
        self.assertEqual(self.t("/opt/homebrew/Cellar/bat/0.24.0/bin/bat"),
                         "brew")

    def test_node_modules(self):
        self.assertEqual(
            self.t("/Users/u/.npm-global/lib/node_modules/x/bin/x.js"), "npm")

    def test_pnpm(self):
        self.assertEqual(self.t("/Users/u/Library/pnpm/nodejs/22/bin/x"), "pnpm")

    def test_pnpm_global_node_modules_not_npm(self):
        # pnpm's global tree contains node_modules; it must map to pnpm,
        # not fall through to the generic node_modules → npm rule.
        self.assertEqual(
            self.t("/Users/u/Library/pnpm/global/5/node_modules/x/bin/x.js"),
            "pnpm")

    def test_yarn_global(self):
        self.assertEqual(
            self.t("/Users/u/.config/yarn/global/node_modules/x/bin/x.js"),
            "yarn")

    def test_cargo_substring_not_matched(self):
        # "cargo" in an unrelated path must not infer the cargo origin.
        self.assertIsNone(self.t("/Users/u/projects/cargo-tools/bin/x"))

    def test_bun(self):
        self.assertEqual(self.t("/Users/u/.bun/install/global/x"), "bun")

    def test_mise(self):
        self.assertEqual(
            self.t("/Users/u/.local/share/mise/installs/node/22/bin/node"),
            "mise")

    def test_unknown(self):
        self.assertIsNone(self.t("/usr/local/opt/something/bin/x"))


class TestValidateFixSection(unittest.TestCase):
    def test_valid_fix(self):
        validate({"known": {}, "bulk": {}, "fix": {"a": "cmd"}})

    def test_fix_not_dict(self):
        with self.assertRaises(ValueError):
            validate({"known": {}, "bulk": {}, "fix": ["a"]})

    def test_fix_value_not_string(self):
        with self.assertRaises(ValueError):
            validate({"known": {}, "bulk": {}, "fix": {"a": 1}})


class TestUpdateCacheVersions(unittest.TestCase):
    def test_update_known_versions(self):
        """Test updating versions for known tools."""
        cache_path = tempfile.mktemp(suffix=".json")
        with open(cache_path, "w") as f:
            json.dump([
                {"name": "tool1", "origin": "npm"},
                {"name": "tool2", "origin": "cargo"},
                {"scanned_at": "2026-06-01T00:00:00Z", "count": 2},
            ], f)
        
        versions = {"known": {"tool1": "1.5.0", "tool2": "2.5.0"}, "bulk": {}}
        update_cache_versions(cache_path, versions)
        
        with open(cache_path, "r") as f:
            data = json.load(f)
        
        tool1 = next(t for t in data if t["name"] == "tool1")
        tool2 = next(t for t in data if t["name"] == "tool2")
        
        self.assertEqual(tool1["version"], "1.5.0")
        self.assertIn("version_updated_at", tool1)
        self.assertEqual(tool2["version"], "2.5.0")
        
        os.unlink(cache_path)
    
    def test_update_bulk_versions(self):
        """Test updating package manager versions for bulk origins."""
        cache_path = tempfile.mktemp(suffix=".json")
        with open(cache_path, "w") as f:
            json.dump([
                {"name": "tool1", "origin": "npm"},
                {"name": "tool2", "origin": "cargo"},
                {"name": "tool3", "origin": "npm"},
                {"scanned_at": "2026-06-01T00:00:00Z", "count": 3},
            ], f)
        
        versions = {"known": {}, "bulk": {"npm": "10.0.0", "cargo": "1.75.0"}}
        update_cache_versions(cache_path, versions)
        
        with open(cache_path, "r") as f:
            data = json.load(f)
        
        # Check that npm tools got the npm version (filter out metadata)
        npm_tools = [t for t in data if "name" in t and t.get("origin") == "npm"]
        self.assertEqual(len(npm_tools), 2)
        for tool in npm_tools:
            self.assertIn("pm_version", tool)
            self.assertEqual(tool["pm_version"], "10.0.0")
        
        # Check that cargo tool got the cargo version
        cargo_tools = [t for t in data if "name" in t and t.get("origin") == "cargo"]
        self.assertEqual(len(cargo_tools), 1)
        for tool in cargo_tools:
            self.assertIn("pm_version", tool)
            self.assertEqual(tool["pm_version"], "1.75.0")
        
        os.unlink(cache_path)
    
    def test_nonexistent_cache(self):
        """Test that function handles nonexistent cache gracefully."""
        versions = {"known": {"tool1": "1.0.0"}, "bulk": {}}
        # Should not raise an exception
        update_cache_versions("/nonexistent/cache.json", versions)

class TestDiscoveryPaths(unittest.TestCase):
    """Integration tests for discovery path coverage."""
    
    def test_npm_global_paths(self):
        """Test that npm global paths are correctly identified."""
        # Test the format that the shell script uses
        tools_input = "lit|npm\nbb|npm\n"
        result = convert_tools_array_to_json(tools_input, "2026-06-02T12:00:00Z")
        data = json.loads(result)
        tools = [t for t in data if "name" in t]
        
        self.assertEqual(len(tools), 2)
        self.assertEqual(tools[0]["name"], "lit")
        self.assertEqual(tools[0]["origin"], "npm")
    
    def test_bun_paths(self):
        """Test that bun paths are correctly identified."""
        tools_input = "bun|bun\nbunx|bun\n"
        result = convert_tools_array_to_json(tools_input, "2026-06-02T12:00:00Z")
        data = json.loads(result)
        tools = [t for t in data if "name" in t]
        
        self.assertEqual(len(tools), 2)
        self.assertEqual(tools[0]["origin"], "bun")
    
    def test_mixed_origins(self):
        """Test that tools from different origins are handled correctly."""
        tools_input = "tool1|npm\ntool2|cargo\ntool3|brew\ntool4|go\ntool5|manual\n"
        result = convert_tools_array_to_json(tools_input, "2026-06-02T12:00:00Z")
        data = json.loads(result)
        tools = [t for t in data if "name" in t]
        
        origins = {t["origin"] for t in tools}
        self.assertEqual(origins, {"npm", "cargo", "brew", "go", "manual"})

class TestBackups(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cache_path = os.path.join(self.dir, "cache.json")
        with open(self.cache_path, "w") as f:
            json.dump([{"name": "tool1", "origin": "npm"}], f)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_create_and_list_backup(self):
        backup_path = create_backup(self.cache_path)
        self.assertTrue(backup_path)
        self.assertTrue(os.path.isfile(backup_path))
        backups = list_backups(self.cache_path)
        self.assertIn(backup_path, backups)

    def test_create_backup_missing_cache(self):
        self.assertEqual(create_backup(os.path.join(self.dir, "missing.json")), "")

    def test_restore_backup(self):
        backup_path = create_backup(self.cache_path)
        with open(self.cache_path, "w") as f:
            json.dump([], f)
        self.assertTrue(restore_backup(self.cache_path, backup_path))
        with open(self.cache_path) as f:
            data = json.load(f)
        self.assertEqual(data[0]["name"], "tool1")

    def test_restore_missing_backup(self):
        self.assertFalse(restore_backup(self.cache_path, "/nonexistent/backup"))

class TestValidateCache(unittest.TestCase):
    def test_valid_cache(self):
        cache_path = tempfile.mktemp(suffix=".json")
        with open(cache_path, "w") as f:
            json.dump([
                {"name": "tool1", "origin": "npm", "version": "1.0"},
                {"scanned_at": "2026-06-01T00:00:00Z", "count": 1},
            ], f)
        result = validate_cache(cache_path)
        self.assertTrue(result["valid"])
        self.assertEqual(result["tools_with_versions"], 1)
        os.unlink(cache_path)

    def test_invalid_tool_name_marks_invalid(self):
        cache_path = tempfile.mktemp(suffix=".json")
        with open(cache_path, "w") as f:
            json.dump([{"name": "", "origin": "npm"}], f)
        result = validate_cache(cache_path)
        self.assertFalse(result["valid"])
        self.assertTrue(result["errors"])
        os.unlink(cache_path)

    def test_missing_cache(self):
        result = validate_cache("/nonexistent/cache.json")
        self.assertFalse(result["valid"])

class TestLogUnknowns(unittest.TestCase):
    def test_missing_cache_raises_value_error(self):
        cfg = {"known": {}, "bulk": {}}
        with self.assertRaises(ValueError):
            log_unknowns("/nonexistent/cache.json", cfg, tempfile.mktemp(suffix=".json"))

    def test_logs_and_increments(self):
        dirpath = tempfile.mkdtemp()
        cache_path = os.path.join(dirpath, "cache.json")
        log_path = os.path.join(dirpath, "unknown.json")
        with open(cache_path, "w") as f:
            json.dump([
                {"name": "mystery", "origin": "?"},
                {"scanned_at": "2026-06-01T00:00:00Z", "count": 1},
            ], f)
        cfg = {"known": {}, "bulk": {}}
        log_unknowns(cache_path, cfg, log_path)
        log_unknowns(cache_path, cfg, log_path)
        with open(log_path) as f:
            data = json.load(f)
        self.assertEqual(data["tools"]["mystery"]["times_seen"], 2)
        import shutil
        shutil.rmtree(dirpath, ignore_errors=True)

    def test_duplicate_origin_covered_name_is_not_logged(self):
        dirpath = tempfile.mkdtemp()
        cache_path = os.path.join(dirpath, "cache.json")
        log_path = os.path.join(dirpath, "unknown.json")
        with open(cache_path, "w") as f:
            json.dump([
                {"name": "fd", "origin": "brew"},
                {"name": "fd", "origin": "path"},
                {"name": "ghostty", "origin": "path"},
                {"scanned_at": "2026-06-01T00:00:00Z", "count": 3},
            ], f)
        cfg = {"known": {}, "bulk": {"brew": "brew upgrade", "path": ""}}
        log_unknowns(cache_path, cfg, log_path)
        with open(log_path) as f:
            data = json.load(f)
        self.assertNotIn("fd", data["tools"])
        self.assertIn("ghostty", data["tools"])
        import shutil
        shutil.rmtree(dirpath, ignore_errors=True)

    def test_empty_bulk_command_origin_is_logged(self):
        dirpath = tempfile.mkdtemp()
        cache_path = os.path.join(dirpath, "cache.json")
        log_path = os.path.join(dirpath, "unknown.json")
        with open(cache_path, "w") as f:
            json.dump([
                {"name": "mimo", "origin": "path"},
                {"name": "covered", "origin": "npm"},
                {"scanned_at": "2026-06-01T00:00:00Z", "count": 2},
            ], f)
        cfg = {"known": {}, "bulk": {"path": "", "npm": "npm update -g"}}
        log_unknowns(cache_path, cfg, log_path)
        with open(log_path) as f:
            data = json.load(f)
        self.assertIn("mimo", data["tools"])
        self.assertNotIn("covered", data["tools"])
        import shutil
        shutil.rmtree(dirpath, ignore_errors=True)

class TestRunSummary(unittest.TestCase):
    def test_sections(self):
        from lib_update_all_clis import format_run_summary
        before = {"known": {"a": "1.0", "b": "2.0"}, "bulk": {"npm": "10.0"}}
        after = {"known": {"a": "1.1", "b": "2.0"}, "bulk": {"npm": "10.0"}}
        out = format_run_summary(before, after, 3, 0, ["mimo"])
        self.assertIn("Upgraded (1):", out)
        self.assertIn("a: 1.0 → 1.1", out)
        self.assertIn("New installs added for future runs (1):", out)
        self.assertIn("  mimo", out)
        self.assertIn("No detected version change (2):", out)
        self.assertIn("b, npm", out)

    def test_empty_sections(self):
        from lib_update_all_clis import format_run_summary
        out = format_run_summary({}, {}, 0, 0)
        self.assertIn("Upgraded (0):", out)
        self.assertIn("New installs added for future runs (0):", out)
        self.assertIn("No detected version change (0):", out)


class TestDiffNewTools(unittest.TestCase):
    def test_detects_new_tools(self):
        from lib_update_all_clis import diff_new_tools
        dirpath = tempfile.mkdtemp()
        prev_path = os.path.join(dirpath, "prev.txt")
        cache_path = os.path.join(dirpath, "cache.json")
        with open(prev_path, "w") as f:
            f.write("old-tool\n")
        with open(cache_path, "w") as f:
            json.dump([
                {"name": "old-tool", "origin": "npm"},
                {"name": "mimo", "origin": "path"},
                {"scanned_at": "2026-06-12T00:00:00Z", "count": 2},
            ], f)
        self.assertEqual(diff_new_tools(prev_path, cache_path), ["mimo"])
        import shutil
        shutil.rmtree(dirpath, ignore_errors=True)

    def test_empty_prev_returns_nothing(self):
        from lib_update_all_clis import diff_new_tools
        dirpath = tempfile.mkdtemp()
        cache_path = os.path.join(dirpath, "cache.json")
        with open(cache_path, "w") as f:
            json.dump([{"name": "x", "origin": "npm"}], f)
        self.assertEqual(diff_new_tools(os.path.join(dirpath, "missing.txt"), cache_path), [])
        import shutil
        shutil.rmtree(dirpath, ignore_errors=True)


class TestCachedVersions(unittest.TestCase):
    def test_load_cached_versions(self):
        from lib_update_all_clis import _load_cached_versions
        dirpath = tempfile.mkdtemp()
        cache_path = os.path.join(dirpath, "cache.json")
        with open(cache_path, "w") as f:
            json.dump([
                {"name": "tool1", "origin": "npm", "version": "1.2.3"},
                {"name": "tool2", "origin": "cargo", "version": "9.9", "pm_version": "1.75"},
                {"name": "noversion", "origin": "npm"},
                {"name": "unresolved", "origin": "bun", "version": "?", "pm_version": "?"},
                {"scanned_at": "x", "count": 2},
            ], f)
        known, bulk = _load_cached_versions(cache_path)
        self.assertEqual(known.get("tool1"), "1.2.3")
        self.assertNotIn("noversion", known)
        self.assertNotIn("unresolved", known)
        self.assertNotIn("bun", bulk)
        self.assertEqual(bulk.get("cargo"), "1.75")
        # missing / none are no-ops
        self.assertEqual(_load_cached_versions("/nonexistent"), ({}, {}))
        self.assertEqual(_load_cached_versions(None), ({}, {}))
        import shutil
        shutil.rmtree(dirpath, ignore_errors=True)

    def test_snapshot_uses_cache_and_skips_probe(self):
        import lib_update_all_clis as m
        dirpath = tempfile.mkdtemp()
        cache_path = os.path.join(dirpath, "cache.json")
        with open(cache_path, "w") as f:
            json.dump([{"name": "cachedtool", "origin": "npm", "version": "7.7.7"}], f)
        called = []
        orig = m.probe_known
        m.probe_known = lambda name: called.append(name) or "PROBED"
        try:
            lines = [f"known{EMIT_SEP}cachedtool{EMIT_SEP}echo{EMIT_SEP}npm"]
            snap = m.snapshot_versions(lines, cache_path)
        finally:
            m.probe_known = orig
        self.assertEqual(snap["known"]["cachedtool"], "7.7.7")
        self.assertEqual(called, [])
        import shutil
        shutil.rmtree(dirpath, ignore_errors=True)


class TestHistoryAppend(unittest.TestCase):
    def setUp(self):
        self.dirpath = tempfile.mkdtemp()
        self.history_path = os.path.join(self.dirpath, "history.jsonl")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.dirpath, ignore_errors=True)

    def _line(self, kind, name, cmd, ec, start, end):
        return f"{kind}{EMIT_SEP}{name}{EMIT_SEP}{cmd}{EMIT_SEP}{ec}{EMIT_SEP}{start}{EMIT_SEP}{end}"

    def test_appends_one_record_per_job(self):
        lines = [
            self._line("known", "foo", "echo foo", 0, 100, 105),
            self._line("bulk", "npm", "npm update -g", 1, 200, 210),
        ]
        before = {"known": {"foo": "1.0"}, "bulk": {"npm": "9.0"}}
        after = {"known": {"foo": "1.1"}, "bulk": {"npm": "9.0"}}
        appended = history_append(self.history_path, "run1", lines, before, after)
        self.assertEqual(appended, 2)
        records = load_history_records(self.history_path)
        self.assertEqual(len(records), 2)
        foo = next(r for r in records if r["name"] == "foo")
        self.assertEqual(foo["status"], "ok")
        self.assertEqual(foo["duration_s"], 5.0)
        self.assertEqual(foo["version_before"], "1.0")
        self.assertEqual(foo["version_after"], "1.1")
        npm = next(r for r in records if r["name"] == "npm")
        self.assertEqual(npm["status"], "fail")
        self.assertEqual(npm["kind"], "bulk")

    def test_skip_lines_ignored(self):
        lines = [
            "skip" + EMIT_SEP + "orphan" + EMIT_SEP + EMIT_SEP,
            self._line("known", "explicitly-skipped", "false", 3, 1, 2),
            self._line("known", "foo", "echo foo", 0, 1, 2),
        ]
        appended = history_append(self.history_path, "run1", lines, {}, {})
        self.assertEqual(appended, 1)
        records = load_history_records(self.history_path)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["name"], "foo")

    def test_missing_version_defaults_to_unknown(self):
        lines = [self._line("known", "foo", "echo foo", 0, 1, 2)]
        appended = history_append(self.history_path, "run1", lines, {}, {})
        self.assertEqual(appended, 1)
        rec = load_history_records(self.history_path)[0]
        self.assertEqual(rec["version_before"], "?")
        self.assertEqual(rec["version_after"], "?")

    def test_history_and_summary_surface_partial_package_deferrals(self):
        import subprocess
        line = self._line("bulk", "uv/pip", "uv tool upgrade --all", 0, 100, 105)
        deferred = ["Deferred local-wheel: installation source is missing."]
        lines = [line + EMIT_SEP + json.dumps(deferred), self._line("known", "foo", "true", 0, 106, 107)]
        history_append(self.history_path, "run1", lines, {}, {})
        uv, foo = load_history_records(self.history_path)
        self.assertEqual(uv["status"], "ok")
        self.assertEqual(uv["deferred"], deferred)
        self.assertNotIn("deferred", foo)
        rendered = "[uv/pip] local-wheel: installation source is missing."
        self.assertIn(rendered, format_history(self.history_path))
        results = os.path.join(self.dirpath, "results")
        snapshot = os.path.join(self.dirpath, "versions.json")
        with open(results, "w") as stream:
            stream.write("\n".join(lines))
        with open(snapshot, "w") as stream:
            json.dump({}, stream)
        for flags in ([], ["--color"]):
            output = subprocess.check_output([
                sys.executable, os.path.join(REPO_ROOT, "lib_update_all_clis.py"),
                "run-summary", snapshot, snapshot, "2", "0", "--results-file", results, *flags,
            ], text=True)
            self.assertIn(rendered, output)

    def test_no_valid_lines_appends_nothing(self):
        appended = history_append(self.history_path, "run1", ["", "garbage"], {}, {})
        self.assertEqual(appended, 0)
        self.assertFalse(os.path.isfile(self.history_path))

    def test_prunes_to_max_lines(self):
        # Seed the file with more than max_lines entries directly.
        with open(self.history_path, "w") as f:
            for i in range(10):
                f.write(json.dumps({"run_id": f"old{i}", "name": f"t{i}"}) + "\n")
        lines = [self._line("known", "newtool", "echo", 0, 1, 2)]
        history_append(self.history_path, "run-new", lines, {}, {}, max_lines=5)
        records = load_history_records(self.history_path)
        self.assertEqual(len(records), 5)
        self.assertEqual(records[-1]["name"], "newtool")

    def test_appends_across_multiple_calls(self):
        history_append(self.history_path, "run1",
                        [self._line("known", "foo", "echo", 0, 1, 2)], {}, {})
        history_append(self.history_path, "run2",
                        [self._line("known", "foo", "echo", 1, 1, 3)], {}, {})
        records = load_history_records(self.history_path)
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["run_id"], "run1")
        self.assertEqual(records[1]["run_id"], "run2")


class TestLoadHistoryByName(unittest.TestCase):
    def test_groups_by_name_preserving_order(self):
        dirpath = tempfile.mkdtemp()
        try:
            history_path = os.path.join(dirpath, "history.jsonl")
            with open(history_path, "w") as f:
                for rec in [
                    {"name": "foo", "run_id": "r1", "duration_s": 1.0, "status": "ok"},
                    {"name": "bar", "run_id": "r1", "duration_s": 2.0, "status": "fail"},
                    {"name": "foo", "run_id": "r2", "duration_s": 3.0, "status": "ok"},
                ]:
                    f.write(json.dumps(rec) + "\n")
            by_name = load_history_by_name(history_path)
            self.assertEqual([r["run_id"] for r in by_name["foo"]], ["r1", "r2"])
            self.assertEqual(len(by_name["bar"]), 1)
        finally:
            import shutil
            shutil.rmtree(dirpath, ignore_errors=True)

    def test_missing_file_returns_empty(self):
        self.assertEqual(load_history_by_name("/nonexistent/history.jsonl"), {})
        self.assertEqual(load_history_by_name(None), {})


class TestHistoricalMeanDurations(unittest.TestCase):
    def test_mean_of_last_n(self):
        by_name = {
            "brew": [{"duration_s": d} for d in [10, 20, 30]],
            "npm": [{"duration_s": 5}],
        }
        means = historical_mean_durations(by_name, per_job=10)
        self.assertEqual(means["brew"], 20.0)
        self.assertEqual(means["npm"], 5.0)

    def test_uses_only_last_per_job_records(self):
        by_name = {"brew": [{"duration_s": d} for d in [100, 100, 2, 2]]}
        means = historical_mean_durations(by_name, per_job=2)
        self.assertEqual(means["brew"], 2.0)

    def test_no_duration_data_omitted(self):
        by_name = {"noduration": [{"status": "ok"}]}
        means = historical_mean_durations(by_name)
        self.assertNotIn("noduration", means)


class TestCollectEmitLinesHistoryOrdering(unittest.TestCase):
    def setUp(self):
        self.cfg = {"known": {"foo": "echo foo", "slow": "echo slow", "bad": "echo bad"},
                    "bulk": {}}
        self.cache_path = tempfile.mktemp(suffix=".json")
        with open(self.cache_path, "w") as f:
            json.dump([
                {"name": "foo", "origin": "manual"},
                {"name": "slow", "origin": "manual"},
                {"name": "bad", "origin": "manual"},
                {"scanned_at": "2026-01-01T00:00:00Z", "count": 3},
            ], f)
        self.history_path = tempfile.mktemp(suffix=".jsonl")

    def tearDown(self):
        for p in (self.cache_path, self.history_path):
            if os.path.isfile(p):
                os.unlink(p)

    def parts(self, line):
        return line.split(EMIT_SEP)

    def _write_history(self, records):
        with open(self.history_path, "w") as f:
            for r in records:
                f.write(json.dumps(r) + "\n")

    def test_slowest_first_ordering(self):
        self._write_history([
            {"name": "slow", "run_id": "r1", "status": "ok", "duration_s": 50},
            {"name": "foo", "run_id": "r1", "status": "ok", "duration_s": 1},
        ])
        lines = collect_emit_lines(self.cache_path, self.cfg, None, None,
                                    history_path=self.history_path)
        names = [self.parts(l)[1] for l in lines]
        # "slow" has the highest mean duration, so it should come first
        # among lines with history; "bad" has no history and sorts after.
        self.assertLess(names.index("slow"), names.index("foo"))
        self.assertLess(names.index("foo"), names.index("bad"))

    def test_no_history_file_is_stable(self):
        lines = collect_emit_lines(self.cache_path, self.cfg, None, None,
                                    history_path="/nonexistent/history.jsonl")
        kinds = {self.parts(l)[0] for l in lines}
        self.assertEqual(kinds, {"known"})


class TestFormatHistory(unittest.TestCase):
    def test_no_history_message(self):
        out = format_history("/nonexistent/history.jsonl")
        self.assertIn("No run history recorded", out)

    def test_formats_last_n_runs_most_recent_first(self):
        dirpath = tempfile.mkdtemp()
        try:
            history_path = os.path.join(dirpath, "history.jsonl")
            with open(history_path, "w") as f:
                records = [
                    {"ts": "2026-01-01T00:00:00Z", "run_id": "r1", "name": "foo",
                     "status": "ok", "version_before": "1.0", "version_after": "1.0"},
                    {"ts": "2026-01-01T00:00:00Z", "run_id": "r1", "name": "bar",
                     "status": "fail", "version_before": "2.0", "version_after": "2.0"},
                    {"ts": "2026-02-01T00:00:00Z", "run_id": "r2", "name": "foo",
                     "status": "ok", "version_before": "1.0", "version_after": "1.1"},
                ]
                for r in records:
                    f.write(json.dumps(r) + "\n")
            out = format_history(history_path, n=3)
            self.assertIn("Run r2", out)
            self.assertIn("Run r1", out)
            self.assertIn("foo: 1.0 → 1.1", out)
            self.assertIn("bar", out)
            # r2 (most recent) should appear before r1 in the output.
            self.assertLess(out.index("Run r2"), out.index("Run r1"))
        finally:
            import shutil
            shutil.rmtree(dirpath, ignore_errors=True)

    def test_limits_to_last_n_runs(self):
        dirpath = tempfile.mkdtemp()
        try:
            history_path = os.path.join(dirpath, "history.jsonl")
            with open(history_path, "w") as f:
                for i in range(5):
                    f.write(json.dumps({"ts": "x", "run_id": f"r{i}", "name": "foo",
                                        "status": "ok"}) + "\n")
            out = format_history(history_path, n=2)
            self.assertNotIn("Run r0", out)
            self.assertNotIn("Run r2", out)
            self.assertIn("Run r3", out)
            self.assertIn("Run r4", out)
        finally:
            import shutil
            shutil.rmtree(dirpath, ignore_errors=True)


class TestGroupHistoryByRun(unittest.TestCase):
    def test_contiguous_grouping(self):
        records = [
            {"run_id": "r1", "name": "a"},
            {"run_id": "r1", "name": "b"},
            {"run_id": "r2", "name": "c"},
        ]
        groups = group_history_by_run(records)
        self.assertEqual([g[0] for g in groups], ["r1", "r2"])
        self.assertEqual(len(groups[0][1]), 2)
        self.assertEqual(len(groups[1][1]), 1)


class TestStdoutSignalsUptodate(unittest.TestCase):
    def test_empty_means_uptodate(self):
        self.assertTrue(_stdout_signals_uptodate(""))
        self.assertTrue(_stdout_signals_uptodate("   \n  "))

    def test_empty_json_container_means_uptodate(self):
        self.assertTrue(_stdout_signals_uptodate("[]"))
        self.assertTrue(_stdout_signals_uptodate("{}"))
        self.assertTrue(_stdout_signals_uptodate("  [] \n"))

    def test_nonempty_json_means_outdated(self):
        self.assertFalse(_stdout_signals_uptodate('["pkg-a"]'))
        self.assertFalse(_stdout_signals_uptodate('{"pkg-a": "1.0"}'))

    def test_nonjson_nonempty_means_outdated(self):
        self.assertFalse(_stdout_signals_uptodate("some-pkg 1.0 -> 2.0"))


class TestRunPrechecks(unittest.TestCase):
    def test_check_reports_uptodate_on_empty_output(self):
        cfg = {"known": {}, "bulk": {}, "check": {"npm": "true"}}
        result = run_prechecks(cfg)
        self.assertIn("npm", result)
        self.assertIsInstance(result["npm"], float)

    def test_nonempty_output_is_not_uptodate(self):
        cfg = {"known": {}, "bulk": {}, "check": {"npm": "echo not-empty"}}
        result = run_prechecks(cfg)
        self.assertNotIn("npm", result)

    def test_failed_check_fails_open(self):
        cfg = {"known": {}, "bulk": {}, "check": {"npm": "exit 1"}}
        result = run_prechecks(cfg)
        self.assertNotIn("npm", result)

    def test_missing_check_section_returns_empty(self):
        cfg = {"known": {}, "bulk": {}}
        self.assertEqual(run_prechecks(cfg), {})

    def test_only_and_skip_filters(self):
        cfg = {"known": {}, "bulk": {}, "check": {"npm": "true", "brew": "true"}}
        self.assertEqual(precheck_candidate_origins(cfg, only_origins="npm"), ["npm"])
        self.assertEqual(precheck_candidate_origins(cfg, skip_origins="npm"), ["brew"])


class TestKnownPkgFromCmd(unittest.TestCase):
    def test_npm_global(self):
        self.assertEqual(
            _known_pkg_from_cmd("npm update -g cline 2>/dev/null"),
            ("npm", "cline"),
        )

    def test_npm_scoped_and_pinned(self):
        self.assertEqual(
            _known_pkg_from_cmd("npm update -g @browserbasehq/cli 2>/dev/null"),
            ("npm", "@browserbasehq/cli"),
        )
        self.assertEqual(
            _known_pkg_from_cmd("npm install -g cline@latest"),
            ("npm", "cline"),
        )

    def test_npm_without_global_flag_rejected(self):
        self.assertIsNone(_known_pkg_from_cmd("npm update cline"))

    def test_brew(self):
        self.assertEqual(
            _known_pkg_from_cmd("brew upgrade bat 2>/dev/null"),
            ("brew", "bat"),
        )

    def test_uv(self):
        self.assertEqual(
            _known_pkg_from_cmd("uv tool upgrade ruff 2>/dev/null"),
            ("uv", "ruff"),
        )

    def test_cargo(self):
        self.assertEqual(
            _known_pkg_from_cmd("cargo install eza --locked 2>/dev/null"),
            ("cargo", "eza"),
        )

    def test_rejected_shapes(self):
        # self-updaters, multi-package, unknown flags, --all, other managers
        self.assertIsNone(_known_pkg_from_cmd("claude update 2>/dev/null"))
        self.assertIsNone(_known_pkg_from_cmd("npm update -g a b"))
        self.assertIsNone(_known_pkg_from_cmd("npm update -g --registry https://x cline"))
        self.assertIsNone(_known_pkg_from_cmd("uv self update && uv tool upgrade --all"))
        self.assertIsNone(_known_pkg_from_cmd("uv tool upgrade --all"))
        self.assertIsNone(_known_pkg_from_cmd("go install golang.org/x/tools/gopls@latest"))
        self.assertIsNone(_known_pkg_from_cmd("gem update rake --user-install"))
        self.assertIsNone(_known_pkg_from_cmd(""))


class TestOutdatedListParsers(unittest.TestCase):
    def test_npm_parseable(self):
        out = (
            "/usr/local/lib/node_modules/cline:cline@3.0.3:cline@3.0.2:\n"
            "/usr/local/lib/node_modules/@browserbasehq/cli:@browserbasehq/cli@0.6.0:@browserbasehq/cli@0.5.7:\n"
        )
        self.assertEqual(
            _npm_outdated_names(out), {"cline", "@browserbasehq/cli"})

    def test_npm_garbage_lines_ignored(self):
        self.assertEqual(_npm_outdated_names(""), set())
        self.assertEqual(_npm_outdated_names("no-colon-here\n\n"), set())

    def test_brew_quiet(self):
        self.assertEqual(_brew_outdated_names("bat\nfzf\n"), {"bat", "fzf"})
        self.assertEqual(_brew_outdated_names(""), set())


class TestNormVersion(unittest.TestCase):
    def test_equalities(self):
        self.assertEqual(_norm_version("1.2.3"), _norm_version("1.2.3"))
        self.assertEqual(_norm_version("v1.2.3"), _norm_version("1.2.3"))
        self.assertEqual(_norm_version("1.2"), _norm_version("1.2.0"))
        self.assertEqual(
            _norm_version("uv 0.11.14 (3fdfdc7d4)"), _norm_version("0.11.14"))

    def test_inequalities(self):
        self.assertNotEqual(_norm_version("1.2.3"), _norm_version("1.2.4"))
        self.assertNotEqual(
            _norm_version("1.2.3-rc.1"), _norm_version("1.2.3"))

    def test_unparseable_returns_none(self):
        # Callers must treat None as "cannot compare" (fail open): the
        # equality short-circuit lives in run_known_prechecks' `is not None`
        # guards, so unparseable versions never cause a skip.
        self.assertIsNone(_norm_version("?"))
        self.assertIsNone(_norm_version(None))
        self.assertIsNone(_norm_version(""))


class TestRunKnownPrechecks(unittest.TestCase):
    def setUp(self):
        self.dirpath = tempfile.mkdtemp()
        self.addCleanup(
            lambda: __import__("shutil").rmtree(self.dirpath, ignore_errors=True))
        self.cache_path = os.path.join(self.dirpath, "cache.json")
        tools = [
            {"name": "cline", "origin": "npm"},
            {"name": "bat", "origin": "brew"},
            {"name": "ruff", "origin": "uv"},
            {"name": "claude", "origin": "npm"},  # self-updater: never a candidate
        ]
        with open(self.cache_path, "w") as f:
            json.dump(tools, f)
        self.cfg = {
            "known": {
                "cline": "npm update -g cline 2>/dev/null",
                "bat": "brew upgrade bat 2>/dev/null",
                "ruff": "uv tool upgrade ruff 2>/dev/null",
                "claude": "claude update 2>/dev/null",
            },
            "bulk": {},
        }

    def test_npm_membership_skip(self):
        # cline NOT in the outdated list -> skipped; bat/uv untouched (no
        # usable brew/uv signal here).
        res = run_known_prechecks(
            self.cache_path, self.cfg,
            uptodate_bulk={},
            check_stdouts={"npm": "/x/cline:other@2.0:other@1.0:\n"},
        )
        self.assertEqual(res, {"cline": 0.0})

    def test_npm_outdated_tool_not_skipped(self):
        res = run_known_prechecks(
            self.cache_path, self.cfg,
            uptodate_bulk={},
            check_stdouts={"npm": "/x/cline:cline@3.0.3:cline@3.0.2:\n"},
        )
        self.assertEqual(res, {})

    def test_npm_untrusted_when_check_failed(self):
        # Empty stdout + npm not confirmed up to date = the npm check never
        # produced a usable list (e.g. offline) -> fail open, nothing skipped.
        res = run_known_prechecks(
            self.cache_path, self.cfg,
            uptodate_bulk={}, check_stdouts={"npm": ""},
        )
        self.assertEqual(res, {})

    def test_npm_all_current_when_origin_uptodate(self):
        # Bulk npm check confirmed everything current (exit 0, empty list).
        res = run_known_prechecks(
            self.cache_path, self.cfg,
            uptodate_bulk={"npm": 1.2}, check_stdouts={"npm": ""},
        )
        self.assertEqual(res, {"cline": 0.0})

    def test_brew_membership_skip(self):
        res = run_known_prechecks(
            self.cache_path, self.cfg,
            uptodate_bulk={}, check_stdouts={"brew": "fzf\n"},
        )
        self.assertEqual(res, {"bat": 0.0})

    def test_uv_version_equality(self):
        import lib_update_all_clis as m
        orig_inst, orig_latest = m._uv_installed_versions, m._pypi_latest_versions
        m._uv_installed_versions = lambda: {"ruff": "0.4.1"}
        m._pypi_latest_versions = lambda pkgs, cache_path=None: {"ruff": "0.4.1"}
        try:
            res = run_known_prechecks(self.cache_path, self.cfg)
        finally:
            m._uv_installed_versions, m._pypi_latest_versions = orig_inst, orig_latest
        self.assertIn("ruff", res)

    def test_uv_newer_available_not_skipped(self):
        import lib_update_all_clis as m
        orig_inst, orig_latest = m._uv_installed_versions, m._pypi_latest_versions
        m._uv_installed_versions = lambda: {"ruff": "0.4.0"}
        m._pypi_latest_versions = lambda pkgs, cache_path=None: {"ruff": "0.4.1"}
        try:
            res = run_known_prechecks(self.cache_path, self.cfg)
        finally:
            m._uv_installed_versions, m._pypi_latest_versions = orig_inst, orig_latest
        self.assertNotIn("ruff", res)

    def test_uv_lookup_failure_fails_open(self):
        import lib_update_all_clis as m
        orig_inst, orig_latest = m._uv_installed_versions, m._pypi_latest_versions
        m._uv_installed_versions = lambda: {}
        m._pypi_latest_versions = lambda pkgs, cache_path=None: {}
        try:
            res = run_known_prechecks(self.cache_path, self.cfg)
        finally:
            m._uv_installed_versions, m._pypi_latest_versions = orig_inst, orig_latest
        self.assertEqual(res, {})

    def test_cargo_version_equality_and_fail_open(self):
        import lib_update_all_clis as m
        tools = [{"name": "eza", "origin": "cargo"}]
        with open(self.cache_path, "w") as f:
            json.dump(tools, f)
        cfg = {"known": {"eza": "cargo install eza --locked 2>/dev/null"}, "bulk": {}}
        orig_inst, orig_latest = m._cargo_installed_versions, m._crates_latest_versions
        try:
            m._cargo_installed_versions = lambda: {"eza": "0.23.5"}
            m._crates_latest_versions = lambda pkgs, cache_path=None: {"eza": "0.23.5"}
            self.assertIn("eza", run_known_prechecks(self.cache_path, cfg))
            m._crates_latest_versions = lambda pkgs, cache_path=None: {"eza": "0.24.0"}
            self.assertEqual(run_known_prechecks(self.cache_path, cfg), {})
            # Unparseable/missing installs fail open (no cargo on this machine).
            m._cargo_installed_versions = lambda: {}
            m._crates_latest_versions = lambda pkgs, cache_path=None: {"eza": "0.23.5"}
            self.assertEqual(run_known_prechecks(self.cache_path, cfg), {})
        finally:
            m._cargo_installed_versions, m._crates_latest_versions = orig_inst, orig_latest

    def test_skip_names_and_origin_filters(self):
        res = run_known_prechecks(
            self.cache_path, self.cfg,
            uptodate_bulk={"npm": 1.0}, check_stdouts={},
            skip_names={"cline"},
        )
        self.assertEqual(res, {})
        res = run_known_prechecks(
            self.cache_path, self.cfg,
            uptodate_bulk={}, check_stdouts={"npm": ""},
            only_origins="brew",
        )
        self.assertEqual(res, {})

    def test_candidates_listing(self):
        names = known_precheck_candidates(self.cache_path, self.cfg)
        self.assertEqual(names, ["bat", "cline", "ruff"])  # claude excluded


class TestPypiLatestCache(unittest.TestCase):
    def test_ttl_cache_roundtrip(self):
        import lib_update_all_clis as m
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        cache_file = os.path.join(dirpath, "latest.json")
        os.environ["UAC_KNOWN_LATEST_CACHE"] = cache_file
        self.addCleanup(lambda: os.environ.pop("UAC_KNOWN_LATEST_CACHE", None))
        calls = []
        orig = m._pypi_latest_version
        m._pypi_latest_version = lambda pkg, timeout=10: calls.append(pkg) or "1.0.0"
        try:
            out1 = _pypi_latest_versions({"ruff"}, None)
            out2 = _pypi_latest_versions({"ruff"}, None)  # served from cache
        finally:
            m._pypi_latest_version = orig
        self.assertEqual(out1, {"ruff": "1.0.0"})
        self.assertEqual(out2, {"ruff": "1.0.0"})
        self.assertEqual(calls, ["ruff"])  # fetched once

    def test_failures_cached_as_null_but_never_returned(self):
        import lib_update_all_clis as m
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        cache_file = os.path.join(dirpath, "latest.json")
        os.environ["UAC_KNOWN_LATEST_CACHE"] = cache_file
        self.addCleanup(lambda: os.environ.pop("UAC_KNOWN_LATEST_CACHE", None))
        calls = []
        orig = m._pypi_latest_version
        m._pypi_latest_version = lambda pkg, timeout=10: calls.append(pkg) or None
        try:
            out1 = _pypi_latest_versions({"git-only-pkg"}, None)
            out2 = _pypi_latest_versions({"git-only-pkg"}, None)
        finally:
            m._pypi_latest_version = orig
        self.assertEqual(out1, {})
        self.assertEqual(out2, {})
        self.assertEqual(calls, ["git-only-pkg"])  # null cached: one fetch total


class TestCollectEmitLinesKnownPrecheck(unittest.TestCase):
    def _cache(self, tools):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        cache_path = os.path.join(dirpath, "cache.json")
        with open(cache_path, "w") as f:
            json.dump(tools, f)
        return cache_path

    def test_known_uptodate_becomes_uptodate_line(self):
        cache_path = self._cache([{"name": "cline", "origin": "npm"}])
        cfg = {"known": {"cline": "npm update -g cline"}, "bulk": {}}
        lines = collect_emit_lines(
            cache_path, cfg, None, None,
            precheck_uptodate_known={"cline": 0.0},
        )
        self.assertEqual(len(lines), 1)
        parts = lines[0].split(EMIT_SEP)
        self.assertEqual(parts[0], "uptodate")
        self.assertEqual(parts[1], "cline")
        self.assertEqual(parts[2], "0.0")

    def test_held_wins_over_known_precheck(self):
        cache_path = self._cache([{"name": "cline", "origin": "npm"}])
        cfg = {"known": {"cline": "npm update -g cline"}, "bulk": {},
               "hold": ["cline"]}
        lines = collect_emit_lines(
            cache_path, cfg, None, None,
            held_config={"cline"},
            precheck_uptodate_known={"cline": 0.0},
        )
        self.assertEqual(lines[0].split(EMIT_SEP)[0], "held")

    def test_bulk_and_known_maps_are_independent(self):
        # A known-tool entry named like an origin must not uptodate the bulk
        # line, and vice versa.
        cache_path = self._cache([
            {"name": "cline", "origin": "npm"},
            {"name": "other", "origin": "npm"},
        ])
        cfg = {"known": {"cline": "npm update -g cline"},
               "bulk": {"npm": "npm update -g"}}
        lines = collect_emit_lines(
            cache_path, cfg, None, None,
            precheck_uptodate_known={"npm": 0.0},   # bogus known entry "npm"
            precheck_uptodate={"cline": 0.0},       # bogus bulk entry "cline"
        )
        kinds = {ln.split(EMIT_SEP)[1]: ln.split(EMIT_SEP)[0] for ln in lines}
        self.assertEqual(kinds.get("cline"), "known")
        self.assertEqual(kinds.get("npm"), "bulk")


class TestMajorHolds(unittest.TestCase):
    def setUp(self):
        self.dirpath = tempfile.mkdtemp()
        self.addCleanup(
            lambda: __import__("shutil").rmtree(self.dirpath, ignore_errors=True))
        self.cache_path = os.path.join(self.dirpath, "cache.json")
        with open(self.cache_path, "w") as f:
            json.dump([{"name": "cline", "origin": "npm"},
                       {"name": "bat", "origin": "brew"},
                       {"name": "ruff", "origin": "uv"},
                       {"name": "claude", "origin": "npm"}], f)

    def _cfg(self, hold):
        return {
            "known": {
                "cline": "npm update -g cline 2>/dev/null",
                "bat": "brew upgrade bat 2>/dev/null",
                "ruff": "uv tool upgrade ruff 2>/dev/null",
                "claude": "claude update 2>/dev/null",
            },
            "bulk": {},
            "hold": hold,
        }

    def test_normalize_major(self):
        self.assertEqual(normalize_hold_entries_major(["cline:major", "bat"]), {"cline"})
        self.assertEqual(normalize_hold_entries_major(None), set())
        self.assertEqual(normalize_hold_entries_major(["cline"]), set())

    def test_npm_block_on_major_jump(self):
        import lib_update_all_clis as m
        cfg = self._cfg(["cline:major"])
        res = m.resolve_major_holds(
            self.cache_path, cfg, None, {},
            {"npm": "/x/cline:cline@3.0.0:cline@2.9.0:\n"},
            probe_installed=lambda name: "2.9.0",
        )
        self.assertEqual(res["block"], {"cline": {"source": "config", "target": "3.0.0"}})
        self.assertEqual(res["allow"], [])

    def test_npm_allow_on_minor_jump(self):
        import lib_update_all_clis as m
        cfg = self._cfg(["cline:major"])
        res = m.resolve_major_holds(
            self.cache_path, cfg, None, {},
            {"npm": "/x/cline:cline@2.9.1:cline@2.9.0:\n"},
            probe_installed=lambda name: "2.9.0",
        )
        self.assertEqual(res["block"], {})
        self.assertEqual(res["allow"], ["cline"])

    def test_npm_allow_when_not_outdated(self):
        import lib_update_all_clis as m
        cfg = self._cfg(["cline:major"])
        res = m.resolve_major_holds(
            self.cache_path, cfg, None, {"npm": 1.0}, {"npm": ""},
            probe_installed=lambda name: "2.9.0",
        )
        self.assertEqual(res["allow"], ["cline"])

    def test_npm_fallback_to_npm_view(self):
        import lib_update_all_clis as m
        cfg = self._cfg(["cline:major"])
        orig = m._npm_latest_versions
        m._npm_latest_versions = lambda pkgs: {"cline": "3.0.0"}
        try:
            # No sidecar signal (e.g. --no-precheck): npm view fallback.
            res = m.resolve_major_holds(
                self.cache_path, cfg, None, {}, {},
                probe_installed=lambda name: "2.9.0",
            )
        finally:
            m._npm_latest_versions = orig
        self.assertEqual(res["block"]["cline"]["target"], "3.0.0")

    def test_unknown_when_unverifiable(self):
        import lib_update_all_clis as m
        cfg = self._cfg(["claude:major"])  # self-updater: no registry
        res = m.resolve_major_holds(
            self.cache_path, cfg, None, {}, {},
            probe_installed=lambda name: "1.0.0",
        )
        self.assertEqual(res["unknown"], ["claude"])

    def test_uv_block(self):
        import lib_update_all_clis as m
        cfg = self._cfg(["ruff:major"])
        orig = m._pypi_latest_versions
        m._pypi_latest_versions = lambda pkgs, cache_path=None: {"ruff": "1.0.0"}
        try:
            res = m.resolve_major_holds(
                self.cache_path, cfg, None, {}, {},
                probe_installed=lambda name: "0.9.0",
            )
        finally:
            m._pypi_latest_versions = orig
        self.assertEqual(res["block"]["ruff"]["target"], "1.0.0")

    def test_adhoc_env_source(self):
        import lib_update_all_clis as m
        cfg = self._cfg([])
        res = m.resolve_major_holds(
            self.cache_path, cfg, "cline:major", {},
            {"npm": "/x/cline:cline@3.0.0:cline@2.9.0:\n"},
            probe_installed=lambda name: "2.9.0",
        )
        self.assertEqual(res["block"]["cline"]["source"], "env")

    def test_plain_hold_takes_precedence(self):
        import lib_update_all_clis as m
        cfg = self._cfg(["cline", "cline:major"])
        res = m.resolve_major_holds(
            self.cache_path, cfg, None, {},
            {"npm": "/x/cline:cline@3.0.0:cline@2.9.0:\n"},
            probe_installed=lambda name: "2.9.0",
        )
        # Plainly held -> not resolved here at all (emit's plain hold wins).
        self.assertEqual(res["block"], {})
        self.assertEqual(res["allow"], [])
        self.assertEqual(res["unknown"], [])

    def test_emit_block_allow_unknown(self):
        cfg = {"known": {"cline": "npm update -g cline"}, "bulk": {},
               "hold": ["cline:major"]}
        # blocked -> held line carrying major:<source>:<target>
        lines = collect_emit_lines(
            self.cache_path, cfg, None, None,
            held_config_major={"cline"},
            major_hold_blocks={"cline": {"source": "config", "target": "3.0.0"}},
        )
        parts = lines[0].split(EMIT_SEP)
        self.assertEqual(parts[0], "held")
        self.assertEqual(parts[2], "major:config:3.0.0")
        # allowed (resolved, no block) -> normal known line
        lines = collect_emit_lines(
            self.cache_path, cfg, None, None,
            held_config_major={"cline"}, major_hold_blocks={},
        )
        self.assertEqual(lines[0].split(EMIT_SEP)[0], "known")
        # no resolve stage (dry-run) -> fail-safe held with unknown target
        lines = collect_emit_lines(
            self.cache_path, cfg, None, None,
            held_config_major={"cline"}, major_hold_blocks=None,
        )
        self.assertEqual(lines[0].split(EMIT_SEP)[2], "major:config:unknown")


class TestScanDirsConfig(unittest.TestCase):
    def _write(self, path, obj):
        with open(path, "w") as f:
            json.dump(obj, f)

    def test_validate_good(self):
        validate({"known": {}, "bulk": {}, "scan_dirs": [
            {"dir": "$HOME/.local/bin", "origin": "uv/pip"},
            {"dir": "/opt/x", "origin": "manual", "mode": "tree"},
        ]})

    def test_validate_bad_shapes(self):
        for bad in (
            "notalist",
            ["notadict"],
            [{"origin": "npm"}],                          # missing dir
            [{"dir": "", "origin": "npm"}],               # empty dir
            [{"dir": "/x"}],                              # missing origin
            [{"dir": "/x", "origin": "npm", "mode": "zip"}],  # bad mode
        ):
            with self.assertRaises(ValueError, msg=f"expected ValueError for {bad!r}"):
                validate({"known": {}, "bulk": {}, "scan_dirs": bad})

    def test_merge_local_appends_and_wins_same_dir(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        base = os.path.join(dirpath, "base.json")
        local = os.path.join(dirpath, "local.json")
        self._write(base, {"known": {}, "bulk": {}, "scan_dirs": [
            {"dir": "/a", "origin": "manual"},
            {"dir": "/b", "origin": "npm"},
        ]})
        self._write(local, {"scan_dirs": [
            {"dir": "/b", "origin": "brew"},   # same dir: local wins
            {"dir": "/c", "origin": "uv"},     # new dir: appended
        ]})
        cfg = load_merge(base, local)
        rows = scan_dirs_config_rows(cfg)
        self.assertEqual(rows, [("/b", "brew", "dir"), ("/c", "uv", "dir"), ("/a", "manual", "dir")])

    def test_rows_mode_default_and_dedupe(self):
        cfg = {"known": {}, "bulk": {}, "scan_dirs": [
            {"dir": "/x", "origin": "npm"},
            {"dir": "/x", "origin": "npm"},
            {"dir": "/y", "origin": "mise", "mode": "tree"},
        ]}
        self.assertEqual(
            scan_dirs_config_rows(cfg),
            [("/x", "npm", "dir"), ("/y", "mise", "tree")],
        )

    def test_base_config_scan_dirs_load(self):
        # The repo's own tool_config.json must validate and produce rows.
        cfg = load_merge(os.path.join(REPO_ROOT, "tool_config.json"), None)
        validate(cfg)
        rows = scan_dirs_config_rows(cfg)
        self.assertGreater(len(rows), 20)
        self.assertIn(("$HOME/.local/bin", "uv/pip", "dir"), rows)

    def test_base_config_has_no_failure_masks(self):
        # A trailing `|| true` forces exit 0, so the executor's retry/fix
        # policy never engages and failures are counted as ok. Genuine
        # fallbacks (`|| cargo update`, `|| zoxide self-update`) contain no
        # `|| true` and are unaffected.
        cfg = load_merge(os.path.join(REPO_ROOT, "tool_config.json"), None)
        for section in ("known", "bulk"):
            for name, cmd in cfg[section].items():
                self.assertNotIn(
                    "|| true", cmd,
                    f"{section}.{name} masks failures with `|| true`")

    def _run_npm_bulk_with_stub(self, fail_pkg):
        # Run the repo's npm bulk command against a stub npm: `outdated`
        # reports two packages, `update` fails only for `fail_pkg`.
        import subprocess
        d = tempfile.mkdtemp()
        self.addCleanup(
            lambda: __import__("shutil").rmtree(d, ignore_errors=True))
        outdated = {}
        for name in ("pkg-a", "pkg-b"):
            path = os.path.join(os.path.realpath(d), "lib", "node_modules", name)
            os.makedirs(path)
            with open(os.path.join(path, "package.json"), "w") as f:
                json.dump({"name": name, "version": "1.0.0"}, f)
            outdated[name] = {"current": "1.0.0", "wanted": "2.0.0", "latest": "2.0.0", "location": path}
        with open(os.path.join(d, "outdated.json"), "w") as f:
            json.dump(outdated, f)
        stub = os.path.join(d, "npm")
        with open(stub, "w") as f:
            f.write("#!/usr/bin/env bash\n"
                    "if [[ \"${1:-}\" == \"prefix\" ]]; then echo \"$HOME\"; exit 0; fi\n"
                    "if [[ \"${1:-}\" == \"outdated\" ]]; then\n"
                    "  cat \"$HOME/outdated.json\"\n"
                    "  exit 1\n"
                    "fi\n"
                    "if [[ \"${1:-}\" == \"update\" ]]; then\n"
                    "  for a in \"$@\"; do\n"
                    "    [[ \"$a\" == \"" + fail_pkg + "\" ]] && exit 1\n"
                    "  done\n"
                    "  printf '{\"name\":\"%s\",\"version\":\"2.0.0\"}\\n' \"${!#}\" "
                    "> \"$HOME/lib/node_modules/${!#}/package.json\"\n"
                    "  exit 0\n"
                    "fi\n"
                    "exit 0\n")
        os.chmod(stub, 0o755)
        # Keep this real config invocation inside its test prefix on hosts
        # with their own Homebrew/Node installation.
        script_dir = os.path.join(d, "scripts")
        os.mkdir(script_dir)
        with open(os.path.join(script_dir, "update_npm_globals.py"), "w") as f:
            f.write("from scripts import update_npm_globals as updater\n"
                    "updater.SYSTEM_PREFIXES = ()\n"
                    "raise SystemExit(updater.main())\n")
        cfg = load_merge(os.path.join(REPO_ROOT, "tool_config.json"), None)
        env = dict(os.environ, HOME=d, LIB_SCRIPT=os.path.join(d, "lib_update_all_clis.py"),
                   HOMEBREW_PREFIX="", NVM_DIR=os.path.join(d, ".nvm"), PYTHONPATH=REPO_ROOT,
                   PATH=d + os.pathsep + os.environ.get("PATH", ""))
        proc = subprocess.run(["bash", "-c", cfg["bulk"]["npm"]],
                              env=env, capture_output=True, text=True)
        return proc.returncode

    def test_npm_bulk_reports_package_failure(self):
        # One failing package must fail the sweep (per-package isolation
        # stays: both packages are still attempted).
        self.assertEqual(self._run_npm_bulk_with_stub("pkg-b"), 1)

    def test_npm_bulk_ok_when_all_packages_succeed(self):
        self.assertEqual(self._run_npm_bulk_with_stub("__none__"), 0)


class TestShellHelperFunctions(unittest.TestCase):
    def setUp(self):
        self.dirpath = tempfile.mkdtemp()
        self.addCleanup(
            lambda: __import__("shutil").rmtree(self.dirpath, ignore_errors=True))

    def test_cache_tool_names(self):
        p = os.path.join(self.dirpath, "cache.json")
        with open(p, "w") as f:
            json.dump([{"name": "b"}, {"name": "a"}, {"scanned_at": "x"}], f)
        self.assertEqual(cache_tool_names(p), ["b", "a"])
        self.assertEqual(cache_tool_names(os.path.join(self.dirpath, "missing.json")), [])

    def test_format_tool_list(self):
        p = os.path.join(self.dirpath, "cache.json")
        with open(p, "w") as f:
            json.dump([
                {"name": "b", "origin": "npm"},
                {"name": "a", "origin": "brew"},
                {"scanned_at": "2026-01-01T00:00:00Z", "count": 2},
            ], f)
        out = format_tool_list(p)
        lines = out.splitlines()
        self.assertEqual(lines[0], "  a  [brew]")
        self.assertEqual(lines[1], "  b  [npm]")
        self.assertIn("Total: 2 tools", lines[-1])
        self.assertIn("2026-01-01", lines[-1])
        self.assertEqual(format_tool_list(os.path.join(self.dirpath, "missing.json")), "")

    def test_lines_to_json(self):
        self.assertEqual(lines_to_json("  a  \n\n b \n"), '["a", "b"]')
        self.assertEqual(lines_to_json(""), "[]")

    def test_unknown_log_summary(self):
        p = os.path.join(self.dirpath, "unknown.json")
        with open(p, "w") as f:
            json.dump({"tools": {
                "a": {"name": "a", "acknowledged": False},
                "b": {"name": "b", "acknowledged": True},
                "c": {"name": "c"},
            }}, f)
        count, sample = unknown_log_summary(p)
        self.assertEqual(count, 2)
        self.assertEqual(sample, "a, c")
        self.assertEqual(unknown_log_summary(os.path.join(self.dirpath, "missing.json")), (0, ""))


class TestRunSummaryModes(unittest.TestCase):
    def _snaps(self):
        before = {"known": {"a": "1.0", "b": "1.0", "c": "1.0"},
                  "bulk": {"npm": "10.0"}}
        after = {"known": {"a": "2.0", "b": "1.0", "c": "1.0"},
                 "bulk": {"npm": "10.0"}}
        return before, after

    def test_full_mode_unchanged(self):
        before, after = self._snaps()
        out = format_run_summary(before, after, 3, 1)
        self.assertIn("Upgraded (1):", out)
        self.assertIn("a: 1.0 → 2.0  [MAJOR UPGRADE]", out)
        self.assertIn("No detected version change (3):", out)
        self.assertIn("b, c, npm", out)
        self.assertNotIn("Failed (", out)

    def test_full_mode_with_failed_names(self):
        before, after = self._snaps()
        out = format_run_summary(before, after, 3, 1, failed=["b"])
        self.assertIn("No detected version change (2):", out)
        self.assertIn("  c, npm", out)
        self.assertIn("Failed (1):\n  b", out)

    def test_failures_mode(self):
        before, after = self._snaps()
        out = format_run_summary(before, after, 3, 1,
                                 new_tools=["z"], held=["h"],
                                 failed=["b"], mode="failures")
        self.assertIn("Failed (1):", out)
        self.assertIn("  b", out)
        # Upgrades (with MAJOR flag) survive; the up-to-date list collapses.
        self.assertIn("Upgraded (1):", out)
        self.assertIn("a: 1.0 → 2.0  [MAJOR UPGRADE]", out)
        self.assertIn("No detected version change: 2 (list omitted in failures mode)", out)
        self.assertNotIn("b, c, npm", out)
        self.assertIn("Held (pinned in config), skipped this run (1):", out)
        self.assertIn("New installs added for future runs (1):", out)

    def test_failures_mode_no_failures(self):
        before, after = self._snaps()
        out = format_run_summary(before, after, 4, 0, failed=[], mode="failures")
        self.assertIn("Failed (0):", out)
        self.assertIn("  (none)", out)


class TestRunSummaryTable(unittest.TestCase):
    """The colored per-package table (format_run_summary_table) shown on
    interactive terminals; format_run_summary stays the plain contract."""

    def _snaps(self):
        before = {"known": {"a": "1.0", "b": "1.0", "c": "1.0", "f": "?"},
                  "bulk": {"npm": "10.0"}}
        after = {"known": {"a": "2.0", "b": "1.0", "c": "1.0", "f": "?"},
                 "bulk": {"npm": "10.0"}}
        return before, after

    def test_upgraded_rows_show_before_after(self):
        before, after = self._snaps()
        out = format_run_summary_table(before, after, 3, 1, color=False)
        self.assertIn("\u2713 Updated (1):", out)
        self.assertRegex(out, r"a\s+1\.0\s+\u2192\s+2\.0")
        self.assertIn("[MAJOR UPGRADE]", out)

    def test_failed_rows_carry_versions(self):
        before, after = self._snaps()
        out = format_run_summary_table(before, after, 3, 1,
                                       failed=["f", "missing"], color=False)
        self.assertIn("\u2717 Failed (2):", out)
        self.assertRegex(out, r"f\s+\?\s+\u2192\s+\?")
        # Failed names absent from both snapshots still get a row.
        self.assertRegex(out, r"missing\s+\?\s+\u2192\s+\?")

    def test_failed_jobs_not_listed_as_up_to_date(self):
        before, after = self._snaps()
        out = format_run_summary_table(before, after, 3, 1, failed=["f"],
                                       color=False)
        self.assertIn("\u2713 No detected version change (3):", out)
        # A failed job must appear only in the Failed section.
        up_section = out.split("No detected version change")[1]
        self.assertRegex(up_section, r"\n\s+b\s")
        self.assertNotRegex(up_section, r"\n\s+f\s")

    def test_up_to_date_one_line_each(self):
        before, after = self._snaps()
        out = format_run_summary_table(before, after, 4, 0, color=False)
        self.assertIn("\u2713 No detected version change (4):", out)
        self.assertRegex(out, r"\bb\s+1\.0")
        self.assertRegex(out, r"\bnpm\s+10\.0")

    def test_header_contract_matches_plain(self):
        # update_all_clis.sh skips the first two summary lines (tail -n +3),
        # so both formats must share them exactly.
        before, after = self._snaps()
        plain = format_run_summary(before, after, 3, 1).splitlines()[:2]
        table = format_run_summary_table(before, after, 3, 1).splitlines()[:2]
        self.assertEqual(plain, table)

    def test_color_toggle(self):
        before, after = self._snaps()
        colored = format_run_summary_table(before, after, 3, 1)
        plain = format_run_summary_table(before, after, 3, 1, color=False)
        self.assertIn("\033[", colored)
        self.assertNotIn("\033[", plain)

    def test_failures_mode_collapses_up_to_date_and_leads_with_failed(self):
        before, after = self._snaps()
        out = format_run_summary_table(before, after, 3, 1, failed=["f"],
                                       mode="failures", color=False)
        self.assertIn("list omitted in failures mode", out)
        self.assertNotIn("No detected version change (", out)
        self.assertLess(out.index("Failed"), out.index("Updated"))

    def test_empty_sections_omitted(self):
        before, after = self._snaps()
        out = format_run_summary_table(before, after, 4, 0, color=False)
        self.assertNotIn("Failed", out)
        self.assertNotIn("Held", out)
        self.assertNotIn("New installs", out)

    def test_held_and_new_tools(self):
        before, after = self._snaps()
        out = format_run_summary_table(before, after, 3, 0, held=["h"],
                                       new_tools=["z"], color=False)
        self.assertIn("Held (1):", out)
        self.assertIn("New installs added for future runs (1):", out)
        self.assertIn("z", out)


class TestInsights(unittest.TestCase):
    def setUp(self):
        self.dirpath = tempfile.mkdtemp()
        self.addCleanup(
            lambda: __import__("shutil").rmtree(self.dirpath, ignore_errors=True))
        self.history = os.path.join(self.dirpath, "history.jsonl")

    def _write_history(self, recs):
        with open(self.history, "w") as f:
            for r in recs:
                f.write(json.dumps(r) + "\n")

    def test_empty_history(self):
        report = build_insights(os.path.join(self.dirpath, "missing.jsonl"))
        self.assertEqual(report["records"], 0)
        self.assertEqual(report["slowest"], [])
        out = format_insights(report)
        self.assertIn("no duration data", out)

    def test_analytics(self):
        recs = []
        for i in range(8):
            recs.append({"name": "brew", "kind": "bulk", "status": "ok",
                         "duration_s": 300, "version_before": "4.0", "version_after": "4.0"})
        for i in range(5):
            recs.append({"name": "badtool", "kind": "known", "status": "fail",
                         "duration_s": 5, "version_before": "1.0", "version_after": "1.0"})
        for i in range(6):
            recs.append({"name": "churner", "kind": "known", "status": "ok",
                         "duration_s": 10,
                         "version_before": f"1.{i}", "version_after": f"1.{i+1}"})
        self._write_history(recs)
        report = build_insights(self.history)
        self.assertEqual(report["slowest"][0]["name"], "brew")
        self.assertEqual(report["slowest"][0]["mean_s"], 300.0)
        self.assertEqual(report["chronic_failures"][0]["name"], "badtool")
        self.assertEqual(report["chronic_failures"][0]["rate"], 1.0)
        self.assertEqual(report["frequently_updated"][0]["name"], "churner")
        self.assertEqual(report["frequently_updated"][0]["changed_runs"], 6)
        sugg = " ".join(report["suggestions"])
        self.assertIn("badtool fails 5/5", sugg)
        self.assertIn("brew is the long pole", sugg)
        self.assertIn("churner changes nearly every run", sugg)
        out = format_insights(report)
        self.assertIn("Slowest jobs", out)
        self.assertIn("5m00s", out)

    def test_small_sample_not_chronic(self):
        # Fewer than 3 appearances: not enough evidence for chronic-failure.
        self._write_history([
            {"name": "flake", "kind": "known", "status": "fail", "duration_s": 1},
            {"name": "flake", "kind": "known", "status": "fail", "duration_s": 1},
        ])
        report = build_insights(self.history)
        self.assertEqual(report["chronic_failures"], [])


class TestDoctorPruneSuggestions(unittest.TestCase):
    def test_prune_suggestions(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        cache_path = os.path.join(dirpath, "cache.json")
        with open(cache_path, "w") as f:
            json.dump([{"name": "seen-tool", "origin": "npm"}], f)
        cfg = {"known": {
            "seen-tool": "npm update -g seen-tool",
            "definitely-not-on-path-or-cache-xyz": "npm update -g x",
        }, "bulk": {}}
        self.assertEqual(
            doctor_prune_suggestions(cache_path, cfg),
            ["definitely-not-on-path-or-cache-xyz"],
        )


class TestCollectEmitLinesPrecheck(unittest.TestCase):
    def test_uptodate_bulk_origin_becomes_uptodate_line(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        cache_path = os.path.join(dirpath, "cache.json")
        with open(cache_path, "w") as f:
            json.dump([{"name": "somepkg", "origin": "npm"}], f)
        cfg = {"known": {}, "bulk": {"npm": "npm update -g"}}
        lines = collect_emit_lines(
            cache_path, cfg, None, None,
            precheck_uptodate={"npm": 1.23},
        )
        self.assertEqual(len(lines), 1)
        parts = lines[0].split(EMIT_SEP)
        self.assertEqual(parts[0], "uptodate")
        self.assertEqual(parts[1], "npm")
        self.assertEqual(parts[2], "1.23")

    def test_no_precheck_leaves_bulk_line_untouched(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        cache_path = os.path.join(dirpath, "cache.json")
        with open(cache_path, "w") as f:
            json.dump([{"name": "somepkg", "origin": "npm"}], f)
        cfg = {"known": {}, "bulk": {"npm": "npm update -g"}}
        lines = collect_emit_lines(cache_path, cfg, None, None)
        self.assertTrue(lines[0].startswith(f"bulk{EMIT_SEP}npm"))


class TestSnapshotVersionsMtimeGate(unittest.TestCase):
    def test_unchanged_mtime_reuses_prior_version_without_probing(self):
        import lib_update_all_clis as m
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        fake_bin = os.path.join(dirpath, "cachedtool")
        with open(fake_bin, "w") as f:
            f.write("#!/bin/sh\n")
        os.chmod(fake_bin, 0o755)

        orig_which = m.shutil.which
        m.shutil.which = lambda name: fake_bin if name == "cachedtool" else orig_which(name)
        called = []
        orig_probe = m.probe_known
        m.probe_known = lambda name: called.append(name) or "FRESH"
        try:
            lines = [f"known{EMIT_SEP}cachedtool{EMIT_SEP}echo{EMIT_SEP}npm"]
            prior_path = os.path.join(dirpath, "prior.json")
            mtime = os.stat(fake_bin).st_mtime
            with open(prior_path, "w") as f:
                json.dump({"known": {"cachedtool": "1.0.0"}, "bulk": {},
                           "mtimes": {"cachedtool": mtime}}, f)
            snap = m.snapshot_versions(lines, None, prior_path)
        finally:
            m.shutil.which = orig_which
            m.probe_known = orig_probe
        self.assertEqual(snap["known"]["cachedtool"], "1.0.0")
        self.assertEqual(called, [])

    def test_changed_mtime_triggers_reprobe(self):
        import lib_update_all_clis as m
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        fake_bin = os.path.join(dirpath, "cachedtool")
        with open(fake_bin, "w") as f:
            f.write("#!/bin/sh\n")
        os.chmod(fake_bin, 0o755)

        orig_which = m.shutil.which
        m.shutil.which = lambda name: fake_bin if name == "cachedtool" else orig_which(name)
        called = []
        orig_probe = m.probe_known
        m.probe_known = lambda name: called.append(name) or "FRESH"
        try:
            lines = [f"known{EMIT_SEP}cachedtool{EMIT_SEP}echo{EMIT_SEP}npm"]
            prior_path = os.path.join(dirpath, "prior.json")
            with open(prior_path, "w") as f:
                json.dump({"known": {"cachedtool": "1.0.0"}, "bulk": {},
                           "mtimes": {"cachedtool": 1.0}}, f)  # stale mtime
            snap = m.snapshot_versions(lines, None, prior_path)
        finally:
            m.shutil.which = orig_which
            m.probe_known = orig_probe
        self.assertEqual(snap["known"]["cachedtool"], "FRESH")
        self.assertEqual(called, ["cachedtool"])


class TestScanDirEntries(unittest.TestCase):
    def test_excludes_hidden_and_shared_runtime_names(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        for name in ("mytool", ".hidden", "npm", "git-foo"):
            p = os.path.join(dirpath, name)
            with open(p, "w") as f:
                f.write("x")
            os.chmod(p, 0o755)
        names = _scan_dir_entries(dirpath)
        self.assertEqual(names, ["mytool"])

    def test_missing_dir_returns_empty(self):
        self.assertEqual(_scan_dir_entries("/definitely/not/a/real/dir"), [])

    def test_excludes_backups_and_versioned_copies_of_siblings(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        for name in ("grok", "grok-1.0.64", "muse", "muse-bin-1.4.11-R6667.1",
                     "omp", "omp.1792411245030.82188.0.bak", "tool.old",
                     "python3.13", "solo-2.1.0"):
            p = os.path.join(dirpath, name)
            with open(p, "w") as f:
                f.write("x")
            os.chmod(p, 0o755)
        names = sorted(_scan_dir_entries(dirpath))
        # A versioned name with no unversioned sibling is a real tool.
        self.assertEqual(names, ["grok", "muse", "omp", "python3.13", "solo-2.1.0"])


class TestIncrementalScanMerge(unittest.TestCase):
    def _mk_dir(self, dirpath, name, files=()):
        d = os.path.join(dirpath, name)
        os.makedirs(d, exist_ok=True)
        for fname in files:
            p = os.path.join(d, fname)
            with open(p, "w") as f:
                f.write("x")
            os.chmod(p, 0o755)
        return d

    def test_first_run_scans_everything(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        bindir = self._mk_dir(dirpath, "bin", files=["footool"])
        cache_path = os.path.join(dirpath, "cache.json")
        rows = [(bindir, "npm", "dir", True)]
        out = json.loads(incremental_scan_merge(rows, cache_path, "2026-01-01T00:00:00Z"))
        tools = [t for t in out if "name" in t]
        self.assertEqual([t["name"] for t in tools], ["footool"])
        self.assertEqual(tools[0]["dir"], bindir)
        mtimes_rec = next(t for t in out if "dir_mtimes" in t)
        self.assertIn(bindir, mtimes_rec["dir_mtimes"])

    def test_unchanged_dir_reuses_cache_without_rescanning(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        bindir = self._mk_dir(dirpath, "bin", files=["footool"])
        cache_path = os.path.join(dirpath, "cache.json")
        rows = [(bindir, "npm", "dir", True)]
        first = incremental_scan_merge(rows, cache_path, "2026-01-01T00:00:00Z")
        with open(cache_path, "w") as f:
            f.write(first)

        # Remove the file on disk WITHOUT touching the directory's mtime by
        # restoring it afterwards — simulate "nothing changed" by just not
        # touching the dir; a second run should still report footool from
        # cache even without re-listing (best proxy: monkeypatch the listdir
        # call to prove it isn't invoked).
        import lib_update_all_clis as m
        orig_listdir = m.os.listdir
        calls = []
        def spy_listdir(path):
            calls.append(path)
            return orig_listdir(path)
        m.os.listdir = spy_listdir
        try:
            second = incremental_scan_merge(rows, cache_path, "2026-01-01T00:01:00Z")
        finally:
            m.os.listdir = orig_listdir
        tools = [t for t in json.loads(second) if "name" in t]
        self.assertEqual([t["name"] for t in tools], ["footool"])
        self.assertEqual(calls, [])  # directory was NOT re-listed

    def test_changed_mtime_triggers_rescan(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        bindir = self._mk_dir(dirpath, "bin", files=["footool"])
        cache_path = os.path.join(dirpath, "cache.json")
        rows = [(bindir, "npm", "dir", True)]
        first = incremental_scan_merge(rows, cache_path, "2026-01-01T00:00:00Z")
        with open(cache_path, "w") as f:
            f.write(first)

        # Add a new binary — changes the directory's mtime.
        newbin = os.path.join(bindir, "bartool")
        with open(newbin, "w") as f:
            f.write("x")
        os.chmod(newbin, 0o755)

        second = json.loads(incremental_scan_merge(rows, cache_path, "2026-01-01T00:01:00Z"))
        names = sorted(t["name"] for t in second if "name" in t)
        self.assertEqual(names, ["bartool", "footool"])

    def test_force_rescan_ignores_stored_mtime(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        bindir = self._mk_dir(dirpath, "bin", files=["footool"])
        cache_path = os.path.join(dirpath, "cache.json")
        rows = [(bindir, "npm", "dir", True)]
        first = incremental_scan_merge(rows, cache_path, "2026-01-01T00:00:00Z")
        with open(cache_path, "w") as f:
            f.write(first)

        import lib_update_all_clis as m
        orig_listdir = m.os.listdir
        calls = []
        def spy_listdir(path):
            calls.append(path)
            return orig_listdir(path)
        m.os.listdir = spy_listdir
        try:
            incremental_scan_merge(rows, cache_path, "2026-01-01T00:01:00Z", force=True)
        finally:
            m.os.listdir = orig_listdir
        self.assertEqual(calls, [bindir])  # forced: re-listed despite unchanged mtime

    def test_disappeared_dir_prunes_cached_tools(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        bindir = self._mk_dir(dirpath, "bin", files=["footool"])
        cache_path = os.path.join(dirpath, "cache.json")
        rows = [(bindir, "npm", "dir", True)]
        first = incremental_scan_merge(rows, cache_path, "2026-01-01T00:00:00Z")
        with open(cache_path, "w") as f:
            f.write(first)

        # Directory no longer exists this run.
        gone_rows = [(bindir, "npm", "dir", False)]
        second = json.loads(incremental_scan_merge(gone_rows, cache_path, "2026-01-01T00:01:00Z"))
        tools = [t for t in second if "name" in t]
        self.assertEqual(tools, [])
        mtimes_rec = next(t for t in second if "dir_mtimes" in t)
        self.assertNotIn(bindir, mtimes_rec["dir_mtimes"])

    def test_carries_forward_untouched_dirs_and_extra_tools(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        cache_path = os.path.join(dirpath, "cache.json")
        with open(cache_path, "w") as f:
            json.dump([
                {"name": "untouched", "origin": "manual", "dir": "/some/other/dir"},
            ], f)
        out = json.loads(incremental_scan_merge(
            [], cache_path, "2026-01-01T00:00:00Z",
            extra_tools=[("fnm", "fnm")],
        ))
        names = sorted(t["name"] for t in out if "name" in t)
        self.assertEqual(names, ["fnm", "untouched"])

    def test_removed_manager_sentinel_is_not_copied_into_new_inventory(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = os.path.join(directory, "cache.json")
            with open(cache, "w") as f:
                json.dump([{"name": "uv", "origin": "uv"}], f)
            refreshed = json.loads(incremental_scan_merge([], cache, "now", extra_tools=[]))
            self.assertFalse(any("name" in item for item in refreshed))

    def test_tree_mode_scans_one_level_of_bin_subdirs(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        cellar = os.path.join(dirpath, "opt")
        self._mk_dir(dirpath, "opt/pkg-a/bin", files=["toola"])
        self._mk_dir(dirpath, "opt/pkg-b/bin", files=["toolb"])
        cache_path = os.path.join(dirpath, "cache.json")
        rows = [(cellar, "brew", "tree", True)]
        out = json.loads(incremental_scan_merge(rows, cache_path, "2026-01-01T00:00:00Z"))
        names = sorted(t["name"] for t in out if "name" in t)
        self.assertEqual(names, ["toola", "toolb"])


class TestParseScanRows(unittest.TestCase):
    def test_parses_tab_separated_rows(self):
        text = "/a/b\tnpm\tdir\t1\n/c/d\tbrew\ttree\t0\n"
        rows = parse_scan_rows(text)
        self.assertEqual(rows, [("/a/b", "npm", "dir", True), ("/c/d", "brew", "tree", False)])

    def test_ignores_blank_lines(self):
        self.assertEqual(parse_scan_rows("\n\n"), [])


class TestNormalizeHoldEntries(unittest.TestCase):
    def test_plain_entries(self):
        self.assertEqual(normalize_hold_entries(["claude", "brew"]), {"claude", "brew"})

    def test_strips_major_suffix(self):
        self.assertEqual(normalize_hold_entries(["claude:major", "brew"]), {"claude", "brew"})

    def test_empty_or_none(self):
        self.assertEqual(normalize_hold_entries(None), set())
        self.assertEqual(normalize_hold_entries([]), set())


class TestEditLocalHold(unittest.TestCase):
    def test_creates_file_and_adds(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        path = os.path.join(dirpath, "config.local.json")
        hold = edit_local_hold(path, add={"claude", "fzf"})
        self.assertEqual(sorted(hold), ["claude", "fzf"])
        with open(path) as f:
            data = json.load(f)
        self.assertEqual(sorted(data["hold"]), ["claude", "fzf"])

    def test_add_is_idempotent(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        path = os.path.join(dirpath, "config.local.json")
        edit_local_hold(path, add={"claude"})
        hold = edit_local_hold(path, add={"claude"})
        self.assertEqual(hold, ["claude"])

    def test_remove_strips_major_suffix_match(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        path = os.path.join(dirpath, "config.local.json")
        edit_local_hold(path, add={"claude:major"})
        hold = edit_local_hold(path, remove={"claude"})
        self.assertEqual(hold, [])

    def test_preserves_other_keys(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        path = os.path.join(dirpath, "config.local.json")
        with open(path, "w") as f:
            json.dump({"known": {"foo": "foo update"}}, f)
        edit_local_hold(path, add={"claude"})
        with open(path) as f:
            data = json.load(f)
        self.assertEqual(data["known"], {"foo": "foo update"})
        self.assertEqual(data["hold"], ["claude"])


class TestCollectEmitLinesHeld(unittest.TestCase):
    def _cache(self, tools):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        cache_path = os.path.join(dirpath, "cache.json")
        with open(cache_path, "w") as f:
            json.dump(tools, f)
        return cache_path

    def test_config_held_known_tool_becomes_held_line(self):
        cache_path = self._cache([{"name": "claude", "origin": "manual"}])
        cfg = {"known": {"claude": "claude update"}, "bulk": {}}
        lines = collect_emit_lines(cache_path, cfg, None, None, held_config={"claude"})
        self.assertEqual(len(lines), 1)
        parts = lines[0].split(EMIT_SEP)
        self.assertEqual(parts[0], "held")
        self.assertEqual(parts[1], "claude")
        self.assertEqual(parts[2], "config")

    def test_adhoc_held_bulk_origin_becomes_held_line(self):
        cache_path = self._cache([{"name": "somepkg", "origin": "npm"}])
        cfg = {"known": {}, "bulk": {"npm": "npm update -g"}}
        lines = collect_emit_lines(cache_path, cfg, None, None, held_adhoc={"npm"})
        self.assertEqual(len(lines), 1)
        parts = lines[0].split(EMIT_SEP)
        self.assertEqual(parts[0], "held")
        self.assertEqual(parts[1], "npm")
        self.assertEqual(parts[2], "env")

    def test_config_hold_takes_precedence_over_adhoc(self):
        cache_path = self._cache([{"name": "claude", "origin": "manual"}])
        cfg = {"known": {"claude": "claude update"}, "bulk": {}}
        lines = collect_emit_lines(
            cache_path, cfg, None, None, held_config={"claude"}, held_adhoc={"claude"},
        )
        parts = lines[0].split(EMIT_SEP)
        self.assertEqual(parts[2], "config")

    def test_not_held_runs_normally(self):
        cache_path = self._cache([{"name": "claude", "origin": "manual"}])
        cfg = {"known": {"claude": "claude update"}, "bulk": {}}
        lines = collect_emit_lines(cache_path, cfg, None, None)
        self.assertTrue(lines[0].startswith(f"known{EMIT_SEP}claude"))

    def test_held_overrides_precheck(self):
        cache_path = self._cache([{"name": "claude", "origin": "manual"}])
        cfg = {"known": {"claude": "claude update"}, "bulk": {}}
        lines = collect_emit_lines(
            cache_path, cfg, None, None,
            held_config={"claude"}, precheck_uptodate_known={"claude": 0.0},
        )
        parts = lines[0].split(EMIT_SEP)
        self.assertEqual(parts[0], "held")


class TestVersionHelpers(unittest.TestCase):
    def test_leading_major_parses_leading_digits(self):
        self.assertEqual(leading_major("2.1.139"), 2)
        self.assertEqual(leading_major("v3.0.0"), 3)

    def test_leading_major_unparseable_is_none(self):
        self.assertIsNone(leading_major("?"))
        self.assertIsNone(leading_major(""))
        self.assertIsNone(leading_major(None))

    def test_is_major_upgrade_true(self):
        self.assertTrue(is_major_upgrade("1.9.0", "2.0.0"))

    def test_is_major_upgrade_false_same_major(self):
        self.assertFalse(is_major_upgrade("1.9.0", "1.10.0"))

    def test_is_major_upgrade_false_when_unparseable(self):
        self.assertFalse(is_major_upgrade("?", "2.0.0"))
        self.assertFalse(is_major_upgrade("1.0.0", "?"))


class TestFormatRunSummaryHeldAndMajor(unittest.TestCase):
    def test_held_section_lists_names(self):
        out = format_run_summary({}, {}, 1, 0, held=["claude", "fzf"])
        self.assertIn("Held (pinned in config), skipped this run (2):", out)
        self.assertIn("claude, fzf", out)

    def test_held_none_shows_none_placeholder(self):
        out = format_run_summary({}, {}, 1, 0)
        self.assertIn("Held (pinned in config), skipped this run (0):", out)

    def test_major_upgrade_marker(self):
        before = {"known": {"claude": "1.9.0"}}
        after = {"known": {"claude": "2.0.0"}}
        out = format_run_summary(before, after, 1, 0)
        self.assertIn("MAJOR UPGRADE", out)

    def test_no_marker_for_minor_upgrade(self):
        before = {"known": {"claude": "1.9.0"}}
        after = {"known": {"claude": "1.10.0"}}
        out = format_run_summary(before, after, 1, 0)
        self.assertNotIn("MAJOR UPGRADE", out)


class TestHistoryAppendHeld(unittest.TestCase):
    def test_held_line_recorded_with_held_status(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        history_path = os.path.join(dirpath, "history.jsonl")
        line = f"held{EMIT_SEP}claude{EMIT_SEP}config{EMIT_SEP}3{EMIT_SEP}100{EMIT_SEP}100"
        appended = history_append(history_path, "run1", [line], {}, {})
        self.assertEqual(appended, 1)
        with open(history_path) as f:
            rec = json.loads(f.readline())
        self.assertEqual(rec["status"], "held")
        self.assertTrue(rec["held"])
        self.assertEqual(rec["name"], "claude")

class TestDoctorBrokenSymlinks(unittest.TestCase):
    def test_detects_broken_symlink(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        broken = os.path.join(dirpath, "broken")
        os.symlink("/definitely/not/a/real/target", broken)
        good_target = os.path.join(dirpath, "target")
        with open(good_target, "w") as f:
            f.write("x")
        good_link = os.path.join(dirpath, "good")
        os.symlink(good_target, good_link)
        found = doctor_broken_symlinks([dirpath])
        self.assertEqual(found, [broken])

    def test_missing_dir_is_skipped(self):
        self.assertEqual(doctor_broken_symlinks(["/definitely/not/a/real/dir"]), [])


class TestDoctorShadowedDuplicates(unittest.TestCase):
    def _write_cache(self, dirpath, entries):
        cache_path = os.path.join(dirpath, "cache.json")
        with open(cache_path, "w") as f:
            json.dump(entries, f)
        return cache_path

    def test_distinct_real_files_reported(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        dir_a = os.path.join(dirpath, "a")
        dir_b = os.path.join(dirpath, "b")
        os.makedirs(dir_a)
        os.makedirs(dir_b)
        for d in (dir_a, dir_b):
            with open(os.path.join(d, "foo"), "w") as f:
                f.write(d)  # distinct contents, distinct real files
        cache_path = self._write_cache(dirpath, [
            {"name": "foo", "origin": "npm", "dir": dir_a},
            {"name": "foo", "origin": "path", "dir": dir_b},
            {"name": "bar", "origin": "npm", "dir": dir_a},
        ])
        dupes = doctor_shadowed_duplicates(cache_path)
        self.assertEqual(len(dupes), 1)
        self.assertEqual(dupes[0]["name"], "foo")
        self.assertEqual(dupes[0]["origins"], ["npm", "path"])
        self.assertEqual(
            dupes[0]["paths"],
            sorted([os.path.realpath(os.path.join(dir_a, "foo")),
                    os.path.realpath(os.path.join(dir_b, "foo"))]),
        )

    def test_same_real_file_via_two_origins_not_reported(self):
        # An npm global seen by both the npm query and the $PATH scan is
        # one file, not shadowing — the pre-fix check false-positived here.
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        dir_a = os.path.join(dirpath, "a")
        dir_b = os.path.join(dirpath, "b")
        os.makedirs(dir_a)
        os.makedirs(dir_b)
        real = os.path.join(dir_a, "foo")
        with open(real, "w") as f:
            f.write("x")
        os.symlink(real, os.path.join(dir_b, "foo"))
        cache_path = self._write_cache(dirpath, [
            {"name": "foo", "origin": "npm", "dir": dir_a},
            {"name": "foo", "origin": "path", "dir": dir_b},
        ])
        self.assertEqual(doctor_shadowed_duplicates(cache_path), [])

    def test_entries_without_dirs_not_reported(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        cache_path = self._write_cache(dirpath, [
            {"name": "foo", "origin": "npm"},
            {"name": "foo", "origin": "path"},
        ])
        self.assertEqual(doctor_shadowed_duplicates(cache_path), [])

    def test_missing_cache_returns_empty(self):
        self.assertEqual(doctor_shadowed_duplicates("/definitely/not/a/real/cache.json"), [])


class TestDoctorChronicFailures(unittest.TestCase):
    def test_three_or_more_failures_in_window(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        history_path = os.path.join(dirpath, "history.jsonl")
        with open(history_path, "w") as f:
            statuses = ["fail", "ok", "fail", "ok", "fail"]
            for s in statuses:
                f.write(json.dumps({"name": "flaky", "status": s}) + "\n")
        result = doctor_chronic_failures(history_path)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["name"], "flaky")
        self.assertEqual(result[0]["failures"], 3)

    def test_below_threshold_not_reported(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        history_path = os.path.join(dirpath, "history.jsonl")
        with open(history_path, "w") as f:
            for s in ["fail", "ok", "ok"]:
                f.write(json.dumps({"name": "flaky", "status": s}) + "\n")
        self.assertEqual(doctor_chronic_failures(history_path), [])


class TestDoctorConfigIssues(unittest.TestCase):
    def test_hold_entry_matching_nothing(self):
        cfg = {"known": {}, "bulk": {}, "hold": ["ghost"]}
        issues = doctor_config_issues(cfg)
        self.assertTrue(any("ghost" in i for i in issues))

    def test_hold_entry_matching_known_is_fine(self):
        cfg = {"known": {"claude": "claude update"}, "bulk": {}, "hold": ["claude"]}
        issues = doctor_config_issues(cfg)
        self.assertFalse(any("claude" in i for i in issues))

    def test_check_without_bulk_command_reported(self):
        cfg = {"known": {}, "bulk": {}, "check": {"npm": "npm outdated"}}
        issues = doctor_config_issues(cfg)
        self.assertTrue(any("npm" in i for i in issues))

    def test_check_with_bulk_command_is_fine(self):
        cfg = {"known": {}, "bulk": {"npm": "npm update -g"}, "check": {"npm": "npm outdated"}}
        issues = doctor_config_issues(cfg)
        self.assertFalse(any("npm" in i for i in issues))

    def test_known_entry_missing_binary_is_informational_not_issue(self):
        # Known entries are a catalog of tools you *might* install; the
        # updater skips absent ones, so they're not config issues.
        cfg = {"known": {"definitely-not-a-real-binary-xyz": "echo hi"}, "bulk": {}}
        self.assertEqual(doctor_config_issues(cfg), [])
        self.assertEqual(
            doctor_not_installed(cfg), ["definitely-not-a-real-binary-xyz"])

    def test_not_installed_excludes_present_binaries(self):
        cfg = {"known": {"sh": "true"}, "bulk": {}}  # /bin/sh always exists
        self.assertEqual(doctor_not_installed(cfg), [])


class TestDoctorIgnore(unittest.TestCase):
    def _cache_with_real_shadow(self, dirpath, name):
        dir_a = os.path.join(dirpath, "a")
        dir_b = os.path.join(dirpath, "b")
        os.makedirs(dir_a)
        os.makedirs(dir_b)
        for d in (dir_a, dir_b):
            with open(os.path.join(d, name), "w") as f:
                f.write(d)
        cache_path = os.path.join(dirpath, "cache.json")
        with open(cache_path, "w") as f:
            json.dump([
                {"name": name, "origin": "npm", "dir": dir_a},
                {"name": name, "origin": "path", "dir": dir_b},
            ], f)
        return cache_path

    def test_ignored_shadow_moved_to_informational(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        cache_path = self._cache_with_real_shadow(dirpath, "wrapped")
        cfg = {"known": {}, "bulk": {}, "doctor_ignore": ["wrapped"]}
        old_path = os.environ.get("PATH", "")
        os.environ["PATH"] = ""
        try:
            report = doctor_report(cache_path, cfg, history_path=os.path.join(dirpath, "h.jsonl"))
        finally:
            os.environ["PATH"] = old_path
        self.assertEqual(report["shadowed_duplicates"], [])
        self.assertEqual(report["ignored_shadows"], ["wrapped"])
        self.assertFalse(doctor_has_findings(report))

    def test_doctor_ignore_merged_additively(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        base = os.path.join(dirpath, "base.json")
        local = os.path.join(dirpath, "local.json")
        with open(base, "w") as f:
            json.dump({"known": {}, "bulk": {}, "doctor_ignore": ["a"]}, f)
        with open(local, "w") as f:
            json.dump({"doctor_ignore": ["b", "a"]}, f)
        cfg = load_merge(base, local)
        self.assertEqual(cfg["doctor_ignore"], ["a", "b"])
        validate(cfg)

    def test_doctor_ignore_validation(self):
        with self.assertRaises(ValueError):
            validate({"known": {}, "bulk": {}, "doctor_ignore": "notalist"})
        with self.assertRaises(ValueError):
            validate({"known": {}, "bulk": {}, "doctor_ignore": [""]})


class TestDoctorReport(unittest.TestCase):
    def test_isolates_check_failures(self):
        import lib_update_all_clis as m
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        cache_path = os.path.join(dirpath, "cache.json")
        with open(cache_path, "w") as f:
            json.dump([{"name": "foo", "origin": "npm"}], f)

        orig = m.doctor_broken_symlinks
        m.doctor_broken_symlinks = lambda dirs: (_ for _ in ()).throw(RuntimeError("boom"))
        try:
            report = doctor_report(cache_path, {"known": {}, "bulk": {}}, history_path=None)
        finally:
            m.doctor_broken_symlinks = orig
        self.assertTrue(any("broken symlink" in e for e in report["errors"]))
        # Other checks still ran despite the crash.
        self.assertIn("cache_validation", report)
        self.assertIn("config_issues", report)

    def test_no_findings_means_clean(self):
        # PATH is cleared for this check so broken symlinks / shadowed dups
        # elsewhere on the real dev machine's PATH don't leak into the
        # "clean" case and make this test environment-dependent.
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        cache_path = os.path.join(dirpath, "cache.json")
        with open(cache_path, "w") as f:
            json.dump([{"name": "foo", "origin": "npm"}, {"scanned_at": "x", "count": 1}], f)
        history_path = os.path.join(dirpath, "history.jsonl")
        old_path = os.environ.get("PATH", "")
        os.environ["PATH"] = ""
        try:
            report = doctor_report(cache_path, {"known": {}, "bulk": {"npm": "npm update -g"}}, history_path=history_path)
        finally:
            os.environ["PATH"] = old_path
        self.assertFalse(doctor_has_findings(report))

    def test_findings_when_config_issue_present(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        cache_path = os.path.join(dirpath, "cache.json")
        with open(cache_path, "w") as f:
            json.dump([{"name": "foo", "origin": "npm"}, {"scanned_at": "x", "count": 1}], f)
        history_path = os.path.join(dirpath, "history.jsonl")
        report = doctor_report(
            cache_path,
            {"known": {}, "bulk": {}, "check": {"npm": "npm outdated"}},
            history_path=history_path,
        )
        self.assertTrue(doctor_has_findings(report))

    def test_format_doctor_report_runs_without_error(self):
        report = doctor_report(
            "/definitely/not/a/real/cache.json", {"known": {}, "bulk": {}}, history_path=None,
        )
        text = format_doctor_report(report)
        self.assertIn("update-all-clis doctor report", text)


class TestChangelogTagMatching(unittest.TestCase):
    def test_tag_to_version_strips_v(self):
        self.assertEqual(tag_to_version("v1.2.3"), "1.2.3")
        self.assertEqual(tag_to_version("1.2.3"), "1.2.3")

    def test_tag_in_range_matches(self):
        self.assertTrue(tag_in_range("v1.2.0", "1.0.0", "1.2.0"))
        self.assertTrue(tag_in_range("v1.1.5", "1.0.0", "1.2.0"))

    def test_tag_in_range_excludes_before(self):
        self.assertFalse(tag_in_range("v1.0.0", "1.0.0", "1.2.0"))

    def test_tag_in_range_excludes_after_upper_bound(self):
        self.assertFalse(tag_in_range("v1.3.0", "1.0.0", "1.2.0"))

    def test_tag_in_range_unparseable_tag_excluded(self):
        self.assertFalse(tag_in_range("release-notes", "1.0.0", "1.2.0"))

    def test_tag_in_range_no_before_only_checks_upper(self):
        self.assertTrue(tag_in_range("v0.5.0", None, "1.2.0"))
        self.assertFalse(tag_in_range("v2.0.0", None, "1.2.0"))


class TestChangelogFormatting(unittest.TestCase):
    def test_truncate_short_body_unchanged(self):
        self.assertEqual(truncate_changelog_body("short"), "short")

    def test_truncate_long_body(self):
        body = "x" * 500
        out = truncate_changelog_body(body, limit=400)
        self.assertEqual(len(out), 401)  # 400 chars + ellipsis
        self.assertTrue(out.endswith("…"))

    def test_truncate_none_is_empty(self):
        self.assertEqual(truncate_changelog_body(None), "")

    def test_format_changelog_section_empty(self):
        self.assertEqual(format_changelog_section([]), "")

    def test_format_changelog_section_basic(self):
        entries = [{
            "name": "fzf", "version_before": "0.72.0", "version_after": "0.74.0",
            "releases": [{"tag": "v0.74.0", "body": "Fixed bugs"}],
        }]
        out = format_changelog_section(entries)
        self.assertIn("Changelog highlights:", out)
        self.assertIn("fzf (0.72.0 → 0.74.0):", out)
        self.assertIn("[v0.74.0] Fixed bugs", out)

    def test_format_changelog_section_capped_note(self):
        entries = [{
            "name": "fzf", "version_before": "0.72.0", "version_after": "0.74.0",
            "releases": [{"tag": "v0.74.0", "body": "x"}],
        }]
        out = format_changelog_section(entries, capped=True, cap=5)
        self.assertIn("capped at 5 tools", out)


class TestChangedToolsWithRepos(unittest.TestCase):
    def test_only_changed_tools_with_repo_mapping_included(self):
        before = {"known": {"fzf": "0.72.0", "claude": "1.0.0"}}
        after = {"known": {"fzf": "0.74.0", "claude": "1.0.0"}}
        repos = {"fzf": "junegunn/fzf", "claude": "anthropics/claude-code"}
        changed = changed_tools_with_repos(before, after, repos)
        self.assertEqual(changed, [("fzf", "0.72.0", "0.74.0")])

    def test_unknown_version_excluded(self):
        before = {"known": {"fzf": "?"}}
        after = {"known": {"fzf": "0.74.0"}}
        repos = {"fzf": "junegunn/fzf"}
        self.assertEqual(changed_tools_with_repos(before, after, repos), [])

    def test_no_repo_mapping_excluded(self):
        before = {"known": {"unmapped": "1.0.0"}}
        after = {"known": {"unmapped": "2.0.0"}}
        self.assertEqual(changed_tools_with_repos(before, after, {}), [])


class TestBuildChangelogDigest(unittest.TestCase):
    def test_no_network_uses_injected_fetch(self):
        before = {"known": {"fzf": "0.72.0"}}
        after = {"known": {"fzf": "0.74.0"}}
        cfg = {"repos": {"fzf": "junegunn/fzf"}}

        def fake_fetch(slug, timeout=8.0):
            self.assertEqual(slug, "junegunn/fzf")
            return [{"tag_name": "v0.74.0", "body": "release notes here"}]

        out = build_changelog_digest(before, after, cfg, fetch=fake_fetch)
        self.assertIn("fzf (0.72.0 → 0.74.0)", out)
        self.assertIn("release notes here", out)

    def test_no_changed_tools_returns_empty(self):
        cfg = {"repos": {"fzf": "junegunn/fzf"}}
        self.assertEqual(build_changelog_digest({}, {}, cfg, fetch=lambda *a, **k: []), "")

    def test_fetch_failure_degrades_silently(self):
        before = {"known": {"fzf": "0.72.0"}}
        after = {"known": {"fzf": "0.74.0"}}
        cfg = {"repos": {"fzf": "junegunn/fzf"}}

        def failing_fetch(slug, timeout=8.0):
            raise RuntimeError("offline")

        out = build_changelog_digest(before, after, cfg, fetch=failing_fetch)
        self.assertEqual(out, "")

    def test_caps_at_max_tools(self):
        before = {"known": {f"tool{i}": "1.0.0" for i in range(7)}}
        after = {"known": {f"tool{i}": "2.0.0" for i in range(7)}}
        cfg = {"repos": {f"tool{i}": f"owner/tool{i}" for i in range(7)}}
        calls = []

        def fake_fetch(slug, timeout=8.0):
            calls.append(slug)
            return [{"tag_name": "v2.0.0", "body": "notes"}]

        out = build_changelog_digest(before, after, cfg, max_tools=5, fetch=fake_fetch)
        self.assertEqual(len(calls), 5)
        self.assertIn("capped at 5 tools", out)


class TestValidateHoldAndRepos(unittest.TestCase):
    def test_valid_hold_and_repos(self):
        cfg = {"known": {}, "bulk": {}, "hold": ["claude"], "repos": {"fzf": "junegunn/fzf"}}
        validate(cfg)  # should not raise

    def test_invalid_hold_type_raises(self):
        cfg = {"known": {}, "bulk": {}, "hold": "claude"}
        with self.assertRaises(ValueError):
            validate(cfg)

    def test_invalid_hold_entry_raises(self):
        cfg = {"known": {}, "bulk": {}, "hold": [123]}
        with self.assertRaises(ValueError):
            validate(cfg)

    def test_invalid_repos_type_raises(self):
        cfg = {"known": {}, "bulk": {}, "repos": "nope"}
        with self.assertRaises(ValueError):
            validate(cfg)

    def test_invalid_repos_value_missing_slash_raises(self):
        cfg = {"known": {}, "bulk": {}, "repos": {"fzf": "junegunn-fzf"}}
        with self.assertRaises(ValueError):
            validate(cfg)


class TestLoadMergeHold(unittest.TestCase):
    def test_local_hold_adds_to_base(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        base_path = os.path.join(dirpath, "base.json")
        local_path = os.path.join(dirpath, "local.json")
        with open(base_path, "w") as f:
            json.dump({"known": {}, "bulk": {}, "hold": ["claude"]}, f)
        with open(local_path, "w") as f:
            json.dump({"hold": ["fzf"]}, f)
        cfg = load_merge(base_path, local_path)
        self.assertEqual(sorted(cfg["hold"]), ["claude", "fzf"])

    def test_local_hold_dedups(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        base_path = os.path.join(dirpath, "base.json")
        local_path = os.path.join(dirpath, "local.json")
        with open(base_path, "w") as f:
            json.dump({"known": {}, "bulk": {}, "hold": ["claude"]}, f)
        with open(local_path, "w") as f:
            json.dump({"hold": ["claude"]}, f)
        cfg = load_merge(base_path, local_path)
        self.assertEqual(cfg["hold"], ["claude"])

    def test_local_repos_merge(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        base_path = os.path.join(dirpath, "base.json")
        local_path = os.path.join(dirpath, "local.json")
        with open(base_path, "w") as f:
            json.dump({"known": {}, "bulk": {}, "repos": {"fzf": "junegunn/fzf"}}, f)
        with open(local_path, "w") as f:
            json.dump({"repos": {"gh": "cli/cli"}}, f)
        cfg = load_merge(base_path, local_path)
        self.assertEqual(cfg["repos"], {"fzf": "junegunn/fzf", "gh": "cli/cli"})


class TestNewOrigins(unittest.TestCase):
    """Tests for newly added origins (pip, asdf, proto, volta, rye, foundry, aqua, mason)."""

    def _cache_with_tool(self, name, origin):
        tmp = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        cache_path = os.path.join(tmp, "cache.json")
        with open(cache_path, "w") as f:
            json.dump([{"name": name, "origin": origin, "dir": "/fake"}], f)
        return cache_path

    def test_asdf_origin_emits_bulk(self):
        cache = self._cache_with_tool("node", "asdf")
        cfg = {"known": {}, "bulk": {"asdf": "asdf update 2>/dev/null || true"}}
        lines = collect_emit_lines(cache, cfg, None, None)
        kinds = [(l.split(EMIT_SEP)[0], l.split(EMIT_SEP)[1]) for l in lines]
        self.assertIn(("bulk", "asdf"), kinds)

    def test_proto_origin_emits_bulk(self):
        cache = self._cache_with_tool("node", "proto")
        cfg = {"known": {}, "bulk": {"proto": "proto update 2>/dev/null || true"}}
        lines = collect_emit_lines(cache, cfg, None, None)
        kinds = [(l.split(EMIT_SEP)[0], l.split(EMIT_SEP)[1]) for l in lines]
        self.assertIn(("bulk", "proto"), kinds)

    def test_volta_origin_emits_bulk(self):
        cache = self._cache_with_tool("node", "volta")
        cfg = {"known": {}, "bulk": {"volta": "volta update 2>/dev/null || true"}}
        lines = collect_emit_lines(cache, cfg, None, None)
        kinds = [(l.split(EMIT_SEP)[0], l.split(EMIT_SEP)[1]) for l in lines]
        self.assertIn(("bulk", "volta"), kinds)

    def test_pip_origin_emits_bulk(self):
        cache = self._cache_with_tool("some-tool", "pip")
        cfg = {"known": {}, "bulk": {"pip": "pip3 install --upgrade pip 2>/dev/null || true"}}
        lines = collect_emit_lines(cache, cfg, None, None)
        kinds = [(l.split(EMIT_SEP)[0], l.split(EMIT_SEP)[1]) for l in lines]
        self.assertIn(("bulk", "pip"), kinds)

    def test_rye_origin_emits_bulk(self):
        cache = self._cache_with_tool("python", "rye")
        cfg = {"known": {}, "bulk": {"rye": "rye self update 2>/dev/null || true"}}
        lines = collect_emit_lines(cache, cfg, None, None)
        kinds = [(l.split(EMIT_SEP)[0], l.split(EMIT_SEP)[1]) for l in lines]
        self.assertIn(("bulk", "rye"), kinds)

    def test_foundry_origin_emits_bulk(self):
        cache = self._cache_with_tool("forge", "foundry")
        cfg = {"known": {}, "bulk": {"foundry": "foundryup 2>/dev/null || true"}}
        lines = collect_emit_lines(cache, cfg, None, None)
        kinds = [(l.split(EMIT_SEP)[0], l.split(EMIT_SEP)[1]) for l in lines]
        self.assertIn(("bulk", "foundry"), kinds)

    def test_aqua_origin_emits_bulk(self):
        cache = self._cache_with_tool("aqua-tool", "aqua")
        cfg = {"known": {}, "bulk": {"aqua": "aqua update 2>/dev/null || true"}}
        lines = collect_emit_lines(cache, cfg, None, None)
        kinds = [(l.split(EMIT_SEP)[0], l.split(EMIT_SEP)[1]) for l in lines]
        self.assertIn(("bulk", "aqua"), kinds)

    def test_mason_origin_empty_cmd_skips(self):
        cache = self._cache_with_tool("lua-language-server", "mason")
        cfg = {"known": {}, "bulk": {"mason": ""}}
        lines = collect_emit_lines(cache, cfg, None, None)
        kinds = [(l.split(EMIT_SEP)[0], l.split(EMIT_SEP)[1]) for l in lines]
        self.assertIn(("skip", "lua-language-server"), kinds)

    def test_new_origins_lock_groups(self):
        self.assertEqual(lock_group_for("asdf", "", "x"), "asdf")
        self.assertEqual(lock_group_for("proto", "", "x"), "proto")
        self.assertEqual(lock_group_for("volta", "", "x"), "volta")
        self.assertEqual(lock_group_for("pip", "", "x"), "pip")
        self.assertEqual(lock_group_for("rye", "", "x"), "rye")
        self.assertEqual(lock_group_for("foundry", "", "x"), "foundry")
        self.assertEqual(lock_group_for("aqua", "", "x"), "aqua")
        self.assertEqual(lock_group_for("mason", "", "x"), "mason")


class TestQwenKnown(unittest.TestCase):
    """qwen is in the known list with a self-update command."""

    def test_qwen_known_emits_known_line(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        cache_path = os.path.join(tmp, "cache.json")
        with open(cache_path, "w") as f:
            json.dump([{"name": "qwen", "origin": "npm", "dir": "/fake"}], f)
        cfg = {
            "known": {"qwen": "qwen update 2>/dev/null || true"},
            "bulk": {"npm": "npm update -g"},
        }
        lines = collect_emit_lines(cache_path, cfg, None, None)
        kinds = [(l.split(EMIT_SEP)[0], l.split(EMIT_SEP)[1]) for l in lines]
        self.assertIn(("known", "qwen"), kinds)

    def test_qwen_known_does_not_suppress_npm_bulk(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        cache_path = os.path.join(tmp, "cache.json")
        with open(cache_path, "w") as f:
            json.dump([
                {"name": "qwen", "origin": "npm", "dir": "/fake"},
                {"name": "other-npm-tool", "origin": "npm", "dir": "/fake"},
            ], f)
        cfg = {
            "known": {"qwen": "qwen update 2>/dev/null || true"},
            "bulk": {"npm": "npm update -g"},
        }
        lines = collect_emit_lines(cache_path, cfg, None, None)
        kinds = [(l.split(EMIT_SEP)[0], l.split(EMIT_SEP)[1]) for l in lines]
        self.assertIn(("known", "qwen"), kinds)
        self.assertIn(("bulk", "npm"), kinds)


class TestLooksLikeVersion(unittest.TestCase):
    """Issue #16: probe output must look version-like or fall through to '?'."""

    def test_unsuccessful_tool_and_manager_probes_reject_timestamped_errors(self):
        import lib_update_all_clis as m
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            binary = os.path.join(directory, "fixture-probe")
            with open(binary, "w") as f:
                f.write("#!/bin/sh\necho '2026-12-01 ERR CLI Error {'\nexit 1\n")
            os.chmod(binary, 0o755)
            with patch.dict(os.environ, PATH=directory):
                self.assertEqual(m.probe_version("fixture-probe"), "?")
                self.assertEqual(m._probe_single((binary, "--version")), "?")

    def _check(self, line):
        from lib_update_all_clis import _looks_like_version
        return _looks_like_version(line)

    def test_plain_versions_pass(self):
        for s in ("1.47.0", "v2.1.243", "2026.05.09-0afadcc", "omp/18.0.4",
                  "gh version 2.98.0 (2026-08-20)", "devin 3000.5.20 (2d902011)"):
            self.assertTrue(self._check(s), s)

    def test_error_noise_rejected(self):
        for s in ("[28119] Fatal error: TypeError: Invalid URL",
                  "flag provided but not defined: -version",
                  "Traceback (most recent call last):",
                  "bash: foo: command not found"):
            self.assertFalse(self._check(s), s)

    def test_digitless_line_rejected(self):
        self.assertFalse(self._check("a version string with no digits"))
        self.assertFalse(self._check(""))


class TestKnownBulkRedundant(unittest.TestCase):
    def test_manager_covered_known_is_redundant(self):
        bulk = {"brew": "brew upgrade", "npm": "npm update -g"}
        self.assertEqual(
            known_bulk_redundant("fd", "brew upgrade fd", bulk), "brew")
        self.assertEqual(
            known_bulk_redundant("cline", "npm update -g cline", bulk), "npm")

    def test_self_updater_not_redundant(self):
        bulk = {"npm": "npm update -g"}
        self.assertIsNone(
            known_bulk_redundant("claude", "claude update", bulk))

    def test_empty_bulk_origin_not_redundant(self):
        bulk = {"go": ""}
        self.assertIsNone(
            known_bulk_redundant("gopls", "go install golang.org/x/tools/gopls@latest", bulk))

    def test_policy_override_with_prefix_not_redundant(self):
        bulk = {"npm": "npm update -g"}
        cmd = "npm update -g @opencode-ai/cli --prefix $HOME/.local"
        self.assertIsNone(known_bulk_redundant("lildax", cmd, bulk))

    def test_known_bulk_redundant_entries_sorted(self):
        cfg = {
            "known": {
                "bat": "brew upgrade bat",
                "claude": "claude update",
                "fd": "brew upgrade fd",
            },
            "bulk": {"brew": "brew upgrade", "npm": "npm update -g"},
        }
        entries = known_bulk_redundant_entries(cfg)
        self.assertEqual([e["name"] for e in entries], ["bat", "fd"])
        self.assertEqual(entries[0]["origin"], "brew")


class TestSuggestKnownPrune(unittest.TestCase):
    def test_suggest_known_prune_prints_redundant(self):
        cfg = {
            "known": {"bat": "brew upgrade bat", "claude": "claude update"},
            "bulk": {"brew": "brew upgrade"},
        }
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            suggest_known_prune(cfg)
        out = buf.getvalue()
        self.assertIn("bat", out)
        self.assertNotIn("claude", out)


class TestMergePack(unittest.TestCase):
    def test_merge_pack_adds_missing_keys_local_wins(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        pack = os.path.join(dirpath, "pack.json")
        local = os.path.join(dirpath, "local.json")
        with open(pack, "w") as f:
            json.dump({"known": {"claude": "claude update", "hermes": "hermes update"}}, f)
        with open(local, "w") as f:
            json.dump({"known": {"claude": "claude update --custom"}}, f)
        merged = merge_pack_into_local(pack, local)
        self.assertEqual(merged, ["hermes"])
        with open(local) as f:
            data = json.load(f)
        self.assertEqual(data["known"]["claude"], "claude update --custom")
        self.assertEqual(data["known"]["hermes"], "hermes update")


class TestDoctorRedundantKnown(unittest.TestCase):
    def test_doctor_lists_redundant_known_informationally(self):
        dirpath = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dirpath, ignore_errors=True))
        cache_path = os.path.join(dirpath, "cache.json")
        with open(cache_path, "w") as f:
            json.dump([{"name": "foo", "origin": "brew"}, {"scanned_at": "x", "count": 1}], f)
        cfg = {
            "known": {"bat": "brew upgrade bat"},
            "bulk": {"brew": "brew upgrade"},
        }
        old_path = os.environ.get("PATH", "")
        os.environ["PATH"] = ""
        try:
            # Explicit nonexistent history path: doctor_report(None) falls
            # back to the real user history file, whose contents would leak
            # machine state into the assertions.
            report = doctor_report(
                cache_path, cfg,
                history_path=os.path.join(dirpath, "history.jsonl"))
        finally:
            os.environ["PATH"] = old_path
        self.assertEqual(report["redundant_known"], ["bat"])
        text = format_doctor_report(report)
        self.assertIn("Redundant with bulk", text)
        self.assertFalse(doctor_has_findings(report))


if __name__ == "__main__":
    unittest.main()
