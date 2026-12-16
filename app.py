
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import re
import sys
import time
import requests

from datetime import datetime
from seleniumbase import SB
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC


# ============================================================
# 1. 环境变量配置
# ============================================================

EMAIL = os.environ.get("EMAIL", "").strip()
PASSWORD = os.environ.get("PASSWORD", "")

TG_CHAT_ID = os.environ.get("TG_CHAT_ID", "").strip()
TG_BOT_TOKEN = os.environ.get("TG_BOT_TOKEN", "").strip()

IS_PROXY = os.environ.get("IS_PROXY", "false").strip().lower() == "true"

PROXY_SERVER = os.environ.get(
    "PROXY_SERVER",
    "socks5://127.0.0.1:1080"
).strip()

HEADLESS = os.environ.get("HEADLESS", "true").strip().lower() == "true"

BASE_URL = "https://bot-hosting.net"
LOGIN_URL = BASE_URL + "/login"
BILLING_URL = BASE_URL + "/dash/billings"

if not EMAIL or not PASSWORD:
    print("❌ 未配置 EMAIL 或 PASSWORD")
    sys.exit(1)


# ============================================================
# 2. Telegram 通知
# ============================================================

def send_telegram_message(message):

    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        print("⚠️ Telegram 未配置，跳过通知")
        return False

    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"

    try:
        response = requests.post(
            url,
            json={
                "chat_id": TG_CHAT_ID.strip(),
                "text": message
            },
            timeout=20
        )

        try:
            result = response.json()
        except ValueError:
            result = {}

        if response.ok and result.get("ok") is True:
            print("✅ Telegram 通知发送成功")
            return True

        print("❌ Telegram 通知失败")
        print("HTTP 状态码:", response.status_code)
        print(
            "Telegram 错误:",
            result.get("description", response.text[:500])
        )

        return False

    except requests.RequestException as e:
        print("❌ Telegram 网络请求失败:", str(e))
        return False


def mask_email(email):

    if "@" not in email:
        return "****"

    name, domain = email.split("@", 1)

    if len(name) <= 2:
        return name[0] + "***@" + domain if name else "***@" + domain

    return name[:2] + "****@" + domain


def format_notification(status, extra="", error="", expiry_date=""):

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    lines = [
        "🇫🇮 Bot-hosting 续期通知",
        "",
        status,
        f"👤 登录账户: {mask_email(EMAIL)}"
    ]

    if expiry_date:
        lines.append(f"📅 到期时间: {expiry_date}")

    if extra:
        lines.append(extra)

    if error:
        lines.append(f"⚠️ 错误信息: {error}")

    lines.append(f"⏱️ 时间: {now}")

    return "\n".join(lines)


# ============================================================
# 3. 网络和代理
# ============================================================

def get_current_ip():

    proxies = None

    if IS_PROXY:
        proxies = {
            "http": PROXY_SERVER,
            "https": PROXY_SERVER
        }

    try:
        response = requests.get(
            "https://api.ip.sb/ip",
            proxies=proxies,
            timeout=15,
            trust_env=False
        )

        response.raise_for_status()
        return response.text.strip()

    except Exception as e:
        print("⚠️ 获取出口 IP 失败:", str(e))
        return "获取失败"


def print_proxy_status():

    print("\n【网络配置检查】")

    if IS_PROXY:
        print("🔗 代理状态: 已开启")
        print("🔗 代理地址:", PROXY_SERVER)
    else:
        print("🔗 代理状态: 已关闭")
        print("🌐 浏览器和 Python 请求使用直连")

    print("📍 当前出口 IP:", get_current_ip())


# ============================================================
# 4. 页面工具
# ============================================================

def get_page_text(sb):

    try:
        return sb.driver.execute_script(
            "return document.body.innerText || '';"
        ) or ""

    except Exception:
        return ""


def wait_page(sb, seconds=3):

    time.sleep(seconds)

    try:
        sb.wait_for_ready_state_complete()
    except Exception:
        pass


def print_login_diagnostics(sb):

    print("\n" + "=" * 55)
    print("登录页面诊断")
    print("=" * 55)

    try:
        print("当前 URL:", sb.driver.current_url)
        print("页面标题:", sb.driver.title)

        print("\n页面可见文字:")
        print(get_page_text(sb)[:5000])

    except Exception as e:
        print("诊断失败:", str(e))

    print("=" * 55)


