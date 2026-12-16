"""DeepSeekOCR 官方插件间服务协议（AstrBot 4.30.4+）。"""

from __future__ import annotations

from typing import Any, Protocol

try:
    from .service_compat import service_contract
except ImportError:  # pragma: no cover
    from service_compat import service_contract  # type: ignore[no-redef]


@service_contract("ocr-read")
class OcrReadService(Protocol):
    """供内生空间或审阅插件只读查询最近一次 OCR 结果与识别本地图片/文档。"""

    async def last_ocr(self, umo: str) -> list[dict[str, Any]]:
        """返回指定会话最近一次识别到的文档/图片 OCR 摘要列表。"""
        ...

    async def recognize_file(
        self, file_path: str, *, purpose: str = ""
    ) -> dict[str, Any]:
        """对本地已有图片/文档执行一次 OCR 识别。"""
        ...
