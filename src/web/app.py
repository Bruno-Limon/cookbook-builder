"""Compose the workspace once and adapt browser requests to application services."""

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

import pycountry
from fastapi import Body, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from filelock import Timeout
from pydantic import Field, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from src.course_settings import COURSE_BY_CATEGORY, COURSE_COLORS
from src.models.analytics import AnalyticsFilters
from src.models.recipe import (
    Book, Conflict, CookbookError, InvalidField, NotFound, Origin, PrintableRecipe, Recipe, RecipeFilters, RecipeStatus,
    Record,
)
from src.renderers.classic import CARD_HEIGHT_MM, PHOTO_RESOLUTION_HEIGHTS, ClassicRenderer
from src.repositories.assets import MAX_IMAGE_BYTES, PORTRAIT, Asset, AssetKind, AssetStore, dietary_badges
from src.repositories.books import BookRepository
from src.repositories.collections import CollectionRepository
from src.repositories.contracts import Contracts
from src.repositories.files import MAX_JSON_BYTES, digest, filename_slug, json_bytes, parse_json
from src.repositories.recipes import JsonRecipeRepository
from src.repositories.removal import RecipeRemoval, remove_recipes
from src.services.analytics import analyze_recipes
from src.services.asset_catalog import flag_regions, recipe_asset_usage
from src.services.cookbooks import CookbookBuilder
from src.services.library import Library
from src.web.exports import ExportQueue

PROJECT = Path(__file__).resolve().parents[2]


class Selection(RecipeFilters):
    q: str = Field(default="", max_length=200)
    library: UUID | None = None
    status: RecipeStatus | None = None
    course: str | None = None
    vegetarian: bool | None = None
    vegan: bool | None = None
    gluten_free: bool | None = None
    dairy_free: bool | None = None

    def filters(self) -> RecipeFilters:
        return RecipeFilters(**self.model_dump(include=set(RecipeFilters.model_fields)))


class RecipeSelection(Selection):
    offset: int = Field(default=0, ge=0)
    limit: int | None = Field(default=None, ge=1, le=200)


class AnalyticsSelection(Selection):
    tag: str | None = None
    language: str | None = None
    ingredient: str | None = None


class Change(Record):
    record: dict
    token: str = Field(pattern=r"^[a-f0-9]{64}$")


class RecipeDeleteSelection(Record):
    ids: tuple[UUID, ...] = Field(min_length=1)


class Crop(Record):
    focus: Literal["left", "center", "right"] = "center"
    left: int | None = Field(default=None, ge=0)
    top: int | None = Field(default=None, ge=0)
    right: int | None = Field(default=None, gt=0)
    bottom: int | None = Field(default=None, gt=0)

    def box(self) -> tuple[int, int, int, int] | None:
        left, top, right, bottom = self.left, self.top, self.right, self.bottom
        if left is None and top is None and right is None and bottom is None:
            return None
        if left is None or top is None or right is None or bottom is None:
            raise CookbookError("Enter all four crop coordinates.")
        return left, top, right, bottom


class Upload(Crop):
    kind: AssetKind
    label: str = Field(default="", max_length=140)
    country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    region: str | None = Field(default=None, max_length=80)
    rights: str | None = Field(default=None, max_length=1000)
    attribution: str | None = Field(default=None, max_length=1000)


class PrintOptions(Record):
    resolution: Literal["low", "medium", "high"] | None = None
    ppi: int | None = Field(default=None, ge=1)
    jpeg_quality: int | None = Field(default=None, ge=1, le=95)

    def height(self) -> int | None:
        if self.ppi is not None:
            if self.resolution is not None:
                raise CookbookError("Choose either a photo resolution or a custom PPI.")
            return self.ppi * CARD_HEIGHT_MM * 10 // 254
        return PHOTO_RESOLUTION_HEIGHTS.get(self.resolution) if self.resolution else None


async def _payload(request: Request, limit: int) -> bytes:
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > limit:
            raise CookbookError(f"The file exceeds the {limit:,}-byte limit.")
        data.extend(chunk)
    return bytes(data)


def _asset_document(asset: Asset) -> dict:
    return {**asset.document(), "kind": asset.kind, "label": asset.label, "dietary_field": asset.dietary_field}


def _document(record: Record, token: str | None = None, **extra) -> dict:
    data = record.document()
    return {"record": data, "token": token or digest(json_bytes(data)), **extra}


def _check_id(expected: UUID, actual: UUID) -> None:
    if expected != actual:
        raise InvalidField("A saved record's ID cannot change.", ("id",))


