"""Local composition root. Run with python -m src.cli from the project checkout."""
import argparse
import json
import sys
from pathlib import Path
from re import fullmatch
from uuid import UUID

from filelock import Timeout
from pypdf.errors import PdfReadError

from src.course_settings import COURSE_BY_CATEGORY, COURSE_COLORS
from src.models.recipe import PRINT_LANGUAGE_PATTERN, CookbookError, Dietary, MissingTranslation, RecipeFilters
from src.renderers.classic import CARD_HEIGHT_MM, PHOTO_RESOLUTION_HEIGHTS, ClassicRenderer
from src.repositories.assets import PORTRAIT, AssetStore
from src.repositories.books import BookRepository
from src.repositories.card_settings import CardSettingsRepository
from src.repositories.collections import CollectionRepository
from src.repositories.contracts import Contracts
from src.repositories.files import atomic_write, json_bytes
from src.repositories.nutrition import JsonFoodRepository
from src.repositories.recipes import JsonRecipeRepository
from src.repositories.workspaces import initialize_space, open_workspace
from src.services.cookbooks import CookbookBuilder
from src.services.library import Library

PROJECT = Path(__file__).resolve().parents[1]


def _dietary_value(value: str) -> bool:
    match value.casefold():
        case "true":
            return True
        case "false":
            return False
    raise argparse.ArgumentTypeError("expected true or false")


def _print_language(value: str) -> str:
    if not fullmatch(PRINT_LANGUAGE_PATTERN, value):
        raise argparse.ArgumentTypeError("use a two-letter lowercase language code such as en or it")
    return value


def _add_recipe_filters(command: argparse.ArgumentParser) -> None:
    filters = command.add_argument_group("recipe selection")
    filters.add_argument("--all", action="store_true", help="select every saved recipe")
    filters.add_argument("--query", default="", help="match text within recipe names")
    filters.add_argument("--country", type=str.strip, metavar="CODE", help="match a two-letter origin country code")
    filters.add_argument("--region", type=str.strip, help="match an origin region")
    filters.add_argument("--category", type=str.strip, help="match a classification category")
    filters.add_argument("--difficulty", type=int, metavar="1-5", help="match a difficulty rating")
    for field in Dietary.model_fields:
        filters.add_argument(f"--{field.replace('_', '-')}", type=_dietary_value, nargs="?", const=True,
                             metavar="{true,false}", help=f"match the {field.replace('_', ' ')} flag (default true if used)")
    filters.add_argument("--time-gt", type=int, metavar="MINUTES", help="match times greater than MINUTES")
    filters.add_argument("--time-lt", type=int, metavar="MINUTES", help="match times less than MINUTES")
    filters.add_argument("--calories-gt", type=float, metavar="KCAL", help="match calories greater than KCAL")
    filters.add_argument("--calories-lt", type=float, metavar="KCAL", help="match calories less than KCAL")


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(description="Local recipe library and print proofs")
    cli.add_argument("--workspace", type=Path, default=PROJECT, help="directory containing data/ and assets/")
    cli.add_argument("--space", metavar="ID", help="use a named local space created with init-space")
    commands = cli.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init-space", help="create the folders for a named local space")
    init.add_argument("space_id", metavar="ID")
    optimize = commands.add_parser("optimize", help="register an original photo and prepare its print portrait")
    optimize.add_argument("photo", help="original photo path relative to assets/, such as img/original/photo.jpg")
    optimize.add_argument("--focus", choices=("left", "center", "right"), default="center")
    optimize.add_argument("--crop-box", nargs=4, type=int, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
                          help="fit this pixel box from the oriented original to the print frame")
    validate = commands.add_parser("validate", help="check a recipe and its asset references")
    validate.add_argument("recipe", metavar="RECIPE_UUID_OR_FILE", help="saved recipe UUID or path to a recipe file")
    for name in ("create", "update"):
        cmd = commands.add_parser(name)
        cmd.add_argument("file", type=Path)
    courses = commands.add_parser("assign-courses", help="apply the default category-to-course mapping")
    courses.add_argument("--dry-run", action="store_true", help="report changes without writing recipe files")
    commands.add_parser("organize-libraries", help="move recipes from old library definitions into named folders")
    listing = commands.add_parser("list", help="list recipe IDs, names, and statuses")
    _add_recipe_filters(listing)
    listing.add_argument("--offset", type=int, default=0)
    listing.add_argument("--limit", type=int)
    get = commands.add_parser("get")
    get.add_argument("id")
    get.add_argument("--out", type=Path, help="write to a new UTF-8 interchange file")
    book = commands.add_parser("make-book", help="save a cookbook from recipe IDs, filters, or the whole library")
    book.add_argument("--title", required=True)
    book.add_argument("--recipe", action="append", help="ordered recipe UUID; repeat for multiple dishes")
    book.add_argument("--copies", type=int, default=1, help="repeat the ordered selection")
    _add_recipe_filters(book)
    for name, help_text in (("card", "export one recipe card"), ("build", "export one cookbook")):
        export = commands.add_parser(name, help=help_text)
        export.add_argument("id", help="recipe UUID" if name == "card" else "cookbook UUID or path to a .json file")
        export.add_argument("--out", type=Path, required=True, help=".pdf file to write or replace")
        export.add_argument("--language", type=_print_language, metavar="CODE",
                            help="print recipe text in a language such as it or en")
        export.add_argument("--browser-channel", choices=("chrome", "msedge", "chromium"))
        resolution = export.add_mutually_exclusive_group()
        resolution.add_argument("--photo-resolution", choices=PHOTO_RESOLUTION_HEIGHTS,
                                help="cap portraits at 480x720, 640x960, or 800x1200 pixels")
        resolution.add_argument("--ppi", type=int, help="set a custom photo PPI target at regular card size")
        export.add_argument("--jpeg-quality", type=int, metavar="1-95", help="re-encode JPEG portraits at this quality")
    return cli