def is_logged_in(sb):

    current_url = sb.driver.current_url.lower()

    if "/login" in current_url:
        return False

    if "error=" in current_url:
        return False

    return True


# ============================================================
# 5. 登录页面处理
# ============================================================

def find_visible_element(sb, selectors):

    for selector in selectors:

        try:
            elements = sb.driver.find_elements(
                By.CSS_SELECTOR,
                selector
            )

            for element in elements:

                if element.is_displayed():
                    return element

        except Exception:
            continue

    return None


def click_continue_with_email(sb):

    print("🖱️ 点击 Continue with email...")

    xpath_list = [
        "//button[contains(normalize-space(.), 'Continue with email')]",
        "//*[@role='button' and contains(normalize-space(.), 'Continue with email')]",
        "//a[contains(normalize-space(.), 'Continue with email')]"
    ]

    for xpath in xpath_list:

        try:
            button = WebDriverWait(
                sb.driver,
                5
            ).until(
                EC.element_to_be_clickable(
                    (By.XPATH, xpath)
                )
            )

            button.click()

            print("✅ 已点击 Continue with email")

            return True

        except Exception:
            continue

    print("❌ 未找到 Continue with email 按钮")

    return False


def login(sb):

    print("\n🚀 启动浏览器")
    print("🌐 访问:", LOGIN_URL)

    sb.open(LOGIN_URL)
    wait_page(sb, 4)

    # --------------------------------------------------------
    # 第一步：检查邮箱输入框
    # --------------------------------------------------------

    email_element = find_visible_element(
        sb,
        [
            'input[type="email"]',
            'input[name="email"]'
        ]
    )

    # 如果没有邮箱输入框，先尝试打开邮箱登录入口
    if not email_element:

        if not click_continue_with_email(sb):
            print_login_diagnostics(sb)
            return False

        try:
            email_element = WebDriverWait(
                sb.driver,
                15
            ).until(
                EC.visibility_of_element_located(
                    (
                        By.CSS_SELECTOR,
                        'input[type="email"]'
                    )
                )
            )

        except Exception as e:

            print("❌ 邮箱输入框未找到:", str(e))
            print_login_diagnostics(sb)

            return False

    print("✅ 已经显示邮箱输入框")

    # --------------------------------------------------------
    # 第二步：填写邮箱
    # --------------------------------------------------------

    try:

        email_element.clear()
        email_element.send_keys(EMAIL)

        print("📧 邮箱填写完成")

    except Exception as e:

        print("❌ 邮箱填写失败:", str(e))
        print_login_diagnostics(sb)

        return False

    # --------------------------------------------------------
    # 第三步：点击 Continue with email
    # --------------------------------------------------------

    if not click_continue_with_email(sb):

        print_login_diagnostics(sb)
        return False

    # --------------------------------------------------------
    # 第四步：等待密码输入框
    # --------------------------------------------------------

    print("⏳ 等待密码输入框...")

    try:

        password_element = WebDriverWait(
            sb.driver,
            20
        ).until(
            EC.visibility_of_element_located(
                (By.CSS_SELECTOR, 'input[type="password"]')
            )
        )

        print("✅ 密码输入框已出现")

    except Exception as e:

        print("❌ 密码输入框未找到:", str(e))
        print_login_diagnostics(sb)

        return False

    # --------------------------------------------------------
    # 第五步：填写密码
    # --------------------------------------------------------

    try:

        password_element.clear()
        password_element.send_keys(PASSWORD)

        print("🔑 密码填写完成")

    except Exception as e:

        print("❌ 密码填写失败:", str(e))
        print_login_diagnostics(sb)

        return False

    # --------------------------------------------------------
    # 第六步：检查人机验证
    # --------------------------------------------------------

    try:

        challenge = sb.driver.execute_script("""
            return !!document.querySelector(
                'iframe[src*="challenges.cloudflare.com"],
                .cf-turnstile'
            );
        """)

    except Exception:
        challenge = False

    if challenge:

        print("\n🛡️ 检测到网站人机验证")
        print("⚠️ 需要通过网站支持的人工方式完成验证。")

        print_login_diagnostics(sb)

        return False

    # --------------------------------------------------------
    # 第七步：提交密码
    # --------------------------------------------------------

    print("🖱️ 提交登录...")

    try:

        submit_button = WebDriverWait(
            sb.driver,
            15
        ).until(
            EC.element_to_be_clickable(
                (By.CSS_SELECTOR, 'button[type="submit"]')
            )
        )

        submit_button.click()

        print("✅ 登录提交按钮已点击")

    except Exception as e:

        print("❌ 登录提交失败:", str(e))
        print_login_diagnostics(sb)

        return False

    # --------------------------------------------------------
    # 第八步：等待服务器认证
    # --------------------------------------------------------

    print("⏳ 等待服务器处理登录...")

    try:

        WebDriverWait(sb.driver, 25).until(
            lambda driver: (
                "/login" not in driver.current_url.lower()
                or "error=" in driver.current_url.lower()
                or "invalid" in driver.page_source.lower()
            )
        )

    except Exception:
        print("⚠️ 登录后页面暂未发生明显变化")

    wait_page(sb, 3)

    print_login_diagnostics(sb)

    current_url = sb.driver.current_url.lower()
    page_text = get_page_text(sb).lower()

    if "error=disconnect" in current_url:

        print("❌ 服务器返回 error=disconnect")
        print("可能原因：代理出口限制、认证会话异常或服务器拒绝请求。")

        return False

    if "/login" in current_url:

        print("❌ 登录后仍然停留在登录页面")

        return False

    if any(
        word in page_text
        for word in [
            "invalid email",
            "invalid password",
            "incorrect password",
            "authentication failed"
        ]
    ):

        print("❌ 页面提示账号或密码验证失败")

        return False

    if not is_logged_in(sb):

        print("❌ 登录状态未确认")

        return False

    print("✅ 登录页面已跳转")

    return True


