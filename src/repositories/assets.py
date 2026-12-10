from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import re
from typing import Literal
from unicodedata import normalize

import pycountry
from filelock import FileLock
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import Field

from src.models.recipe import Conflict, CookbookError, Dietary, NotFound, Origin, Record
from src.repositories.files import atomic_write, digest, filename_slug, json_bytes, read_bytes, read_json, within

MAX_IMAGE_BYTES = 32 * 1024 * 1024
MAX_PIXELS = 24_000_000
PORTRAIT = "portrait-v1"
DIETARY_ICON_PATHS = {
    "vegetarian": "img/optimized/icons/vegetarian.png",
    "vegan": "img/optimized/icons/vegan.png",
    "gluten_free": "img/optimized/icons/gluten-free.png",
    "dairy_free": "img/optimized/icons/dairy-free.png",
}
DIETARY_ICON_FIELDS = {path: field for field, path in DIETARY_ICON_PATHS.items()}
ICONS_DIRECTORY = "img/optimized/icons"
FLAGS_DIRECTORY = "img/optimized/flags"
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


@lru_cache(maxsize=8)
def _read_inventory(path: Path, _version: tuple[int, ...]) -> dict[str, Asset]:
    manifest = Manifest.model_validate(read_json(path))
    assets = {asset.id: asset for asset in manifest.assets}
    if len(assets) != len(manifest.assets):
        raise CookbookError("duplicate asset IDs in manifest")
    return assets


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


def inspect_image(data: bytes, path: str) -> ImageFile:
    if len(data) > MAX_IMAGE_BYTES:
        raise CookbookError(f"image exceeds the {MAX_IMAGE_BYTES}-byte limit: {path}")
    try:
        with Image.open(BytesIO(data)) as im:
            if im.format not in ("PNG", "JPEG") or im.width * im.height > MAX_PIXELS:
                raise CookbookError(f"choose a PNG or JPEG with at most {MAX_PIXELS:,} pixels: {path}")
            im.verify()
            return ImageFile(path=path, sha256=digest(data), media_type=Image.MIME[im.format],
                             width=im.width, height=im.height, byte_size=len(data))
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError) as exc:
        raise CookbookError(f"invalid or unreadable image: {path}") from exc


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


