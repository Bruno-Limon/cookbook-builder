from os import utime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from src.models.recipe import Conflict, CookbookError, NotFound, RecipeFilters
from src.repositories import files, recipes
from src.repositories import collections as collection_files
from src.repositories.collections import CollectionRepository
from src.repositories.files import atomic_write, json_bytes, within


def test_crud_utf8_and_filters(contracts, workspace, sample):
    sample["name"] = "Crème à l'orange"
    repo = workspace.recipes
    new = repo.create(contracts.recipe(sample))
    assert repo.path(new.id).name == f"demo-pancakes--{new.id}.json"
    assert new.created_at == new.updated_at and repo.get(new.id) == new
    assert "Crème".encode() in repo.path(new.id).read_bytes()
    assert repo.list("CRÈME", 0, 2) == [new] and repo.list(offset=1) == []
    with pytest.raises(Conflict):
        repo.create(new)
    renamed = contracts.recipe({**new.document(), "slug": "changed"})
    changed = repo.update(renamed)
    assert changed.id == new.id and changed.created_at == new.created_at and changed.slug == "changed"
    assert repo.path(new.id).name == f"demo-pancakes--{new.id}.json"
    assert repo.get(new.id) == changed
    repo.delete(new.id)
    with pytest.raises(NotFound):
        repo.get(new.id)
    with pytest.raises(NotFound):
        repo.update(renamed)


def test_legacy_and_renamed_files_lookup_and_duplicate_ids(contracts, workspace, sample):
    repo = workspace.recipes
    recipe = repo.create(contracts.recipe(sample))
    named = repo.path(recipe.id)
    legacy = named.with_name(f"{recipe.id}.json")
    named.rename(legacy)
    assert repo.get(recipe.id) == recipe and repo.list() == [recipe]

    renamed = named.with_name(f"manual-label--{recipe.id}.json")
    legacy.rename(renamed)
    assert repo.get(recipe.id) == recipe and repo.list() == [recipe]

    folder = repo.directory / "Family meals"
    folder.mkdir()
    nested = renamed.rename(folder / renamed.name)
    assert repo.path(recipe.id) == nested and repo.get(recipe.id) == recipe
    legacy.write_bytes(nested.read_bytes())
    with pytest.raises(Conflict, match="multiple recipe files"):
        repo.get(recipe.id)
    with pytest.raises(Conflict, match="multiple recipe files"):
        repo.list()
    with pytest.raises(Conflict, match="multiple recipe files"):
        repo.list_summaries()


def test_catalog_reuses_recipe_reads_and_detects_replacements(workspace, sample, monkeypatch):
    repo = workspace.recipes
    stored = repo.create(repo.contracts.recipe({**sample, "name": "Cold bake"}))
    path = repo.path(stored.id)
    read_json = recipes.read_json
    reads = []

    def tracked_read(path):
        reads.append(path)
        return read_json(path)

    monkeypatch.setattr(recipes, "read_json", tracked_read)
    assert [row.name for row in repo.list_browse("", filters=RecipeFilters(), ids=None)] == ["Cold bake"]
    assert [row.recipe.name for row in repo.browse_candidates("cold", ids=None)] == ["Cold bake"]
    assert repo.list_summaries()[0].name == "Cold bake"
    assert reads == [path]

    stat = path.stat()
    atomic_write(path, path.read_bytes().replace(b"Cold bake", b"Warm bake"))
    utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert [row.name for row in repo.list_browse("", filters=RecipeFilters(), ids=None)] == ["Warm bake"]
    assert reads == [path, path]


def test_bounded_read_checks_for_growth_after_sizing(tmp_path, monkeypatch):
    path = tmp_path / "input.json"
    path.write_bytes(b"12345")
    with monkeypatch.context() as changes:
        changes.setattr(files.os, "fstat", lambda _: SimpleNamespace(st_size=2))
        assert files.read_bytes(path, 5) == b"12345"
        with pytest.raises(CookbookError, match="4-byte input limit"):
            files.read_bytes(path, 4)


def test_library_move_rolls_back_if_writing_the_folder_marker_fails(contracts, workspace, sample, monkeypatch):
    repo = workspace.recipes
    recipe = repo.create(contracts.recipe(sample))
    original = repo.path(recipe.id)
    content = original.read_bytes()
    libraries = CollectionRepository(repo)
    library = contracts.collection({"id": str(uuid4()), "name": "Family meals", "recipe_ids": [str(recipe.id)]})

    def fail(*args):
        raise OSError("simulated marker write failure")

    monkeypatch.setattr(collection_files, "atomic_write", fail)
    with pytest.raises(OSError, match="marker write"):
        libraries.save(library)
    assert original.read_bytes() == content
    assert libraries.list() == []


def test_legacy_library_import_uses_existing_folder_and_preserves_bytes(contracts, workspace, sample):
    repo = workspace.recipes
    recipe = repo.create(contracts.recipe(sample))
    original = repo.path(recipe.id)
    original_bytes = original.read_bytes()
    folder = repo.directory / "Family meals"
    folder.mkdir()
    library_id = uuid4()
    legacy = workspace.root / "data/libraries"
    definition = legacy / f"{library_id}.json"
    record = {"id": str(library_id), "name": "Family meals", "recipe_ids": [str(recipe.id)]}
    atomic_write(definition, json_bytes(record))
    libraries = CollectionRepository(repo)

    assert libraries.import_legacy(legacy) == {"libraries_converted": 1, "recipes_moved": 1}
    assert libraries.get(library_id).document() == record
    assert libraries.folder(library_id) == folder
    assert not original.exists() and repo.path(recipe.id).read_bytes() == original_bytes
    assert repo.path(recipe.id).parent == folder
    assert definition.read_bytes() == json_bytes(record)
    assert libraries.import_legacy(legacy) == {"libraries_converted": 0, "recipes_moved": 0}


