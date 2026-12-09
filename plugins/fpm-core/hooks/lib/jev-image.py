"""jev-image.py — Jev 이미지 입력 공용 전처리 (prj3#Issue1145)

⚠️ 글로벌 SCAR 변경 가드 (Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.
설계: _doc_arch/selection-arch.md §이미지·Box · 사용처: sh/jev-box.py(/jev-box) · hooks/lib/selection.py judge(image 선언 kind)

한 곳에 둔 이유 — 이미지 한도(변 280~1568px · 총 픽셀)·EXIF·알파 처리가 호출 경로마다 갈라지면 한쪽만 400 이 난다(판정 단일 지점).
⚠️ 이미지는 텍스트처럼 비밀 패턴을 가릴 수 없다 — 호출자가 «보내도 되는 이미지인가» 를 책임진다(`refuse_reason` 은 최소 차단선).
"""
import base64
import io
import os

IMAGE_HEADER = {"TypeSafe-Danger-Zone-Images": "true"}
SIDE_MIN, SIDE_MAX, PIXELS_MAX = 280, 1568, 2458624     # 공식 이미지 한도(2026-10-20 docs.typesafe.ai/images)

# 비밀이 담기는 자리 — 이미지 판정에 넘기지 않는다(최소 차단선. 화면 캡처 안의 비밀까지 가려내지는 못한다)
_DENY_DIR_PARTS = (".ssh", ".gnupg", "_token", "_pass", ".aws", ".config/gcloud")


def refuse_reason(path):
    """보내면 안 되는 경로면 사유, 아니면 None."""
    real = os.path.realpath(os.path.expanduser(str(path)))
    parts = real.replace("\\", "/")
    for d in _DENY_DIR_PARTS:
        if f"/{d}/" in parts or parts.endswith(f"/{d}"):
            return f"secret_path:{d}"
    return None


def _pil():
    try:
        from PIL import Image, ImageDraw, ImageOps
    except ImportError:
        raise SystemExit("Pillow 가 필요하다: python3 -m pip install pillow")
    return Image, ImageDraw, ImageOps


def prepare(path):
    """원본 → (보낼 PNG 바이트, 변환 정보, 원본 이미지). 변환 정보 = 보낸 캔버스 크기·그 안 실제 내용 크기·원본 크기.

    EXIF 회전을 픽셀에 적용(API 는 EXIF 를 무시한다) · 알파는 흰 바탕에 합성 · 긴 변 1568·총 픽셀 상한으로 축소 · 280 미만이면
    확대하고, 그래도 한 변이 모자라면(극단 비율) 흰 여백을 오른쪽·아래에 붙인다 — 좌표는 convert 에서 되돌린다."""
    Image, _, ImageOps = _pil()
    orig = Image.open(path)
    orig.load()
    orig = ImageOps.exif_transpose(orig)
    W, H = orig.size
    rgb = orig.convert("RGBA") if orig.mode in ("RGBA", "LA", "P") else orig.convert("RGB")
    if rgb.mode == "RGBA":
        base = Image.new("RGB", rgb.size, (255, 255, 255))
        base.paste(rgb, mask=rgb.split()[3])
        rgb = base
    scale = 1.0
    if max(W, H) > SIDE_MAX:
        scale = SIDE_MAX / max(W, H)
    if W * H * scale * scale > PIXELS_MAX:
        scale = min(scale, (PIXELS_MAX / (W * H)) ** 0.5)
    if min(W, H) * scale < SIDE_MIN:        # 짧은 변이 모자라면 긴 변 상한 안에서 확대 — 그래도 모자라면 아래에서 여백
        scale = min(SIDE_MIN / min(W, H), SIDE_MAX / max(W, H))
    w, h = max(1, int(W * scale)), max(1, int(H * scale))
    if (w, h) != (W, H):
        rgb = rgb.resize((w, h), Image.LANCZOS)
    cw, ch = max(w, SIDE_MIN), max(h, SIDE_MIN)
    if (cw, ch) != (w, h):
        canvas = Image.new("RGB", (cw, ch), (255, 255, 255))
        canvas.paste(rgb, (0, 0))
        rgb = canvas
    buf = io.BytesIO()
    rgb.save(buf, format="PNG")
    return buf.getvalue(), {"canvas": (cw, ch), "content": (w, h), "orig": (W, H)}, orig


def asset_request(png):
    """요청 조각 — (state 의 자산 id, assets). 호출자가 state/questions 를 채운다."""
    return "img", {"img": {"type": "image", "data_base64": base64.b64encode(png).decode("ascii"), "format": "png"}}