# ============================================================
# 6. 日期识别
# ============================================================

DATE_PATTERNS = [
    r"\b\d{4}-\d{1,2}-\d{1,2}\b",
    r"\b\d{4}/\d{1,2}/\d{1,2}\b",
    r"\b\d{1,2}/\d{1,2}/\d{4}\b",
    r"\b\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}\b",
    r"\b[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4}\b"
]


def normalize_date(date_string):

    formats = [
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%m/%d/%Y",
        "%d/%m/%Y",
        "%d %b %Y",
        "%d %B %Y",
        "%b %d, %Y",
        "%b %d %Y",
        "%B %d, %Y",
        "%B %d %Y"
    ]

    for fmt in formats:

        try:

            result = datetime.strptime(
                date_string.strip(),
                fmt
            )

            return result.strftime("%Y/%m/%d")

        except ValueError:
            continue

    return date_string


def find_date(text):

    if not text:
        return None

    for pattern in DATE_PATTERNS:

        match = re.search(pattern, text, re.I)

        if match:
            return normalize_date(match.group(0))

    return None


def extract_expiry_date(page_text):

    if not page_text:
        return None

    keywords = [
        "expires",
        "expiry",
        "expiration",
        "expire date",
        "expiration date",
        "next renewal",
        "renewal date",
        "到期",
        "过期",
        "续期日期"
    ]

    lines = page_text.splitlines()

    for index, line in enumerate(lines):

        if any(word in line.lower() for word in keywords):

            result = find_date(line)

            if result:
                return result

            if index + 1 < len(lines):

                result = find_date(lines[index + 1])

                if result:
                    return result

    return None


# ============================================================
# 7. 账单页面诊断
# ============================================================

def diagnose_billing_page(sb):

    print("\n" + "=" * 55)
    print("账单页面 DOM 诊断")
    print("=" * 55)

    print("URL:", sb.driver.current_url)
    print("标题:", sb.driver.title)

    print("\n【页面文字】")
    print(get_page_text(sb)[:10000])

    print("\n【按钮】")

    try:

        buttons = sb.driver.execute_script("""
            return Array.from(document.querySelectorAll(
                'button, input[type="button"], input[type="submit"], [role="button"]'
            )).map(el => ({
                tag: el.tagName,
                text: (el.innerText || el.value || '').trim(),
                disabled: !!el.disabled,
                class: typeof el.className === 'string'
                    ? el.className : ''
            }));
        """)

        for item in buttons:
            print(item)

    except Exception as e:
        print("按钮诊断失败:", str(e))

    print("\n【日期及续期元素】")

    try:

        elements = sb.driver.execute_script("""
            return Array.from(document.querySelectorAll(
                'time, [datetime], [class*="date"], [class*="expire"], [class*="renew"], [class*="meta"]'
            )).map(el => ({
                tag: el.tagName,
                text: (el.innerText || '').trim(),
                datetime: el.getAttribute('datetime'),
                class: typeof el.className === 'string'
                    ? el.className : ''
            })).filter(el => el.text || el.datetime);
        """)

        for item in elements:
            print(item)

    except Exception as e:
        print("日期诊断失败:", str(e))

    print("=" * 55)