class AssetStore:
    def __init__(self, root: Path):
        self.root = root
        self.manifest_path = root / "manifest.json"

    def registered_inventory(self) -> dict[str, Asset]:
        try:
            stat = self.manifest_path.stat()
        except FileNotFoundError:
            return {}
        version = stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, stat.st_ino
        return _read_inventory(self.manifest_path, version).copy()

    def inventory(self) -> dict[str, Asset]:
        return self._include_local_artwork(self.registered_inventory())

    def _include_local_artwork(self, registered: dict[str, Asset]) -> dict[str, Asset]:
        assets = registered.copy()
        registered_paths = {Path(asset.path) for asset in registered.values()}
        for kind, directory in (("icon", ICONS_DIRECTORY), ("flag", FLAGS_DIRECTORY)):
            for path in sorted(within(self.root, directory).glob("*")):
                relative = f"{directory}/{path.name}"
                if path.suffix.casefold() not in {".png", ".jpg", ".jpeg"} or Path(relative) in registered_paths:
                    continue
                try:
                    image = inspect_image(read_bytes(within(self.root, relative), MAX_IMAGE_BYTES), relative)
                except (CookbookError, OSError):
                    # A dropped file can be incomplete while it is being copied.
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
        inspect_image(data, "upload")
        variant, encoded = _portrait(data, "preview.jpg", focus, crop_box)
        return ResolvedImage(variant, encoded)

    def import_photo(
        self, data: bytes, label: str, focus: str, crop_box: tuple[int, int, int, int] | None, *,
        rights: str | None, attribution: str | None,
    ) -> Asset:
        original = inspect_image(data, "upload")
        ext = "jpg" if original.media_type == "image/jpeg" else "png"
        prefix = filename_slug(label, fallback="photo")[:60]
        original = original.model_copy(update={"path": f"img/original/{prefix}--{original.sha256}.{ext}"})
        return self._register_portrait(original, data, focus, crop_box, imported=True,
                                       rights=rights, attribution=attribution)

    def _register_portrait(
        self, original: ImageFile, data: bytes, focus: str, crop_box: tuple[int, int, int, int] | None, *,
        imported: bool = False, rights: str | None = None, attribution: str | None = None,
    ) -> Asset:
        asset_id = "img-" + original.sha256
        stem = Path(original.path).stem
        label = filename_slug(stem.rsplit("--", 1)[0] if imported else stem, fallback="photo")
        legacy_path = f"img/optimized/{asset_id}-{PORTRAIT}-{focus}.jpg"
        portrait_path = f"img/optimized/{label}--{asset_id}-{PORTRAIT}-{focus}.jpg"
        variant, encoded = _portrait(data, portrait_path, focus, crop_box)

        self.root.mkdir(parents=True, exist_ok=True)
        with FileLock(self.root / ".manifest.lock", timeout=10):
            inventory = self.registered_inventory()
            existing = inventory.get(asset_id)
            variants = dict(existing.variants) if existing else {}
            previous_portrait = variants.get(PORTRAIT)
            if imported and previous_portrait is not None and previous_portrait.sha256 == variant.sha256:
                variant = previous_portrait
            if (previous_portrait is not None and previous_portrait != variant
                    and not (previous_portrait.path == legacy_path
                             and (crop_box is not None or previous_portrait.sha256 == variant.sha256))):
                raise Conflict(f"asset already has a different {PORTRAIT} crop")
            variants[PORTRAIT] = variant
            previous = existing.document() if existing else {
                **original.document(), "id": asset_id, "rights": rights, "attribution": attribution}
            if not within(self.root, previous["path"]).is_file():
                previous["path"] = original.path
            if imported:
                self._write_image(previous["path"], original.sha256, data)
            self._write_image(variant.path, variant.sha256, encoded)
            asset = Asset.model_validate({**previous, "variants": variants})
            inventory[asset_id] = asset
            self._write_inventory(inventory)
            return asset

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
        with FileLock(self.root / ".manifest.lock", timeout=10):
            inventory = self.registered_inventory()
            for existing in self._include_local_artwork(inventory).values():
                if existing.kind != kind:
                    continue
                if kind == "flag" and flag_key(Path(existing.path).stem) != target:
                    continue
                if existing.sha256 == image.sha256:
                    self._write_image(existing.path, image.sha256, data)
                    if existing.id not in inventory:
                        existing = existing.model_copy(update={"rights": rights, "attribution": attribution})
                        inventory[existing.id] = existing
                        self._write_inventory(inventory)
                    return existing
                if kind == "flag":
                    place = ", ".join(part for part in (origin.country, origin.region) if part)
                    raise Conflict(f"A different flag is registered for {place}.")
            self._write_image(relative, image.sha256, data)
            asset = Asset.model_validate({**image.document(), "path": relative, "id": asset_id,
                                          "rights": rights, "attribution": attribution, "variants": {}})
            inventory[asset_id] = asset
            self._write_inventory(inventory)
            return asset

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
        if inventory is None:
            inventory = self.inventory()
        asset = self.find_asset(asset_id, inventory)
        if asset.id != asset_id:
            profile = profile or PORTRAIT
        metadata = asset if profile is None else asset.variants.get(profile)
        if not metadata:
            raise NotFound(f"missing {profile} derivative for {asset_id}")
        if profile and not metadata.path.startswith("img/optimized/"):
            raise CookbookError(f"{profile} must resolve within img/optimized")
        if profile == PORTRAIT and metadata.width * 3 != metadata.height * 2:
            raise CookbookError(f"{asset_id}: portrait must be 2:3")
        path = within(self.root, metadata.path)
        if not path.is_file():
            raise NotFound(f"missing asset file: {metadata.path}")
        data = read_bytes(path, MAX_IMAGE_BYTES)
        actual = inspect_image(data, metadata.path)
        if any(getattr(actual, k) != getattr(metadata, k) for k in ImageFile.model_fields):
            raise Conflict(f"asset bytes or dimensions changed: {metadata.path}")
        return ResolvedImage(metadata, data)

    def thumbnail(self, asset: Asset, *, inventory: dict[str, Asset]) -> bytes:
        try:
            source = self.resolve(asset.id, PORTRAIT if PORTRAIT in asset.variants else None, inventory=inventory)
        except NotFound:
            source = self.resolve(asset.id, inventory=inventory)
        with Image.open(BytesIO(source.content)) as image, BytesIO() as thumbnail:
            oriented = ImageOps.exif_transpose(image)
            oriented.thumbnail((320, 320), Image.Resampling.LANCZOS)
            oriented.convert("RGBA").save(thumbnail, format="PNG")
            return thumbnail.getvalue()
