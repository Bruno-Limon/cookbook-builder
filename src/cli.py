"""Local composition root. Run with python -m src.cli from the project checkout."""
import argparse
import json
import sys
from pathlib import Path

from filelock import Timeout
from pdfminer.pdfparser import PDFSyntaxError
from pypdf.errors import PdfReadError

from src.importers.card_pdf import extract_card
from src.models.recipe import Conflict, CookbookError
from src.renderers.classic import ClassicRenderer
from src.repositories.assets import AssetStore
from src.repositories.books import BookRepository
from src.repositories.contracts import Contracts
from src.repositories.files import atomic_write, json_bytes, new_directory, read_json
from src.repositories.recipes import JsonRecipeRepository
from src.repositories.staging import StagingStore
from src.services.cookbooks import CookbookBuilder
from src.services.ingest import Intake
from src.services.library import Library

PROJECT = Path(__file__).resolve().parents[1]


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(description="Local recipe library and print proofs")
    cli.add_argument("--workspace", type=Path, default=PROJECT, help="directory containing data/ and assets/")
    commands = cli.add_subparsers(dest="command", required=True)
    stage = commands.add_parser("stage-pdf", help="extract one selected card into a private review directory")
    stage.add_argument("pdf", type=Path)
    stage.add_argument("--page", type=int, default=1)
    stage.add_argument("--card", type=int, choices=(1, 2, 3), default=1)
    stage.add_argument("--language", help="reviewed BCP 47 content language")
    stage.add_argument("--photo", help="original image path relative to assets/, otherwise match the title")
    stage.add_argument("--focus", choices=("left", "center", "right"), default="center")
    stage.add_argument("--dry-run", action="store_true")
    commit = commands.add_parser("commit", help="accept a stage into the library as a draft")
    commit.add_argument("stage_key")
    commit.add_argument("--allow-same-title", action="store_true", help="allow a reviewed, distinct source with the same name")
    optimize = commands.add_parser("optimize", help="prepare or restore missing derivatives from a reviewed staging plan")
    optimize.add_argument("stage_key")
    for name in ("validate", "create", "update"):
        cmd = commands.add_parser(name)
        cmd.add_argument("file", type=Path)
        if name == "update":
            cmd.add_argument("--expected-revision", type=int, required=True)
    migrate = commands.add_parser("migrate-v1", help="write a separate v2 copy of a three-circle recipe")
    migrate.add_argument("file", type=Path)
    migrate.add_argument("--out", type=Path, required=True)
    listing = commands.add_parser("list")
    listing.add_argument("--query", default="")
    listing.add_argument("--offset", type=int, default=0)
    listing.add_argument("--limit", type=int)
    get = commands.add_parser("get")
    get.add_argument("id")
    get.add_argument("--out", type=Path, help="write to a new UTF-8 interchange file")
    book = commands.add_parser("make-book")
    book.add_argument("--title", required=True)
    book.add_argument("--recipe", action="append", required=True, help="ordered recipe UUID; repeat for multiple dishes")
    book.add_argument("--copies", type=int, default=1, help="repeat the ordered selection")
    build = commands.add_parser("build")
    build.add_argument("book_id")
    build.add_argument("--out", type=Path, required=True, help="new directory for the complete proof")
    build.add_argument("--browser-channel", choices=("chrome", "msedge", "chromium"))
    return cli


def run(args: argparse.Namespace) -> dict | list:
    root = args.workspace.resolve()
    contracts = Contracts(PROJECT / "schemas")
    recipes = JsonRecipeRepository(root / "data/recipes", contracts)
    library = Library(recipes, AssetStore(root / "assets"))
    stages = StagingStore(root / "data/staging")
    intake = Intake(library, contracts, stages)
    books = BookRepository(root / "data/cookbooks", contracts)
    builder = CookbookBuilder(library, books, contracts)
    match args.command:
        case "stage-pdf":
            card = extract_card(args.pdf, args.page, args.card)
            report = intake.stage(card, language=args.language, photo=args.photo, focus=args.focus, dry_run=args.dry_run)
            return report if args.dry_run else {**report, "stage_directory": str(stages.directory(report["stage_key"]))}
        case "commit":
            recipe = intake.commit(args.stage_key, allow_same_title=args.allow_same_title)
            return {"id": str(recipe.id), "revision": recipe.revision, "status": recipe.status, "file": str(recipes.path(recipe.id))}
        case "optimize":
            return {"asset_ids": intake.optimize(args.stage_key)}
        case "validate" | "create" | "update":
            recipe = contracts.recipe(read_json(args.file))
            if args.command == "validate":
                issues = library.asset_issues(recipe)
                if recipe.status in ("reviewed", "published") and issues:
                    raise CookbookError(", ".join(issues))
                return {"id": str(recipe.id), "status": recipe.status, "asset_issues": issues}
            return library.save(recipe, getattr(args, "expected_revision", None)).document()
        case "migrate-v1":
            recipe = contracts.migrate_v1(read_json(args.file))
            atomic_write(args.out, json_bytes(recipe.document()), replace=False)
            return {"id": str(recipe.id), "file": str(args.out), "difficulty": recipe.difficulty}
        case "get":
            document = recipes.get(args.id).document()
            if args.out:
                atomic_write(args.out, json_bytes(document), replace=False)
                return {"id": args.id, "file": str(args.out)}
            return document
        case "list":
            return [{"id": str(r.id), "name": r.name, "status": r.status, "revision": r.revision}
                    for r in recipes.list(args.query, args.offset, args.limit)]
        case "make-book":
            return builder.define(args.title, args.recipe, args.copies).document()
        case "build":
            if args.out.exists():
                raise Conflict(f"choose a new proof directory: {args.out}")
            book = books.get(args.book_id)
            artifacts = builder.build(book, ClassicRenderer(PROJECT / "templates", args.browser_channel))
            with new_directory(args.out) as directory:
                for name, content in artifacts.items():
                    atomic_write(directory / name, content)
            return {"directory": str(args.out.resolve()), "files": list(artifacts)}
    raise CookbookError("unknown command")


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        result = run(args)
    except (ValueError, OSError, Timeout, PDFSyntaxError, PdfReadError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=True), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=not (sys.stdout.encoding or "").lower().startswith("utf"), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
