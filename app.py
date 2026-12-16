
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import re
import sys
import time
import requests
from datetime import datetime
from seleniumbase import SB


# ============================================================
# 1. 环境变量配置
# ============================================================

EMAIL = os.environ.get("EMAIL", "").strip()
PASSWORD = os.environ.get("PASSWORD", "")

TG_CHAT_ID = os.environ.get("TG_CHAT_ID", "").strip()
TG_BOT_TOKEN = os.environ.get("TG_BOT_TOKEN", "").strip()

IS_PROXY = os.environ.get("IS_PROXY", "false").lower() == "true"
PROXY_SERVER = os.environ.get(
    "PROXY_SERVER", "socks5://127.0.0.1:1080"
).strip()

HEADLESS = os.environ.get("HEADLESS", "false").lower() == "true"

BASE_URL = "https://bot-hosting.net"
BILLING_URL = BASE_URL + "/dash/billings"


if not EMAIL or not PASSWORD:
    print("❌ 未配置 EMAIL 或 PASSWORD，脚本终止")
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
                "chat_id": TG_CHAT_ID,
                "text": message
            },
            timeout=15
        )

        response.raise_for_status()
        result = response.json()

        if result.get("ok") is True:
            print("✅ Telegram 通知发送成功")
            return True

        print("❌ Telegram 返回失败:", result.get("description"))
        return False

    except Exception as e:
        print(f"❌ Telegram 发送失败: {type(e).__name__}: {e}")
        return False


def mask_email(email):
    if "@" not in email:
        return email[:2] + "****"

    name, domain = email.split("@", 1)

    if len(name) <= 4:
        return name + "@" + domain

    return name[:2] + "****" + name[-2:] + "@" + domain


def format_notification(status, extra="", error="", expiry_date=""):
    now = time.strftime(
        "%Y-%m-%d %H:%M:%S",
        time.gmtime(time.time() + 8 * 3600)
    )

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
# 3. 基础工具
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
            timeout=15
        )
        response.raise_for_status()
        return response.text.strip()

    except Exception as e:
        print(f"⚠️ 获取出口 IP 失败: {e}")
        return "获取失败"


def get_page_text(sb):
    try:
        return sb.driver.execute_script(
            "return document.body.innerText || '';"
        ) or ""
    except Exception:
        return ""


def get_page_source(sb):
    try:
        return sb.driver.page_source or ""
    except Exception:
        return ""


def wait_page(sb, seconds=3):
    sb.sleep(seconds)

    try:
        sb.wait_for_ready_state_complete()
    except Exception:
        pass


# ============================================================
# 4. 日期识别
# ============================================================

DATE_PATTERNS = [
    # 2027-01-15
    r"\b\d{4}-\d{1,2}-\d{1,2}\b",

    # 2027/01/15
    r"\b\d{4}/\d{1,2}/\d{1,2}\b",

    # 01/15/2027
    r"\b\d{1,2}/\d{1,2}/\d{4}\b",

    # 15 Jan 2027
    r"\b\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}\b",

    # Jan 15, 2027
    r"\b[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4}\b"
]


def normalize_date(date_string):
    date_string = date_string.strip()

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
            result = datetime.strptime(date_string, fmt)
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

    lines = page_text.splitlines()

    # 优先查找包含到期关键词的行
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

    for index, line in enumerate(lines):
        if any(word in line.lower() for word in keywords):
            result = find_date(line)

            if result:
                return result

            # 有些网页把标题和日期分成两行
            if index + 1 < len(lines):
                result = find_date(lines[index + 1])

                if result:
                    return result

    return None


# ============================================================
# 5. DOM 诊断
# ============================================================

def diagnose_billing_page(sb):
    print("\n" + "=" * 60)
    print("开始 DOM 页面诊断")
    print("=" * 60)

    print("\n【页面基本信息】")

    try:
        print("URL:", sb.driver.current_url)
        print("标题:", sb.driver.title)
    except Exception as e:
        print("页面信息读取失败:", e)

    print("\n【页面可见文字】")

    body_text = get_page_text(sb)

    if body_text:
        print(body_text[:10000])
    else:
        print("没有获取到页面文字")

    print("\n【按钮信息】")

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

        if not buttons:
            print("没有找到按钮")

    except Exception as e:
        print("按钮诊断失败:", e)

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

        if not elements:
            print("没有找到日期或续期相关元素")

    except Exception as e:
        print("日期元素诊断失败:", e)

    print("\n" + "=" * 60)
    print("DOM 页面诊断结束")
    print("=" * 60)


# ============================================================
# 6. 人工完成网站验证
# ============================================================

