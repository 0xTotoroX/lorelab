"""发行选择、哈希与归档边界，构建步骤使用小型本地 payload。"""

import fcntl
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from lorelab import __version__
from test_install import PACKAGING, common, fixture_source, installer, put

spec = importlib.util.spec_from_file_location("lorelab_builder", PACKAGING / "build_release.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="lorelab bundle ")
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name).resolve()
        self.root = self.base / "source"
        fixture_source(self.root)

    def test_archive_keeps_component_sources_excludes_private_and_is_stable(self):
        for name in [".private/secrets.json", "dist/old.tar.gz", "cache/session.json",
                     "modules/mubu-cli/.local/token", "modules/soota/docs/private/plan.md",
                     "src/lorehub/cli.py", "skills/lorehub/SKILL.md"]:
            put(self.root, name, "MUST NOT SHIP")
        subprocess.run(["git", "init", "-q", self.root], check=True)
        subprocess.run(["git", "-C", self.root, "add", "."], check=True)
        put(self.root, "modules/mubu-cli/untracked-secret.json", "MUST NOT SHIP")

        def payload(root, scratch, uv):
            put(root, "packaging/prebuilt/cubox-cli", "#!/bin/sh\nexit 0\n", True)
            put(root, "packaging/wheels/example.whl", "fixed wheel bytes")

        with patch.object(builder, "build_payload", side_effect=payload), \
             patch.object(builder, "get_uv", return_value=Path("/unused/uv")):
            first = builder.build(self.root, self.base / "first")
            second = builder.build(self.root, self.base / "second")
        self.assertEqual(first.read_bytes(), second.read_bytes())
        self.assertTrue(first.name.startswith("lorelab-0.1.0-"))
        checksum = first.with_name(first.name + ".sha256").read_text().split()[0]
        self.assertEqual(common.sha256(first), checksum)
        extracted = self.base / "extracted"
        with tarfile.open(first) as archive:
            for entry in archive.getmembers():
                self.assertFalse(entry.issym() or entry.islnk())
                self.assertEqual((entry.uid, entry.gid, entry.mtime), (0, 0, 0))
                self.assertNotIn(".git/", entry.name)
                self.assertNotIn("untracked-secret", entry.name)
                self.assertNotIn("MUST NOT SHIP", archive.extractfile(entry).read().decode(errors="replace"))
            archive.extractall(extracted, filter="data")
        unpacked = next(extracted.iterdir())
        common.verify_bundle(unpacked)
        common.verify_components(unpacked)
        for path in ("modules/cubox-cli/main.go", "modules/mubu-cli/scripts/mubu_api.py",
                     "modules/mubu-cli/docs/guide.md", "skills/lorelab/SKILL.md",
                     "src/lorelab/cli.py", "NOTICE.md", "uv.lock"):
            self.assertTrue((unpacked / path).is_file(), path)
        self.assertFalse((unpacked / "src/lorehub").exists())
        self.assertFalse((unpacked / "skills/lorehub").exists())

    def test_missing_bundle_manifest_never_falls_back_to_source_build(self):
        (self.root / common.BUNDLE).unlink()
        with (
            patch.object(installer, "build_payload", side_effect=AssertionError("must not build")),
            self.assertRaisesRegex(common.PackagingError, "no bundle manifest"),
        ):
            installer.install(self.root, self.base / "prefix")

    def test_product_wheel_has_lorelab_entry_local_soota_and_markdown_parser(self):
        metadata = tomllib.loads((PACKAGING.parent / "pyproject.toml").read_text())
        self.assertEqual(metadata["project"]["name"], "lorelab")
        self.assertEqual(metadata["project"]["version"], __version__)
        self.assertEqual(metadata["project"]["dependencies"],
                         ["soota>=0.1.0", "markdown-it-py>=3,<5", "tomlkit>=0.13,<1", "pyyaml>=6,<7",
                          "opencc==1.4.2"])
        scripts = metadata["project"]["scripts"]
        self.assertEqual(scripts, {"lorelab": "lorelab.cli:main"})
        self.assertEqual(metadata["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"],
                         ["src/lorelab"])
        self.assertEqual(metadata["tool"]["uv"]["sources"]["soota"], {"path": "modules/soota"})
        locked = tomllib.loads((PACKAGING.parent / "uv.lock").read_text())
        soota = next(package for package in locked["package"] if package["name"] == "soota")
        self.assertEqual(soota["source"], {"directory": "modules/soota"})

    def test_runtime_lock_covers_product_and_component_direct_dependencies(self):
        from packaging.requirements import Requirement

        locks = dict(re.findall(r"^([A-Za-z0-9_-]+)==([^\s;]+)",
                                (PACKAGING / "requirements.lock").read_text(), re.MULTILINE))
        for path in (PACKAGING.parent / "pyproject.toml", PACKAGING.parent / "modules/soota/pyproject.toml"):
            metadata = tomllib.loads(path.read_text())
            for declared in metadata["project"]["dependencies"]:
                dependency = Requirement(declared)
                if dependency.name == "soota":
                    continue  # 从本地组件源码构建，不从索引下载。
                self.assertIn(dependency.name, locks, f"安装锁缺少 {declared}")
                self.assertIn(locks[dependency.name], dependency.specifier)

    def test_old_product_bundle_is_rejected_before_touching_existing_prefix(self):
        lock = json.loads((self.root / "components.lock.json").read_text())
        lock["product"]["name"] = "lorehub"
        common.write_json(self.root / "components.lock.json", lock)
        common.seal_bundle(self.root)
        prefix = self.base / "existing prefix"
        sentinel = put(prefix, "keep.txt", "existing installation")
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        with self.assertRaisesRegex(common.PackagingError, "original installer"):
            installer.install(self.root, prefix)
        self.assertEqual(list(prefix.iterdir()), [sentinel])
        self.assertEqual({p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()},
                         before)

    def test_new_bundle_rejects_retired_source_skill_and_wheel(self):
        for name in ("src/lorehub/cli.py", "skills/lorehub/SKILL.md",
                     "packaging/wheels/lorehub-0.1.0-py3-none-any.whl"):
            with self.subTest(name=name):
                path = put(self.root, name, "retired content")
                with self.assertRaisesRegex(common.PackagingError, "forbidden bundle file"):
                    common.seal_bundle(self.root)
                path.unlink()

    def test_payload_builds_product_and_soota_only_from_local_source(self):
        put(self.root, "modules/cubox-cli/go.mod", "module example.com/synthetic/cubox\n")
        lock = json.loads((self.root / "components.lock.json").read_text())
        lock["components"] = {"cubox": {"version": "1.0.0+synthetic"}}
        common.write_json(self.root / "components.lock.json", lock)
        shutil.rmtree(self.root / "packaging/prebuilt")
        shutil.rmtree(self.root / "packaging/wheels")
        with patch.object(common, "platform_tag", return_value="darwin-arm64"), \
             patch("go_toolchain.get_go", return_value=Path("/unused/go")), \
             patch.object(common, "create_venv", return_value=self.base / "python"), \
             patch.object(common, "run") as run:
            common.build_payload(self.root, self.base / "scratch", Path("/unused/uv"))
        command = run.call_args_list[-1].args[0]
        self.assertEqual(command[-2:], [self.root, self.root / "modules/soota"])
        for call in run.call_args_list[-2:]:
            self.assertEqual(call.args[0][1:4], ["-I", "-X", "utf8"])
        for flag in ("--no-index", "--no-deps", "--no-build-isolation"):
            self.assertIn(flag, command)

    def test_installer_uv_override_supports_both_names_and_rejects_conflict(self):
        executable = put(self.base, "uv with spaces", "synthetic", executable=True)
        for prefix in ("LORELAB", "LOREHUB"):
            with patch.dict(os.environ, {f"{prefix}_INSTALL_UV": str(executable)}, clear=True), \
                 patch.object(common, "run", side_effect=AssertionError("must not bootstrap")):
                self.assertEqual(common.get_uv(self.root, self.base / "scratch"), executable)
        with patch.dict(os.environ, {"LORELAB_INSTALL_UV": str(executable),
                                     "LOREHUB_INSTALL_UV": str(self.base / "other-uv")}, clear=True), \
             self.assertRaisesRegex(common.PackagingError, "conflicting"):
            common.get_uv(self.root, self.base / "scratch")

    def test_tracked_worktree_changes_are_copied_but_untracked_files_are_not(self):
        subprocess.run(["git", "init", "-q", self.root], check=True)
        subprocess.run(["git", "-C", self.root, "add", "."], check=True)
        lock = self.root / "components.lock.json"
        lock.write_text('{"refreshed_but_not_committed": true}\n')
        put(self.root, "modules/mubu-cli/untracked-secret.json", "private")
        files = common.source_files(self.root)
        destination = self.base / "snapshot"
        common.copy_source(self.root, destination, files)
        self.assertEqual((destination / "components.lock.json").read_bytes(), lock.read_bytes())
        self.assertFalse((destination / "modules/mubu-cli/untracked-secret.json").exists())

    def test_bundle_rejects_external_symlink_even_with_same_bytes(self):
        path = self.root / "packaging/requirements.lock"
        path.unlink()
        outside = put(self.base, "outside-lock", "")
        path.symlink_to(outside)
        with self.assertRaisesRegex(common.PackagingError, "symlink"):
            common.verify_bundle(self.root)

    def test_release_id_and_lock_hash_are_validated(self):
        path = self.root / common.BUNDLE
        original = json.loads(path.read_text())
        for field in ("release_id", "components_lock_sha256"):
            with self.subTest(field=field):
                common.write_json(path, {**original, field: "wrong"})
                with self.assertRaises(common.PackagingError):
                    common.verify_bundle(self.root)

    def test_overlapping_skill_and_command_directory_is_rejected(self):
        prefix = self.base / "prefix"
        with self.assertRaisesRegex(common.PackagingError, "overlap"):
            installer.install(self.root, prefix, prefix / "bin")

    def test_foreign_current_and_release_symlinks_are_not_modified(self):
        prefix = self.base / "prefix"
        prefix.mkdir()
        foreign = self.base / "foreign"
        foreign.mkdir()
        for name in ("current", "releases", "bin"):
            with self.subTest(name=name):
                link = prefix / name
                link.symlink_to(foreign)
                with self.assertRaises(common.PackagingError):
                    installer.install(self.root, prefix)
                self.assertEqual(os.readlink(link), str(foreign))
                link.unlink()

    def test_concurrent_install_fails_before_creating_a_release(self):
        prefix = self.base / "prefix"
        prefix.mkdir()
        with (prefix / ".install.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(common.PackagingError, "another installation"):
                installer.install(self.root, prefix)
        self.assertFalse((prefix / "releases").exists())


if __name__ == "__main__":
    unittest.main()
