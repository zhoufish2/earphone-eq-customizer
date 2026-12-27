"""Generate a crisp Sony WH-1000XM3 matte-black & champagne-gold app icon (.ico)."""

from pathlib import Path
from PIL import Image, ImageDraw


def generate_icon(output_path: Path) -> None:
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Rounded dark obsidian tile
    margin = 14
    draw.rounded_rectangle(
        [margin, margin, size - margin, size - margin],
        radius=54,
        fill=(18, 21, 28, 255),
        outline=(212, 175, 106, 220),
        width=6,
    )

    # Subtle inner ring
    draw.rounded_rectangle(
        [margin + 12, margin + 12, size - margin - 12, size - margin - 12],
        radius=44,
        outline=(44, 50, 64, 180),
        width=2,
    )

    # Equalizer bars inside (matching the signature XM3 curve!)
    bars = [
        (56, 152, 74, 198, (212, 175, 106, 255)),
        (86, 130, 104, 198, (186, 150, 88, 255)),
        (116, 166, 134, 198, (96, 146, 214, 255)),  # Mid-bass cut accent
        (146, 98, 164, 198, (232, 196, 124, 255)),
        (176, 76, 194, 198, (245, 212, 142, 255)),
    ]
    for x0, y0, x1, y1, color in bars:
        draw.rounded_rectangle([x0, y0, x1, y1], radius=9, fill=color)

    # Top glowing gold dot / headphone arc hint
    draw.arc([58, 42, 198, 152], start=200, end=340, fill=(212, 175, 106, 190), width=7)

    img.save(
        output_path,
        format="ICO",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
    )


if __name__ == "__main__":
    out = Path(__file__).parent / "app_icon.ico"
    generate_icon(out)
    print(f"Generated icon: {out}")
