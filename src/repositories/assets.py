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
SYMBOL = "symbol-v1"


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


class AssetInput(Record):
    kind: Literal["photo", "symbol"]
    path: str
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    focus: Literal["left", "center", "right"] = "center"

    @property
    def asset_id(self) -> str:
        return "img-" + self.sha256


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


def optimize(data: bytes, item: AssetInput) -> tuple[ImageFile, bytes]:
    """Crop at native resolution first. Encoded derivatives contain no source EXIF."""
    with Image.open(BytesIO(data)) as im:
        oriented = ImageOps.exif_transpose(im)
        if item.kind == "photo":
            unit = min(400, oriented.width // 2, oriented.height // 3)
            if not unit:
                raise CookbookError("photo is too small for a 2:3 portrait")
            focus = {"left": 0.0, "center": 0.5, "right": 1.0}[item.focus]
            photo = oriented.convert("RGB")
            result = ImageOps.fit(photo, (2 * unit, 3 * unit), Image.Resampling.LANCZOS,
                                  centering=(focus, 0.5))
            filename = f"{item.asset_id}-{PORTRAIT}-{item.focus}.jpg"
            encoder = {"format": "JPEG", "quality": 91, "subsampling": 0, "optimize": True}
        else:
            result = oriented.convert("RGBA")
            result.thumbnail((160, 160), Image.Resampling.LANCZOS)
            filename = f"{item.asset_id}-{SYMBOL}.png"
            encoder = {"format": "PNG", "optimize": True}
        result.info.clear()
        buffer = BytesIO()
        result.save(buffer, **encoder)
    encoded = buffer.getvalue()
    return inspect_image(encoded, "img/optimized/" + filename), encoded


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

    def photo_candidates(self, slug: str) -> list[str]:
        if not slug:
            return []
        root = self.root / "img"
        return sorted(p.relative_to(self.root).as_posix() for p in root.rglob(slug + "*")
                      if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg"}
                      and (p.stem == slug or p.stem.startswith(slug + "-slide-"))
                      and p.relative_to(root).parts[0] not in {"optimized", "thumbnails", "source-symbols"})

    def photo_input(self, relative: str, focus: str) -> AssetInput:
        if not relative.startswith("img/") or relative.split("/")[1] in {"optimized", "thumbnails", "source-symbols"}:
            raise CookbookError("select an original photo under assets/img")
        data = read_bytes(within(self.root, relative), MAX_IMAGE_BYTES)
        original = inspect_image(data, relative)
        return AssetInput(kind="photo", path=relative, sha256=original.sha256, focus=focus)

    def install(self, inputs: tuple[AssetInput, ...], staged: Path) -> None:
        """Verify the whole input set before publishing its manifest, which is written last."""
        self.root.mkdir(parents=True, exist_ok=True)
        with FileLock(self.root / ".manifest.lock", timeout=10):
            inventory = self.inventory()
            pending: dict[Path, bytes] = {}
            for spec in inputs:
                if spec.kind == "symbol" and spec.path != f"symbol-{spec.sha256}.png":
                    raise CookbookError("invalid staged symbol filename")
                origin = self.root if spec.kind == "photo" else staged
                data = read_bytes(within(origin, spec.path), MAX_IMAGE_BYTES)
                if digest(data) != spec.sha256:
                    raise Conflict(f"source asset changed after staging: {spec.path}")
                relative = spec.path if spec.kind == "photo" else "img/source-symbols/" + spec.path
                original = inspect_image(data, relative)
                variant, encoded = optimize(data, spec)
                profile = PORTRAIT if spec.kind == "photo" else SYMBOL
                existing = inventory.get(spec.asset_id)
                variants = dict(existing.variants) if existing else {}
                if profile in variants and variants[profile] != variant:
                    raise Conflict(f"asset already has a different {profile} crop")
                variants[profile] = variant
                previous = existing.document() if existing else {
                    **original.document(), "id": spec.asset_id, "rights": None, "attribution": None}
                inventory[spec.asset_id] = Asset.model_validate({**previous, "variants": variants})
                if spec.kind == "symbol":
                    pending[within(self.root, relative)] = data
                pending[within(self.root, variant.path)] = encoded
            for path, content in pending.items():
                if path.exists() and digest(read_bytes(path, MAX_IMAGE_BYTES)) != digest(content):
                    raise Conflict(f"existing asset has different bytes: {path.name}")
            for path, content in pending.items():
                if not path.exists():
                    atomic_write(path, content)
            atomic_write(self.manifest_path, json_bytes({
                "schema_version": 1, "assets": [inventory[k].document() for k in sorted(inventory)]}))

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