# ============================================================
# 8. 续期按钮识别
# ============================================================

def inspect_renew_buttons(sb):

    print("\n🔍 检查续期按钮")

    try:

        buttons = sb.driver.find_elements(
            By.CSS_SELECTOR,
            "button, [role='button'], a"
        )

    except Exception as e:

        print("按钮读取失败:", str(e))
        return None, None

    countdown = None
    renew_button = None

    for button in buttons:

        try:

            if not button.is_displayed():
                continue

            text = (button.text or "").strip()

            if not text:
                continue

            print("按钮:", text[:150])

            match = re.search(
                r"(?:Renew in|Renewal cooldown)\s+(\d{1,3}:\d{2}:\d{2})",
                text,
                re.I
            )

            if match:
                countdown = match.group(1)
                continue

            if re.fullmatch(
                r"Renew free plan|Renew",
                text,
                re.I
            ):

                if button.is_enabled():
                    renew_button = button

        except Exception:
            continue

    return renew_button, countdown


def format_countdown(value):

    try:

        h, m, s = map(int, value.split(":"))

        if h > 0:
            return f"{h}小时{m}分钟"

        if m > 0:
            return f"{m}分钟"

        return f"{s}秒"

    except Exception:
        return value


# ============================================================
# 9. 续期结果检查
# ============================================================

def verify_renewal(sb, old_expiry):

    print("\n⏳ 等待续期结果更新")

    wait_page(sb, 5)

    try:
        sb.refresh()
    except Exception as e:
        print("刷新失败:", str(e))

    wait_page(sb, 5)

    if "/dash/billings" not in sb.driver.current_url:

        print("❌ 刷新后离开账单页面")

        send_telegram_message(
            format_notification(
                "⚠️ 续期结果未知",
                error="刷新后未能保持在账单页面",
                expiry_date=old_expiry or ""
            )
        )

        return False

    new_text = get_page_text(sb)
    new_expiry = extract_expiry_date(new_text)

    print("\n【续期后状态】")

    if new_expiry:
        print("新到期日期:", new_expiry)
    else:
        print("⚠️ 未识别到新的到期日期")

    countdown_match = re.search(
        r"(?:Renewal cooldown|Renew in)\s+(\d{1,3}:\d{2}:\d{2})",
        new_text,
        re.I
    )

    if new_expiry and new_expiry != old_expiry:

        print("✅ 到期日期发生变化")

        send_telegram_message(
            format_notification(
                "✅ 续期成功：到期日期已更新",
                expiry_date=new_expiry
            )
        )

        return True

    if countdown_match:

        countdown = countdown_match.group(1)

        print("检测到续期冷却倒计时:", countdown)

        send_telegram_message(
            format_notification(
                "⏳ 已检测到续期冷却倒计时",
                extra=f"下次可续期时间: {format_countdown(countdown)}后",
                expiry_date=new_expiry or old_expiry or ""
            )
        )

        print("⚠️ 已检测到冷却状态，但仍建议核对到期日期")
        return False

    print("⚠️ 暂时无法确认续期成功")

    send_telegram_message(
        format_notification(
            "⚠️ 续期结果未知",
            extra="请登录网站手动检查续期状态",
            expiry_date=new_expiry or old_expiry or ""
        )
    )

    return False


# ============================================================
# 10. 主流程
# ============================================================

