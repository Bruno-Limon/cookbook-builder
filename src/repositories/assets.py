from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import re
from typing import Literal
from unicodedata import normalize
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

import pycountry
from filelock import FileLock
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import Field

from src.models.card_design import PhotoCrop
from src.models.recipe import Conflict, CookbookError, Dietary, NotFound, Origin, Record
from src.repositories.files import atomic_write, digest, filename_slug, json_bytes, read_bytes, read_json, within

MAX_IMAGE_BYTES = 32 * 1024 * 1024
MAX_PIXELS = 24_000_000
STORED_IMAGE_FORMATS = ("JPEG", "PNG")
PHOTO_UPLOAD_FORMATS = (*STORED_IMAGE_FORMATS, "AVIF", "WEBP")
PORTRAIT = "portrait-v1"
CARD_PORTRAIT_RATIO = (20, 33)  # 60 × 99 mm on a single card.
DIETARY_ICON_PATHS = {
    "vegetarian": "img/optimized/icons/vegetarian.png",
    "vegan": "img/optimized/icons/vegan.png",
    "gluten_free": "img/optimized/icons/gluten-free.png",
    "dairy_free": "img/optimized/icons/dairy-free.png",
}
DIETARY_ICON_FIELDS = {path: field for field, path in DIETARY_ICON_PATHS.items()}
ICONS_DIRECTORY = "img/optimized/icons"
FLAGS_DIRECTORY = "img/optimized/flags"
EFFECTS_DIRECTORY = "img/effects"
PRINT_EFFECTS = ("torn-paper.png", "clock.png", *(f"difficulty-{score}.png" for score in range(6)))
type AssetKind = Literal["photo", "icon", "flag"]


class ImageFile(Record):
    path: str
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    media_type: Literal["image/png", "image/jpeg"]
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    byte_size: int = Field(gt=0)


class Asset(ImageFile):
    id: str
    rights: str | None
    attribution: str | None
    variants: dict[str, ImageFile]

    @property
    def kind(self) -> AssetKind:
        parent = Path(self.path).parent.as_posix()
        if parent == ICONS_DIRECTORY:
            return "icon"
        if parent == FLAGS_DIRECTORY:
            return "flag"
        return "photo"

    @property
    def dietary_field(self) -> str | None:
        return DIETARY_ICON_FIELDS.get(self.path)

    @property
    def flag_place(self) -> tuple[str, str] | None:
        if self.kind != "flag":
            return None
        code, *parts = re.split(r"[-_]", Path(self.path).stem, maxsplit=1)
        if not pycountry.countries.get(alpha_2=code.upper()):
            return None
        region = parts[0] if parts else ""
        region = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", region)
        return code.upper(), re.sub(r"[-_]+", " ", region).strip().title()

    @property
    def label(self) -> str:
        if place := self.flag_place:
            code, region = place
            country = pycountry.countries.get(alpha_2=code)
            return f"{country.name} · {region}" if region else country.name
        stem = Path(self.path).stem.split("--", 1)[0]
        return re.sub(r"[-_]+", " ", stem).capitalize()


def dietary_badges(inventory: dict[str, Asset]) -> dict[str, Asset]:
    by_path = {asset.path: asset for asset in inventory.values() if asset.dietary_field}
    return {field: by_path[path] for field, path in DIETARY_ICON_PATHS.items() if path in by_path}


class Manifest(Record):
    schema_version: Literal[1]
    assets: tuple[Asset, ...]


def _file_version(path: Path) -> tuple[int, ...]:
    stat = path.stat()
    return stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, stat.st_ino


@lru_cache(maxsize=8)
def _read_inventory(path: Path, _version: tuple[int, ...]) -> tuple[dict[str, Asset], dict[str, Asset]]:
    manifest = Manifest.model_validate(read_json(path))
    assets = {asset.id: asset for asset in manifest.assets}
    if len(assets) != len(manifest.assets):
        raise CookbookError("duplicate asset IDs in manifest")
    portraits = {}
    for asset in assets.values():
        if asset.kind == "photo" and (portrait := asset.variants.get(PORTRAIT)):
            portraits.setdefault(Path(portrait.path).stem, asset)
    return assets, portraits


@dataclass(frozen=True)
class ResolvedImage:
    metadata: ImageFile
    content: bytes


@dataclass(frozen=True)
class LabeledImage:
    label: str
    image: ResolvedImage | None


