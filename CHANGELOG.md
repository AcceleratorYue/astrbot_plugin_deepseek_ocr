# Changelog

## 0.1.3 (2026-12-17)

- 适配 AstrBot 4.30.5 官方插件间服务（`context.service`）：新增 `initialize()` 发布 `ocr-read` 服务（`last_ocr` / `recognize_file`）及类型存根。

## 0.1.2 (2026-12-15)

收窄自动 OCR 触发面、把文件 I/O 移出事件循环、增加负缓存与会话缓存上限。

### 背景
旧版 `auto_inject` 对所有图片/GIF 都自动 OCR，表情包与引用图片都会触发付费调用；日志里出现多次“OCR 没有识别出文字”。同时文件哈希/打开/尺寸检查在事件循环里同步执行，`_last` 会话缓存无上限，失败结果也没有负缓存。

### 改动
- 自动 OCR 范围收窄：文档默认自动；图片仅在「来自被引用消息 + 当前消息 @Bot」（私聊为引用图片）时自动识别；GIF 与小于阈值（`image_min_kb`/`image_min_side`）的小图跳过；手动 `/ocr` 不受影响；
- 文件哈希（`_sha256`）、`getsize`、`open`、图片尺寸读取（Pillow）全部放入 `asyncio.to_thread`；
- 新增确定性失败负缓存（`negative_cache_seconds`，默认 600s；仅缓存“无文字/文件超限/4xx 非 408/429”，网络/超时/5xx/429 不缓存）；
- `_last` 改为有界 `OrderedDict`（`max_last_sessions`，默认 128）；
- 新增配置：`auto_inject_documents`、`auto_inject_images`、`image_min_kb`、`image_min_side`、`negative_cache_seconds`、`max_last_sessions`。

### 测试
`tests/test_offline.py` 覆盖自动范围选择（文档/直接图片/引用+@/私聊引用/GIF/小图）、@Bot 识别、负缓存命中与不缓存网络错误、`_last` 有界与复用。

## 0.1.1 (2026-11-21)

首次开源发布。

- 支持引用消息中的图片、PDF、Word、PPT OCR；
- OCR 结果作为临时资料注入当前 LLM 请求，不写入长期历史；
- 支持 `/ocr` 手动识别和按文件哈希缓存；
- 未配置 API Key 时复用 AstrBot 的 DeepSeek Provider。
