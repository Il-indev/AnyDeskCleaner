import math
from pathlib import Path
from PIL import Image, ImageDraw


def draw_icon_frame(size: int) -> Image.Image:
    # Тёмный графитовый фон с мягким скруглением
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = max(1, int(size * 0.06))
    radius = max(4, int(size * 0.22))
    draw.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=radius,
        fill=(24, 26, 31, 255),
        outline=(68, 74, 86, 255),
        width=max(1, int(size * 0.025)),
    )

    # Минималистичная дуга очистки/обновления + стрелка
    cx, cy = size / 2.0, size / 2.0
    r = size * 0.27
    stroke = max(2, int(size * 0.085))
    bbox = [cx - r, cy - r, cx + r, cy + r]

    # Рисуем дугу примерно на 285 градусов
    draw.arc(bbox, start=-45, end=240, fill=(235, 240, 248, 255), width=stroke)

    # Небольшой акцентный узел в центре
    dot_r = max(2, int(size * 0.065))
    draw.ellipse(
        [cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r],
        fill=(229, 72, 77, 255),
    )

    # Наконечник стрелки на конце дуги (угол -45 град)
    ang = math.radians(-45)
    tip_x = cx + r * math.cos(ang)
    tip_y = cy + r * math.sin(ang)

    # Касательная к окружности в точке tip
    tx = -math.sin(ang)
    ty = math.cos(ang)
    # Нормаль наружу/внутрь
    nx = math.cos(ang)
    ny = math.sin(ang)

    head_len = size * 0.14
    head_w = size * 0.095

    p1 = (tip_x + tx * (head_len * 0.45), tip_y + ty * (head_len * 0.45))
    p2 = (tip_x - tx * (head_len * 0.55) + nx * head_w, tip_y - ty * (head_len * 0.55) + ny * head_w)
    p3 = (tip_x - tx * (head_len * 0.55) - nx * head_w, tip_y - ty * (head_len * 0.55) - ny * head_w)

    draw.polygon([p1, p2, p3], fill=(235, 240, 248, 255))
    return img


def main() -> None:
    sizes = [256, 128, 64, 48, 32, 16]
    frames = [draw_icon_frame(s) for s in sizes]
    out_path = Path(__file__).resolve().parent / "icon.ico"
    frames[0].save(
        out_path,
        format="ICO",
        sizes=[(s, s) for s in sizes],
        append_images=frames[1:],
    )
    print(f"Иконка сохранена: {out_path}")


if __name__ == "__main__":
    main()