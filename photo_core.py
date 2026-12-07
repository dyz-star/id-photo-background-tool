"""Offline, deterministic solid-background replacement. No network or model."""
from __future__ import annotations

from collections import deque
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps


PRESETS_MM = {
    "一寸 25×35 mm": (25, 35),
    "二寸 35×49 mm": (35, 49),
    "小一寸 22×32 mm": (22, 32),
    "小二寸 33×48 mm": (33, 48),
}


def output_dimensions(spec, width="25", height="35", dpi="300"):
    resolution = int(dpi)
    if not 72 <= resolution <= 1200:
        raise ValueError("DPI 请填写 72 到 1200 之间的整数")
    if spec == "保留原比例 / 自动尺寸":
        return None, resolution
    if spec in PRESETS_MM:
        width, height = PRESETS_MM[spec]
    if spec == "自定义像素":
        w, h = int(width), int(height)
    else:
        mmw, mmh = float(width), float(height)
        if not (0 < mmw <= 500 and 0 < mmh <= 500):
            raise ValueError("毫米尺寸必须大于 0，且不超过 500 mm")
        w, h = round(mmw / 25.4 * resolution), round(mmh / 25.4 * resolution)
    if min(w, h) < 10 or max(w, h) > 12000 or w * h > 40_000_000:
        raise ValueError("输出尺寸须至少 10×10 像素，单边不超过 12000，总像素不超过 4000 万")
    return (w, h), resolution


def crop_box(size, target_size):
    w, h = size
    tw, th = target_size
    if w / h > tw / th:
        cw = h * tw / th
        return ((w-cw)/2, 0, (w+cw)/2, h)
    ch = w * th / tw
    return (0, (h-ch)/2, w, (h+ch)/2)


