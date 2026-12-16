# -*- coding: utf-8 -*-
"""DeepSeek OCR 离线回归：自动范围收窄、线程化入口、负缓存、_last 有界。"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import main as ocr  # noqa: E402
from astrbot.api.message_components import At, Plain, Reply  # noqa: E402

try:
    from PIL import Image as PILImage
except Exception:  # pragma: no cover
    PILImage = None


class FakeEvent:
    def __init__(self, messages, *, private: bool = False, self_id: str = "999") -> None:
        self._messages = list(messages)
        self._private = private
        self._self_id = self_id

    def get_messages(self):
        return self._messages

    def is_private_chat(self) -> bool:
        return self._private

    def get_self_id(self) -> str:
        return self._self_id


class DeepSeekOcrOfflineTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="dsocr_test_"))
        self.doc = self.tmp / "doc.pdf"
        self.doc.write_bytes(b"%PDF-1.4 fake")
        self.big = self.tmp / "big.png"
        self.tiny = self.tmp / "tiny.png"
        self.gif = self.tmp / "anim.gif"
        if PILImage is not None:
            # 用随机像素生成 >32KB 的“正常图片”，避免被 image_min_kb 过滤
            PILImage.frombytes("RGB", (300, 300), os.urandom(300 * 300 * 3)).save(self.big)
            PILImage.new("RGB", (16, 16), "white").save(self.tiny)
            frames = [PILImage.new("RGB", (300, 300), c) for c in ("white", "black")]
            frames[0].save(self.gif, save_all=True, append_images=frames[1:])
        else:  # pragma: no cover
            self.big.write_bytes(b"x" * 40000)
            self.tiny.write_bytes(b"x" * 100)
            self.gif.write_bytes(b"GIF89a")

    def _plugin(self, **cfg):
        base = {
            "enable": True,
            "auto_inject": True,
            "auto_inject_documents": True,
            "auto_inject_images": True,
            "image_min_kb": 32,
            "image_min_side": 120,
            "negative_cache_seconds": 600,
            "max_last_sessions": 3,
        }
        base.update(cfg)
        return ocr.DeepSeekOcrPlugin(context=None, config=base)

    def _att(self, path: Path, kind: str, *, quoted: bool) -> ocr.Attachment:
        return ocr.Attachment(path=str(path), name=path.name, kind=kind, from_quote=quoted)

    async def test_auto_scope_group(self) -> None:
        plugin = self._plugin()
        at = At(qq="999")
        doc = self._att(self.doc, "file", quoted=False)
        big_q = self._att(self.big, "image", quoted=True)
        big_direct = self._att(self.big, "image", quoted=False)
        gif_q = self._att(self.gif, "image", quoted=True)
        tiny_q = self._att(self.tiny, "image", quoted=True)

        # 引用 + @Bot：文档与合格图片
        ev = FakeEvent([Plain("@bot"), at, Reply(id="1", chain=[Plain("q")])])
        selected = await plugin._select_auto_attachments(ev, [doc, big_q, gif_q, tiny_q])
        self.assertEqual([a.name for a in selected], ["doc.pdf", "big.png"])

        # 直接发的图片/@ 不算：仅文档 + 引用图片
        ev2 = FakeEvent([Plain("看图"), at])
        selected2 = await plugin._select_auto_attachments(ev2, [doc, big_direct, big_q])
        self.assertEqual([a.name for a in selected2], ["doc.pdf", "big.png"])

        # 引用但未 @Bot：图片不自动 OCR，文档仍自动
        ev3 = FakeEvent([Plain("看看"), Reply(id="1", chain=[Plain("q")])])
        selected3 = await plugin._select_auto_attachments(ev3, [doc, big_q])
        self.assertEqual([a.name for a in selected3], ["doc.pdf"])

    async def test_auto_scope_private_and_switches(self) -> None:
        plugin = self._plugin()
        big_q = self._att(self.big, "image", quoted=True)
        ev = FakeEvent([Plain("q")], private=True)
        selected = await plugin._select_auto_attachments(ev, [big_q])
        self.assertEqual([a.name for a in selected], ["big.png"])

        off = self._plugin(auto_inject_images=False, auto_inject_documents=False)
        self.assertEqual(await off._select_auto_attachments(ev, [big_q]), [])
        doc = self._att(self.doc, "file", quoted=False)
        self.assertEqual(await off._select_auto_attachments(ev, [doc]), [])

    async def test_mentions_bot(self) -> None:
        plugin = self._plugin()
        self.assertTrue(plugin._mentions_bot(FakeEvent([At(qq="999")])))
        self.assertFalse(plugin._mentions_bot(FakeEvent([At(qq="111")])))
        self.assertFalse(plugin._mentions_bot(FakeEvent([Plain("@bot")])))

    async def test_image_large_enough(self) -> None:
        plugin = self._plugin()
        self.assertFalse(await plugin._image_large_enough(self._att(self.gif, "image", quoted=True)))
        self.assertFalse(await plugin._image_large_enough(self._att(self.tiny, "image", quoted=True)))
        self.assertTrue(await plugin._image_large_enough(self._att(self.big, "image", quoted=True)))

    async def test_negative_cache_deterministic_failure(self) -> None:
        plugin = self._plugin()
        calls = {"n": 0}

        async def fake_request(attachment, *, cache_key=""):
            calls["n"] += 1
            raise ocr.OcrError("OCR 没有识别出文字")

        plugin._request_ocr = fake_request  # type: ignore[method-assign]
        att = self._att(self.big, "image", quoted=True)
        with self.assertRaises(ocr.OcrError):
            await plugin._recognize(att)
        with self.assertRaises(ocr.OcrError):
            await plugin._recognize(att)
        self.assertEqual(calls["n"], 1)

    async def test_negative_cache_skips_transient_failure(self) -> None:
        plugin = self._plugin()
        calls = {"n": 0}

        async def fake_request(attachment, *, cache_key=""):
            calls["n"] += 1
            raise ocr.OcrError("HTTP 503: busy")

        plugin._request_ocr = fake_request  # type: ignore[method-assign]
        att = self._att(self.big, "image", quoted=True)
        for _ in range(2):
            with self.assertRaises(ocr.OcrError):
                await plugin._recognize(att)
        self.assertEqual(calls["n"], 2)

    def test_should_negative_cache(self) -> None:
        self.assertTrue(ocr.DeepSeekOcrPlugin._should_negative_cache("OCR 没有识别出文字"))
        self.assertTrue(ocr.DeepSeekOcrPlugin._should_negative_cache("文件超过 100 MiB 上限"))
        self.assertTrue(ocr.DeepSeekOcrPlugin._should_negative_cache("HTTP 404: not found"))
        self.assertFalse(ocr.DeepSeekOcrPlugin._should_negative_cache("HTTP 429: limit"))
        self.assertFalse(ocr.DeepSeekOcrPlugin._should_negative_cache("HTTP 503: busy"))
        self.assertFalse(ocr.DeepSeekOcrPlugin._should_negative_cache("Connection error"))

    def test_last_cache_bounded(self) -> None:
        plugin = self._plugin()
        doc = ocr.OcrDoc(name="a", text="t", pages=1, purpose="text_recognition")
        for i in range(6):
            plugin._remember_last(f"umo:{i}", [doc])
        self.assertEqual(len(plugin._last), 3)
        self.assertNotIn("umo:0", plugin._last)
        self.assertIn("umo:5", plugin._last)
        plugin._remember_last("umo:3", [doc])
        self.assertIn("umo:3", plugin._last)


    def test_ocr_service(self) -> None:
        from astrbot.core.star.plugin_service import PluginServiceRegistry
        from astrbot.core.star.star import StarMetadata
        from astrbot.core.utils.plugin_scope import plugin_scope

        reg = PluginServiceRegistry()
        meta = StarMetadata(author="AcceleratorYue", name="astrbot_plugin_deepseek_ocr", version=ocr.VERSION)

        class FakeCtx:
            service = reg

        async def run():
            plugin = ocr.DeepSeekOcrPlugin(FakeCtx(), {})
            with plugin_scope(meta.plugin_id), reg._lifecycle(meta):
                await plugin.initialize()
            h = await reg.require("acceleratoryue/astrbot_plugin_deepseek_ocr", "ocr-read", timeout=0)
            self.assertEqual(await h.last_ocr("none"), [])
            await plugin.terminate()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
