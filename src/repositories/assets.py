from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import re
from typing import Literal
from unicodedata import normalize

from filelock import FileLock
from PIL import Image, ImageOps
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


class Manifest(Record):
    schema_version: Literal[1]
    assets: tuple[Asset, ...]


@dataclass(frozen=True)
class ResolvedImage:
    metadata: ImageFile
    content: bytes


@dataclass(frozen=True)
class LabeledImage:
    label: str
    image: ResolvedImage | None


def _flag_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", normalize("NFKD", value).casefold())


def inspect_image(data: bytes, path: str) -> ImageFile:
    with Image.open(BytesIO(data)) as im:
        if im.format not in ("PNG", "JPEG") or im.width * im.height > MAX_PIXELS:
            raise CookbookError(f"unsupported format or too many pixels: {path}")
        im.verify()
        return ImageFile(path=path, sha256=digest(data), media_type=Image.MIME[im.format],
                         width=im.width, height=im.height, byte_size=len(data))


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

    def inventory(self) -> dict[str, Asset]:
        if not self.manifest_path.exists():
            return {}
        manifest = Manifest.model_validate(read_json(self.manifest_path))
        assets = {a.id: a for a in manifest.assets}
        if len(assets) != len(manifest.assets):
            raise CookbookError("duplicate asset IDs in manifest")
        return assets

    def optimize_photo(self, relative: str, focus: str = "center",
                       crop_box: tuple[int, int, int, int] | None = None) -> str:
        """Register an original and write its print portrait before publishing the manifest."""
        if not relative.startswith("img/") or relative.split("/")[1].lower() in {
                "optimized", "thumbnails"}:
            raise CookbookError("select an original photo under assets/img")
        data = read_bytes(within(self.root, relative), MAX_IMAGE_BYTES)
        original = inspect_image(data, relative)
        asset_id = "img-" + original.sha256
        label = filename_slug(Path(relative).stem, fallback="photo")
        legacy_path = f"img/optimized/{asset_id}-{PORTRAIT}-{focus}.jpg"
        portrait_path = f"img/optimized/{label}--{asset_id}-{PORTRAIT}-{focus}.jpg"
        variant, encoded = _portrait(data, portrait_path, focus, crop_box)

        with FileLock(self.root / ".manifest.lock", timeout=10):
            inventory = self.inventory()
            existing = inventory.get(asset_id)
            variants = dict(existing.variants) if existing else {}
            previous_portrait = variants.get(PORTRAIT)
            if (previous_portrait is not None and previous_portrait != variant
                    and not (previous_portrait.path == legacy_path
                             and (crop_box is not None or previous_portrait.sha256 == variant.sha256))):
                raise Conflict(f"asset already has a different {PORTRAIT} crop")
            variants[PORTRAIT] = variant
            previous = existing.document() if existing else {
                **original.document(), "id": asset_id, "rights": None, "attribution": None}
            if not within(self.root, previous["path"]).is_file():
                previous["path"] = relative
            inventory[asset_id] = Asset.model_validate({**previous, "variants": variants})

            path = within(self.root, variant.path)
            if path.exists():
                if digest(read_bytes(path, MAX_IMAGE_BYTES)) != variant.sha256:
                    raise Conflict(f"existing asset has different bytes: {path.name}")
            else:
                atomic_write(path, encoded)
            atomic_write(self.manifest_path, json_bytes({
                "schema_version": 1, "assets": [inventory[k].document() for k in sorted(inventory)]}))
        return asset_id

    def card_symbols(self, origins: tuple[Origin, ...], symbol_ids: tuple[str, ...],
                     *, inventory: dict[str, Asset], dietary: Dietary | None = None,
                     region_labels: dict[str, str] | None = None,
                     ) -> tuple[tuple[LabeledImage, ...], tuple[LabeledImage, ...]]:
        flag_ids = {_flag_key(Path(a.path).stem): a.id for a in inventory.values()
                    if Path(a.path).parent.as_posix() == "img/optimized/flags"}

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
                flags.append(LabeledImage(country, find(flag_ids.get(_flag_key(country)))))
            if origin.region:
                key = _flag_key(f"{origin.country}_{origin.region}") if origin.country else None
                label = (region_labels or {}).get(origin.region, origin.region)
                flags.append(LabeledImage(label, find(flag_ids.get(key) if key else None)))

        if dietary is not None:
            registered = {asset.path: asset.id for asset in inventory.values()
                          if asset.path in DIETARY_ICON_PATHS.values()}
            for field, path in DIETARY_ICON_PATHS.items():
                icon_id = registered.get(path)
                if icon_id is None:
                    continue
                status = getattr(dietary, field)
                if status is True and icon_id not in symbol_ids:
                    symbol_ids = (*symbol_ids, icon_id)
                elif status is False or (status is None and field != "vegetarian"):
                    symbol_ids = tuple(asset_id for asset_id in symbol_ids if asset_id != icon_id)

        icons = []
        for asset_id in symbol_ids:
            asset = inventory.get(asset_id)
            if asset is not None and Path(asset.path).parent.as_posix() == "img/optimized/icons":
                image = find(asset_id)
                if image is not None:
                    name = re.sub(r"[-_]+", " ", Path(asset.path).stem)
                    icons.append(LabeledImage(name.capitalize(), image))
        return tuple(flags), tuple(icons)

    def resolve(self, asset_id: str, profile: str | None = None,
                *, inventory: dict[str, Asset] | None = None) -> ResolvedImage:
        if inventory is None:
            inventory = self.inventory()
        asset = inventory.get(asset_id)
        if asset is None:
            for candidate in inventory.values():
                portrait = candidate.variants.get(PORTRAIT)
                if portrait is not None and Path(portrait.path).stem == asset_id:
                    asset = candidate
                    profile = profile or PORTRAIT
                    break
        if asset is None:
            raise NotFound(f"unresolved asset: {asset_id}")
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
