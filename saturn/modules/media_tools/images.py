"""Images par lot avec PIL : conversion, réduction, filigrane. Jamais un original remplacé."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

FORMATS = {"png": ("PNG", ".png"), "jpeg": ("JPEG", ".jpg"), "webp": ("WEBP", ".webp")}
POSITIONS = ("bottom-right", "bottom-left", "top-right", "top-left", "center")
FONT_PATHS = ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf")


def free(folder: Path, stem: str, suffix: str) -> Path:
    for number in range(1, 1000):
        target = folder / (f"{stem}{suffix}" if number == 1 else f"{stem} ({number}){suffix}")
        if not target.exists():
            return target
    raise OSError("aucun nom libre")


def _open(path: Path) -> Image.Image:
    image = Image.open(path)
    return ImageOps.exif_transpose(image)  # une photo de téléphone garde son sens


def _save(image: Image.Image, target: Path, kind: str, quality: int) -> Path:
    pil_format, _suffix = FORMATS[kind]
    if pil_format == "JPEG" and image.mode not in ("RGB", "L"):
        background = Image.new("RGB", image.size, "#ffffff")
        background.paste(image, mask=image.convert("RGBA").split()[-1])
        image = background
    options = {"quality": quality, "optimize": True} if pil_format in ("JPEG", "WEBP") else {"optimize": True}
    image.save(target, pil_format, **options)
    return target


def convert(path: Path, kind: str, max_width: int = 0, quality: int = 85) -> Path:
    if kind not in FORMATS:
        raise ValueError(f"format inconnu : {kind}")
    with _open(path) as image:
        if max_width and image.width > max_width:
            image = image.resize((max_width, round(image.height * max_width / image.width)), Image.Resampling.LANCZOS)
        same = path.suffix.lower() in {".jpg", ".jpeg"} if kind == "jpeg" else path.suffix.lower() == FORMATS[kind][1]
        stem = f"{path.stem} réduite" if same or max_width else path.stem
        return _save(image, free(path.parent, stem, FORMATS[kind][1]), kind, quality)


def watermark(path: Path, text: str, position: str = "bottom-right", opacity: int = 160) -> Path:
    if not text.strip():
        raise ValueError("texte du filigrane vide")
    if position not in POSITIONS:
        raise ValueError(f"position inconnue : {position}")
    with _open(path) as source:
        image = source.convert("RGBA")
    size = max(14, image.width // 28)
    font_path = next((p for p in FONT_PATHS if Path(p).exists()), None)
    font = ImageFont.truetype(font_path, size) if font_path else ImageFont.load_default(size)
    layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    w, h, margin = right - left, bottom - top, size
    x = {"left": margin, "right": image.width - w - margin}.get(position.split("-")[-1], (image.width - w) // 2)
    y = {"top": margin, "bottom": image.height - h - margin}.get(position.split("-")[0], (image.height - h) // 2)
    draw.text((x - left, y - top), text, font=font, fill=(255, 255, 255, opacity), stroke_width=max(1, size // 14),
              stroke_fill=(0, 0, 0, opacity // 2))
    result = Image.alpha_composite(image, layer)
    kind = "jpeg" if path.suffix.lower() in {".jpg", ".jpeg"} else "webp" if path.suffix.lower() == ".webp" else "png"
    return _save(result, free(path.parent, f"{path.stem} filigrane", FORMATS[kind][1]), kind, 92)
