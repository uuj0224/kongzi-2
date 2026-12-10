"""按入选原句临时生成三格连环画，返回图片后即释放。"""

import base64
import json
import os
from typing import Annotated

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, StringConstraints


router = APIRouter()
MAX_IMAGE_BYTES = 12 * 1024 * 1024
MAX_BASE64_CHARS = 4 * ((MAX_IMAGE_BYTES + 2) // 3)
MAX_RESPONSE_BYTES = MAX_BASE64_CHARS + 256 * 1024


class ComicRequest(BaseModel):
    passage_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    quote: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=240)]


def image_key():
    return os.getenv("COMIC_IMAGE_API_KEY", "").strip()


def image_data_uri(payload):
    try:
        encoded = payload["data"][0]["b64_json"]
        if not isinstance(encoded, str) or len(encoded) > MAX_BASE64_CHARS:
            raise ValueError
        raw = base64.b64decode(encoded, validate=True)
        if raw.startswith(b"\x89PNG\r\n\x1a\n"):
            mime = "image/png"
        elif raw.startswith(b"\xff\xd8\xff"):
            mime = "image/jpeg"
        elif raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
            mime = "image/webp"
        else:
            raise ValueError
        return f"data:{mime};base64,{encoded}"
    except (TypeError, KeyError, IndexError, ValueError):
        raise HTTPException(502, "画师返回的画幅无法读取，请再试一次。") from None


async def generate_image(passage, quote, key):
    prompt = (
        "创作一幅横向三格中国连环画。纸本淡彩，清晰的墨线，人物装束与画风前后一致。"
        "严格依据下方原文的事件、人物关系、地点和动作来组织三格分镜。"
        "从左到右画出原文中可确认的起因、行动和结果；原文没有交代的细节只能做克制的环境补足，不能新增历史人物、对白、事件或现代物件。"
        "如果原文是格言或议论，不要伪造它的历史发生现场，使用含义相符的日常化象征场景，并保持这是视觉演绎。"
        "读者应能仅凭人物动作、表情和环境看懂这句古文在生活中的含义。"
        "这是以经典为灵感的虚构画面，不代表史实复原。画内保留三幅画的分格，不画任何文字、题签、印章或对白。"
        f"选句出自《{passage['book']}》{passage['chapter']}。本次只画这一句：{quote}。"
        f"必须先理解这段原文的上下文，再决定分镜：{passage['text'][:1200]}"
    )
    base = os.getenv("COMIC_IMAGE_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
    model = os.getenv("COMIC_IMAGE_MODEL", "gpt-image-1").strip()
    size = os.getenv("COMIC_IMAGE_SIZE", "1536x1024").strip()
    body = {"model": model, "size": size, "n": 1, "prompt": prompt}
    # GPT Image 已默认返回 b64_json，不接受 response_format 参数。
    if not model.startswith("gpt-image"):
        body["response_format"] = "b64_json"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=10)) as client:
            async with client.stream(
                "POST", f"{base}/images/generations", json=body,
                headers={"Authorization": f"Bearer {key}"},
            ) as upstream:
                upstream.raise_for_status()
                content = bytearray()
                async for chunk in upstream.aiter_bytes():
                    if len(content) + len(chunk) > MAX_RESPONSE_BYTES:
                        raise HTTPException(502, "画幅过大，请调整画幅尺寸后重试。")
                    content.extend(chunk)
        return image_data_uri(json.loads(content))
    except httpx.TimeoutException:
        raise HTTPException(504, "绘制用时较长，请稍后重试。") from None
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 429:
            raise HTTPException(429, "画师正在忙，请稍后再试。") from None
        raise HTTPException(502, "绘图服务暂时无法完成画作，请稍后重试。") from None
    except (httpx.RequestError, httpx.InvalidURL, ValueError):
        raise HTTPException(502, "绘图服务暂时无法响应，请稍后重试。") from None


@router.post("/api/comics")
async def draw_comic(selection: ComicRequest, request: Request, response: Response):
    passage = request.app.state.by_id.get(selection.passage_id)
    if passage is None:
        raise HTTPException(404, "未找到这条原文。")
    if selection.quote not in passage["text"]:
        raise HTTPException(422, "所选名句与这段典籍原文不符。")
    key = image_key()
    if not key:
        raise HTTPException(503, "云端绘图尚未启用。")
    slots = request.app.state.comic_slots
    if slots.locked():
        raise HTTPException(429, "画师正在忙，请稍后再试。")
    async with slots:
        image = await generate_image(passage, selection.quote, key)
    response.headers["Cache-Control"] = "no-store"
    return {"image": image}