def test_legacy_library_import_checks_overlapping_members_before_moving(contracts, workspace, sample):
    repo = workspace.recipes
    recipe = repo.create(contracts.recipe(sample))
    original = repo.path(recipe.id)
    legacy = workspace.root / "data/libraries"
    for name in ("Breakfast", "Favorites"):
        library_id = uuid4()
        atomic_write(legacy / f"{library_id}.json", json_bytes({
            "id": str(library_id), "name": name, "recipe_ids": [str(recipe.id)],
        }))

    libraries = CollectionRepository(repo)
    with pytest.raises(Conflict, match="another old library"):
        libraries.import_legacy(legacy)
    assert repo.path(recipe.id) == original
    assert libraries.list() == []


def test_existing_duplicate_recipe_names_can_be_resolved_in_place(contracts, workspace, sample):
    repo = workspace.recipes
    first = repo.create(contracts.recipe(sample))
    legacy = {**first.document(), "id": str(uuid4())}
    path = repo.path(legacy["id"])
    atomic_write(path, json_bytes(legacy))

    edited = repo.update(contracts.recipe({**legacy, "description": "An editorial change"}))
    assert edited.name == first.name
    renamed = repo.update(contracts.recipe({**edited.document(), "name": "Distinct recipe"}))
    assert repo.path(renamed.id) == path
    assert repo.get(first.id).name == first.name


@pytest.mark.parametrize(("title", "label"), [
    ("Veneto appetizers", "veneto-appetizers"),
    ("../Crème: Coffee?", "creme-coffee"),
    ("!?!", "cookbook"),
])
def test_cookbook_create_uses_title_in_filename(contracts, workspace, sample, title, label):
    book = contracts.book({"id": sample["id"], "title": title, "entries": [sample["id"]]})
    repo = workspace.books
    repo.create(book)

    assert list(repo.directory.glob("*.json")) == [repo.directory / f"{label}--{book.id}.json"]
    assert repo.get(str(book.id)) == book


def test_cookbook_long_title_fits_in_a_nested_workspace(contracts, workspace, sample):
    title = "A" * 99 + " / Coffee " * 20
    book = contracts.book({"id": sample["id"], "title": title, "entries": [sample["id"]]})
    repo = workspace.books
    repo.create(book)

    path, = repo.directory.glob("*.json")
    label, suffix = path.name.split("--")
    assert 1 <= len(label) <= 99 and label == "a" * len(label)
    assert suffix == f"{book.id}.json"
    assert repo.get(str(book.id)) == book


@pytest.mark.parametrize("filename", ["favorites.json", "{id}.json", "old-title--{id}.json"])
def test_cookbook_create_rejects_existing_id(contracts, workspace, sample, filename):
    book = contracts.book({"id": sample["id"], "title": "Favorites", "entries": [sample["id"]]})
    repo = workspace.books
    repo.directory.mkdir(parents=True)
    path = repo.directory / filename.format(id=book.id)
    path.write_bytes(json_bytes(book.document()))

    assert repo.get(str(book.id)) == book
    with pytest.raises(Conflict, match="already exists"):
        repo.create(book)
    assert list(repo.directory.glob("*.json")) == [path]


@pytest.mark.parametrize("filename", ["{id}.json", "favorites--{id}.json", "legacy-favorites.json"])
def test_cookbook_delete_by_uuid(contracts, workspace, sample, filename):
    book = contracts.book({"id": sample["id"], "title": "Favorites", "entries": [sample["id"]]})
    path = workspace.books.directory / filename.format(id=book.id)
    atomic_write(path, json_bytes(book.document()))

    workspace.books.delete(str(book.id))

    assert workspace.books.list() == []
    with pytest.raises(NotFound):
        workspace.books.get(str(book.id))


def test_cookbook_delete_refuses_mismatched_id(contracts, workspace, sample):
    book = contracts.book({"id": str(uuid4()), "title": "Favorites", "entries": [sample["id"]]})
    path = workspace.books.directory / f"{sample['id']}.json"
    data = json_bytes(book.document())
    atomic_write(path, data)

    with pytest.raises(Conflict, match="ID differs from filename"):
        workspace.books.delete(sample["id"])
    assert path.read_bytes() == data


def test_cookbook_delete_refuses_duplicate_definitions(contracts, workspace, sample):
    book = contracts.book({"id": sample["id"], "title": "Favorites", "entries": [sample["id"]]})
    workspace.books.create(book)
    duplicate = workspace.books.directory / "duplicate-from-an-older-workspace.json"
    atomic_write(duplicate, json_bytes(book.document()))

    with pytest.raises(Conflict, match="multiple cookbook files"):
        workspace.books.delete(str(book.id))
    assert len(list(workspace.books.directory.glob("*.json"))) == 2


def test_failed_atomic_write_preserves_old_record(contracts, workspace, sample, monkeypatch):
    repo = workspace.recipes
    new = repo.create(contracts.recipe(sample))
    before = repo.path(new.id).read_bytes()
    def fail(*args):
        raise OSError("simulated rename failure")
    monkeypatch.setattr(files.os, "replace", fail)
    with pytest.raises(OSError, match="rename"):
        repo.update(new)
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
