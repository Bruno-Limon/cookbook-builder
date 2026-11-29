from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Literal

from filelock import FileLock
from PIL import Image, ImageOps
from pydantic import Field

from src.models.recipe import Conflict, CookbookError, NotFound, Record
from src.repositories.files import atomic_write, digest, json_bytes, read_bytes, read_json, within

MAX_IMAGE_BYTES = 32 * 1024 * 1024
MAX_PIXELS = 24_000_000
PORTRAIT = "portrait-v1"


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


def inspect_image(data: bytes, path: str) -> ImageFile:
    with Image.open(BytesIO(data)) as im:
        if im.format not in ("PNG", "JPEG") or im.width * im.height > MAX_PIXELS:
            raise CookbookError(f"unsupported format or too many pixels: {path}")
        im.verify()
        return ImageFile(path=path, sha256=digest(data), media_type=Image.MIME[im.format],
                         width=im.width, height=im.height, byte_size=len(data))


def _portrait(data: bytes, asset_id: str, focus: str) -> tuple[ImageFile, bytes]:
    """Crop at native resolution first. Encoded derivatives contain no source EXIF."""
    centering = {"left": 0.0, "center": 0.5, "right": 1.0}
    if focus not in centering:
        raise CookbookError("choose a crop focus of left, center or right")
    with Image.open(BytesIO(data)) as im:
        oriented = ImageOps.exif_transpose(im)
        unit = min(400, oriented.width // 2, oriented.height // 3)
        if not unit:
            raise CookbookError("photo is too small for a 2:3 portrait")
        result = ImageOps.fit(oriented.convert("RGB"), (2 * unit, 3 * unit), Image.Resampling.LANCZOS,
                              centering=(centering[focus], 0.5))
        result.info.clear()
        buffer = BytesIO()
        result.save(buffer, format="JPEG", quality=91, subsampling=0, optimize=True)
    encoded = buffer.getvalue()
    return inspect_image(encoded, f"img/optimized/{asset_id}-{PORTRAIT}-{focus}.jpg"), encoded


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

    def optimize_photo(self, relative: str, focus: str = "center") -> str:
        """Register an original and write its print portrait before publishing the manifest."""
        if not relative.startswith("img/") or relative.split("/")[1].lower() in {
                "optimized", "thumbnails"}:
            raise CookbookError("select an original photo under assets/img")
        data = read_bytes(within(self.root, relative), MAX_IMAGE_BYTES)
        original = inspect_image(data, relative)
        asset_id = "img-" + original.sha256
        variant, encoded = _portrait(data, asset_id, focus)

        with FileLock(self.root / ".manifest.lock", timeout=10):
            inventory = self.inventory()
            existing = inventory.get(asset_id)
            variants = dict(existing.variants) if existing else {}
            if PORTRAIT in variants and variants[PORTRAIT] != variant:
                raise Conflict(f"asset already has a different {PORTRAIT} crop")
            variants[PORTRAIT] = variant
            previous = existing.document() if existing else {
                **original.document(), "id": asset_id, "rights": None, "attribution": None}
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

    def resolve(self, asset_id: str, profile: str | None = None) -> ResolvedImage:
        asset = self.inventory().get(asset_id)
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
