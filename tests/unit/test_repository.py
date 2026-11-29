from concurrent.futures import ThreadPoolExecutor
import subprocess
import sys

import pytest

from src.cli import PROJECT
from src.models.recipe import Conflict, CookbookError, NotFound
from src.repositories import files
from src.repositories.files import json_bytes, within


def test_crud_utf8_revisions_and_filters(contracts, workspace, sample):
    sample["name"] = "Crème à l'orange"
    repo = workspace.recipes
    new = repo.create(contracts.recipe(sample))
    assert new.created_at == new.updated_at and repo.get(new.id) == new
    assert "Crème".encode() in repo.path(new.id).read_bytes()
    assert repo.list("CRÈME", 0, 2) == [new] and repo.list(offset=1) == []
    with pytest.raises(Conflict):
        repo.create(new)
    renamed = contracts.recipe({**new.document(), "slug": "changed"})
    changed = repo.update(renamed, 1)
    assert changed.id == new.id and changed.created_at == new.created_at and changed.revision == 2
    with pytest.raises(Conflict):
        repo.update(renamed, 1)
    with pytest.raises(Conflict):
        repo.delete(new.id, 1)
    repo.delete(new.id, 2)
    with pytest.raises(NotFound):
        repo.get(new.id)


def test_failed_atomic_write_preserves_old_record(contracts, workspace, sample, monkeypatch):
    repo = workspace.recipes
    new = repo.create(contracts.recipe(sample))
    before = repo.path(new.id).read_bytes()
    def fail(*args):
        raise OSError("simulated rename failure")
    monkeypatch.setattr(files.os, "replace", fail)
    with pytest.raises(OSError, match="rename"):
        repo.update(new, 1)
    assert repo.path(new.id).read_bytes() == before
    assert not list(repo.directory.glob(".writing-*"))


@pytest.mark.parametrize("path", ["../outside", "img/../outside", "C:/outside", "//host/share", "img/x:stream", "img\\outside"])
def test_reject_unsafe_paths(workspace, path):
    with pytest.raises(CookbookError):
        within(workspace.root, path)
    with pytest.raises(CookbookError):
        workspace.recipes.get(path)


def test_duplicate_json_keys_rejected(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text('{"difficulty":1,"difficulty":5}', encoding="utf-8")
    with pytest.raises(CookbookError, match="duplicate JSON key"):
        files.read_json(path)


def test_two_processes_one_expected_revision(contracts, workspace, sample):
    new = workspace.recipes.create(contracts.recipe(sample))
    incoming = workspace.root / "update.json"
    incoming.write_bytes(json_bytes(new.document()))
    cmd = [sys.executable, "-m", "src.cli", "--workspace", str(workspace.root), "update", str(incoming),
           "--expected-revision", "1"]
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: subprocess.run(cmd, cwd=PROJECT, capture_output=True), range(2)))
    assert sorted(p.returncode for p in results) == [0, 2]
    assert workspace.recipes.get(new.id).revision == 2