def wait_for_manual_verification(sb, timeout=180):
    """
    不自动破解或绕过人机验证。
    如果检测到验证组件，等待用户在浏览器中完成验证。
    """

    try:
        challenge_exists = sb.driver.execute_script("""
            return !!document.querySelector(
                'iframe[src*="challenges.cloudflare.com"], .cf-turnstile'
            );
        """)
    except Exception:
        challenge_exists = False

    if not challenge_exists:
        return True

    print("\n🛡️ 检测到网站人机验证")
    print("请在浏览器中正常完成人工验证。")

    try:
        input("完成验证后，请回到终端按 Enter 继续...")
    except EOFError:
        print("❌ 当前环境无法接收人工确认")
        return False

    deadline = time.time() + timeout

    while time.time() < deadline:
        try:
            still_present = sb.driver.execute_script("""
                return !!document.querySelector(
                    'iframe[src*="challenges.cloudflare.com"], .cf-turnstile'
                );
            """)

            if not still_present:
                print("✅ 验证组件已消失")
                return True

        except Exception:
            pass

        time.sleep(2)

    print("⚠️ 验证状态无法确认，请检查浏览器")
    return False


# ============================================================
# 7. 续期按钮识别
# ============================================================

def inspect_renew_buttons(sb):
    print("\n🔍 正在检查续期按钮...")

    try:
        buttons = sb.driver.find_elements(
            "css selector",
            "button, [role='button'], a"
        )
    except Exception as e:
        print("按钮读取失败:", e)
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

            print(f"按钮: {text[:150]}")

            match = re.search(
                r"(?:Renew in|Renewal cooldown)\s+(\d{1,3}:\d{2}:\d{2})",
                text,
                re.I
            )

            if match:
                countdown = match.group(1)
                continue

            # 只匹配明确的续期操作按钮
            if re.fullmatch(
                r"Renew free plan|Renew",
                text,
                re.I
            ):
                if not button.is_enabled():
                    continue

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
# 8. 续期后状态检查
# ============================================================

def verify_renewal(sb, old_expiry):
    print("\n⏳ 等待页面更新...")

    wait_page(sb, 5)

    try:
        sb.refresh()
    except Exception as e:
        print("页面刷新失败:", e)

    wait_page(sb, 5)

    new_text = get_page_text(sb)
    new_expiry = extract_expiry_date(new_text)

    print("\n【续期后状态】")

    if new_expiry:
        print("新的到期日期:", new_expiry)
    else:
        print("⚠️ 未识别到新的到期日期")

    countdown_match = re.search(
        r"(?:Renewal cooldown|Renew in)\s+(\d{1,3}:\d{2}:\d{2})",
        new_text,
        re.I
    )

    if countdown_match:
        countdown = countdown_match.group(1)

        print("新的倒计时:", countdown)

        send_telegram_message(
            format_notification(
                "✅ 已检测到续期冷却倒计时",
                extra=f"⏱️ 下次可续期时间: {format_countdown(countdown)}后",
                expiry_date=new_expiry or "未获取到"
            )
        )

        return True

    if new_expiry and new_expiry != old_expiry:
        print("✅ 到期日期已发生变化")

        send_telegram_message(
            format_notification(
                "✅ 到期日期已更新",
                extra="请留意账户续期状态",
                expiry_date=new_expiry
            )
        )

        return True

    print("⚠️ 暂时无法确认续期成功")

    send_telegram_message(
        format_notification(
            "⚠️ 续期结果未知",
            extra="请登录网站手动检查续期状态",
            expiry_date=new_expiry or old_expiry or "未获取到"
        )
    )

    return False


# ============================================================
# 9. 主流程
# ============================================================

