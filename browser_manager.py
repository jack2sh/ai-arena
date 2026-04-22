"""
浏览器管理器 - 使用 Playwright 自动化控制 AI 聊天网页
"""
import asyncio
import logging
from typing import Optional

from playwright.async_api import async_playwright, Browser, BrowserContext, Page

from config import PLATFORMS

logger = logging.getLogger("browser_manager")


class BrowserManager:
    def __init__(self):
        self.playwright = None
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self.pages: dict[str, Page] = {}  # page_id -> Page

    async def start(self):
        """启动浏览器"""
        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(
            headless=False,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-blink-features=AutomationControlled",
            ],
        )
        self.context = await self.browser.new_context(
            viewport={"width": 1280, "height": 800},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        )
        logger.info("浏览器启动完成")

    async def stop(self):
        """关闭浏览器"""
        if self.context:
            await self.context.close()
        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()

    async def open_platform(self, platform: str) -> str:
        """打开平台页面，返回 page_id"""
        if platform not in PLATFORMS:
            raise ValueError(f"不支持的平台: {platform}")

        info = PLATFORMS[platform]
        page = await self.context.new_page()

        # 访问平台 URL
        await page.goto(info["url"], wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(3000)

        # 注入自动化辅助脚本
        await page.evaluate("""
            // 标记为自动化页面，方便调试
            document.title = '[Arena] ' + document.title;
        """)

        page_id = f"{platform}_{id(page)}"
        self.pages[page_id] = page
        logger.info(f"已打开 {info['name']}: {info['url']}")

        return page_id

    async def close_page(self, page_id: str):
        """关闭页面"""
        if page_id in self.pages:
            try:
                await self.pages[page_id].close()
            except Exception:
                pass
            del self.pages[page_id]

    async def send_message(self, page_id: str, message: str) -> str:
        """向指定平台发送消息并获取回复"""
        page = self.pages.get(page_id)
        if not page:
            raise ValueError(f"页面不存在: {page_id}")

        # page_id 格式: {platform}_{page_obj_id}
        platform = page_id.rsplit("_", 1)[0] if "_" in page_id else None

        if not platform or platform not in PLATFORMS:
            raise ValueError(f"无法确定平台类型: {page_id}")

        info = PLATFORMS[platform]

        # 1. 输入消息
        await self._type_message(page, info, message)

        # 2. 发送
        await self._click_send(page, info)

        # 3. 等待并获取回复
        response = await self._wait_for_response(page, info)

        return response

    async def _type_message(self, page: Page, info: dict, message: str):
        """输入消息到输入框"""
        try:
            # 尝试多种输入框选择器
            input_selectors = [
                info.get("input_selector", ""),
                'textarea[placeholder]',
                'textarea',
                'div[contenteditable="true"]',
                'input[type="text"]',
            ]

            input_el = None
            for selector in input_selectors:
                if not selector:
                    continue
                try:
                    input_el = await page.wait_for_selector(selector, timeout=3000)
                    if input_el:
                        break
                except Exception:
                    continue

            if not input_el:
                raise Exception("无法找到输入框，请检查页面是否正常加载")

            # 清空输入框并输入
            await input_el.click()
            await page.keyboard.press("Control+a")
            await page.keyboard.press("Backspace")

            # 逐字符输入（模拟真人）
            tag = await input_el.evaluate("el => el.tagName.toLowerCase()")

            if tag == "textarea" or tag == "input":
                await input_el.fill(message)
            else:
                # contenteditable div
                for char in message:
                    await page.keyboard.type(char, delay=30)
                    await page.wait_for_timeout(20)

        except Exception as e:
            logger.error(f"输入消息失败: {e}")
            raise

    async def _click_send(self, page: Page, info: dict):
        """点击发送按钮"""
        send_selectors = [
            info.get("send_selector", ""),
            'button[aria-label*="send" i]',
            'button[aria-label*="发送"]',
            'button:has(svg)',  # 很多平台用 SVG 图标做发送按钮
        ]

        for selector in send_selectors:
            if not selector:
                continue
            try:
                btn = await page.wait_for_selector(selector, timeout=3000)
                if btn:
                    await btn.click()
                    return
            except Exception:
                continue

        # 如果找不到发送按钮，尝试按 Enter
        logger.warning("未找到发送按钮，尝试按 Enter 发送")
        await page.keyboard.press("Enter")

    async def _wait_for_response(self, page: Page, info: dict, timeout: int = 120) -> str:
        """等待 AI 回复完成"""
        max_wait = timeout
        check_interval = 1.5
        elapsed = 0
        last_content = ""
        stable_count = 0

        # 先等待一下让响应开始生成
        await page.wait_for_timeout(3000)

        while elapsed < max_wait:
            try:
                # 尝试多种方式获取最新回复
                content = await self._extract_latest_response(page, info)

                if content and content == last_content and len(content) > 10:
                    stable_count += 1
                    if stable_count >= 3:  # 内容连续3次不变，认为回复完成
                        return content.strip()
                else:
                    stable_count = 0

                last_content = content

            except Exception as e:
                logger.debug(f"获取响应时出错: {e}")

            await page.wait_for_timeout(int(check_interval * 1000))
            elapsed += check_interval

        # 超时返回已有内容
        return last_content.strip() if last_content.strip() else "（未获取到回复）"

    async def _extract_latest_response(self, page: Page, info: dict) -> str:
        """提取最新的 AI 回复内容"""
        # 策略1：使用平台特定的选择器
        selectors = [
            info.get("response_selector", ""),
        ]

        for selector in selectors:
            if not selector:
                continue
            try:
                elements = await page.query_selector_all(selector)
                if elements:
                    # 获取最后一个（最新的）
                    last_el = elements[-1]
                    text = await last_el.inner_text()
                    if text.strip():
                        return text.strip()
            except Exception:
                continue

        # 策略2：通用方法 - 查找最后一个包含较多文本的元素
        try:
            content = await page.evaluate("""
                () => {
                    // 查找所有可能是 AI 回复的元素
                    const candidates = document.querySelectorAll(
                        'div[class*="markdown"], div[class*="message"], div[class*="content"], div[class*="answer"], div[class*="response"]'
                    );
                    if (candidates.length === 0) return '';
                    // 返回最后一个的文本
                    return candidates[candidates.length - 1].innerText || '';
                }
            """)
            if content.strip():
                return content.strip()
        except Exception:
            pass

        # 策略3：直接获取页面所有文本区域的最后一段
        try:
            content = await page.evaluate("""
                () => {
                    const allText = [];
                    const walker = document.createTreeWalker(
                        document.body,
                        NodeFilter.SHOW_TEXT,
                        null,
                        false
                    );
                    let node;
                    while (node = walker.nextNode()) {
                        const text = node.textContent.trim();
                        if (text.length > 50) {
                            allText.push(text);
                        }
                    }
                    return allText.length > 0 ? allText[allText.length - 1] : '';
                }
            """)
            return content.strip()
        except Exception:
            return ""

    async def take_screenshot(self, page_id: str) -> bytes:
        """截图"""
        page = self.pages.get(page_id)
        if not page:
            raise ValueError(f"页面不存在: {page_id}")
        return await page.screenshot(full_page=False)
