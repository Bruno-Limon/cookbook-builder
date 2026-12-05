"""Local composition root. Run with python -m src.cli from the project checkout."""
import argparse
import json
import sys
from pathlib import Path

from filelock import Timeout
from pypdf.errors import PdfReadError

from src.models.recipe import Conflict, CookbookError
from src.renderers.classic import ClassicRenderer
from src.repositories.assets import PORTRAIT, AssetStore
from src.repositories.books import BookRepository
from src.repositories.contracts import Contracts
from src.repositories.files import atomic_write, json_bytes, read_json
from src.repositories.recipes import JsonRecipeRepository
from src.services.cookbooks import CookbookBuilder
from src.services.library import Library

PROJECT = Path(__file__).resolve().parents[1]


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(description="Local recipe library and print proofs")
    cli.add_argument("--workspace", type=Path, default=PROJECT, help="directory containing data/ and assets/")
    commands = cli.add_subparsers(dest="command", required=True)
    optimize = commands.add_parser("optimize", help="register an original photo and prepare its print portrait")
    optimize.add_argument("photo", help="original photo path relative to assets/, such as img/original/photo.jpg")
    optimize.add_argument("--focus", choices=("left", "center", "right"), default="center")
    optimize.add_argument("--crop-box", nargs=4, type=int, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
                          help="fit this pixel box from the oriented original to the print frame")
    for name in ("validate", "create", "update"):
        cmd = commands.add_parser(name)
        cmd.add_argument("file", type=Path)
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
    for name, help_text in (("card", "export one recipe card"), ("build", "export one cookbook")):
        export = commands.add_parser(name, help=help_text)
        export.add_argument("id", help="recipe UUID" if name == "card" else "cookbook UUID or path to a .json file")
        export.add_argument("--out", type=Path, required=True, help="new .pdf file")
        export.add_argument("--browser-channel", choices=("chrome", "msedge", "chromium"))
    return cli


def run(args: argparse.Namespace) -> dict | list:
    root = args.workspace.resolve()
    contracts = Contracts(PROJECT / "schemas")
    recipes = JsonRecipeRepository(root / "data/recipes", contracts)
    library = Library(recipes, AssetStore(root / "assets"))
    books = BookRepository(root / "data/cookbooks", contracts)
    builder = CookbookBuilder(library, books, contracts)
    match args.command:
        case "optimize":
            crop_box = tuple(args.crop_box) if args.crop_box is not None else None
            asset_id = library.assets.optimize_photo(args.photo, args.focus, crop_box)
            portrait = Path(library.assets.resolve(asset_id, PORTRAIT).metadata.path)
            return {"asset_id": portrait.stem, "file": portrait.as_posix()}
        case "validate" | "create" | "update":
            try:
                recipe = contracts.recipe(read_json(args.file))
            except ValueError as exc:
                raise CookbookError(f"{args.file.name}: {exc}") from exc
            if args.command == "validate":
                issues = library.asset_issues(recipe)
                if recipe.status in ("reviewed", "published") and issues:
                    raise CookbookError(", ".join(issues))
                return {"id": str(recipe.id), "status": recipe.status, "asset_issues": issues}
            return library.save(recipe, update=args.command == "update").document()
        case "get":
            document = recipes.get(args.id).document()
            if args.out:
                atomic_write(args.out, json_bytes(document), replace=False)
                return {"id": args.id, "file": str(args.out)}
            return document
        case "list":
            return [recipe.document() for recipe in recipes.list_summaries(args.query, args.offset, args.limit)]
        case "make-book":
            return builder.define(args.title, args.recipe, args.copies).document()
        case "card" | "build":
            if args.out.suffix.lower() != ".pdf":
                raise CookbookError("choose an output filename ending in .pdf")
            if args.out.exists():
                raise Conflict(f"choose a new PDF file: {args.out}")
            renderer = ClassicRenderer(PROJECT / "templates", args.browser_channel)
            if args.command == "card":
                content = builder.build_card(args.id, renderer)
            else:
                book_path = Path(args.id)
                book = books.get_file(book_path) if book_path.suffix.lower() == ".json" else books.get(args.id)
                content = builder.build(book, renderer)
            atomic_write(args.out, content, replace=False)
            return {"file": str(args.out.resolve())}
    raise CookbookError("unknown command")


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        result = run(args)
    except (ValueError, OSError, Timeout, PdfReadError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=True), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=not (sys.stdout.encoding or "").lower().startswith("utf"), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