def apply_geometry(image, target_size=None, fill=(255,255,255), fit="居中裁切"):
    if target_size is None:
        return image.copy()
    if fit == "完整保留（留边）":
        photo = ImageOps.contain(image, target_size, Image.Resampling.LANCZOS)
        out = Image.new("RGB",target_size,tuple(fill))
        out.paste(photo,((target_size[0]-photo.width)//2,(target_size[1]-photo.height)//2))
        return out
    return image.resize(target_size,Image.Resampling.LANCZOS,box=crop_box(image.size,target_size))


def load_photo(path):
    with Image.open(path) as image:
        image = ImageOps.exif_transpose(image)
        if image.mode == "RGBA":
            base = Image.new("RGBA", image.size, "white")
            image = Image.alpha_composite(base, image)
        return image.convert("RGB")


def sample_background(image):
    small = image.copy()
    small.thumbnail((400, 400))
    a = np.asarray(small)
    h, w = a.shape[:2]
    n = max(2, min(h, w) // 30)
    samples = np.concatenate((a[:n].reshape(-1, 3), a[:h * 3 // 4, :n].reshape(-1, 3),
                              a[:h * 3 // 4, -n:].reshape(-1, 3)))
    bins = samples.astype(np.int32) // 24
    keys = bins[:, 0] * 121 + bins[:, 1] * 11 + bins[:, 2]
    values, counts = np.unique(keys, return_counts=True)
    dominant = samples[keys == values[np.argmax(counts)]]
    return tuple(int(x) for x in np.median(dominant, axis=0))


def border_connected(candidate):
    """Return only candidate pixels connected to an image border, by scanline fill."""
    h, w = candidate.shape
    seen = np.zeros_like(candidate, dtype=bool)
    seeds = deque()
    for y in (0, h - 1):
        row = candidate[y]
        starts = np.flatnonzero(row & np.r_[True, ~row[:-1]])
        seeds.extend((y, int(x)) for x in starts)
    for x in (0, w - 1):
        col = candidate[:, x]
        starts = np.flatnonzero(col & np.r_[True, ~col[:-1]])
        seeds.extend((int(y), x) for y in starts)
    while seeds:
        y, x = seeds.pop()
        if seen[y, x] or not candidate[y, x]:
            continue
        left = right = x
        while left > 0 and candidate[y, left - 1] and not seen[y, left - 1]:
            left -= 1
        while right + 1 < w and candidate[y, right + 1] and not seen[y, right + 1]:
            right += 1
        seen[y, left:right + 1] = True
        for ny in (y - 1, y + 1):
            if not 0 <= ny < h:
                continue
            span = candidate[ny, left:right + 1] & ~seen[ny, left:right + 1]
            starts = np.flatnonzero(span & np.r_[True, ~span[:-1]])
            seeds.extend((ny, left + int(i)) for i in starts)
    return seen


def replace_background(image, source, target=(255, 255, 255), tolerance=68,
                       edge=2, strokes=()):
    """Keep foreground pixels intact; infer a local matte at chroma-key edges.

    Strokes contain normalized (x, y, radius, mode), where mode is keep/remove.
    There is no face detection, face reconstruction, skin retouching, or upload.
    """
    image = image.convert("RGB")
    small = image.copy()
    small.thumbnail((1500, 1500), Image.Resampling.LANCZOS)
    source = np.asarray(source, dtype=np.float32)
    target = np.asarray(target, dtype=np.float32)
    a = np.asarray(small, dtype=np.float32)
    if float(np.max(source) - np.min(source)) >= 35:
        # A studio backdrop often gets lighter at the bottom. Compare chroma
        # separately so a lighting gradient is not left behind as blue patches.
        mean = a.mean(axis=2, keepdims=True)
        source_mean = source.mean()
        chroma_delta = (a - mean) - (source - source_mean)
        distance = np.sqrt(np.sum(chroma_delta ** 2, axis=2) +
                           .08 * (mean[:, :, 0] - source_mean) ** 2)
    else:
        distance = np.sqrt(np.sum((a - source) ** 2, axis=2))
    region = border_connected(distance <= float(tolerance))
    mask = Image.fromarray(region.astype(np.uint8) * 255)
    if mask.size != image.size:
        mask = mask.resize(image.size, Image.Resampling.LANCZOS)
    rgb = np.asarray(image, dtype=np.float32)
    if edge > 0:
        radius = max(1, int(round(edge * max(image.size) / 1000)))
        radius = min(radius, 12)
        inner = np.asarray(mask.filter(ImageFilter.MinFilter(2 * radius + 1)), dtype=np.float32) / 255
        outer = np.asarray(mask.filter(ImageFilter.MaxFilter(2 * radius + 1)), dtype=np.float32) / 255
        dominant = int(np.argmax(source))
        others = [i for i in range(3) if i != dominant]
        saturation = float(source[dominant] - max(source[others]))
        if saturation >= 22:
            # Edge unmixing removes blue/red spill from hair and white clothes.
            fraction = (rgb[:, :, dominant] - np.maximum(rgb[:, :, others[0]], rgb[:, :, others[1]])) / saturation
            fraction = np.clip(fraction, 0, 1)
        else:
            fraction = np.asarray(mask.filter(ImageFilter.GaussianBlur(max(0.5, radius / 2))), dtype=np.float32) / 255
        matte = inner + (outer - inner) * fraction
    else:
        matte = np.asarray(mask, dtype=np.float32) / 255
    # C = (1-t)F + tB; replace B without re-generating F.
    result = np.clip(rgb + matte[:, :, None] * (target - source), 0, 255)
    result[matte >= 0.995] = target
    if strokes:
        override = Image.new("L", image.size, 0)
        draw = ImageDraw.Draw(override)
        w, h = image.size
        for x, y, radius, mode in strokes:
            px, py, r = x * w, y * h, radius * max(w, h)
            draw.ellipse((px-r, py-r, px+r, py+r), fill=1 if mode == "keep" else 2)
        override = np.asarray(override)
        result[override == 1] = rgb[override == 1]
        result[override == 2] = target
    return Image.fromarray(np.rint(result).astype(np.uint8)), float(region.mean())


def _encode(image, fmt, quality, dpi):
    buffer = BytesIO()
    if fmt == "JPEG":
        try:
            image.save(buffer,"JPEG",quality=quality,optimize=True,
                       progressive=True,subsampling=0,dpi=(dpi,dpi))
        except OSError:
            # Some libjpeg versions need a larger-than-estimated buffer for
            # noisy 4:4:4 progressive images. Streaming baseline is reliable.
            buffer = BytesIO()
            image.save(buffer,"JPEG",quality=quality,optimize=False,
                       progressive=False,subsampling=0,dpi=(dpi,dpi))
    elif fmt == "PNG":
        image.save(buffer,"PNG",compress_level=9,dpi=(dpi,dpi))
    elif fmt == "WEBP":
        exif = Image.Exif()
        exif[282],exif[283],exif[296] = dpi,dpi,2
        image.save(buffer,"WEBP",quality=quality,method=4,exif=exif)
    else:
        raise ValueError("不支持的图片格式")
    return buffer.getvalue()


def encode_photo(image, fmt="JPEG", max_bytes=1_000_000, allow_resize=True, dpi=300):
    """Honor fixed pixel dimensions; never silently shrink an exact-size photo."""
    fmt = {"JPG":"JPEG","JPEG":"JPEG","PNG":"PNG","WEBP":"WEBP","WebP":"WEBP"}.get(fmt)
    if fmt is None:
        raise ValueError("请选择 JPG、PNG 或 WebP")
    if max_bytes and max_bytes < 10_000:
        raise ValueError("文件大小上限至少为 10 KB")
    image = image.convert("RGB")
    if fmt == "PNG":
        data = _encode(image,fmt,97,dpi)
        if max_bytes and len(data) >= max_bytes:
            raise ValueError(f"当前 PNG 为 {len(data)/1000:.1f} KB，超过限制。PNG 使用无损保存；请改用 JPG/WebP、较小尺寸，或选择不限文件大小。")
        return data,image.size,None
    if not max_bytes:
        return _encode(image,fmt,97,dpi),image.size,97
    for _ in range(16):
        best = None
        low, high = (40 if fmt == "JPEG" else 25),97
        while low <= high:
            quality = (low + high) // 2
            data = _encode(image,fmt,quality,dpi)
            if len(data) < max_bytes:
                best = (data, image.size, quality)
                low = quality + 1
            else:
                high = quality - 1
        if best is not None:
            return best
        if not allow_resize:
            raise ValueError("在指定的精确尺寸下无法达到文件大小限制。请选择 WebP、提高文件大小上限，或减小输出尺寸。")
        image = image.resize((max(1, round(image.width * .85)),
                              max(1, round(image.height * .85))), Image.Resampling.LANCZOS)
    raise ValueError("无法在大小限制内导出，请提高上限")


def encode_jpeg(image, max_bytes=1_000_000, max_side=0):
    if max_side and max(image.size) > max_side:
        image = ImageOps.contain(image,(max_side,max_side),Image.Resampling.LANCZOS)
    return encode_photo(image,"JPEG",max_bytes)


def save_jpeg(image, path, max_bytes=1_000_000, max_side=0):
    data, size, quality = encode_jpeg(image, max_bytes, max_side)
    Path(path).write_bytes(data)
    return {"path": str(path), "bytes": len(data), "width": size[0],
            "height": size[1], "quality": quality}


def save_photo(image,path,fmt="JPG",max_bytes=1_000_000,target_size=None,dpi=300,
               fit="居中裁切",fill=(255,255,255)):
    image = apply_geometry(image,target_size,fill,fit)
    data,size,quality = encode_photo(image,fmt,max_bytes,allow_resize=target_size is None,dpi=dpi)
    Path(path).write_bytes(data)
    return {"path":str(path),"bytes":len(data),"width":size[0],"height":size[1],
            "quality":quality,"format":fmt,"dpi":dpi}
