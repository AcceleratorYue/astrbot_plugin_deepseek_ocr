from typing import Any, Protocol

class OcrReadService(Protocol):
    async def last_ocr(self, umo: str) -> list[dict[str, Any]]: ...
    async def recognize_file(
        self, file_path: str, *, purpose: str = ""
    ) -> dict[str, Any]: ...
