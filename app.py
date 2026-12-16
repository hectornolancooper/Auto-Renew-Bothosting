from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC


# ============================================================
# 1. 环境变量
# ============================================================

EMAIL = os.getenv("EMAIL", "").strip()
PASSWORD = os.getenv("PASSWORD", "")

TG_BOT_TOKEN = os.getenv("TG_BOT_TOKEN", "").strip()
TG_CHAT_ID = os.getenv("TG_CHAT_ID", "").strip()

IS_PROXY = os.getenv("IS_PROXY", "true").strip().lower() in ("1", "true", "yes", "on")
PROXY_SERVER = os.getenv(
    "PROXY_SERVER",
    "socks5://fi20.bot-hosting.cloud:27558"
).strip()

PROXY_USERNAME = os.getenv("PROXY_USERNAME", "")
PROXY_PASSWORD = os.getenv("PROXY_PASSWORD", "")

HEADLESS = os.getenv("HEADLESS", "false").strip().lower() in ("1", "true", "yes", "on")

BASE_URL = "https://bot-hosting.net"
BILLING_URL = f"{BASE_URL}/dash/billings"

PAGE_TIMEOUT = 45
ELEMENT_TIMEOUT = 25


# ============================================================
# 2. 通用工具
# ============================================================

def log(message):
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}", flush=True)


def build_proxy_url():
    """为 requests 构造带认证信息的 SOCKS5 URL（如需要）。"""
    if not IS_PROXY:
        return None

    if not PROXY_SERVER:
        raise RuntimeError("IS_PROXY=true，但 PROXY_SERVER 为空")

    parsed = urlsplit(PROXY_SERVER if "://" in PROXY_SERVER else f"socks5h://{PROXY_SERVER}")
    scheme = parsed.scheme or "socks5h"
    host = parsed.hostname
    port = parsed.port

    if not host or not port:
        raise RuntimeError(f"代理地址格式不正确：{PROXY_SERVER}")

    if PROXY_USERNAME or PROXY_PASSWORD:
        user = quote(PROXY_USERNAME, safe="")
        password = quote(PROXY_PASSWORD, safe="")
        auth = f"{user}:{password}@"
    else:
        auth = ""

    # socks5h 让 DNS 解析也通过代理进行
    if scheme in ("socks5", "socks5h"):
        scheme = "socks5h"

    return f"{scheme}://{auth}{host}:{port}"


def build_selenium_proxy():
    """
    SeleniumBase 接收代理服务器地址。
    认证信息通过 user:password@host:port 形式传入。
    如果 SOCKS5 服务不要求认证，只传入主机和端口。
    """
    if not IS_PROXY:
        return None

    parsed = urlsplit(PROXY_SERVER if "://" in PROXY_SERVER else f"socks5://{PROXY_SERVER}")
    host = parsed.hostname
    port = parsed.port

    if not host or not port:
        raise RuntimeError(f"代理地址格式不正确：{PROXY_SERVER}")

    if PROXY_USERNAME or PROXY_PASSWORD:
        user = quote(PROXY_USERNAME, safe="")
        password = quote(PROXY_PASSWORD, safe="")
        return f"socks5://{user}:{password}@{host}:{port}"

    return f"socks5://{host}:{port}"


def send_telegram(message):
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        log("⚠️ Telegram 配置不完整，跳过通知")
        return False

    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
    try:
        response = requests.post(
            url,
            json={"chat_id": TG_CHAT_ID, "text": message},
            timeout=20
        )
        if response.ok:
            log("✅ Telegram 通知发送成功")
            return True

        # 不输出 token，也不打印完整请求 URL
        log(f"❌ Telegram 通知失败：HTTP {response.status_code}，{response.text[:500]}")
        return False
    except Exception as exc:
        log(f"❌ Telegram 通知异常：{exc}")
        return False


def check_proxy():
    if not IS_PROXY:
        log("ℹ️ 未启用代理")
        return

    proxy_url = build_proxy_url()
    proxies = {"http": proxy_url, "https": proxy_url}

    log(f"检查 SOCKS5 代理：{urlsplit(PROXY_SERVER).hostname}:{urlsplit(PROXY_SERVER).port}")
    try:
        response = requests.get(
            "https://api.ipify.org",
            proxies=proxies,
            timeout=25
        )
        response.raise_for_status()
        log(f"✅ 代理连接成功，出口 IP：{response.text.strip()}")
    except Exception as exc:
        raise RuntimeError(
            "SOCKS5 代理连接失败。请检查 Bot-Hosting 服务、端口及代理认证信息。"
            f" 原因：{exc}"
        ) from exc


# ============================================================
# 3. 页面操作
# ============================================================

def wait_for_page(sb, timeout=PAGE_TIMEOUT):
    WebDriverWait(sb.driver, timeout).until(
        lambda driver: driver.execute_script("return document.readyState") == "complete"
    )


def click_continue_with_email(sb):
    """登录页先填写邮箱，再点击 Continue with email。"""
    email_selectors = [
        'input[type="email"]',
        'input[name="email"]',
        'input[placeholder*="email" i]',
    ]