def main():

    print("#" * 45)
    print("       Bot-hosting 自动续期")
    print("#" * 45)

    print_proxy_status()

    sb_kwargs = {
        "headless": HEADLESS,
        "locale_code": "en-US"
    }

    if IS_PROXY:

        if not PROXY_SERVER:
            print("❌ IS_PROXY=true，但 PROXY_SERVER 为空")
            return

        sb_kwargs["proxy"] = PROXY_SERVER

    print("\n【浏览器配置】")

    print("HEADLESS:", HEADLESS)
    print("IS_PROXY:", IS_PROXY)

    if IS_PROXY:
        print("浏览器代理:", PROXY_SERVER)
    else:
        print("浏览器代理: 无")

    try:

        with SB(**sb_kwargs) as sb:

            # ------------------------------------------------
            # 登录
            # ------------------------------------------------

            if not login(sb):

                print("❌ 自动登录失败")

                send_telegram_message(
                    format_notification(
                        "❌ Bot-Hosting 登录失败",
                        error="登录未成功，请查看 Actions 登录诊断日志"
                    )
                )

                return

            # ------------------------------------------------
            # 访问账单页面
            # ------------------------------------------------

            print("\n🌐 打开账单页面")

            sb.open(BILLING_URL)
            wait_page(sb, 5)

            current_url = sb.driver.current_url

            print("当前 URL:", current_url)
            print("页面标题:", sb.driver.title)

            if "/dash/billings" not in current_url:

                print("❌ 未能进入账单页面")

                print_login_diagnostics(sb)

                send_telegram_message(
                    format_notification(
                        "❌ 登录失败",
                        error="登录后无法访问账单页面"
                    )
                )

                return

            print("✅ 登录成功，已到达账单页")

            # ------------------------------------------------
            # DOM 诊断
            # ------------------------------------------------

            diagnose_billing_page(sb)

            # ------------------------------------------------
            # 到期日期
            # ------------------------------------------------

            page_text = get_page_text(sb)
            current_expiry = extract_expiry_date(page_text)

            print("\n📅 当前到期日期:", current_expiry or "未获取到")

            # ------------------------------------------------
            # 续期按钮
            # ------------------------------------------------

            renew_button, countdown = inspect_renew_buttons(sb)

            if countdown:

                friendly = format_countdown(countdown)

                print("⏳ 当前处于续期冷却期:", countdown)

                send_telegram_message(
                    format_notification(
                        "⏳ 尚未到续期时间",
                        extra=f"剩余时间: {friendly}",
                        expiry_date=current_expiry or ""
                    )
                )

                return

            if not renew_button:

                print("⚠️ 未找到明确可用的续期按钮")

                send_telegram_message(
                    format_notification(
                        "⚠️ 无法确认续期状态",
                        extra="未找到可用续期按钮或倒计时，请检查 DOM 诊断结果",
                        expiry_date=current_expiry or ""
                    )
                )

                return

            # ------------------------------------------------
            # 点击续期入口
            # ------------------------------------------------

            print("\n🔄 找到续期按钮，准备点击")

            try:

                renew_button.click()
                wait_page(sb, 3)

            except Exception as e:

                print("❌ 点击续期入口失败:", str(e))

                send_telegram_message(
                    format_notification(
                        "❌ 续期失败",
                        error="点击续期入口失败",
                        expiry_date=current_expiry or ""
                    )
                )

                return

            # ------------------------------------------------
            # 检查确认弹窗
            # ------------------------------------------------

            print("\n🔍 检查续期确认弹窗")

            try:

                dialogs = sb.driver.find_elements(
                    By.CSS_SELECTOR,
                    '[role="dialog"]'
                )

                confirm_button = None

                for dialog in dialogs:

                    buttons = dialog.find_elements(
                        By.CSS_SELECTOR,
                        "button"
                    )

                    for button in buttons:

                        text = (button.text or "").strip()

                        if (
                            re.fullmatch(
                                r"Renew(?: free plan)?",
                                text,
                                re.I
                            )
                            and button.is_displayed()
                            and button.is_enabled()
                        ):

                            confirm_button = button
                            break

                    if confirm_button:
                        break

                if not confirm_button:

                    print("⚠️ 未找到明确的续期确认按钮")

                    diagnose_billing_page(sb)

                    send_telegram_message(
                        format_notification(
                            "⚠️ 续期待确认",
                            extra="未找到明确的确认按钮，请手动检查弹窗",
                            expiry_date=current_expiry or ""
                        )
                    )

                    return

                print("🔄 点击续期确认按钮")

                confirm_button.click()

            except Exception as e:

                print("❌ 续期确认操作失败:", str(e))

                send_telegram_message(
                    format_notification(
                        "❌ 续期失败",
                        error="确认按钮操作失败",
                        expiry_date=current_expiry or ""
                    )
                )

                return

            # ------------------------------------------------
            # 检查结果
            # ------------------------------------------------

            verify_renewal(sb, current_expiry)

            print("\n🏁 脚本执行完毕")

    except Exception as e:

        error_message = f"{type(e).__name__}: {str(e)[:200]}"

        print("\n❌ 程序发生异常:", error_message)

        send_telegram_message(
            format_notification(
                "❌ 脚本运行异常",
                error=error_message
            )
        )


# ============================================================
# 11. 程序入口
# ============================================================

if __name__ == "__main__":
    main()