def main():

    print("#" * 35)
    print("       Bot-hosting 自动续期")
    print("#" * 35)

    print("\n【代理检查】")

    if IS_PROXY:
        print("🔗 代理:", PROXY_SERVER)
    else:
        print("🍭 使用直连")

    ip = get_current_ip()
    print("📍 当前出口 IP:", ip)

    sb_kwargs = {
        "headless": HEADLESS,
        "locale_code": "en-US"
    }

    if IS_PROXY:
        sb_kwargs["proxy"] = PROXY_SERVER

    login_ok = False

    try:

        with SB(**sb_kwargs) as sb:

            # ------------------------------------------------
            # 登录
            # ------------------------------------------------

            print("\n🚀 启动浏览器...")
            print("🌐 访问登录页面:", BASE_URL + "/login")

            sb.open(BASE_URL + "/login")
            wait_page(sb, 4)

            # 先点击邮箱登录入口
            try:
                sb.click('button[type="submit"]', timeout=10)
                wait_page(sb, 3)
            except Exception:
                print("ℹ️ 未找到初始登录按钮，继续检查页面")

            # 填写邮箱
            try:
                sb.wait_for_element_visible(
                    'input[type="email"]',
                    timeout=20
                )

                sb.input('input[type="email"]', EMAIL)
                print("📧 邮箱填写完成")

            except Exception as e:
                print("❌ 邮箱输入框未找到:", e)
                send_telegram_message(
                    format_notification(
                        "❌ 登录失败",
                        error="邮箱输入框未找到"
                    )
                )
                return

            # 填写密码
            try:
                sb.wait_for_element_visible(
                    'input[type="password"]',
                    timeout=20
                )

                sb.input('input[type="password"]', PASSWORD)
                print("🔑 密码填写完成")

            except Exception as e:
                print("❌ 密码输入框未找到:", e)
                send_telegram_message(
                    format_notification(
                        "❌ 登录失败",
                        error="密码输入框未找到"
                    )
                )
                return

            # 人工完成验证（如果出现）
            wait_page(sb, 2)

            if not wait_for_manual_verification(sb):
                send_telegram_message(
                    format_notification(
                        "❌ 登录未完成",
                        error="网站人机验证未能确认完成"
                    )
                )
                return

            # 提交登录
            print("🖱️ 提交登录...")

            try:
                sb.click('button[type="submit"]', timeout=15)
            except Exception as e:
                print("❌ 登录按钮点击失败:", e)
                send_telegram_message(
                    format_notification(
                        "❌ 登录失败",
                        error="登录按钮点击失败"
                    )
                )
                return

            wait_page(sb, 6)

            # 进入账单页
            sb.open(BILLING_URL)
            wait_page(sb, 5)

            current_url = sb.driver.current_url

            print("📝 当前 URL:", current_url)
            print("📝 页面标题:", sb.driver.title)

            if "/dash/billings" not in current_url:
                print("❌ 未能进入账单页面")

                send_telegram_message(
                    format_notification(
                        "❌ 登录失败",
                        error="没有成功进入账单页面"
                    )
                )
                return

            login_ok = True
            print("✅ 登录成功，已到达账单页")

            # ------------------------------------------------
            # DOM 诊断
            # ------------------------------------------------

            diagnose_billing_page(sb)

            # ------------------------------------------------
            # 到期日期提取
            # ------------------------------------------------

            print("\n📅 正在提取到期日期...")

            page_text = get_page_text(sb)
            current_expiry = extract_expiry_date(page_text)

            if current_expiry:
                print("✅ 当前到期日期:", current_expiry)
            else:
                print("⚠️ 未能提取当前到期日期")

            # ------------------------------------------------
            # 识别续期按钮和倒计时
            # ------------------------------------------------

            renew_button, countdown = inspect_renew_buttons(sb)

            if countdown:

                friendly = format_countdown(countdown)

                print("⏳ 当前处于续期冷却期:", countdown)

                send_telegram_message(
                    format_notification(
                        "⏳ 尚未到续期时间",
                        extra=f"⏱️ 剩余时间: {friendly}",
                        expiry_date=current_expiry or "未获取到"
                    )
                )

                return

            if not renew_button:

                print("⚠️ 未找到明确可用的续期按钮")

                send_telegram_message(
                    format_notification(
                        "⚠️ 无法确认续期状态",
                        extra="未找到可用续期按钮或倒计时，请检查 DOM 诊断结果",
                        expiry_date=current_expiry or "未获取到"
                    )
                )

                return

            # ------------------------------------------------
            # 点击续期入口
            # ------------------------------------------------

            print("\n🔄 找到续期按钮")

            try:
                renew_button.click()
                wait_page(sb, 4)

            except Exception as e:
                print("❌ 点击续期入口失败:", e)

                send_telegram_message(
                    format_notification(
                        "❌ 续期失败",
                        error="点击续期入口失败",
                        expiry_date=current_expiry or ""
                    )
                )

                return

            # 如果续期弹窗出现人工验证，等待用户处理
            if not wait_for_manual_verification(sb):
                send_telegram_message(
                    format_notification(
                        "⚠️ 续期验证未完成",
                        error="请手动检查续期弹窗",
                        expiry_date=current_expiry or ""
                    )
                )
                return

            # ------------------------------------------------
            # 识别弹窗中的确认按钮
            # ------------------------------------------------

            print("\n🔍 检查续期确认按钮...")

            try:
                dialogs = sb.driver.find_elements(
                    "css selector",
                    '[role="dialog"]'
                )

                confirm_button = None

                for dialog in dialogs:
                    buttons = dialog.find_elements(
                        "css selector",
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

                print("🔄 点击续期确认按钮...")
                confirm_button.click()

            except Exception as e:
                print("❌ 续期确认操作失败:", e)

                send_telegram_message(
                    format_notification(
                        "❌ 续期失败",
                        error="确认按钮操作失败",
                        expiry_date=current_expiry or ""
                    )
                )

                return

            # ------------------------------------------------
            # 检查续期结果
            # ------------------------------------------------

            verify_renewal(sb, current_expiry)

            print("\n🏁 脚本执行完毕")

    except Exception as e:

        print(
            f"\n❌ 程序发生异常: {type(e).__name__}: {str(e)[:300]}"
        )

        send_telegram_message(
            format_notification(
                "❌ 脚本运行异常",
                error=f"{type(e).__name__}: {str(e)[:150]}"
            )
        )


# ============================================================
# 10. 程序入口
# ============================================================

if __name__ == "__main__":
    main()
