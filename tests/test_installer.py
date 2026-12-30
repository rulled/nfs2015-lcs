"""Installer and deterministic package contracts. Writes stay in pytest temp."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "install"))
import lcs_installer as inst  # noqa: E402


def write(path: Path, body: bytes | str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body.encode("utf-8") if isinstance(body, str) else body)


def snapshot(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def fixture(tmp_path: Path, *, with_payload: bool = True) -> dict[str, Path]:
    source, ac = tmp_path / "repo" / "src", tmp_path / "ac"
    write(source / f"{inst.PRODUCT}/NFS 2015 LCS Edition.ini", "[NFS_2015_LCS]\nversion=0.1.0\n")
    write(source / "NFS 2015 LCS Edition/purelcs_scripts/NFS 2015 LCS Edition.lua", "-- fixture, stage OFF\n")
    write(source / "NFS 2015 LCS Edition/purelcs_scripts/NFS 2015 LCS Edition/nfs_policy.lua", "-- policy\n")
    write(source / "NFS 2015 LCS Edition/purelcs_scripts/NFS 2015 LCS Edition/big_module.lua", "x" * 100000)
    write(source / "extension/lua/pp-filters/nfs2015-lcs/filter.lua", "-- shader\n")
    write(source / "extension/lua/pp-filters/nfs2015-lcs/filter.fx", b"\x80\x00\xff\r\n")
    write(ac / "system/cfg/ppfilters/NFS 2015.ini", b"; old Gamma by Vatsky\r\n[SAMPLES]\nVALUE=1\r\n")
    write(ac / "extension/textures/color_grading/NFS2015W.png", b"\x89PNG\r\n\x1a\nold-lut")
    write(ac / "cfg/video.ini", "[VIDEO]\nPP_FILTER=NFS 2015\n")
    write(ac / "apps/lua/PurePP/PurePP.lua", "-- PurePP untouched\n")
    write(ac / "system/cfg/ppfilters/pure/other.lua", "-- unrelated\n")
    if not with_payload:
        shutil.rmtree(source)
    return {"src": source, "ac": ac, "repo": tmp_path / "repo"}


def test_empty_source_is_clear_error_and_no_writes(tmp_path: Path) -> None:
    paths = fixture(tmp_path, with_payload=False)
    paths["src"].mkdir()
    before = snapshot(paths["ac"])
    with pytest.raises(inst.InstallError, match="(?s)empty source folder.*NFS 2015 LCS"):
        inst.install(paths["src"], paths["ac"])
    assert snapshot(paths["ac"]) == before


def test_source_mapping_dry_run_apply_preserves_legacy_and_rollback(tmp_path: Path) -> None:
    paths = fixture(tmp_path)
    src, ac = paths["src"], paths["ac"]
    before = snapshot(ac)
    source_before = snapshot(src)
    plan = inst.install(src, ac, dry_run=True)
    assert plan["would_install"] == 6 and snapshot(ac) == before
    result = inst.install(src, ac)
    assert result["installed_count"] == 6
    assert (ac / inst.FILTER).read_bytes() == source_before[f"{inst.PRODUCT}/NFS 2015 LCS Edition.ini"]
    assert (ac / inst.SCRIPT).read_bytes() == source_before[f"{inst.PRODUCT}/purelcs_scripts/NFS 2015 LCS Edition.lua"]
    assert (ac / "extension/lua/pp-filters/nfs2015-lcs/filter.fx").read_bytes() == b"\x80\x00\xff\r\n"
    assert not (ac / "cfg/ppfilters").exists()
    assert snapshot(ac)[inst.LEGACY + ".ini"] == before[inst.LEGACY + ".ini"]
    assert snapshot(ac)[inst.OLD_LUT] == before[inst.OLD_LUT]
    assert snapshot(ac)["cfg/video.ini"] == before["cfg/video.ini"]
    assert snapshot(ac)["apps/lua/PurePP/PurePP.lua"] == before["apps/lua/PurePP/PurePP.lua"]
    assert snapshot(ac)["system/cfg/ppfilters/pure/other.lua"] == before["system/cfg/ppfilters/pure/other.lua"]
    assert snapshot(src) == source_before
    with pytest.raises(inst.InstallError, match="already installed"):
        inst.install(src, ac)
    inst.uninstall(ac)
    assert snapshot(ac) == before


def test_zip_is_reproducible_path_independent_and_roundtrips(tmp_path: Path) -> None:
    paths = fixture(tmp_path)
    src, ac = paths["src"], paths["ac"]
    first, second = tmp_path / "first.zip", tmp_path / "second.zip"
    assert inst.main(["build", "--source", str(src), "--output", str(first)]) == 0
    copy = tmp_path / "another" / "src"
    shutil.copytree(src, copy)
    assert inst.main(["build", "--source", str(copy), "--output", str(second)]) == 0
    assert first.read_bytes() == second.read_bytes()
    with zipfile.ZipFile(first) as zf:
        names = zf.namelist()
        assert names[0] == inst.MANIFEST_FILE and "payload/" + inst.FILTER in names
        assert names[1:] == sorted(names[1:])
        assert all(i.date_time == inst.ZIP_TIME and not i.extra and i.create_system == 3 for i in zf.infolist())
        manifest = json.loads(zf.read(inst.MANIFEST_FILE))
        assert manifest["version"] == "0.1.0" and manifest["release"] == "0.1.0-dev"
        assert manifest["source_map"].startswith("src root -> AC root")
        assert len(names) == 7
    source_before = snapshot(src)
    head = snapshot(ac)
    assert inst.install(first, ac, dry_run=True)["would_install"] == 6
    assert snapshot(ac) == head
    assert inst.install(first, ac)["installed_count"] == 6
    assert (ac / inst.FILTER).read_bytes() == source_before[f"{inst.PRODUCT}/NFS 2015 LCS Edition.ini"]
    assert snapshot(src) == source_before
    inst.uninstall(ac)
    assert snapshot(ac) == head
    with pytest.raises(inst.InstallError, match="replace existing output"):
        inst.build_zip(src, first)


@pytest.mark.parametrize("change", ["member", "manifest", "traversal", "extra"])
def test_corrupt_or_unlisted_zip_refuses_before_ac_write(tmp_path: Path, change: str) -> None:
    paths = fixture(tmp_path)
    archive = tmp_path / "r.zip"
    inst.build_zip(paths["src"], archive)
    with zipfile.ZipFile(archive) as zf:
        members = [(info, zf.read(info)) for info in zf.infolist()]
    target = "payload/" + inst.FILTER
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as zf:
        for info, body in members:
            if info.filename == target and change == "member":
                body = body.replace(b"0.1.0", b"9.9.9")
            elif info.filename == inst.MANIFEST_FILE and change == "manifest":
                body = body.replace(b"0.1.0", b"9.9.9", 1)
            elif info.filename == target and change == "traversal":
                info = zipfile.ZipInfo("../escape.ini")
            zf.writestr(info, body)
        if change == "extra":
            zf.writestr("payload/system/cfg/ppfilters/extra.ini", b"extra")
    before = snapshot(paths["ac"])
    with pytest.raises(inst.InstallError):
        inst.install(bad, paths["ac"])
    assert snapshot(paths["ac"]) == before


def test_existing_conflicting_file_refuses_without_overwriting_anything(tmp_path: Path) -> None:
    paths = fixture(tmp_path)
    ac, src = paths["ac"], paths["src"]
    write(ac / "extension/lua/pp-filters/nfs2015-lcs/filter.fx", b"prior local implementation")
    before = snapshot(ac)
    with pytest.raises(inst.InstallError, match="differs"):
        inst.install(src, ac)
    assert snapshot(ac) == before
    assert snapshot(ac)["extension/lua/pp-filters/nfs2015-lcs/filter.fx"] == b"prior local implementation"
    write(ac / "extension/lua/pp-filters/nfs2015-lcs/filter.fx", b"\x80\x00\xff\r\n")
    # Identical bytes are preserved; this source install is allowed to skip
    # only the matching file. Install is still additive and tracks only new files.
    new = ac / "extension/lua/pp-filters/nfs2015-lcs/filter.fx"
    stamp = new.stat().st_mtime_ns
    source_before = snapshot(src)
    before = snapshot(ac)
    result = inst.install(src, ac)
    assert new.stat().st_mtime_ns == stamp and new.read_bytes() == b"\x80\x00\xff\r\n"
    assert snapshot(src) == source_before
    commit = json.loads((ac / inst.RECEIPT_DIR / "commit.json").read_text())
    assert result["installed_count"] == 6 and len(commit["created"]) == 5
    assert "extension/lua/pp-filters/nfs2015-lcs/filter.fx" in commit["preexisting"]
    report = inst.uninstall(ac)
    assert snapshot(ac) == before
    assert snapshot(src) == source_before
    assert report["kept_preexisting"] == ["extension/lua/pp-filters/nfs2015-lcs/filter.fx"]
    assert not (ac / inst.RECEIPT_DIR).exists()


def test_old_id_attempt_is_rejected_and_legacy_survives_rollback(tmp_path: Path) -> None:
    paths = fixture(tmp_path)
    src, ac = paths["src"], paths["ac"]
    write(src / "NFS 2015 LCS Edition/NFS 2015.ini", b"replacement old ID")
    before = snapshot(ac)
    with pytest.raises(inst.InstallError, match="outside owned product trees|unmapped"):
        inst.install(src, ac)
    assert snapshot(ac) == before
    (src / "NFS 2015 LCS Edition/NFS 2015.ini").unlink()
    write(src / "NFS 2015 LCS Edition/purelcs_scripts/NFS 2015.ini", b"replacement old script")
    with pytest.raises(inst.InstallError, match="outside owned product trees"):
        inst.install(src, ac)
    assert snapshot(ac)[inst.LEGACY + ".ini"] == before[inst.LEGACY + ".ini"]
    assert snapshot(ac) == before


def test_modified_owned_file_refuses_all_deletion(tmp_path: Path) -> None:
    paths = fixture(tmp_path)
    ac = paths["ac"]
    inst.install(paths["src"], ac)
    write(ac / inst.SCRIPT, "-- edited after install\n")
    before = snapshot(ac)
    with pytest.raises(inst.TransactionError, match="changed"):
        inst.uninstall(ac)
    assert snapshot(ac) == before and (ac / inst.FILTER).exists()


def test_rollback_leaves_unrelated_file_in_shared_dir(tmp_path: Path) -> None:
    paths = fixture(tmp_path)
    ac = paths["ac"]
    inst.install(paths["src"], ac)
    unrelated = ac / "system/cfg/ppfilters/purelcs_scripts/user_saved.lua"
    write(unrelated, "-- do not remove")
    write(ac / "install/readme-local.txt", "leave this")
    inst.uninstall(ac)
    assert unrelated.read_text() == "-- do not remove"
    assert (ac / "install/readme-local.txt").read_text() == "leave this"
    assert snapshot(ac)[inst.OLD_LUT].endswith(b"old-lut")


@pytest.mark.parametrize("point", ["claim", "after:system/cfg/ppfilters/NFS 2015 LCS Edition.ini", "manifest", "receipt", "before-publish", "after-publish", "committed"])
def test_interrupted_install_keeps_journal_then_explicit_rollback_recovers(tmp_path: Path, point: str) -> None:
    paths = fixture(tmp_path)
    ac = paths["ac"]
    before = snapshot(ac)

    def fail(hit: str) -> None:
        if hit == point:
            raise RuntimeError(f"test fault at {hit}")

    with pytest.raises(inst.TransactionError, match="interrupted"):
        inst.install(paths["src"], ac, fault=fail)
    folder = ac / inst.RECEIPT_DIR
    assert (folder / ("commit.json" if point == "committed" else "claim.json")).exists()
    with pytest.raises(inst.InstallError, match="interrupted|already exists|already installed"):
        inst.install(paths["src"], ac)
    inst.uninstall(ac)
    assert snapshot(ac) == before
    # Retrying the same operation from a clean copy works after journal removal.
    assert inst.install(paths["src"], ac)["installed_count"] == 6
    inst.uninstall(ac)
    assert snapshot(ac) == before


def test_profile_diagnostic_never_opens_or_changes_profile_and_launcher_warning(tmp_path: Path) -> None:
    profile = tmp_path / "profile"
    write(profile / "cfg/video.ini", b"PRIVATE-SECRET-CANARY\n")
    write(profile / "cfg/extension/config.ini", b"controller = private-secret")
    write(profile / "cfg/ppfilters/other.ini", b"SECRET-2")
    before = snapshot(profile)
    stamps = {p: p.stat().st_mtime_ns for p in profile.rglob("*")}
    real_open = Path.open

    def forbid(self: Path, *args, **kwargs):
        raise AssertionError(f"profile probe opened {self}")

    Path.open = forbid
    try:
        report = inst.profile_diagnostics(profile, profile / "cfg/ppfilters/other.ini")
    finally:
        Path.open = real_open
    assert report["read_only"] and report["controls_read"] is False and report["contents_read"] is False
    assert report["active_mode_verified"] is False
    assert any("launcher may overwrite" in line.lower() for line in report["instructions"])
    assert "PRIVATE-SECRET-CANARY" not in json.dumps(report) and "private-secret" not in json.dumps(report)
    assert snapshot(profile) == before and stamps == {p: p.stat().st_mtime_ns for p in profile.rglob("*")}
    assert inst.main(["diagnose", "--profile", str(profile)]) == 0
    assert snapshot(profile) == before


@pytest.mark.parametrize("rel", ["/absolute.ini", "../escape.ini", "system/cfg/ppfilters\\evil.ini", "C:/absolute.ini", "system//x.ini", "system/cfg/ppfilters/../x.ini"])
def test_unsafe_paths_are_rejected(rel: str) -> None:
    with pytest.raises(inst.InstallError, match="unsafe"):
        inst._safe(rel, "path")


def test_cli_refusal_exit_code_and_source_must_be_distinct(tmp_path: Path) -> None:
    paths = fixture(tmp_path)
    before = snapshot(paths["ac"])
    assert inst.main(["install", "--home", str(tmp_path / "missing"), "--source", str(paths["src"])]) == 2
    with pytest.raises(inst.InstallError, match="distinct"):
        inst.install(paths["src"], paths["repo"])
    assert snapshot(paths["ac"]) == before
