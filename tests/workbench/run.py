#!/usr/bin/env python3
"""
Phase 5 工作台布局与交互验收。

- 视口固定 1280×900，只改宿主面板宽度 320/360/420/599/600/620/959/960/1280。
- 每个可见主按钮中心用 document.elementFromPoint 命中自身或后代。
- 覆盖键盘设置流、模态 Esc/焦点归还、草稿分书、重复提交、迟到回包与审批令牌。
- 产出 tests/workbench/artifacts/report.json 与截图。

运行：
  PLAYWRIGHT_BROWSERS_PATH=/home/ubuntu/.cache/ms-playwright \
  /home/ubuntu/venvs/dsh/bin/python tests/workbench/run.py
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
import traceback
import urllib.request
from pathlib import Path
from urllib.parse import quote

from playwright.sync_api import Browser, Page, Playwright, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "tests" / "workbench" / "artifacts"
SCREENS = ARTIFACTS / "screens"
VIEWPORT = {"width": 1280, "height": 900}
WIDTHS = [320, 360, 420, 599, 600, 620, 959, 960, 1280]
EXPECTED_MODE = {w: ("wide" if w >= 960 else "medium" if w >= 600 else "narrow") for w in WIDTHS}
SETTINGS_WIDTH = 960
COMPOSER = '[data-testid="composer"]'
SEND = '[data-action="send"]'
TEXTAREA = "#wb-composer-input"

HIT_TEST_JS = r"""
() => {
  const root = document.querySelector('.wb-root');
  if (!root) return { tested: 0, failures: [{ label: 'missing root' }] };
  const clipped = (el, x, y) => {
    let node = el.parentElement;
    while (node && node !== document.body) {
      const cs = getComputedStyle(node);
      if (/(auto|scroll|hidden)/.test(cs.overflowY + cs.overflowX)) {
        const r = node.getBoundingClientRect();
        if (x < r.left || x > r.right || y < r.top || y > r.bottom) return true;
      }
      node = node.parentElement;
    }
    return false;
  };
  const failures = [];
  let tested = 0;
  for (const el of root.querySelectorAll('button, [role="button"], a[href]')) {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) continue;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
    if (el.closest('[hidden]') || el.closest('[inert]')) continue;
    if (el.disabled) continue;
    const x = r.left + r.width / 2;
    const y = r.top + r.height / 2;
    if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) continue;
    if (clipped(el, x, y)) continue;
    tested += 1;
    const hit = document.elementFromPoint(x, y);
    const ok = hit === el || el.contains(hit);
    if (!ok) {
      failures.push({
        label: (el.getAttribute('data-action') || el.getAttribute('aria-label') || el.textContent || '').trim().slice(0, 40),
        hit: hit ? `${hit.tagName}.${String(hit.className || '').slice(0, 40)}` : null,
        rect: { x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height) },
      });
    }
  }
  return { tested, failures };
}
"""


class Report:
    def __init__(self) -> None:
        self.rows: list[dict] = []
        self.screenshots: list[str] = []
        self.page_errors: list[str] = []
        self.console_errors: list[str] = []

    def record(self, check_id: str, category: str, expected, actual, ok: bool, details: str = "") -> bool:
        self.rows.append(
            {
                "id": check_id,
                "category": category,
                "expected": expected,
                "actual": actual,
                "status": "PASS" if ok else "FAIL",
                "details": details,
            }
        )
        mark = "PASS" if ok else "FAIL"
        print(f"[{mark}] {check_id}: {details}")
        return ok

    def shot(self, page: Page, name: str, selector: str | None = None) -> None:
        SCREENS.mkdir(parents=True, exist_ok=True)
        path = SCREENS / f"{name}.png"
        try:
            if selector:
                page.locator(selector).screenshot(path=str(path))
            else:
                page.screenshot(path=str(path))
        except Exception as error:  # 截图失败不应掩盖业务断言，但要在报告里可见
            self.record(f"shot-{name}", "screenshot", "saved", str(error), False)
            return
        self.screenshots.append(str(path.relative_to(ROOT)))
        print(f"[SHOT] {path.relative_to(ROOT)}")


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def start_server() -> tuple[subprocess.Popen, str]:
    port = free_port()
    env = dict(os.environ, PORT=str(port), HOST="127.0.0.1")
    proc = subprocess.Popen(
        ["node", str(ROOT / "packages" / "host-desktop-contract" / "server.mjs")],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    url = f"http://127.0.0.1:{port}/packages/host-desktop-contract/index.html"
    deadline = time.time() + 15
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return proc, url
        except Exception:
            time.sleep(0.15)
    proc.terminate()
    raise RuntimeError("静态服务器未就绪")


def start_api_server(author_token: str) -> tuple[subprocess.Popen, str]:
    """用真实 FastAPI create_app 起一个临时工作区，供跨 HTTP 验收使用。"""
    port = free_port()
    env = dict(
        os.environ,
        PORT=str(port),
        HOST="127.0.0.1",
        CW_FIXTURE_AUTHOR_TOKEN=author_token,
        PYTHONPATH=str(ROOT / "backend") + os.pathsep + os.environ.get("PYTHONPATH", ""),
    )
    proc = subprocess.Popen(
        [sys.executable, str(ROOT / "tests" / "workbench" / "api_fixture.py"), "--port", str(port)],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    api_url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 20
    while time.time() < deadline:
        if proc.poll() is not None:
            output = proc.stdout.read() if proc.stdout else ""
            raise RuntimeError(f"API 夹具启动失败：{output[-2000:]}")
        try:
            with urllib.request.urlopen(f"{api_url}/api/v1/capabilities", timeout=1) as response:
                if response.status == 200:
                    return proc, api_url
        except Exception:
            time.sleep(0.2)
    proc.terminate()
    raise RuntimeError("API 夹具未就绪")


def find_chromium() -> str | None:
    explicit = os.environ.get("CHROMIUM_PATH")
    if explicit and Path(explicit).exists():
        return explicit
    cache = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or (Path.home() / ".cache" / "ms-playwright"))
    try:
        candidates = sorted(cache.glob("chromium-*/chrome-linux*/chrome"))
    except OSError:
        return None
    if candidates:
        return str(candidates[-1])
    return None


def wait_ready(page: Page) -> None:
    page.wait_for_function(
        "() => Boolean(window.__workbenchHost && window.__workbenchHost.ready)",
        timeout=20000,
    )


def load(page: Page, url: str, width: int) -> None:
    page.goto(url, wait_until="load")
    wait_ready(page)
    set_width(page, width)


def set_width(page: Page, width: int) -> None:
    page.evaluate("(w) => window.__workbenchHost.setWidth(w)", width)
    page.wait_for_function(
        "(w) => { const root = document.querySelector('.wb-root'); return root && Number(root.dataset.width) === w; }",
        arg=width,
        timeout=5000,
    )
    page.wait_for_timeout(120)


def state(page: Page) -> dict:
    return page.evaluate("() => window.__workbenchHost.getState()")


def wait_state(page: Page, expression: str, timeout: int = 6000) -> None:
    page.wait_for_function(f"() => {{ const s = window.__workbenchHost.getState(); return {expression}; }}", timeout=timeout)


def canvas_visible(page: Page) -> bool:
    return page.locator(".wb-canvas").is_visible()


def composer_visible(page: Page) -> bool:
    locator = page.locator(COMPOSER)
    return locator.count() > 0 and locator.first.is_visible()


def root_metrics(page: Page) -> dict:
    return page.evaluate(
        """() => {
          const root = document.querySelector('.wb-root');
          const body = document.querySelector('.wb-body');
          const header = document.querySelector('.wb-header');
          const box = root.getBoundingClientRect();
          return {
            mode: root.dataset.layout,
            width: Number(root.dataset.width),
            rootScroll: root.scrollWidth,
            rootClient: root.clientWidth,
            bodyScroll: body ? body.scrollWidth : 0,
            bodyClient: body ? body.clientWidth : 0,
            headerScroll: header ? header.scrollWidth : 0,
            headerClient: header ? header.clientWidth : 0,
            box: { width: Math.round(box.width), height: Math.round(box.height) },
          };
        }"""
    )


def hit_test(page: Page) -> dict:
    return page.evaluate(HIT_TEST_JS)


def assert_no_overflow(page: Page, report: Report, check_id: str, expected_width: int) -> bool:
    metrics = root_metrics(page)
    ok = (
        metrics["rootScroll"] <= metrics["rootClient"] + 1
        and metrics["bodyScroll"] <= metrics["bodyClient"] + 1
        and metrics["headerScroll"] <= metrics["headerClient"] + 1
    )
    return report.record(
        check_id,
        "overflow",
        "root/body/header 无横向溢出",
        metrics,
        ok,
        f"root {metrics['rootScroll']}/{metrics['rootClient']} · body {metrics['bodyScroll']}/{metrics['bodyClient']} · width {metrics['width']}",
    )


def check_buttons(page: Page, report: Report, check_id: str, scope: str = "root") -> bool:
    result = hit_test(page)
    failures = result["failures"]
    ok = len(failures) == 0 and result["tested"] > 0
    return report.record(
        check_id,
        "hit-test",
        "每个可见按钮中心命中自身或后代",
        {"tested": result["tested"], "failures": failures},
        ok,
        f"{result['tested']} 个按钮" + (f"，失败 {len(failures)}：{failures[:3]}" if failures else ""),
    )


def matrix(report: Report, browser: Browser, url: str) -> None:
    context = browser.new_context(viewport=VIEWPORT, device_scale_factor=1)
    page = context.new_page()
    page.on("pageerror", lambda error: report.page_errors.append(str(error)))
    page.on(
        "console",
        lambda message: report.console_errors.append(message.text) if message.type == "error" else None,
    )
    load(page, url, 1280)

    for width in WIDTHS:
        set_width(page, width)
        metrics = root_metrics(page)
        expected_mode = EXPECTED_MODE[width]
        chat_visible = page.locator(".wb-chat").is_visible()
        compose = composer_visible(page)
        overflow_ok = (
            metrics["rootScroll"] <= metrics["rootClient"] + 1
            and metrics["bodyScroll"] <= metrics["bodyClient"] + 1
            and metrics["headerScroll"] <= metrics["headerClient"] + 1
        )
        mode_ok = metrics["mode"] == expected_mode
        chat_ok = chat_visible
        ok = mode_ok and chat_ok and compose and overflow_ok and metrics["width"] == width
        report.record(
            f"layout-{width}",
            "layout",
            {"mode": expected_mode, "chat": True, "composer": True, "noOverflow": True, "width": width},
            {
                "mode": metrics["mode"],
                "chat": chat_visible,
                "composer": compose,
                "overflow": not overflow_ok,
                "width": metrics["width"],
            },
            ok,
            f"mode {metrics['mode']} · chat {chat_visible} · composer {compose} · root {metrics['rootScroll']}/{metrics['rootClient']}",
        )
        if width == 960 or width == 1280:
            chat_box = page.locator(".wb-chat").bounding_box()
            canvas_box = page.locator(".wb-canvas").bounding_box()
            widths_ok = bool(chat_box and canvas_box and chat_box["width"] >= 360 and canvas_box["width"] >= 420)
            report.record(
                f"columns-{width}",
                "layout",
                "双栏 chat>=360 canvas>=420",
                {"chat": round(chat_box["width"]) if chat_box else None, "canvas": round(canvas_box["width"]) if canvas_box else None},
                widths_ok,
                f"chat {round(chat_box['width']) if chat_box else None} · canvas {round(canvas_box['width']) if canvas_box else None}",
            )

        # 滚动到顶部和底部各测一次，覆盖消息卡里的按钮。
        page.evaluate("() => { const m = document.querySelector('.wb-messages'); if (m) m.scrollTop = 0; }")
        check_buttons(page, report, f"hit-top-{width}")
        page.evaluate("() => { const m = document.querySelector('.wb-messages'); if (m) m.scrollTop = m.scrollHeight; }")
        check_buttons(page, report, f"hit-bottom-{width}")
        report.shot(page, f"layout-{width}", "#panel")

        page.evaluate("() => window.__workbenchHost.openCanvas('chapter')")
        wait_state(page, "s.canvas.open === true")
        page.wait_for_timeout(200)
        canvas_vis = canvas_visible(page)
        chat_vis = page.locator(".wb-chat").is_visible()
        compose_vis = composer_visible(page)
        back = page.locator('.wb-canvas [data-action="canvas-back"]')
        back_vis = back.count() > 0 and back.first.is_visible()
        if width < 600:
            canvas_ok = canvas_vis and not chat_vis and not compose_vis and back_vis
            expected = "画布全屏子视图 + 返回"
        elif width < 960:
            canvas_ok = canvas_vis and not chat_vis and compose_vis
            expected = "同一空间切到画布，输入框仍可见"
        else:
            canvas_ok = canvas_vis and chat_vis and compose_vis
            expected = "双栏同时可见"
        canvas_box = page.locator(".wb-canvas").bounding_box()
        if width < 600 and canvas_box:
            canvas_ok = canvas_ok and abs(canvas_box["width"] - width) <= 2
        report.record(
            f"canvas-{width}",
            "canvas",
            expected,
            {"canvas": canvas_vis, "chat": chat_vis, "composer": compose_vis, "back": back_vis},
            canvas_ok,
            f"canvas {canvas_vis} · chat {chat_vis} · composer {compose_vis} · back {back_vis}",
        )
        check_buttons(page, report, f"hit-canvas-{width}")
        report.shot(page, f"canvas-{width}", "#panel")

        if width < 600:
            page.locator('.wb-canvas [data-action="canvas-back"]').first.click()
            wait_state(page, "s.canvas.mobileSubview === false")
        else:
            page.locator('[data-action="close-canvas"]').first.click()
            wait_state(page, "s.canvas.open === false")
        page.wait_for_timeout(100)
        report.record(
            f"canvas-close-{width}",
            "canvas",
            "关闭/返回后回到对话且输入框可见",
            {"composer": composer_visible(page), "chat": page.locator(".wb-chat").is_visible()},
            composer_visible(page) and page.locator(".wb-chat").is_visible(),
            "closed",
        )

    # 320 与 960 的设置弹层：宽度、按钮命中、Esc 关闭。
    for width in (320, 960):
        set_width(page, width)
        page.locator('[data-action="open-settings"]').first.click()
        wait_state(page, "s.overlays.length === 1")
        page.wait_for_timeout(150)
        dialog = page.locator(".wb-overlay")
        box = dialog.bounding_box()
        fits = bool(box and box["width"] <= width + 1 and box["x"] >= -1)
        metrics = page.evaluate(
            "() => { const d = document.querySelector('.wb-overlay'); return {scroll: d.scrollWidth, client: d.clientWidth}; }"
        )
        report.record(
            f"settings-{width}",
            "settings",
            "弹层适配面板宽度且无横向溢出",
            {"width": round(box["width"]) if box else None, "scroll": metrics["scroll"], "client": metrics["client"]},
            fits and metrics["scroll"] <= metrics["client"] + 1,
            f"dialog {round(box['width']) if box else None}px · {metrics['scroll']}/{metrics['client']}",
        )
        check_buttons(page, report, f"hit-settings-{width}")
        report.shot(page, f"settings-{width}", "#panel")
        page.keyboard.press("Escape")
        wait_state(page, "s.overlays.length === 0")
        page.wait_for_timeout(100)

    context.close()


def keyboard_settings(report: Report, browser: Browser, url: str) -> None:
    context = browser.new_context(viewport=VIEWPORT, device_scale_factor=1)
    page = context.new_page()
    page.on("pageerror", lambda error: report.page_errors.append(str(error)))
    load(page, url, SETTINGS_WIDTH)

    page.locator('[data-action="open-settings"]').first.focus()
    page.keyboard.press("Enter")
    wait_state(page, "s.overlays.length === 1")
    page.wait_for_timeout(200)
    active = page.evaluate("() => window.__workbenchHost.activeElement()")
    report.record(
        "keyboard-settings-open",
        "keyboard",
        "键盘打开设置并聚焦第一个页签",
        active,
        active is not None and active.get("tag") == "BUTTON" and (active.get("text") or "").strip() == "模型与成本",
        f"focus={active}",
    )

    trapped = True
    for _ in range(24):
        page.keyboard.press("Tab")
        inside = page.evaluate("() => Boolean(document.activeElement && document.activeElement.closest('.wb-overlay'))")
        if not inside:
            trapped = False
            break
    report.record("keyboard-focus-trap", "keyboard", "Tab 始终停留在模态内", trapped, trapped, "24 次 Tab 未逃逸")

    row = page.locator('[data-price-model="echo-large"]').first
    row.locator('[data-field="input"]').focus()
    page.keyboard.type("2")
    row.locator('[data-field="output"]').focus()
    page.keyboard.type("8")
    row.locator('[data-action="save-price"]').focus()
    page.keyboard.press("Enter")
    page.wait_for_selector("[data-price-receipt]", timeout=8000)
    receipt = page.locator("[data-price-receipt]").inner_text()
    counts_ok = "已保存 1 条" in receipt and "补算 1 条" in receipt and "仍缺 2 条" in receipt
    report.record(
        "keyboard-price-save",
        "settings",
        "键盘为无历史价目模型保存并显示三项计数",
        receipt,
        counts_ok,
        receipt.replace("\n", " / "),
    )
    state_after = state(page)
    report.record(
        "price-receipt-state",
        "settings",
        "传输层返回保存回执",
        state_after["settings"]["priceReceipt"],
        bool(state_after["settings"]["priceReceipt"])
        and state_after["settings"]["priceReceipt"]["saved"] == 1
        and state_after["settings"]["priceReceipt"]["backfilled"] == 1,
        json.dumps(state_after["settings"]["priceReceipt"], ensure_ascii=False)[:160],
    )

    page.screenshot(path=str(SCREENS / "settings-price-receipt.png"))
    report.screenshots.append("tests/workbench/artifacts/screens/settings-price-receipt.png")

    page.keyboard.press("Escape")
    wait_state(page, "s.overlays.length === 0")
    page.wait_for_timeout(200)
    restored = page.evaluate("() => window.__workbenchHost.activeElement()")
    report.record(
        "keyboard-focus-restore",
        "keyboard",
        "Esc 关闭后焦点回到设置按钮",
        restored,
        restored is not None and restored.get("action") == "open-settings",
        f"focus={restored}",
    )
    context.close()


def permissions_layers(report: Report, browser: Browser, url: str) -> None:
    context = browser.new_context(viewport=VIEWPORT, device_scale_factor=1)
    page = context.new_page()
    page.on("pageerror", lambda error: report.page_errors.append(str(error)))
    load(page, url, SETTINGS_WIDTH)

    page.locator('[data-action="open-settings"]').first.focus()
    page.keyboard.press("Enter")
    wait_state(page, "s.overlays.length === 1")
    page.wait_for_timeout(150)
    page.locator('[data-tab="permissions"]').first.focus()
    page.keyboard.press("Enter")
    page.wait_for_function(
        "() => window.__workbenchHost.getState().settings.grants.length > 0",
        timeout=8000,
    )
    page.wait_for_timeout(150)

    inert = page.evaluate("() => document.querySelector('.wb-shell').hasAttribute('inert')")
    composer_hit = page.evaluate(
        """() => {
          const composer = document.querySelector('[data-testid="composer"]');
          const r = composer.getBoundingClientRect();
          const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
          return { composer: Boolean(hit && composer.contains(hit)), hit: hit ? hit.className : null };
        }"""
    )
    report.record(
        "modal-background-inert",
        "accessibility",
        "模态打开时背景 inert 且输入区不可命中",
        {"inert": inert, "hit": composer_hit},
        inert and not composer_hit["composer"],
        f"inert={inert} · composerHit={composer_hit['composer']}",
    )

    revoke = page.locator('[data-action="revoke-grant"]').first
    revoke.focus()
    page.keyboard.press("Enter")
    wait_state(page, "s.overlays.length === 2")
    page.wait_for_timeout(150)
    report.record(
        "revoke-confirm-layer",
        "keyboard",
        "撤销动作先进入第二层确认",
        state(page)["overlays"],
        state(page)["overlays"][-1]["kind"] == "revoke-confirm",
        json.dumps(state(page)["overlays"], ensure_ascii=False),
    )
    page.keyboard.press("Escape")
    wait_state(page, "s.overlays.length === 1")
    page.wait_for_timeout(200)
    active_after_first = page.evaluate("() => window.__workbenchHost.activeElement()")
    report.record(
        "esc-layer-by-layer",
        "keyboard",
        "第一层 Esc 只关闭确认层，焦点回撤销按钮",
        {"overlays": state(page)["overlays"], "focus": active_after_first},
        len(state(page)["overlays"]) == 1
        and state(page)["overlays"][0]["kind"] == "settings"
        and active_after_first is not None
        and active_after_first.get("action") == "revoke-grant",
        f"overlays={len(state(page)['overlays'])} focus={active_after_first}",
    )

    page.keyboard.press("Escape")
    wait_state(page, "s.overlays.length === 0")
    page.wait_for_timeout(200)
    active_after_second = page.evaluate("() => window.__workbenchHost.activeElement()")
    report.record(
        "esc-closes-settings",
        "keyboard",
        "第二次 Esc 关闭设置并归还焦点",
        active_after_second,
        active_after_second is not None and active_after_second.get("action") == "open-settings",
        f"focus={active_after_second}",
    )

    # 真正的撤销：确认后回执与列表状态。
    page.locator('[data-action="open-settings"]').first.click()
    wait_state(page, "s.overlays.length === 1")
    page.wait_for_timeout(120)
    page.locator('[data-tab="permissions"]').first.click()
    page.wait_for_function("() => window.__workbenchHost.getState().settings.grants.length > 0")
    page.locator('[data-action="revoke-grant"]').first.click()
    wait_state(page, "s.overlays.length === 2")
    page.locator('[data-action="confirm-revoke"]').first.click()
    wait_state(page, "s.overlays.length === 1")
    wait_state(page, "s.settings.grants.some((g) => g.revokedAt !== null)")
    revoked = [g for g in state(page)["settings"]["grants"] if g["revokedAt"]]
    report.record(
        "grant-revoked",
        "permissions",
        "撤销后授权带 revokedAt 且按钮禁用",
        {"revoked": len(revoked), "stats": page.evaluate("() => window.__workbenchHost.getTransportStats()")},
        len(revoked) == 1,
        f"revoked={len(revoked)}",
    )
    page.keyboard.press("Escape")
    wait_state(page, "s.overlays.length === 0")
    context.close()


def draft_isolation(report: Report, browser: Browser, url: str) -> None:
    context = browser.new_context(viewport=VIEWPORT, device_scale_factor=1)
    page = context.new_page()
    page.on("pageerror", lambda error: report.page_errors.append(str(error)))
    load(page, url, 620)

    page.fill(TEXTAREA, "书一草稿：改第二段")
    page.wait_for_timeout(100)
    page.select_option('select[aria-label="当前作品"]', "book-b")
    wait_state(page, "s.project.currentBookId === 'book-b' && s.project.status === 'ready'")
    value_b = page.input_value(TEXTAREA)
    report.record(
        "draft-switch-empty",
        "draft",
        "切到书二后输入框为空",
        value_b,
        value_b == "",
        f"value={value_b!r}",
    )

    page.fill(TEXTAREA, "书二草稿：换开头")
    page.wait_for_timeout(100)
    drafts = state(page)["drafts"]
    report.record(
        "draft-book-ids",
        "draft",
        "两份草稿分别带 bookId",
        {key: value["text"] for key, value in drafts.items()},
        drafts.get("book-a", {}).get("text") == "书一草稿：改第二段"
        and drafts.get("book-b", {}).get("text") == "书二草稿：换开头",
        json.dumps({key: value["text"] for key, value in drafts.items()}, ensure_ascii=False),
    )

    page.select_option('select[aria-label="当前作品"]', "book-a")
    wait_state(page, "s.project.currentBookId === 'book-a' && s.project.status === 'ready'")
    value_a = page.input_value(TEXTAREA)
    report.record(
        "draft-switch-back",
        "draft",
        "切回书一恢复原草稿",
        value_a,
        value_a == "书一草稿：改第二段",
        f"value={value_a!r}",
    )
    page.screenshot(path=str(SCREENS / "draft-isolation.png"))
    report.screenshots.append("tests/workbench/artifacts/screens/draft-isolation.png")
    context.close()


def duplicate_submit(report: Report, browser: Browser, url: str) -> None:
    context = browser.new_context(viewport=VIEWPORT, device_scale_factor=1)
    page = context.new_page()
    page.on("pageerror", lambda error: report.page_errors.append(str(error)))
    load(page, url, SETTINGS_WIDTH)

    page.fill(TEXTAREA, "重复提交测试")
    before = page.evaluate("() => window.__workbenchHost.getTransportStats().turns")
    # 同一任务里连续点击两次，模拟鼠标双击（第二次可能落在已禁用按钮上）。
    page.evaluate(
        """() => {
          const button = document.querySelector('[data-action="send"]');
          const composer = document.querySelector('[data-testid="composer"]');
          const textarea = document.querySelector('#wb-composer-input');
          const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
          setter.call(textarea, '重复提交测试');
          textarea.dispatchEvent(new Event('input', { bubbles: true }));
          button.click();
          button.click();
          return composer ? true : false;
        }"""
    )
    page.wait_for_timeout(700)
    stats = page.evaluate("() => window.__workbenchHost.getTransportStats()")
    dom_count = page.evaluate(
        "() => [...document.querySelectorAll('[data-role=user] .wb-message-text')].filter((n) => n.textContent.includes('重复提交测试')).length"
    )
    state_count = len(
        [m for m in state(page)["timeline"]["messages"] if m["role"] == "user" and "重复提交测试" in m["text"]]
    )
    report.record(
        "duplicate-submit",
        "dedupe",
        "双击只产生一个回合",
        {"turns": stats["turns"], "domUser": dom_count, "stateUser": state_count},
        stats["turns"] - before == 1 and dom_count == 1 and state_count == 1,
        f"turns +{stats['turns'] - before} · dom {dom_count} · state {state_count}",
    )
    # 助手回包也只有一个。
    replies = page.evaluate(
        "() => [...document.querySelectorAll('[data-role=assistant] .wb-message-text')].filter((n) => n.textContent.includes('收到')).length"
    )
    report.record("duplicate-ack", "dedupe", "助手回包只追加一次", replies, replies == 1, f"replies={replies}")
    context.close()


def late_response(report: Report, browser: Browser, url: str) -> None:
    context = browser.new_context(viewport=VIEWPORT, device_scale_factor=1)
    page = context.new_page()
    page.on("pageerror", lambda error: report.page_errors.append(str(error)))
    load(page, url, SETTINGS_WIDTH)

    page.evaluate("() => window.__workbenchHost.holdResponses(true)")
    page.fill(TEXTAREA, "迟到的回包")
    page.keyboard.press("Enter")
    page.wait_for_timeout(200)
    optimistic = page.evaluate(
        "() => [...document.querySelectorAll('[data-role=user] .wb-message-text')].some((n) => n.textContent.includes('迟到的回包'))"
    )
    page.select_option('select[aria-label="当前作品"]', "book-b")
    wait_state(page, "s.project.currentBookId === 'book-b' && s.project.status === 'ready'")
    page.evaluate("() => window.__workbenchHost.releaseResponses()")
    page.wait_for_timeout(700)
    leaked = page.evaluate("() => document.querySelector('.wb-root').innerText.includes('迟到的回包')")
    state_leak = any("迟到的回包" in m["text"] for m in state(page)["timeline"]["messages"])
    report.record(
        "late-response-dropped",
        "isolation",
        "切书后旧回包不渲染到新书",
        {"dom": leaked, "state": state_leak, "optimisticBefore": optimistic},
        optimistic and not leaked and not state_leak,
        f"optimistic {optimistic} · dom {leaked} · state {state_leak}",
    )
    context.close()


def approvals(report: Report, browser: Browser, url: str) -> None:
    context = browser.new_context(viewport=VIEWPORT, device_scale_factor=1)
    page = context.new_page()
    page.on("pageerror", lambda error: report.page_errors.append(str(error)))
    load(page, url, SETTINGS_WIDTH)

    model = page.evaluate("() => window.__workbenchHost.attemptModelApprovalDecision('appr-1')")
    stats = page.evaluate("() => window.__workbenchHost.getTransportStats()")
    approval = state(page)["approvals"]["appr-1"]
    report.record(
        "approval-model-forgery",
        "approval",
        "模型路径提交审批被拒绝且决定未生效",
        {"result": model, "attempts": stats["modelDecisionAttempts"], "status": approval["status"]},
        model["ok"] is False
        and model["code"] in ("forbidden", "approval_required")
        and stats["modelDecisionAttempts"] == 1
        and approval["status"] == "pending",
        f"code={model['code']} · attempts={stats['modelDecisionAttempts']} · status={approval['status']}",
    )

    button = page.locator('[data-action="approve-once"]').first
    button.scroll_into_view_if_needed()
    button.click()
    wait_state(page, "s.approvals['appr-1'].status === 'resolved'")
    page.wait_for_timeout(200)
    resolved = state(page)["approvals"]["appr-1"]
    card_text = page.locator(".wb-card-approval").first.inner_text()
    report.record(
        "approval-author-decision",
        "approval",
        "作者通道批准后卡片显示已批准（仅本次）",
        {"decision": resolved["decision"], "card": card_text[-40:]},
        resolved["decision"] == "approve_once" and "已批准（仅本次）" in card_text,
        f"decision={resolved['decision']}",
    )
    page.screenshot(path=str(SCREENS / "approval-resolved.png"))
    report.screenshots.append("tests/workbench/artifacts/screens/approval-resolved.png")
    context.close()


def canvas_guards(report: Report, browser: Browser, url: str) -> None:
    context = browser.new_context(viewport=VIEWPORT, device_scale_factor=1)
    page = context.new_page()
    page.on("pageerror", lambda error: report.page_errors.append(str(error)))
    load(page, url, SETTINGS_WIDTH)

    page.evaluate("() => window.__workbenchHost.openCanvas('outline_world')")
    wait_state(page, "s.canvas.open === true && s.canvas.target.kind === 'outline_world'")
    page.wait_for_timeout(150)
    page.locator('[data-action="pin-canvas"]').first.click()
    wait_state(page, "s.canvas.pinned === true")
    page.evaluate("() => window.__workbenchHost.submit('生成一个新结果')")
    wait_state(page, "s.canvas.deferred !== null", timeout=8000)
    deferred = state(page)["canvas"]["deferred"]
    target = state(page)["canvas"]["target"]
    report.record(
        "canvas-pinned-no-steal",
        "canvas",
        "固定画布时自动打开只进入待查看",
        {"target": target["kind"] if target else None, "deferred": deferred["kind"] if deferred else None},
        target["kind"] == "outline_world" and deferred["kind"] == "chapter",
        f"target={target['kind'] if target else None} · deferred={deferred['kind'] if deferred else None}",
    )
    take = page.locator('[data-action="take-deferred-canvas"]').first
    report.record("canvas-deferred-button", "canvas", "待查看按钮可见", take.is_visible(), take.is_visible(), "查看新结果")
    take.click()
    wait_state(page, "s.canvas.target.kind === 'chapter' && s.canvas.deferred === null")
    report.record("canvas-deferred-take", "canvas", "作者点击后切到新结果", state(page)["canvas"]["target"]["kind"], True, "chapter")

    # 未保存草稿：自动结果不抢焦点，关闭时先确认。
    page.evaluate("() => window.__workbenchHost.openCanvas('chapter')")
    wait_state(page, "s.canvas.target.kind === 'chapter'")
    page.wait_for_timeout(120)
    textarea = page.locator('[aria-label="章节正文"]').first
    textarea.fill("未保存的修改：把第二段改成女主视角。")
    wait_state(page, "s.canvas.dirty === true")
    page.evaluate("() => window.__workbenchHost.submit('再生成一个结果')")
    wait_state(page, "s.canvas.deferred !== null", timeout=8000)
    report.record(
        "canvas-dirty-no-steal",
        "canvas",
        "未保存修改时自动结果只进入待查看",
        {"dirty": state(page)["canvas"]["dirty"], "deferred": state(page)["canvas"]["deferred"] is not None},
        state(page)["canvas"]["dirty"] and state(page)["canvas"]["deferred"] is not None,
        "dirty + deferred",
    )
    page.locator('[data-action="close-canvas"]').first.click()
    wait_state(page, "s.overlays.length === 1 && s.overlays[0].kind === 'canvas-close-confirm'")
    page.keyboard.press("Escape")
    wait_state(page, "s.overlays.length === 0")
    page.wait_for_timeout(100)
    still_open = state(page)["canvas"]["open"]
    page.locator('[data-action="close-canvas"]').first.click()
    page.locator('[data-action="discard-canvas"]').first.click()
    wait_state(page, "s.canvas.open === false")
    report.record(
        "canvas-dirty-close-confirm",
        "canvas",
        "有未保存修改时关闭需确认，Esc 留在画布",
        {"openAfterEsc": still_open, "openAfterDiscard": state(page)["canvas"]["open"]},
        still_open and not state(page)["canvas"]["open"],
        "confirm layer respected",
    )
    context.close()


def cost_and_keyboard_canvas(report: Report, browser: Browser, url: str) -> None:
    context = browser.new_context(viewport=VIEWPORT, device_scale_factor=1)
    page = context.new_page()
    page.on("pageerror", lambda error: report.page_errors.append(str(error)))
    load(page, url, 620)

    page.locator('[data-action="slot-canvas"]').first.focus()
    page.keyboard.press("Enter")
    wait_state(page, "s.layout.slot === 'canvas'")
    page.wait_for_timeout(150)
    reached = False
    active = None
    for _ in range(10):
        page.keyboard.press("Tab")
        active = page.evaluate("() => window.__workbenchHost.activeElement()")
        if active and active.get("action") == "open-cost":
            reached = True
            break
    report.record(
        "keyboard-canvas-reachable",
        "keyboard",
        "键盘可从顶栏进入画布空状态按钮",
        active,
        reached,
        f"focus={active}",
    )
    if reached:
        outline = page.evaluate(
            "() => { const el = document.activeElement; const cs = getComputedStyle(el); return { outline: cs.outlineStyle, width: cs.outlineWidth }; }"
        )
        report.record(
            "keyboard-visible-focus",
            "accessibility",
            "键盘聚焦有可见轮廓",
            outline,
            outline["outline"] != "none" and outline["width"] not in ("0px", ""),
            f"outline={outline}",
        )
        page.keyboard.press("Enter")
        wait_state(page, "s.canvas.target !== null && s.canvas.target.kind === 'cost'")
        page.wait_for_function(
            "() => { const s = window.__workbenchHost.getState(); return s.settings.costs && s.settings.costs.totals.length >= 2; }",
            timeout=8000,
        )
        totals = page.evaluate(
            "() => [...document.querySelectorAll('[data-currency]')].map((n) => ({ currency: n.dataset.currency, unknown: n.querySelector('[data-unknown-count]')?.textContent }))"
        )
        report.record(
            "cost-currency-sections",
            "cost",
            "成本按 CNY/USD 分币种展示并单列未知笔数",
            totals,
            len(totals) == 2 and {t["currency"] for t in totals} == {"CNY", "USD"} and totals[0]["unknown"] == "2",
            json.dumps(totals, ensure_ascii=False),
        )
        page.select_option('[aria-label="成本分组"]', "day")
        page.locator('[data-action="refresh-costs"]').first.click()
        wait_state(page, "s.settings.costs !== null && s.settings.costs.groupBy === 'day'", timeout=8000)
        report.record(
            "cost-group-filter",
            "cost",
            "分组筛选走同一报表接口",
            state(page)["settings"]["costs"]["groupBy"],
            state(page)["settings"]["costs"]["groupBy"] == "day",
            "groupBy=day",
        )
        page.screenshot(path=str(SCREENS / "canvas-cost-620.png"))
        report.screenshots.append("tests/workbench/artifacts/screens/canvas-cost-620.png")
    context.close()


def font_scaling(report: Report, browser: Browser, url: str) -> None:
    context = browser.new_context(viewport=VIEWPORT, device_scale_factor=1)
    page = context.new_page()
    page.on("pageerror", lambda error: report.page_errors.append(str(error)))
    load(page, url, 620)
    page.evaluate("() => { document.documentElement.style.fontSize = '32px'; }")
    page.wait_for_timeout(300)
    metrics = root_metrics(page)
    ok = (
        metrics["rootScroll"] <= metrics["rootClient"] + 1
        and metrics["headerScroll"] <= metrics["headerClient"] + 1
        and composer_visible(page)
    )
    report.record(
        "font-200-percent",
        "accessibility",
        "系统字号 200% 时无横向溢出且输入框可见",
        metrics,
        ok,
        f"root {metrics['rootScroll']}/{metrics['rootClient']} · header {metrics['headerScroll']}/{metrics['headerClient']}",
    )
    page.screenshot(path=str(SCREENS / "font-200-percent.png"), full_page=False)
    report.screenshots.append("tests/workbench/artifacts/screens/font-200-percent.png")
    context.close()

    # 200% 浏览器缩放的布局等价场景：CSS 视口减半，面板宽度 640。
    context = browser.new_context(viewport={"width": 640, "height": 450}, device_scale_factor=2)
    page = context.new_page()
    page.on("pageerror", lambda error: report.page_errors.append(str(error)))
    load(page, url, 640)
    metrics = root_metrics(page)
    ok = metrics["mode"] == "medium" and metrics["rootScroll"] <= metrics["rootClient"] + 1 and composer_visible(page)
    report.record(
        "zoom-200-proxy",
        "accessibility",
        "200% 缩放等价视口下布局切到中档且不溢出",
        {"mode": metrics["mode"], "root": [metrics["rootScroll"], metrics["rootClient"]], "composer": composer_visible(page)},
        ok,
        f"mode={metrics['mode']}",
    )
    page.screenshot(path=str(SCREENS / "zoom-200-proxy.png"))
    report.screenshots.append("tests/workbench/artifacts/screens/zoom-200-proxy.png")
    context.close()


def _srgb(channel: float) -> float:
    value = channel / 255.0
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def _luminance(rgb: tuple[float, float, float]) -> float:
    return 0.2126 * _srgb(rgb[0]) + 0.7152 * _srgb(rgb[1]) + 0.0722 * _srgb(rgb[2])


def _contrast(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    high, low = max(_luminance(a), _luminance(b)), min(_luminance(a), _luminance(b))
    return (high + 0.05) / (low + 0.05)


def _blend(fg: tuple[float, float, float], alpha: float, bg: tuple[float, float, float]) -> tuple[float, float, float]:
    return tuple(fg[i] * alpha + bg[i] * (1 - alpha) for i in range(3))


def muted_contrast(report: Report, browser: Browser, url: str) -> None:
    """浅色与冰霜主题的 muted 文本对最暗极光底仍须 >= 4.5:1。"""
    context = browser.new_context(viewport=VIEWPORT, device_scale_factor=1)
    page = context.new_page()
    page.on("pageerror", lambda error: report.page_errors.append(str(error)))
    load(page, url, SETTINGS_WIDTH)
    worst_background = (183.0, 207.0, 238.0)  # 浅色 grad-a 0.38 over #eef1f7
    for palette in ("aurora", "frost"):
        raw = page.evaluate(
            """(palette) => {
              const root = document.querySelector('.wb-root');
              root.setAttribute('data-wb-theme', 'light');
              root.setAttribute('data-wb-palette', palette);
              return getComputedStyle(root).getPropertyValue('--wb-muted').trim();
            }""",
            palette,
        )
        match = re.match(r"rgba?\(([^)]+)\)", raw)
        values = [float(part.strip()) for part in match.group(1).split(",")] if match else []
        if len(values) < 3:
            report.record(f"muted-contrast-{palette}", "accessibility", ">=4.5", raw, False, f"无法解析 {raw!r}")
            continue
        alpha = values[3] if len(values) > 3 else 1.0
        blended = _blend((values[0], values[1], values[2]), alpha, worst_background)
        ratio = _contrast(blended, worst_background)
        report.record(
            f"muted-contrast-{palette}",
            "accessibility",
            "浅色 muted 对比度 >= 4.5:1",
            {"var": raw, "ratio": round(ratio, 2)},
            ratio >= 4.5,
            f"{raw} · {ratio:.2f}:1",
        )
    context.close()


def book_switch_guard(report: Report, browser: Browser, url: str) -> None:
    context = browser.new_context(viewport=VIEWPORT, device_scale_factor=1)
    page = context.new_page()
    page.on("pageerror", lambda error: report.page_errors.append(str(error)))
    load(page, url, SETTINGS_WIDTH)

    page.evaluate("() => window.__workbenchHost.openCanvas('chapter')")
    wait_state(page, "s.canvas.open === true && s.canvas.target.kind === 'chapter'")
    page.wait_for_timeout(150)
    page.locator('[aria-label="章节正文"]').first.fill("未保存：切书前必须确认。")
    wait_state(page, "s.canvas.dirty === true")

    page.select_option('select[aria-label="当前作品"]', "book-b")
    wait_state(page, "s.overlays.length === 1 && s.overlays[0].kind === 'book-switch-confirm'")
    report.record(
        "book-switch-dirty-confirm",
        "draft",
        "有未保存画布修改时切书先确认，取消后留在原书",
        {"book": state(page)["project"]["currentBookId"], "overlay": state(page)["overlays"][0]["kind"]},
        state(page)["project"]["currentBookId"] == "book-a",
        "overlay=book-switch-confirm · 仍为 book-a",
    )
    page.locator('[data-action="cancel-book-switch"]').first.click()
    wait_state(page, "s.overlays.length === 0")
    page.wait_for_timeout(100)
    report.record(
        "book-switch-cancel",
        "draft",
        "取消后留在原书且草稿仍在",
        {"book": state(page)["project"]["currentBookId"], "dirty": state(page)["canvas"]["dirty"]},
        state(page)["project"]["currentBookId"] == "book-a" and state(page)["canvas"]["dirty"],
        "cancel keeps book-a + dirty",
    )

    page.select_option('select[aria-label="当前作品"]', "book-b")
    wait_state(page, "s.overlays.length === 1 && s.overlays[0].kind === 'book-switch-confirm'")
    page.locator('[data-action="confirm-book-switch"]').first.click()
    wait_state(page, "s.project.currentBookId === 'book-b' && s.project.status === 'ready'")
    report.record(
        "book-switch-confirm",
        "draft",
        "确认后切到书二并清空书一授权",
        {"book": state(page)["project"]["currentBookId"], "grants": state(page)["settings"]["grants"]},
        state(page)["project"]["currentBookId"] == "book-b" and state(page)["settings"]["grants"] == [],
        "book-b · grants cleared",
    )
    context.close()


def brief_adopt_preserves_draft(report: Report, browser: Browser, url: str) -> None:
    context = browser.new_context(viewport=VIEWPORT, device_scale_factor=1)
    page = context.new_page()
    page.on("pageerror", lambda error: report.page_errors.append(str(error)))
    load(page, url, SETTINGS_WIDTH)

    page.fill(TEXTAREA, "作者未发送的草稿")
    before = page.evaluate("() => window.__workbenchHost.getTransportStats().turns")
    adopt = page.locator('[data-action="brief-adopt"]').first
    adopt.scroll_into_view_if_needed()
    adopt.click()
    page.wait_for_function(
        "(before) => window.__workbenchHost.getTransportStats().turns > before",
        arg=before,
        timeout=8000,
    )
    page.wait_for_timeout(200)
    value = page.input_value(TEXTAREA)
    report.record(
        "brief-adopt-preserves-draft",
        "draft",
        "采纳建议不覆盖作者未发送的输入框草稿",
        {"composer": value, "turns": page.evaluate("() => window.__workbenchHost.getTransportStats().turns")},
        value == "作者未发送的草稿",
        f"composer={value!r}",
    )
    context.close()


def cross_http(report: Report, browser: Browser, url: str, api_url: str, author_token: str) -> None:
    """真实 FastAPI create_app + HttpTransport：books/snapshot/价格/成本。"""
    context = browser.new_context(viewport=VIEWPORT, device_scale_factor=1)
    page = context.new_page()
    page.on("pageerror", lambda error: report.page_errors.append(str(error)))
    page.add_init_script("window.__fixtureAuthorToken = " + json.dumps(author_token))
    page.goto(f"{url}?api={quote(api_url, safe='')}", wait_until="load")
    wait_ready(page)
    state_now = state(page)
    titles = page.locator('select[aria-label="当前作品"] option').all_text_contents()
    body_text = page.locator(".wb-root").inner_text()
    report.record(
        "cross-http-bootstrap",
        "http",
        "真实 GET /books 信封驱动 bootstrap 到 ready",
        {"status": state_now["project"]["status"], "titles": titles},
        state_now["project"]["status"] == "ready"
        and any("真实 HTTP 作品" in title for title in titles)
        and state_now["project"]["currentBookId"] is not None,
        f"status={state_now['project']['status']} · titles={titles}",
    )
    report.record(
        "cross-http-snapshot",
        "http",
        "真实 {session,asOfSeq,messages} 快照应用到时间线",
        {"messages": [message["text"] for message in state_now["timeline"]["messages"]],
         "lastSeq": state_now["timeline"]["lastSeq"]},
        any("真实 HTTP 快照消息" in message["text"] for message in state_now["timeline"]["messages"])
        and state_now["timeline"]["lastSeq"] > 0,
        f"lastSeq={state_now['timeline']['lastSeq']}",
    )
    report.record(
        "cross-http-snapshot-dom",
        "http",
        "快照历史渲染到真实页面",
        "真实 HTTP 快照消息" in body_text,
        "真实 HTTP 快照消息" in body_text,
        "snapshot rendered",
    )

    page.locator('[data-action="open-settings"]').first.click()
    wait_state(page, "s.overlays.length === 1")
    page.wait_for_selector('[data-price-model="http-model"]', timeout=8000)
    row = page.locator('[data-price-model="http-model"]').first
    row.locator('[data-field="input"]').fill("2")
    row.locator('[data-field="output"]').fill("8")
    row.locator('[data-action="save-price"]').click()
    page.wait_for_selector("[data-price-receipt]", timeout=8000)
    receipt_text = page.locator("[data-price-receipt]").inner_text()
    state_after = state(page)
    report.record(
        "cross-http-price",
        "http",
        "真实 PUT prices 接受数字 expectedRev 并返回回执",
        {"receipt": receipt_text.replace("\n", " / "), "rev": state_after["settings"]["priceReceipt"].get("rev") if state_after["settings"]["priceReceipt"] else None},
        "已保存 1 条" in receipt_text
        and state_after["settings"]["priceReceipt"] is not None
        and state_after["settings"]["priceReceipt"]["rev"] >= 1,
        receipt_text.replace("\n", " / "),
    )
    page.keyboard.press("Escape")
    wait_state(page, "s.overlays.length === 0")

    page.evaluate("() => window.__workbenchHost.openCanvas('cost')")
    page.wait_for_function(
        "() => { const s = window.__workbenchHost.getState(); return s.settings.costs !== null; }",
        timeout=8000,
    )
    costs = state(page)["settings"]["costs"]
    report.record(
        "cross-http-costs",
        "http",
        "真实 GET /costs 结果按工作台报表形状归一化",
        {"groupBy": costs["groupBy"], "totals": costs["totals"]},
        costs["groupBy"] == "chapter" and isinstance(costs["totals"], list),
        f"groupBy={costs['groupBy']} · totals={len(costs['totals'])}",
    )
    context.close()


def bundle_hygiene(report: Report) -> dict:
    bundle = ROOT / "packages" / "workbench" / "dist" / "workbench.js"
    css = ROOT / "packages" / "workbench" / "dist" / "workbench.css"
    text = bundle.read_text(encoding="utf-8")
    patterns = {
        "openai_key": r"\bsk-[A-Za-z0-9]{16,}",
        "aws_key": r"AKIA[0-9A-Z]{16}",
        "windows_user_path": r"C:\\\\Users\\\\",
        "mac_user_path": r"/Users/[A-Za-z][^/\s\"']*/",
        "linux_home_path": r"/home/[A-Za-z][^/\s\"']*/",
        "private_key": r"BEGIN (RSA|OPENSSH|EC) PRIVATE KEY",
        "author_data": r"长夜行舟|春山可望|echo-large|appr-1|book-a",
    }
    hits = {name: re.findall(pattern, text) for name, pattern in patterns.items()}
    hits = {name: matches[:3] for name, matches in hits.items() if matches}
    ok = not hits
    report.record(
        "bundle-hygiene",
        "bundle",
        "产物不含作者数据、本机路径或密钥",
        hits or "clean",
        ok,
        f"{bundle.stat().st_size} bytes · {'clean' if ok else hits}",
    )
    exports_ok = "mountWorkbench" in text and "FakeTransport" in text
    report.record("bundle-exports", "bundle", "同一产物导出 mountWorkbench 与 FakeTransport", exports_ok, exports_ok, "exports")
    return {
        "workbenchJs": str(bundle.relative_to(ROOT)),
        "workbenchJsBytes": bundle.stat().st_size,
        "workbenchCss": str(css.relative_to(ROOT)),
        "workbenchCssBytes": css.stat().st_size,
        "hygiene": hits or "clean",
    }


def node_tests(report: Report) -> dict:
    command = ["node", "--test", "tests/workbench/node/core.test.mjs",
               "tests/workbench/node/host-dsh.test.mjs", "tests/workbench/node/http-contract.test.mjs"]
    completed = subprocess.run(command, cwd=str(ROOT), capture_output=True, text=True, timeout=120)
    output = (completed.stdout + completed.stderr).strip()
    match = re.search(r"ℹ pass (\d+)", output)
    fail_match = re.search(r"ℹ fail (\d+)", output)
    passed = int(match.group(1)) if match else 0
    failed = int(fail_match.group(1)) if fail_match else 0
    if not passed and completed.returncode == 0:
        passed = len(re.findall(r"^ok \d+", output, re.M))
    ok = completed.returncode == 0 and failed == 0 and passed > 0
    report.record(
        "node-unit-tests",
        "unit",
        "reducer、宿主通道与 HTTP 契约测试实际执行且全部通过",
        {"passed": passed, "failed": failed, "exit": completed.returncode},
        ok,
        f"pass {passed} · fail {failed} · exit {completed.returncode}",
    )
    return {"command": " ".join(command), "exitCode": completed.returncode, "passed": passed, "failed": failed, "outputTail": output[-2000:]}


def main() -> int:
    report = Report()
    shutil.rmtree(ARTIFACTS, ignore_errors=True)
    SCREENS.mkdir(parents=True, exist_ok=True)

    build = bundle_hygiene(report)
    node_result = node_tests(report)

    server, url = start_server()
    api_server = None
    api_url = None
    author_token = secrets.token_urlsafe(32)
    try:
        api_server, api_url = start_api_server(author_token)
    except Exception:
        report.record("api-fixture", "runner", "真实 FastAPI 夹具可启动", traceback.format_exc(), False, "api fixture failed")
        traceback.print_exc()
    executable = find_chromium()
    try:
        with sync_playwright() as playwright:
            launch_args = {"headless": True, "args": ["--no-sandbox", "--disable-dev-shm-usage"]}
            if executable:
                launch_args["executable_path"] = executable
            browser = playwright.chromium.launch(**launch_args)
            browser_version = browser.version
            matrix(report, browser, url)
            keyboard_settings(report, browser, url)
            permissions_layers(report, browser, url)
            draft_isolation(report, browser, url)
            duplicate_submit(report, browser, url)
            late_response(report, browser, url)
            approvals(report, browser, url)
            canvas_guards(report, browser, url)
            cost_and_keyboard_canvas(report, browser, url)
            font_scaling(report, browser, url)
            muted_contrast(report, browser, url)
            book_switch_guard(report, browser, url)
            brief_adopt_preserves_draft(report, browser, url)
            if api_url:
                cross_http(report, browser, url, api_url, author_token)
            browser.close()
    except Exception:
        report.record("runner", "runner", "无异常", traceback.format_exc(), False, "runner exception")
        traceback.print_exc()
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except Exception:
            server.kill()
        if api_server is not None:
            api_server.terminate()
            try:
                api_server.wait(timeout=5)
            except Exception:
                api_server.kill()

    runtime_ok = not report.page_errors
    report.record(
        "runtime-errors",
        "runtime",
        "无未捕获页面异常",
        report.page_errors[:5],
        runtime_ok,
        "clean" if runtime_ok else f"{len(report.page_errors)} errors",
    )

    passed = sum(1 for row in report.rows if row["status"] == "PASS")
    failed = sum(1 for row in report.rows if row["status"] == "FAIL")
    payload = {
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "phase": 5,
        "command": "PLAYWRIGHT_BROWSERS_PATH=<playwright cache> python tests/workbench/run.py",
        "viewport": VIEWPORT,
        "browser": {"version": browser_version if "browser_version" in locals() else None, "executable": executable},
        "summary": {"total": len(report.rows), "passed": passed, "failed": failed},
        "checks": report.rows,
        "screenshots": report.screenshots,
        "build": build,
        "nodeTests": node_result,
        "consoleErrors": report.console_errors[:10],
    }
    (ARTIFACTS / "report.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n==== 工作台验收 ====")
    print(f"total {len(report.rows)} · passed {passed} · failed {failed}")
    for row in report.rows:
        if row["status"] == "FAIL":
            print(f"FAIL {row['id']} expected={row['expected']} actual={row['actual']} details={row['details']}")
    print(f"report: {ARTIFACTS / 'report.json'}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