def run(args: argparse.Namespace) -> dict | list:
    if args.command == "init-space":
        if args.space is not None:
            raise CookbookError("Pass the space ID after init-space.")
        paths = initialize_space(args.workspace, args.space_id)
        return {"id": args.space_id, "data": str(paths.data), "assets": str(paths.assets), "output": str(paths.output)}

    paths = open_workspace(args.workspace, args.space)
    assets = AssetStore(paths.assets)
    contracts = Contracts(PROJECT / "schemas", assets=assets)
    recipes = JsonRecipeRepository(paths.data / "recipes", contracts)
    library = Library(recipes, assets)
    books = BookRepository(paths.data / "cookbooks", contracts)
    builder = CookbookBuilder(library, books, contracts, CardSettingsRepository(paths.data / "card-settings.json"),
                              JsonFoodRepository(paths.data))
    match args.command:
        case "optimize":
            crop_box = tuple(args.crop_box) if args.crop_box is not None else None
            asset_id = library.assets.optimize_photo(args.photo, args.focus, crop_box)
            portrait = Path(library.assets.resolve(asset_id, PORTRAIT).metadata.path)
            return {"asset_id": portrait.stem, "file": portrait.as_posix()}
        case "validate":
            try:
                recipe_id = UUID(args.recipe)
            except ValueError:
                recipe = recipes.get_file(Path(args.recipe))
            else:
                recipe = recipes.get(recipe_id)
            issues = library.asset_issues(recipe)
            if recipe.status in ("reviewed", "published") and issues:
                raise CookbookError(", ".join(issues))
            return {"id": str(recipe.id), "status": recipe.status, "asset_issues": issues}
        case "create" | "update":
            recipe = recipes.get_file(args.file)
            return library.save(recipe, update=args.command == "update").document()
        case "assign-courses":
            missing = sorted(set(COURSE_BY_CATEGORY.values()) - COURSE_COLORS.keys())
            if missing:
                raise CookbookError(f"add a print color for each mapped course: {', '.join(missing)}")
            return recipes.assign_courses(COURSE_BY_CATEGORY, dry_run=args.dry_run)
        case "organize-libraries":
            return CollectionRepository(recipes).import_legacy(paths.data / "libraries")
        case "get":
            document = recipes.get(args.id).document()
            if args.out:
                atomic_write(args.out, json_bytes(document), replace=False)
                return {"id": args.id, "file": str(args.out)}
            return document
        case "list" | "make-book":
            filters = RecipeFilters(**{field: getattr(args, field) for field in RecipeFilters.model_fields})
            has_filters = bool(args.query or filters.model_dump(exclude_defaults=True))
            if args.command == "list":
                if args.all and has_filters:
                    raise CookbookError("use --all on its own or select recipes with filters")
                matches = recipes.list_summaries(args.query, args.offset, args.limit, filters=filters)
                return [recipe.document() for recipe in matches]
            if sum((bool(args.recipe), args.all, has_filters)) != 1:
                raise CookbookError("choose --recipe, --all, or one or more recipe filters")
            if args.recipe:
                return builder.define(args.title, args.recipe, args.copies).document()
            return builder.define_matching(args.title, args.query, filters, args.copies).document()
        case "card" | "build":
            if args.out.suffix.lower() != ".pdf":
                raise CookbookError("choose an output filename ending in .pdf")
            max_photo_height = PHOTO_RESOLUTION_HEIGHTS.get(args.photo_resolution)
            if args.ppi is not None:
                if args.ppi < 1:
                    raise CookbookError("photo PPI must be a positive integer")
                # The regular portrait fills the 99 mm height. One inch is 25.4 mm.
                max_photo_height = args.ppi * CARD_HEIGHT_MM * 10 // 254
            renderer = ClassicRenderer(PROJECT / "templates", args.browser_channel,
                                       max_photo_height=max_photo_height, jpeg_quality=args.jpeg_quality,
                                       asset_root=paths.assets if paths.space is not None else None)
            if args.command == "card":
                content = builder.build_card(args.id, renderer, language=args.language)
            else:
                book_path = Path(args.id)
                book = books.get_file(book_path) if book_path.suffix.lower() == ".json" else books.get(args.id)
                content = builder.build(book, renderer, language=args.language)
            atomic_write(args.out, content)
            return {"file": str(args.out.resolve())}
    raise CookbookError("unknown command")


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        result = run(args)
    except MissingTranslation as exc:
        print(json.dumps({"error": exc.message, "recipes": exc.details}, ensure_ascii=True, indent=2), file=sys.stderr)
        return 2
    except (ValueError, OSError, Timeout, PdfReadError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=True), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=not (sys.stdout.encoding or "").lower().startswith("utf"), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