def flag_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", normalize("NFKD", value).casefold())


def _convert_photo_upload(image: Image.Image) -> bytes:
    if getattr(image, "is_animated", False):
        raise CookbookError("Choose a still photo for upload.")
    oriented = ImageOps.exif_transpose(image)
    profile = oriented.info.get("icc_profile")
    with BytesIO() as output:
        if oriented.has_transparency_data:
            oriented.convert("RGBA").save(output, format="PNG", icc_profile=profile)
        else:
            oriented.convert("RGB").save(output, format="JPEG", quality=95, icc_profile=profile)
        return output.getvalue()


def _read_image(data: bytes, path: str, *, photo_upload: bool = False) -> ResolvedImage:
    if len(data) > MAX_IMAGE_BYTES:
        raise CookbookError(f"image exceeds the {MAX_IMAGE_BYTES}-byte limit: {path}")
    formats = PHOTO_UPLOAD_FORMATS if photo_upload else STORED_IMAGE_FORMATS
    try:
        with Image.open(BytesIO(data)) as im:
            if im.format not in formats:
                raise CookbookError(f"unsupported image format (use {' / '.join(formats)}): {path}")
            if im.width * im.height > MAX_PIXELS:
                raise CookbookError(f"image exceeds the {MAX_PIXELS:,}-pixel limit: {path}")
            if im.format in STORED_IMAGE_FORMATS:
                im.verify()
                metadata = ImageFile(path=path, sha256=digest(data), media_type=Image.MIME[im.format],
                                     width=im.width, height=im.height, byte_size=len(data))
                return ResolvedImage(metadata, data)
            converted = _convert_photo_upload(im)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError) as exc:
        raise CookbookError(f"invalid or unreadable image: {path}") from exc
    return ResolvedImage(inspect_image(converted, path), converted)


def inspect_image(data: bytes, path: str) -> ImageFile:
    return _read_image(data, path).metadata


@lru_cache(maxsize=512)
def _read_local_image(path: Path, relative: str, _version: tuple[int, ...]) -> ImageFile:
    return inspect_image(read_bytes(path, MAX_IMAGE_BYTES), relative)


