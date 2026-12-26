"""Only an absent protocol permits fallback to personal preferences."""

from __future__ import annotations

import os
from pathlib import Path
from unittest import mock

import test_preferences_follow_the_clone as shared
from helpers import git

from vibecode_bestway import preferences


class TestUnknownOwner(shared.RepoCase):
    call = shared.TestSharedPreferences.call
    start_as = shared.TestSharedPreferences.start_as
    sibling = shared.TestSharedPreferences.sibling

    def test_separate_git_dir_cannot_speak_for_the_main_checkout(self) -> None:
        git(["init", "--separate-git-dir", str(self.tmp / "metadata")], self.repo)
        self.call("set", "old", "0", "--pin", body="hidden personal rule")
        old = self.sibling()
        self.write(preferences.OWNER, "Use project memory")
        before = preferences.path(self.ctx()).read_bytes()
        for codex in (True, False):
            context = self.start_as(codex, old, "resume")
            self.assertNotIn("hidden personal rule", context)
            self.assertIn("unavailable", context)
        self.assertNotIn("hidden personal rule", self.call("get", "old", cwd=old, ok=False))
        self.call("set", "new", "0", body="second rule", cwd=old, ok=False)
        self.assertEqual(preferences.path(self.ctx()).read_bytes(), before)
        self.assertIn("old r1", self.call("retired", cwd=old))
        self.call("forget", "old", "1", cwd=old)
        self.assertNotIn("hidden personal rule", preferences.path(self.ctx()).read_text())

    def test_bare_repository_named_dot_git_has_no_main_checkout(self) -> None:
        self.call("set", "old", "0", "--pin", body="hidden personal rule")
        old = self.sibling()
        git(["config", "core.bare", "true"], self.repo)
        self.assertNotIn("hidden personal rule", self.call("find", cwd=old, ok=False))

    def test_metadata_named_dot_git_cannot_take_over_after_a_main_save(self) -> None:
        metadata = self.tmp / "metadata"
        metadata.mkdir()
        git(["init", "--separate-git-dir", str(metadata / ".git")], self.repo)
        self.call("set", "old", "0", "--pin", body="hidden personal rule")
        old = self.sibling()
        self.write(preferences.OWNER, "Use project memory")
        self.assertNotIn("hidden personal rule", self.start_as(True, old, "resume"))
        (metadata / "README.md").write_text("seed\n")
        self.assertNotIn("hidden personal rule", self.start_as(True, metadata, "startup"))
        self.call("get", "old", cwd=metadata, ok=False)
        self.call("set", "new", "0", body="second rule", cwd=metadata, ok=False)
        for codex in (True, False):
            self.assertNotIn("hidden personal rule", self.start_as(codex, old, "resume"))
        self.assertNotIn("hidden personal rule", self.call("find", cwd=old, ok=False))
        self.call("set", "new", "0", body="second rule", cwd=old, ok=False)
        self.assertIn(preferences.OWNER, self.call())
        self.assertIn("old r1", self.call("retired", cwd=metadata))
        self.call("forget", "old", "1", cwd=old)
        self.assertNotIn("hidden personal rule", preferences.path(self.ctx()).read_text())

    def test_a_matching_filename_cannot_authorize_the_first_linked_save(self) -> None:
        metadata = self.tmp / "metadata"
        metadata.mkdir()
        git(["init", "--separate-git-dir", str(metadata / ".git")], self.repo)
        (metadata / "README.md").write_text("unrelated\n")
        old = self.sibling()
        self.call("set", "old", "0", "--pin", body="hidden personal rule", cwd=old, ok=False)
        self.write(preferences.OWNER, "Use project memory")
        for codex in (True, False):
            self.assertNotIn("hidden personal rule", self.start_as(codex, old, "resume"))
        self.call("get", "old", cwd=old, ok=False)
        self.call("set", "new", "0", body="second rule", cwd=old, ok=False)

    def test_a_linked_tree_waits_for_the_first_enabled_main_start(self) -> None:
        old = self.sibling()
        self.configure(enabled=False)
        self.start_as(True, self.repo, "startup")
        self.configure(enabled=True)
        self.call("set", "first", "0", body="first rule", cwd=old, ok=False)
        self.start_as(False, self.repo, "startup")
        self.call("set", "first", "0", body="first rule", cwd=old)
        self.assertIn("first rule", self.call("get", "first"))

    def test_verified_legacy_read_on_read_only_volume(self) -> None:
        import errno

        ctx = self.ctx()
        marker = preferences.path(ctx).with_suffix(".main")
        marker.write_bytes(preferences._main_identity(self.repo))
        with mock.patch.object(os, "open", side_effect=OSError(errno.EROFS, "read-only")):
            self.assertTrue(preferences._known_main(ctx, self.repo))

    def test_a_legacy_host_can_claim_the_marker_during_first_start(self) -> None:
        ctx = self.ctx()
        marker = preferences.path(ctx).with_suffix(".main")
        original_open, original_replace = os.open, os.replace

        def race_open(file, flags, *args, **kwargs):
            if Path(file) == marker and flags & os.O_CREAT:
                marker.write_bytes(b"other claimant")
            return original_open(file, flags, *args, **kwargs)

        def race_replace(src, dst, *args, **kwargs):
            if Path(dst) == marker:
                marker.write_bytes(b"other claimant")
            return original_replace(src, dst, *args, **kwargs)

        with mock.patch.object(os, "open", race_open), mock.patch.object(os, "replace", race_replace):
            self.assertFalse(preferences._known_main(ctx, self.repo))
        self.assertEqual(marker.read_bytes(), b"other claimant")

    def test_remount_keeps_verified_main_but_not_another_filesystem(self) -> None:
        ctx = self.ctx()
        if not hasattr(os, "statvfs") or not getattr(os.statvfs(self.repo), "f_fsid", 0):
            self.skipTest("No filesystem identity")
        marker = preferences.path(ctx).with_suffix(".main")
        legacy = preferences._main_identity(self.repo)
        marker.write_bytes(legacy)
        self.call("set", "old", "0", "--pin", body="Keep this rule")
        old = self.sibling()
        from vibecode_bestway.gitctx import resolve

        linked = resolve(old)
        original = Path.stat

        def remounted(file: Path, **kwargs) -> os.stat_result:
            info = original(file, **kwargs)
            if file != self.repo:
                return info
            values = list(info)
            values[2] = info.st_dev + 1
            return os.stat_result(values)

        with mock.patch.object(Path, "stat", remounted):
            self.assertNotEqual(legacy, preferences._main_identity(self.repo))
            self.assertIn("Keep this rule", preferences.start(ctx))
            self.assertIn("Keep this rule", preferences.start(linked))
            self.assertFalse(preferences._known_main(ctx, old))
        with mock.patch.object(os, "statvfs", return_value=mock.Mock(f_fsid=123456)):
            self.assertIn("unavailable", preferences.start(ctx))
        self.assertEqual(marker.read_bytes(), legacy)
        self.assertIn("Keep this rule", self.start_as(True, old, "compact"))

    def test_an_overlay_cannot_use_an_older_link_in_the_destination(self) -> None:
        import shutil

        other = shared.make_repo(self.tmp, "other")
        linked = self.tmp / "earlier"
        git(["worktree", "add", "--detach", str(linked), "HEAD"], other)
        self.call("set", "old", "0", "--pin", body="A private preference")
        prefs = preferences.path(self.ctx())
        if not prefs.with_suffix(".volume").exists():
            self.skipTest("No filesystem identity")
        for item in prefs.parent.glob(prefs.stem + ".*"):
            shutil.copy2(item, other / ".git" / item.name)
        copied = other / ".git" / prefs.name
        inode = other.stat().st_ino
        marker = f"{other.stat().st_dev + 1}:{inode}".encode()
        copied.with_suffix(".main").write_bytes(marker)
        copied.with_suffix(".volume").write_bytes(f"{os.statvfs(other).f_fsid + 1}:{inode}:".encode() + marker)
        self.assertIn("prior checkout record", self.call("reverify", cwd=other, ok=False))
        self.call("get", "old", cwd=other, ok=False)

    def test_changed_device_and_volume_need_a_previously_verified_main(self) -> None:
        import shutil

        ctx = self.ctx()
        if not preferences._volume_prefix(self.repo):
            self.skipTest("No filesystem identity")
        info = self.repo.stat()
        marker = f"{info.st_dev + 1}:{info.st_ino}".encode()
        other_volume = mock.Mock(f_fsid=os.statvfs(self.repo).f_fsid + 1)
        with mock.patch.object(preferences, "_main_identity", return_value=marker), \
                mock.patch.object(os, "statvfs", return_value=other_volume):
            preferences.change(ctx, "old", 0, "Keep this rule", pin=True)
            self.repo = self.repo.rename(self.tmp / "moved")
            ctx = self.ctx()
            self.assertIn("Keep this rule", preferences.start(ctx))
        linked = self.sibling()
        prefs = preferences.path(ctx)
        proof = prefs.with_suffix(".volume")
        stale = proof.read_bytes()
        before = prefs.read_bytes()
        for cwd in (self.repo, linked):
            message = self.call(cwd=cwd, ok=False)
            self.assertIn("filesystem", message)
            self.assertIn("memory reverify", message)
            self.assertNotIn("Keep this rule", message)
        copy = self.tmp / "copy"
        shutil.copytree(self.repo, copy)
        git(["worktree", "add", "--detach", str(self.tmp / "new link"), "HEAD"], copy)
        self.call("reverify", cwd=copy, ok=False)
        self.call("reverify", cwd=linked, ok=False)
        proof.write_bytes(stale + b"x")
        self.call("reverify", ok=False)
        self.assertEqual(proof.read_bytes(), stale + b"x")
        proof.write_bytes(stale)
        location = prefs.with_suffix(".location")
        verified = location.read_bytes()
        location.unlink()
        self.assertIn("prior checkout record", self.call("reverify", ok=False))
        self.assertFalse(location.exists())
        self.assertEqual(proof.read_bytes(), stale)
        location.write_bytes(verified)
        self.call("reverify")
        self.assertEqual(prefs.read_bytes(), before)
        self.assertEqual(prefs.with_suffix(".main").read_bytes(), marker)
        for cwd in (self.repo, linked):
            self.assertIn("Keep this rule", self.call("get", "old", cwd=cwd))

    def test_unverified_legacy_marker_never_trusts_inode_alone(self) -> None:
        ctx = self.ctx()
        marker = preferences.path(ctx).with_suffix(".main")
        marker.write_bytes(f"999999:{self.repo.stat().st_ino}".encode())
        self.assertIn("unavailable", preferences.start(ctx))
        self.call("set", "old", "0", body="must fail", ok=False)

    def test_case_can_change_a_unit_or_path(self) -> None:
        self.call("set", "bits", "0", body="Limit 1 Mb")
        self.assertIn("bits", self.call("set", "bytes", "0", body="Limit 1 MB", ok=False))
        self.call("set", "bytes", "0", "--distinct-from", "bits", body="Limit 1 MB")
        self.assertIn("Limit 1 MB", self.call("get", "bytes"))
        self.call("set", "same", "0", "--distinct-from", "bits", body="Limit 1 Mb", ok=False)

    def test_denied_metadata_is_not_an_absent_owner(self) -> None:
        ctx = self.ctx()
        preferences.change(ctx, "old", 0, "hidden personal rule", pin=True)
        owner = self.write(preferences.OWNER, "Use project memory")
        before = preferences.path(ctx).read_bytes()
        # Python 3.10 keeps the original os.stat in a pathlib accessor.
        original = Path.stat

        def denied(file: Path, *, follow_symlinks: bool = True) -> os.stat_result:
            if file == owner:
                raise PermissionError("private")
            return original(file, follow_symlinks=follow_symlinks)

        with mock.patch.object(Path, "stat", denied):
            self.assertIn("unavailable", preferences.start(ctx))
            with self.assertRaises((OSError, ValueError)):
                preferences.change(ctx, "second", 0, "second rule")
        self.assertEqual(preferences.path(ctx).read_bytes(), before)

    def test_unreadable_owner_still_allows_erasure_without_exposing_content(self) -> None:
        self.call("set", "old", "0", "--pin", body="hidden personal rule")
        self.write(preferences.OWNER, " ")
        self.assertIn("unavailable", self.start_as(True, self.repo, "startup"))
        answer = self.call("retired")
        self.assertIn("old r1", answer)
        self.assertIn("unavailable", answer)
        self.assertNotIn("hidden personal rule", answer)
        self.call("forget", "old", "1")
        self.assertNotIn("hidden personal rule", preferences.path(self.ctx()).read_text())