def create_app(
    workspace: Path = PROJECT, *, browser_channel: str | None = None, ui_directory: Path | None = None,
) -> FastAPI:
    root = workspace.resolve()
    assets = AssetStore(root / "assets")
    contracts = Contracts(PROJECT / "schemas", assets=assets)
    recipes = JsonRecipeRepository(root / "data/recipes", contracts)
    books = BookRepository(root / "data/cookbooks", contracts)
    collections = CollectionRepository(recipes)
    library = Library(recipes, assets)
    builder = CookbookBuilder(library, books, contracts)
    exports = ExportQueue(root / "output")

    def classic(options: PrintOptions = PrintOptions()) -> ClassicRenderer:
        return ClassicRenderer(PROJECT / "templates", browser_channel, max_photo_height=options.height(),
                               jpeg_quality=options.jpeg_quality)

    # Templates and their artwork are loaded once. Recipe artwork is resolved on each request.
    preview_renderer = classic()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        await run_in_threadpool(exports.close)

    app = FastAPI(title="Cookbook", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url="/api/openapi.json")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def local_requests(request: Request, call_next):
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if origin is not None and origin != f"{request.url.scheme}://{request.headers.get('host')}":
                return JSONResponse({"message": "Open the local Cookbook app to make changes."}, status_code=403)
            is_image = request.url.path in ("/api/assets/import", "/api/assets/preview")
            limit = MAX_IMAGE_BYTES if is_image else MAX_JSON_BYTES
            length = request.headers.get("content-length", "")
            if length.isdigit() and int(length) > limit:
                return JSONResponse({"message": f"The request exceeds the {limit:,}-byte limit."}, status_code=413)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(CookbookError)
    async def domain_error(_: Request, error: CookbookError):
        status = 409 if isinstance(error, Conflict) else 404 if isinstance(error, NotFound) else 422
        result: dict = {"message": str(error)}
        if isinstance(error, InvalidField):
            result["issues"] = [{"path": list(error.path), "message": str(error)}]
        return JSONResponse(result, status_code=status)

    @app.exception_handler(ValidationError)
    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, error: ValidationError | RequestValidationError):
        issues = [{"path": list(issue["loc"]), "message": issue["msg"]} for issue in error.errors()]
        message = issues[0]["message"] if issues else "Check the supplied fields."
        return JSONResponse({"message": message, "issues": issues}, status_code=422)

    @app.exception_handler(Timeout)
    async def storage_busy(_: Request, error: Timeout):
        return JSONResponse({"message": "The workspace is busy. Try again in a moment."}, status_code=409)

    @app.exception_handler(OSError)
    async def storage_error(_: Request, error: OSError):
        return JSONResponse({"message": f"Workspace file error: {error}"}, status_code=422)

    def members(selection: Selection) -> set[UUID] | None:
        return set(collections.get(selection.library).recipe_ids) if selection.library else None

    @app.get("/api/options")
    def options():
        return {
            "countries": [{"code": country.alpha_2, "name": country.name}
                          for country in sorted(pycountry.countries, key=lambda country: country.name)],
            "courses": sorted(COURSE_COLORS),
            "categories": sorted(COURSE_BY_CATEGORY),
        }

    @app.get("/api/options/artwork")
    def artwork_options():
        inventory = assets.inventory()
        return {
            "dietary_icons": {field: asset.id for field, asset in dietary_badges(inventory).items()},
            "regions": flag_regions(inventory.values()),
        }

    @app.get("/api/recipes")
    def recipe_list(selection: Annotated[RecipeSelection, Query()]):
        rows = recipes.list_browse(selection.q, filters=selection.filters(), ids=members(selection))
        rows = [row for row in rows if (not selection.status or row.status == selection.status)
                and (not selection.course or selection.course in row.classification.course)]
        end = None if selection.limit is None else selection.offset + selection.limit
        return {"total": len(rows), "items": [
            {"id": str(row.id), "name": row.name, "status": row.status,
             "origins": [origin.document() for origin in row.origins], "courses": row.classification.course,
             "time": row.time, "photo": row.images[0].asset_id if row.images else None}
            for row in rows[selection.offset:end]
        ]}

    def saved_recipe(recipe: Recipe, token: str | None = None):
        return _document(recipe, token, warnings=library.asset_issues(recipe))

    @app.post("/api/recipes", status_code=201)
    def create_recipe(record: Annotated[dict, Body()]):
        return saved_recipe(library.save(contracts.recipe(record)))

    @app.post("/api/recipes/import", status_code=201)
    async def import_recipe(request: Request):
        data = await _payload(request, MAX_JSON_BYTES)
        try:
            record = parse_json(data, "recipe upload")
        except ValueError as exc:
            raise CookbookError(f"Invalid recipe JSON: {exc}") from exc
        return await run_in_threadpool(create_recipe, record)

    @app.post("/api/recipes/assign-courses")
    def assign_courses(dry_run: bool = True):
        return recipes.assign_courses(COURSE_BY_CATEGORY, dry_run=dry_run)

    @app.post("/api/recipes/bulk-delete")
    def delete_recipe_selection(selection: RecipeDeleteSelection) -> RecipeRemoval:
        return remove_recipes(recipes, books, collections, selection.ids)

    @app.get("/api/recipes/{recipe_id}")
    def open_recipe(recipe_id: UUID):
        recipe, token = recipes.get_for_edit(recipe_id)
        return saved_recipe(recipe, token)

    @app.put("/api/recipes/{recipe_id}")
    def update_recipe(recipe_id: UUID, change: Change):
        recipe = contracts.recipe(change.record)
        _check_id(recipe_id, recipe.id)
        return saved_recipe(library.save(recipe, update=True, expected_token=change.token))

    @app.delete("/api/recipes/{recipe_id}")
    def delete_recipe(recipe_id: UUID) -> RecipeRemoval:
        return remove_recipes(recipes, books, collections, (recipe_id,))

    @app.get("/api/recipes/{recipe_id}/json")
    def recipe_json(recipe_id: UUID):
        recipe = recipes.get(recipe_id)
        name = f"{filename_slug(recipe.name, fallback='recipe')}--{recipe.id}.json"
        return Response(json_bytes(recipe.document()), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    def card_preview(recipe: PrintableRecipe):
        html, photo = builder.preview_card(recipe, preview_renderer)
        return {"html": html, "warnings": [] if photo else ["Add a photo with a print portrait to export a standalone card."]}

    @app.get("/api/recipes/{recipe_id}/preview")
    def open_card(recipe_id: UUID):
        return card_preview(recipes.get_for_print(recipe_id))

    @app.post("/api/previews/card")
    def preview_card(record: Annotated[dict, Body()]):
        return card_preview(contracts.printable_recipe(record))

    def named_entries(ids: tuple[UUID, ...]) -> dict[str, str | None]:
        names = {}
        for recipe_id in dict.fromkeys(ids):
            try:
                names[str(recipe_id)] = recipes.get_summary(recipe_id).name
            except NotFound:
                names[str(recipe_id)] = None
        return names

    @app.get("/api/cookbooks")
    def cookbook_list():
        return [{"id": str(book.id), "title": book.title, "count": len(book.entries)} for book in books.list()]

    @app.get("/api/cookbooks/{book_id}")
    def open_book(book_id: UUID):
        book = books.get(str(book_id))
        return _document(book, names=named_entries(book.entries))

    @app.post("/api/cookbooks", status_code=201)
    def create_book(record: Annotated[dict, Body()]):
        book = contracts.book(record)
        builder.save(book)
        return _document(book, names=named_entries(book.entries))

    @app.put("/api/cookbooks/{book_id}")
    def update_book(book_id: UUID, change: Change):
        book = contracts.book(change.record)
        _check_id(book_id, book.id)
        builder.save(book, expected_token=change.token)
        return _document(book, names=named_entries(book.entries))

    @app.delete("/api/cookbooks/{book_id}", status_code=204)
    def delete_book(book_id: UUID) -> Response:
        books.delete(str(book_id))
        return Response(status_code=204)

    @app.post("/api/previews/book")
    def preview_book(record: Annotated[dict, Body()], sheet: Annotated[int, Query(ge=1)] = 1):
        html, has_next = builder.preview_book(contracts.book(record), preview_renderer, sheet=sheet)
        return {"html": html, "has_next": has_next}

    @app.get("/api/libraries")
    def library_list():
        return [{"id": str(item.id), "name": item.name, "count": len(item.recipe_ids)} for item in collections.list()]

    @app.get("/api/libraries/{library_id}")
    def open_library(library_id: UUID):
        collection = collections.get(library_id)
        return _document(collection, names=named_entries(collection.recipe_ids))

    def save_collection(record: dict, library_id: UUID | None = None, token: str | None = None):
        collection = contracts.collection(record)
        if library_id is not None:
            _check_id(library_id, collection.id)
        with recipes.write_lock():
            names = named_entries(collection.recipe_ids)
            if missing := [key for key, name in names.items() if name is None]:
                raise NotFound("Remove missing recipe references before saving: " + ", ".join(missing))
            saved = collections.save(collection, expected_token=token)
        return _document(saved, names=names)

    @app.post("/api/libraries", status_code=201)
    def create_library(record: Annotated[dict, Body()]):
        return save_collection(record)

    @app.post("/api/libraries/{library_id}/recipes", status_code=201)
    def create_recipe_in_library(library_id: UUID, record: Annotated[dict, Body()]):
        recipe = contracts.recipe(record)
        with recipes.write_lock():
            return saved_recipe(library.save(recipe, folder=collections.folder(library_id)))

    @app.put("/api/libraries/{library_id}")
    def update_library(library_id: UUID, change: Change):
        return save_collection(change.record, library_id, change.token)

    @app.get("/api/assets")
    def asset_list(kind: AssetKind = "photo", q: str = "", offset: Annotated[int, Query(ge=0)] = 0,
                   limit: Annotated[int, Query(ge=1, le=100)] = 30):
        matches = [asset for asset in assets.inventory().values()
                   if asset.kind == kind and q.casefold() in f"{asset.label} {asset.path}".casefold()]
        matches.sort(key=lambda asset: (asset.label, asset.id))
        return {"total": len(matches), "items": [_asset_document(asset) for asset in matches[offset:offset + limit]]}

    @app.get("/api/assets/{asset_id}")
    def asset_details(asset_id: str):
        asset = assets.find_asset(asset_id, assets.inventory())
        return {**_asset_document(asset), "uses": recipe_asset_usage(asset, recipes)}

    @app.get("/api/assets/{asset_id}/image")
    def asset_image(asset_id: str, variant: Literal["thumbnail", "original", "portrait"] = "thumbnail"):
        inventory = assets.inventory()
        asset = assets.find_asset(asset_id, inventory)
        headers = {"Cache-Control": "private, max-age=300"}
        if variant == "thumbnail":
            return Response(assets.thumbnail(asset, inventory=inventory), media_type="image/png", headers=headers)
        image = assets.resolve(asset.id, PORTRAIT if variant == "portrait" else None, inventory=inventory)
        return Response(image.content, media_type=image.metadata.media_type, headers=headers)

    @app.post("/api/assets/preview")
    async def preview_upload(request: Request, crop: Annotated[Crop, Query()]):
        data = await _payload(request, MAX_IMAGE_BYTES)
        image = await run_in_threadpool(assets.preview_photo, data, crop.focus, crop.box())
        return Response(image.content, media_type=image.metadata.media_type)

    @app.post("/api/assets/import", status_code=201)
    async def import_asset(request: Request, upload: Annotated[Upload, Query()]):
        data = await _payload(request, MAX_IMAGE_BYTES)
        rights, attribution = upload.rights or None, upload.attribution or None
        if upload.kind == "photo":
            asset = await run_in_threadpool(assets.import_photo, data, upload.label, upload.focus, upload.box(),
                                            rights=rights, attribution=attribution)
        else:
            origin = Origin(country=upload.country, region=upload.region) if upload.kind == "flag" else None
            asset = await run_in_threadpool(assets.import_symbol, data, upload.kind, upload.label, origin=origin,
                                            rights=rights, attribution=attribution)
        return _asset_document(asset)

    @app.post("/api/assets/{asset_id}/portrait")
    def prepare_portrait(asset_id: str):
        asset = assets.find_asset(asset_id, assets.inventory())
        if asset.kind != "photo":
            raise CookbookError("Choose a photo to prepare a print portrait.")
        if PORTRAIT not in asset.variants:
            asset_id = assets.optimize_photo(asset.path)
            asset = assets.find_asset(asset_id, assets.inventory())
        return _asset_document(asset)

    @app.get("/api/analytics")
    def analytics(selection: Annotated[AnalyticsSelection, Query()]):
        records = recipes.list(selection.q, filters=selection.filters(), ids=members(selection))
        filters = AnalyticsFilters(**selection.model_dump(include=set(AnalyticsFilters.model_fields)))
        return analyze_recipes(records, filters=filters).model_dump(mode="json")

    @app.post("/api/exports/{kind}/{record_id}", status_code=202)
    def export_pdf(kind: Literal["card", "book"], record_id: UUID, options: PrintOptions):
        renderer = preview_renderer if options == PrintOptions() else classic(options)
        if kind == "card":
            recipe = recipes.get_summary(record_id)
            job = exports.start(recipe.name, lambda: builder.build_card(str(recipe.id), renderer))
        else:
            book = books.get(str(record_id))
            job = exports.start(book.title, lambda: builder.build(book, renderer))
        return job.document()

    @app.get("/api/exports/{job_id}")
    def export_status(job_id: UUID):
        return exports.get(job_id).document()

    @app.get("/api/exports/{job_id}/file")
    def export_file(job_id: UUID, download: bool = False):
        path = exports.file(job_id)
        return FileResponse(path, filename=path.name, media_type="application/pdf",
                            content_disposition_type="attachment" if download else "inline")

    ui = ui_directory or PROJECT / "web/dist"
    if (ui / "static").is_dir():
        app.mount("/static", StaticFiles(directory=ui / "static"), name="web-static")

    @app.get("/{route:path}", include_in_schema=False)
    def browser_page(route: str):
        if route in ("api", "static") or route.startswith(("api/", "static/")):
            raise NotFound("This URL does not exist.")
        if not (ui / "index.html").is_file():
            return Response("Build the UI with 'pnpm build' from web/. See docs/web-app.md.", status_code=503)
        return FileResponse(ui / "index.html", media_type="text/html", headers={"Cache-Control": "no-cache"})

    return app