def _portrait(data: bytes, path: str, focus: str,
              crop_box: tuple[int, int, int, int] | None) -> tuple[ImageFile, bytes]:
    """Crop at native resolution first. Encoded derivatives contain no source EXIF."""
    centering = {"left": 0.0, "center": 0.5, "right": 1.0}
    if focus not in centering:
        raise CookbookError("choose a crop focus of left, center or right")
    with Image.open(BytesIO(data)) as im:
        oriented = ImageOps.exif_transpose(im)
        photo = oriented.convert("RGB")
        if crop_box is not None:
            left, top, right, bottom = crop_box
            if not (0 <= left < right <= photo.width and 0 <= top < bottom <= photo.height):
                raise CookbookError("crop box must lie inside the oriented original")
            photo = photo.crop(crop_box)
        unit = min(400, photo.width // 2, photo.height // 3)
        if not unit:
            raise CookbookError("photo is too small for a 2:3 portrait")
        size = (2 * unit, 3 * unit)
        if crop_box is None:
            result = ImageOps.fit(photo, size, Image.Resampling.LANCZOS, centering=(centering[focus], 0.5))
        else:
            result = photo.resize(size, Image.Resampling.LANCZOS)
        result.info.clear()
        buffer = BytesIO()
        try:
            result.save(buffer, format="JPEG", quality=91, subsampling=0, optimize=True)
        except OSError:
            if im.format != "JPEG":
                raise
            buffer = BytesIO()
        if im.format == "JPEG" and (buffer.tell() == 0 or buffer.tell() >= len(data)):
            for quality in (91, 86, 80):
                buffer.seek(0)
                buffer.truncate()
                result.save(buffer, format="JPEG", quality=quality, subsampling=2, optimize=True)
                if buffer.tell() < len(data):
                    break
    encoded = buffer.getvalue()
    return inspect_image(encoded, path), encoded


def _framed_portrait(data: bytes, path: str, crop: PhotoCrop) -> ResolvedImage:
    across, down = CARD_PORTRAIT_RATIO
    output_format = "PNG" if Path(path).suffix.lower() == ".png" else "JPEG"
    with Image.open(BytesIO(data)) as image, BytesIO() as output:
        oriented = ImageOps.exif_transpose(image)
        width, height = oriented.size
        box = (crop.left * width, crop.top * height, crop.right * width, crop.bottom * height)
        unit = max(1, int(min(1200 // down, (box[2] - box[0]) / across, (box[3] - box[1]) / down)))
        pixels = oriented.convert("RGBA" if output_format == "PNG" and oriented.has_transparency_data else "RGB")
        framed = pixels.resize((across * unit, down * unit), Image.Resampling.LANCZOS, box=box)
        framed.info.clear()
        if output_format == "PNG":
            framed.save(output, format="PNG", optimize=True)
        else:
            framed.save(output, format="JPEG", quality=91, subsampling=2, optimize=True)
        encoded = output.getvalue()
    return ResolvedImage(inspect_image(encoded, path), encoded)


def is_card_portrait(image: ImageFile) -> bool:
    across, down = CARD_PORTRAIT_RATIO
    return image.width * down == image.height * across


class AssetStore:
    def __init__(self, root: Path):
        self.root = root
        self.manifest_path = root / "manifest.json"
        self._write_lock = FileLock(root / ".manifest.lock", timeout=10)

    def write_lock(self) -> FileLock:
        return self._write_lock

    def _registrations(self) -> tuple[dict[str, Asset], dict[str, Asset]]:
        try:
            version = _file_version(self.manifest_path)
        except FileNotFoundError:
            return {}, {}
        return _read_inventory(self.manifest_path, version)

    def registered_inventory(self) -> dict[str, Asset]:
        registered, _ = self._registrations()
        return registered.copy()

    def inventory(self, *, flag_filter: Callable[[str], bool] | None = None) -> dict[str, Asset]:
        registered, _ = self._registrations()
        return self._include_local_artwork(registered, flag_filter=flag_filter)

    def card_inventory(self, origins: tuple[Origin, ...]) -> dict[str, Asset]:
        flags = {flag_key(place) for origin in origins if origin.country
                 for place in (origin.country, origin.country + (origin.region or ""))}
        return self.inventory(flag_filter=lambda stem: flag_key(stem) in flags)

    def get(self, asset_id: str) -> Asset:
        registered, portraits = self._registrations()
        if asset := registered.get(asset_id):
            if asset.kind == "photo":
                return asset
            try:
                if self._local_image(asset.path).sha256 == asset.sha256:
                    return asset
            except (CookbookError, OSError):
                pass
        elif portrait := portraits.get(asset_id):
            # Old recipe records use the portrait filename stem as their photo ID.
            return portrait
        # Folder-added artwork and older portrait IDs also resolve through the live inventory.
        return self.find_asset(asset_id, self._include_local_artwork(registered))

    def has_photo_file(self, photo: Asset) -> bool:
        return bool(self.photo_source_version(photo) or self.photo_source_version(photo, PORTRAIT))

    def photo_source_version(self, asset: Asset, profile: str | None = None) -> str | None:
        image = asset if profile is None else asset.variants.get(profile)
        try:
            if image and within(self.root, image.path).is_file():
                return image.sha256
        except (CookbookError, OSError):
            pass
        return None

    def _local_image(self, relative: str) -> ImageFile:
        path = within(self.root, relative)
        return _read_local_image(path, relative, _file_version(path))

    def _include_local_artwork(
        self, registered: dict[str, Asset], *, flag_filter: Callable[[str], bool] | None = None,
    ) -> dict[str, Asset]:
        assets = {}
        registered_artwork: dict[tuple[Path, str], list[Asset]] = defaultdict(list)
        for asset in registered.values():
            if asset.kind == "photo":
                assets[asset.id] = asset
            else:
                registered_artwork[Path(asset.path), asset.sha256].append(asset)

        for kind, directory in (("icon", ICONS_DIRECTORY), ("flag", FLAGS_DIRECTORY)):
            for path in sorted(within(self.root, directory).glob("*")):
                if path.suffix.casefold() not in {".png", ".jpg", ".jpeg"}:
                    continue
                if kind == "flag" and flag_filter is not None and not flag_filter(path.stem):
                    continue
                relative = f"{directory}/{path.name}"
                try:
                    image = self._local_image(relative)
                except (CookbookError, OSError):
                    # A dropped file can be incomplete while it is being copied.
                    continue
                if entries := registered_artwork.get((Path(relative), image.sha256)):
                    assets.update((entry.id, entry) for entry in entries)
                    continue
                if kind == "flag":
                    key = f"flag-{flag_key(path.stem)}"
                else:
                    # Preserve distinct names even when two dropped icons have identical bytes.
                    key = f"icon-{digest(relative.encode('utf-8'))[:16]}"
                asset_id = f"{key}-{image.sha256}"
                if asset_id not in assets:
                    assets[asset_id] = Asset(**image.document(), id=asset_id, rights=None, attribution=None, variants={})
        return assets

    def optimize_photo(self, relative: str, focus: str = "center",
                       crop_box: tuple[int, int, int, int] | None = None) -> str:
        """Register an original and write its print portrait before publishing the manifest."""
        if not relative.startswith("img/") or relative.split("/")[1].lower() in {
                "optimized", "thumbnails"}:
            raise CookbookError("select an original photo under assets/img")
        data = read_bytes(within(self.root, relative), MAX_IMAGE_BYTES)
        original = inspect_image(data, relative)
        return self._register_portrait(original, data, focus, crop_box).id

    def preview_photo(self, data: bytes, focus: str, crop_box: tuple[int, int, int, int] | None) -> ResolvedImage:
        upload = _read_image(data, "upload", photo_upload=True)
        variant, encoded = _portrait(upload.content, "preview.jpg", focus, crop_box)
        return ResolvedImage(variant, encoded)

    def import_photo(
        self, data: bytes, label: str, focus: str, crop_box: tuple[int, int, int, int] | None, *,
        rights: str | None, attribution: str | None, framing: PhotoCrop | None = None,
    ) -> Asset:
        upload = _read_image(data, "upload", photo_upload=True)
        original = upload.metadata
        ext = "jpg" if original.media_type == "image/jpeg" else "png"
        prefix = filename_slug(label, fallback="photo")[:60]
        original = original.model_copy(update={"path": f"img/original/{prefix}--{original.sha256}.{ext}"})
        return self._register_portrait(original, upload.content, focus, crop_box, imported=True,
                                       rights=rights, attribution=attribution, framing=framing)

    def prepare_photo(self, asset_id: str) -> Asset:
        self.root.mkdir(parents=True, exist_ok=True)
        with self.write_lock():
            asset = self.get(asset_id)
            if asset.kind != "photo":
                raise CookbookError("Choose a photo to prepare a print portrait.")
            if PORTRAIT in asset.variants:
                return asset
            source = self.resolve(asset.id, inventory={asset.id: asset})
            return self._register_portrait(source.metadata, source.content, "center", None, asset_id=asset.id)

    def replace_portrait(self, asset_id: str, framing: PhotoCrop) -> Asset:
        with self.write_lock():
            asset = self.get(asset_id)
            if asset.kind != "photo":
                raise CookbookError("Choose a photo to edit its framing.")
            source = self.resolve(asset.id, inventory={asset.id: asset})
            return self._register_portrait(source.metadata, source.content, "center", None,
                                           asset_id=asset.id, framing=framing)

    def preview_framing(self, source: ResolvedImage, framing: PhotoCrop) -> ResolvedImage:
        return _framed_portrait(source.content, "preview.png" if source.metadata.media_type == "image/png"
                                else "preview.jpg", framing)

    def _register_portrait(
        self, original: ImageFile, data: bytes, focus: str, crop_box: tuple[int, int, int, int] | None, *,
        imported: bool = False, rights: str | None = None, attribution: str | None = None, asset_id: str | None = None,
        framing: PhotoCrop | None = None,
    ) -> Asset:
        stem = Path(original.path).stem
        if imported or asset_id is not None:
            stem = stem.removesuffix("--" + original.sha256)
        asset_id = asset_id or "img-" + original.sha256
        label = filename_slug(stem, fallback="photo")
        self.root.mkdir(parents=True, exist_ok=True)
        with self.write_lock():
            inventory = self.registered_inventory()
            existing = inventory.get(asset_id)
            if existing and existing.kind != "photo":
                asset_id += "-photo"
                existing = inventory.get(asset_id)
                if existing and existing.kind != "photo":
                    raise Conflict("An artwork registration already uses this photo ID.")
            legacy_path = f"img/optimized/{asset_id}-{PORTRAIT}-{focus}.jpg"
            portrait_path = f"img/optimized/{label}--{asset_id}-{PORTRAIT}-{focus}.jpg"
            variants = dict(existing.variants) if existing else {}
            previous_portrait = variants.get(PORTRAIT)
            if framing is None:
                variant, encoded = _portrait(data, portrait_path, focus, crop_box)
                if imported and previous_portrait is not None and previous_portrait.sha256 == variant.sha256:
                    variant = previous_portrait
                if (previous_portrait is not None and previous_portrait != variant
                        and not (previous_portrait.path == legacy_path
                                 and (crop_box is not None or previous_portrait.sha256 == variant.sha256))):
                    raise Conflict(f"asset already has a different {PORTRAIT} crop")
            else:
                if previous_portrait:
                    portrait_path = previous_portrait.path
                elif original.media_type == "image/png":
                    portrait_path = portrait_path.removesuffix(".jpg") + ".png"
                photo = _framed_portrait(data, portrait_path, framing)
                variant, encoded = photo.metadata, photo.content
            variants[PORTRAIT] = variant
            previous = existing.document() if existing else {
                **original.document(), "id": asset_id, "rights": rights, "attribution": attribution}
            if not within(self.root, previous["path"]).is_file():
                previous["path"] = original.path
            if imported:
                self._write_image(previous["path"], original.sha256, data)
            asset = Asset.model_validate({**previous, "variants": variants})
            inventory[asset_id] = asset
            if framing is None:
                self._write_image(variant.path, variant.sha256, encoded)
                self._write_inventory(inventory)
            else:
                self._save_framed_portrait(variant, encoded, inventory)
            return asset

    def _save_framed_portrait(self, variant: ImageFile, encoded: bytes, inventory: dict[str, Asset]) -> None:
        if not variant.path.startswith("img/optimized/"):
            raise CookbookError(f"{PORTRAIT} must resolve within img/optimized")
        path = within(self.root, variant.path)
        previous = read_bytes(path, MAX_IMAGE_BYTES) if path.is_file() else None
        atomic_write(path, encoded, replace=previous is not None)
        try:
            self._write_inventory(inventory)
        except Exception:
            if previous is None:
                path.unlink()
            else:
                atomic_write(path, previous)
            raise

    def _write_image(self, relative: str, sha256: str, data: bytes) -> None:
        path = within(self.root, relative)
        if path.exists():
            if digest(read_bytes(path, MAX_IMAGE_BYTES)) != sha256:
                raise Conflict(f"existing asset has different bytes: {path.name}")
        else:
            atomic_write(path, data, replace=False)

    def _write_inventory(self, inventory: dict[str, Asset]) -> None:
        atomic_write(self.manifest_path, json_bytes({
            "schema_version": 1, "assets": [inventory[key].document() for key in sorted(inventory)],
        }))

    def install_starter_artwork(self, starter: "AssetStore", country_flags: Path) -> None:
        """Copy catalog artwork into an independent space, keeping its existing artwork."""
        source = starter.inventory()
        with self.write_lock():
            inventory = self.registered_inventory()
            active = self._include_local_artwork(inventory)
            by_path: dict[str, list[Asset]] = defaultdict(list)
            national = {}
            for artwork in active.values():
                by_path[artwork.path].append(artwork)
                if (place := artwork.flag_place) and not place[1]:
                    national[place[0]] = artwork

            def add(asset: Asset, content: bytes) -> None:
                if asset.id in active:
                    # Preserve the ID and add credits for an unregistered copy left by a retry.
                    inventory.setdefault(asset.id, asset)
                    return
                if place := asset.flag_place:
                    if local := national.get(place[0]):
                        if local.sha256 != asset.sha256:
                            return
                        asset = asset.model_copy(update={"path": local.path})
                    national[place[0]] = asset
                elif any(local.sha256 != asset.sha256 for local in by_path[asset.path]):
                    path = Path(asset.path)
                    name = path.with_stem(f"{path.stem}--{asset.sha256}").as_posix()
                    asset = asset.model_copy(update={"path": name})
                self._write_image(asset.path, asset.sha256, content)
                for local in by_path[asset.path]:
                    inventory.setdefault(local.id, local)
                inventory[asset.id] = asset

            for asset in source.values():
                place = asset.flag_place
                if asset.kind == "icon" or (place and not place[1]):
                    image = starter.resolve(asset.id, inventory=source)
                    add(asset.model_copy(update={"variants": {}}), image.content)

            missing = {country.alpha_2 for country in pycountry.countries} - national.keys()
            if missing and starter.root != country_flags.parent and not country_flags.is_file():
                defaults = AssetStore(country_flags.parent)
                available = defaults.inventory(flag_filter=lambda stem: stem.upper() in missing)
                for asset in available.values():
                    if asset.kind == "flag":
                        image = defaults.resolve(asset.id, inventory=available)
                        add(asset.model_copy(update={"variants": {}}), image.content)
                missing -= national.keys()
            if missing:
                try:
                    with ZipFile(country_flags) as archive:
                        for code in sorted(missing):
                            relative = f"{FLAGS_DIRECTORY}/{code}.png"
                            data = archive.read(f"{code.lower()}.png")
                            image = inspect_image(data, relative)
                            asset = Asset(**image.document(), id=f"flag-{code.lower()}-{image.sha256}",
                                          variants={}, rights="Public domain (Flagpedia)", attribution="Flagpedia.net")
                            add(asset, data)
                except (BadZipFile, KeyError) as exc:
                    raise CookbookError("The bundled country flags archive is invalid or incomplete.") from exc
            self._write_inventory(inventory)

    def import_symbol(
        self, data: bytes, kind: Literal["flag", "icon"], label: str, *,
        origin: Origin | None, rights: str | None, attribution: str | None,
    ) -> Asset:
        image = inspect_image(data, "upload")
        ext = "jpg" if image.media_type == "image/jpeg" else "png"
        if kind == "flag":
            if origin is None or origin.country is None:
                raise CookbookError("Choose a country for the flag.")
            if origin.region is not None and not flag_key(origin.region):
                raise CookbookError("This region cannot be matched to a flag name.")
            target = flag_key(origin.country + (origin.region or ""))
            region = flag_key(origin.region or "")
            readable_region = filename_slug((origin.region or "").casefold(), fallback=region)
            if flag_key(readable_region) != region:
                readable_region = region
            filename = origin.country + (f"_{readable_region}" if readable_region else "")
            relative = f"{FLAGS_DIRECTORY}/{filename}.{ext}"
            asset_id = f"flag-{target}-{image.sha256}"
        else:
            prefix = filename_slug(label, fallback="icon")[:60]
            asset_id = f"icon-{image.sha256}"
            relative = f"{ICONS_DIRECTORY}/{prefix}--{image.sha256}.{ext}"
        self.root.mkdir(parents=True, exist_ok=True)
        with self.write_lock():
            inventory = self.registered_inventory()
            active = self._include_local_artwork(inventory)
            existing_assets = list(active.values())
            existing_assets.extend(asset for asset in inventory.values() if asset.id not in active)
            for existing in existing_assets:
                if existing.kind != kind:
                    continue
                if kind == "flag" and flag_key(Path(existing.path).stem) != target:
                    continue
                if existing.sha256 == image.sha256:
                    if existing.id not in active and within(self.root, existing.path).exists():
                        continue
                    self._write_image(existing.path, image.sha256, data)
                    if existing.id not in inventory:
                        existing = existing.model_copy(update={"rights": rights, "attribution": attribution})
                        inventory[existing.id] = existing
                        self._write_inventory(inventory)
                    return existing
                if kind == "flag" and existing.id in active:
                    place = ", ".join(part for part in (origin.country, origin.region) if part)
                    raise Conflict(f"A different flag is registered for {place}.")
            if asset_id in inventory or (kind == "icon" and any(
                Path(asset.path) == Path(relative) for asset in active.values()
            )):
                suffix = uuid4().hex
                asset_id = f"{asset_id}-{suffix}"
                if kind == "icon":
                    relative = f"{ICONS_DIRECTORY}/{prefix}--{image.sha256}-{suffix}.{ext}"
            self._write_image(relative, image.sha256, data)
            asset = Asset.model_validate({**image.document(), "path": relative, "id": asset_id,
                                          "rights": rights, "attribution": attribution, "variants": {}})
            inventory[asset_id] = asset
            self._write_inventory(inventory)
            return asset

    def replace_icon(
        self, asset_id: str, data: bytes, *, expected_sha256: str, rights: str | None, attribution: str | None,
    ) -> Asset:
        image = inspect_image(data, "upload")
        with self.write_lock():
            inventory = self.registered_inventory()
            active = self._include_local_artwork(inventory)
            asset = self.find_asset(asset_id, active)
            if asset.kind != "icon":
                raise CookbookError("Choose an icon to replace.")
            old_name = Path(asset.path)
            if old_name.suffix.casefold() == ".png" and image.media_type == "image/jpeg":
                # Keep the existing PNG filename usable by the print template.
                try:
                    with Image.open(BytesIO(data)) as source, BytesIO() as output:
                        ImageOps.exif_transpose(source).save(output, format="PNG")
                        data = output.getvalue()
                except OSError as exc:
                    raise CookbookError("Could not read the replacement JPEG.") from exc
                image = inspect_image(data, "upload")
            credits = {
                "rights": asset.rights if rights is None else rights or None,
                "attribution": asset.attribution if attribution is None else attribution or None,
            }
            same_image = asset.sha256 == image.sha256
            if asset.sha256 != expected_sha256:
                if same_image and all(getattr(asset, field) == value for field, value in credits.items()):
                    return asset
                raise Conflict("This icon changed. Reopen it before replacing it.")
            if same_image:
                updated = asset.model_copy(update=credits)
                if inventory.get(asset.id) != updated:
                    inventory[asset.id] = updated
                    self._write_inventory(inventory)
                return updated

            suffix = old_name.suffix if image.media_type == asset.media_type else (
                ".png" if image.media_type == "image/png" else ".jpg"
            )
            new_name = old_name.with_suffix(suffix)
            shared = any(other.id != asset.id and Path(other.path) == old_name for other in active.values())
            occupied = new_name != old_name and within(self.root, new_name.as_posix()).exists()
            if (shared and new_name == old_name) or occupied:
                if asset.dietary_field:
                    raise Conflict(f"Another icon uses {new_name.name}. Free that filename before replacing this badge.")
                stem = old_name.stem.split("--", 1)[0]
                new_name = old_name.with_name(f"{stem}--{uuid4().hex}{suffix}")

            # Keep the asset ID while updating the file metadata and checksum.
            updated = asset.model_copy(update={
                **image.document(), **credits, "path": new_name.as_posix(), "variants": {},
            })
            old_path = self.root / old_name
            new_path = self.root / new_name
            within(self.root, asset.path)
            version = _file_version(old_path)
            original = read_bytes(old_path, MAX_IMAGE_BYTES)
            if digest(original) != asset.sha256 or _file_version(old_path) != version:
                raise Conflict("This icon changed. Reopen it before replacing it.")
            within(self.root, updated.path)
            in_place = old_name == new_name
            atomic_write(new_path, data, replace=in_place)
            removed_old = False
            try:
                if not in_place and not shared:
                    if _file_version(old_path) != version:
                        raise Conflict("This icon changed. Reopen it before replacing it.")
                    old_path.unlink()
                    removed_old = True
                inventory[asset.id] = updated
                self._write_inventory(inventory)
            except Exception:
                if in_place or removed_old:
                    atomic_write(old_path, original, replace=in_place)
                if not in_place:
                    new_path.unlink()
                raise
            return updated

    def delete(self, asset_id: str) -> None:
        if not self.root.is_dir():
            raise NotFound(f"unresolved asset: {asset_id}")
        with self.write_lock():
            registered = self.registered_inventory()
            active = self._include_local_artwork(registered)
            asset = self.find_asset(asset_id, {**registered, **active})
            remaining = {key: entry for key, entry in registered.items() if key != asset.id}
            shared = {
                (Path(image.path), image.sha256)
                for entry in remaining.values()
                for image in (entry, *entry.variants.values())
            }
            files: dict[Path, tuple[bytes, tuple[int, ...]]] = {}
            for image in (asset, *asset.variants.values()):
                if (Path(image.path), image.sha256) in shared:
                    continue
                within(self.root, image.path)
                path = self.root / image.path
                if not path.is_file():
                    continue
                try:
                    version = _file_version(path)
                    original = read_bytes(path, MAX_IMAGE_BYTES)
                except FileNotFoundError:
                    continue
                if digest(original) == image.sha256:
                    files[path] = original, version

            deleted: list[tuple[Path, bytes]] = []
            try:
                for path, (original, version) in files.items():
                    if _file_version(path) != version:
                        raise Conflict(f"Asset changed before deletion: {path.name}. Refresh assets and try again.")
                    path.unlink()
                    deleted.append((path, original))
                if asset.id in registered:
                    self._write_inventory(remaining)
            except Exception as failure:
                unrestored = []
                for path, original in reversed(deleted):
                    try:
                        atomic_write(path, original, replace=False)
                    except OSError:
                        unrestored.append(path.name)
                if unrestored:
                    raise CookbookError(f"Asset deletion failed. Could not restore: {', '.join(unrestored)}") from failure
                raise

    def resolve_icon(self, asset_id: str, *, inventory: dict[str, Asset]) -> ResolvedImage:
        asset = inventory.get(asset_id)
        if not asset or asset.kind != "icon":
            raise NotFound(f"unavailable recipe icon: {asset_id}")
        return self.resolve(asset_id, inventory=inventory)

    def card_artwork(self, origins: tuple[Origin, ...], icon_ids: tuple[str, ...],
                     *, inventory: dict[str, Asset], dietary: Dietary,
                     region_labels: dict[str, str] | None = None,
                     ) -> tuple[tuple[LabeledImage, ...], tuple[LabeledImage, ...]]:
        flag_ids: dict[str, str] = {}
        for asset in inventory.values():
            if asset.kind == "flag":
                flag_ids.setdefault(flag_key(Path(asset.path).stem), asset.id)

        def find(asset_id: str | None) -> ResolvedImage | None:
            if asset_id is None:
                return None
            try:
                return self.resolve(asset_id, inventory=inventory)
            except NotFound:
                return None

        flags = []
        for origin in origins:
            if origin.country:
                country = origin.country
                flags.append(LabeledImage(country, find(flag_ids.get(flag_key(country)))))
            if origin.region:
                key = flag_key(f"{origin.country}_{origin.region}") if origin.country else None
                label = (region_labels or {}).get(origin.region, origin.region)
                flags.append(LabeledImage(label, find(flag_ids.get(key) if key else None)))

        automatic_ids = (asset.id for field, asset in dietary_badges(inventory).items() if getattr(dietary, field))
        icons = []
        for asset_id in dict.fromkeys((*icon_ids, *automatic_ids)):
            asset = inventory.get(asset_id)
            if asset is None or asset.kind != "icon":
                continue
            if asset.dietary_field and getattr(dietary, asset.dietary_field) is False:
                continue
            if image := find(asset_id):
                icons.append(LabeledImage(asset.label, image))
        return tuple(flags), tuple(icons)

    @staticmethod
    def find_asset(asset_id: str, inventory: dict[str, Asset]) -> Asset:
        if asset_id in inventory:
            return inventory[asset_id]
        for asset in inventory.values():
            portrait = asset.variants.get(PORTRAIT)
            if portrait is not None and Path(portrait.path).stem == asset_id:
                return asset
        raise NotFound(f"unresolved asset: {asset_id}")

    def resolve(self, asset_id: str, profile: str | None = None,
                *, inventory: dict[str, Asset] | None = None) -> ResolvedImage:
        asset = self.get(asset_id) if inventory is None else self.find_asset(asset_id, inventory)
        if asset.id != asset_id:
            profile = profile or PORTRAIT
        metadata = asset if profile is None else asset.variants.get(profile)
        if not metadata:
            raise NotFound(f"missing {profile} derivative for {asset_id}")
        if profile and not metadata.path.startswith("img/optimized/"):
            raise CookbookError(f"{profile} must resolve within img/optimized")
        if profile == PORTRAIT and metadata.width * 3 != metadata.height * 2 and not is_card_portrait(metadata):
            raise CookbookError(f"{asset_id}: portrait must fit the card frame or use the legacy 2:3 ratio")
        path = within(self.root, metadata.path)
        if not path.is_file():
            raise NotFound(f"missing asset file: {metadata.path}")
        data = read_bytes(path, MAX_IMAGE_BYTES)
        actual = inspect_image(data, metadata.path)
        if any(getattr(actual, k) != getattr(metadata, k) for k in ImageFile.model_fields):
            raise Conflict(f"asset bytes or dimensions changed: {metadata.path}")
        return ResolvedImage(metadata, data)

    def thumbnail(self, asset: Asset, *, inventory: dict[str, Asset], size: int = 320) -> bytes:
        try:
            source = self.resolve(asset.id, PORTRAIT if PORTRAIT in asset.variants else None, inventory=inventory)
        except NotFound:
            source = self.resolve(asset.id, inventory=inventory)
        with Image.open(BytesIO(source.content)) as image, BytesIO() as thumbnail:
            image.draft("RGB", (size, size))
            oriented = ImageOps.exif_transpose(image)
            oriented.thumbnail((size, size), Image.Resampling.LANCZOS)
            oriented.convert("RGBA").save(thumbnail, format="PNG")
            return thumbnail.getvalue()
