import json
import os
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

STATE_FILE = "state.json"
CREATOR_MARKERS = ("我的作品", "我的小说", "创建作品", "创建新书", "章节管理", "创作中心")


def _harden_file(path: Path) -> None:
    """P3-C14: 收紧登录态文件权限为 0o600（POSIX）并尝试调用 bridge.harden_secret_file。"""
    if os.name != "nt":
        os.chmod(path, 0o600)
    try:
        from integration import bridge
        bridge.harden_secret_file(path)
    except Exception:
        pass


def save_storage_state_atomic(path: Path, state: dict) -> None:
    """校验 cookies 非空并以 0o600 原子写入登录态文件。"""
    if not isinstance(state, dict) or not state.get("cookies"):
        raise RuntimeError("没有有效的登录 Cookie，登录状态未保存")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.{os.getpid()}.{time.time_ns()}.tmp")
    raw = json.dumps(state, ensure_ascii=False, indent=2).encode("utf-8")
    try:
        if os.name != "nt":
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
        else:
            with open(tmp, "wb") as handle:
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
        os.replace(tmp, target)
        _harden_file(target)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def login():
    print("准备启动浏览器...")
    state_path = Path(STATE_FILE)
    with sync_playwright() as p:
        # 打开 Chromium 浏览器，非无头模式（需要您看到界面扫码）
        browser = p.chromium.launch(headless=False)
        try:
            if state_path.is_file():
                print(f"找到已有的 {STATE_FILE}，将加载现有登录状态尝试打开...")
                context = browser.new_context(storage_state=str(state_path))
            else:
                context = browser.new_context()

            page = context.new_page()

            print("正在打开番茄小说作家后台...")
            try:
                page.goto("https://fanqienovel.com/main/writer/?enter_from=author_zone", timeout=60000)
            except Exception as e:
                print(f"打开网页遇到问题，请检查网络: {e}")
                print("浏览器仍然保持打开，您可以手动在地址栏输入 https://fanqienovel.com/writer")

            print("\n" + "=" * 50)
            print("请在弹出的浏览器窗口中登录您的账号（可以密码、验证码或扫码登录）。")
            print("如果您已经登录完成，并且看到了作家后台首页，请回到这个黑框/终端里按【回车键】！")
            print("=" * 50 + "\n")

            input(">>> 确认登录完成后，请按回车键以保存登录状态并退出：")

            page.goto("https://fanqienovel.com/main/writer/book-manage", timeout=60000)
            page.wait_for_timeout(1200)
            if "book-manage" not in page.url:
                raise RuntimeError("尚未进入作品管理页，登录状态未保存")
            visible = page.locator("body").inner_text(timeout=10000)
            if not any(marker in visible for marker in CREATOR_MARKERS):
                raise RuntimeError("无法确认作者后台，登录状态未保存")

            saved = context.storage_state()
            save_storage_state_atomic(state_path, saved)
            print(f"\n登录状态已安全保存到 {STATE_FILE}（权限已收紧）！")
            print("以后运行自动发布脚本时，会自动加载这个文件，无需再次手动登录。")
        finally:
            browser.close()


if __name__ == "__main__":
    login()
