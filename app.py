
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Bot-Hosting 自动续期脚本

功能：
1. 检查代理出口 IP
2. SeleniumBase 自动登录
3. 检查邮箱登录第二阶段
4. 检测 Turnstile 人工验证
5. 访问账单页面
6. 识别当前到期日期
7. 查找并点击续期按钮
8. 检查续期后的到期日期
9. Telegram 发送运行结果

注意：
- 不绕过 Cloudflare Turnstile。
- 如果出现人工验证，脚本会等待验证完成。
- 只有检测到到期日期变化，才报告续期成功。
"""

import os
import re
import sys
import time
import traceback
import requests

from datetime import datetime
from urllib.parse import urlparse

from seleniumbase import SB
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException


# ============================================================
# 1. 环境变量配置
# ============================================================

EMAIL = os.environ.get("EMAIL", "").strip()
PASSWORD = os.environ.get("PASSWORD", "").strip()

TG_BOT_TOKEN = os.environ.get("TG_BOT_TOKEN", "").strip()
TG_CHAT_ID = os.environ.get("TG_CHAT_ID", "").strip()

NODE_LINK = os.environ.get("NODE_LINK", "").strip()

BASE_URL = "https://bot-hosting.net"
LOGIN_URL = BASE_URL + "/login"
BILLING_URL = BASE_URL + "/dash/billings"

IS_PROXY = (
    os.environ.get("IS_PROXY", "false").strip().lower() == "true"
)

PROXY_SERVER = os.environ.get(
    "PROXY_SERVER",
    "socks5://127.0.0.1:1080"
).strip()

HEADLESS = (
    os.environ.get("HEADLESS", "true").strip().lower() == "true"
)

PAGE_TIMEOUT = 30
ELEMENT_TIMEOUT = 15

# 人工验证等待时间
CAPTCHA_WAIT_SECONDS = 120

# 日期识别格式
DATE_PATTERNS = [
    r"\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b",
    r"\b\d{1,2}[-/]\d{1,2}[-/]\d{4}\b",
]


# ============================================================
# 2. 日志输出
# ============================================================

def log(message):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{now}] {message}", flush=True)


# ============================================================
# 3. Telegram 通知
# ============================================================

def send_telegram_message(message):
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        log("⚠️ Telegram 配置不完整，跳过通知")
        return False

    url = (
        f"https://api.telegram.org/"
        f"bot{TG_BOT_TOKEN}/sendMessage"
    )

    payload = {
        "chat_id": TG_CHAT_ID,
        "text": message,
        "disable_web_page_preview": True,
    }

    try:
        response = requests.post(
            url,
            json=payload,
            timeout=20
        )

        log(f"Telegram HTTP 状态码: {response.status_code}")

        try:
            result = response.json()
        except Exception:
            result = {}

        if response.ok and result.get("ok"):
            log("✅ Telegram 通知发送成功")
            return True

        log(
            "❌ Telegram 通知失败: "
            + str(result.get("description", response.text[:500]))
        )

        return False

    except Exception as e:
        log(f"❌ Telegram 请求异常: {e}")
        return False


# ============================================================
# 4. 获取当前出口 IP
# ============================================================

def get_current_ip():
    log("========== 网络配置检查 ==========")

    if IS_PROXY:
        log("🔗 代理状态: 已开启")
        log(f"🔗 代理地址: {PROXY_SERVER}")
    else:
        log("🔗 代理状态: 未开启，使用直连")

    proxies = None

    if IS_PROXY:
        proxies = {
            "http": PROXY_SERVER,
            "https": PROXY_SERVER,
        }

    try:
        response = requests.get(
            "https://api.ipify.org",
            proxies=proxies,
            timeout=15
        )

        response.raise_for_status()

        ip = response.text.strip()
        log(f"📍 当前出口 IP: {ip}")

        return ip

    except Exception as e:
        log(f"⚠️ 获取出口 IP 失败: {e}")
        return "获取失败"


# ============================================================
# 5. Selenium 页面工具
# ============================================================

def get_page_text(sb):
    try:
        return sb.driver.find_element(
            By.TAG_NAME,
            "body"
        ).text
    except Exception:
        return ""


def print_page_diagnostics(sb):
    log("========== 页面诊断 ==========")

    try:
        log(f"当前 URL: {sb.driver.current_url}")
    except Exception:
        pass

    try:
        log(f"页面标题: {sb.driver.title}")
    except Exception:
        pass

    try:
        text = get_page_text(sb)

        log("页面可见文字:")
        print(text[:6000], flush=True)

    except Exception as e:
        log(f"读取页面文字失败: {e}")

    log("========== 页面诊断结束 ==========")


def find_visible_element(sb, selectors, timeout=10):
    """
    依次查找可见元素。
    selectors 格式：
    [
        (By.ID, "email"),
        (By.NAME, "email"),
        (By.CSS_SELECTOR, "input[type=email]")
    ]
    """

    end_time = time.time() + timeout

    while time.time() < end_time:
        for by, selector in selectors:
            try:
                elements = sb.driver.find_elements(by, selector)

                for element in elements:
                    if element.is_displayed():
                        return element

            except Exception:
                continue

        time.sleep(0.5)

    return None


def click_first_available(sb, selectors, timeout=10):
    end_time = time.time() + timeout

    while time.time() < end_time:
        for by, selector in selectors:
            try:
                elements = sb.driver.find_elements(by, selector)

                for element in elements:
                    if element.is_displayed() and element.is_enabled():
                        element.click()
                        return True

            except Exception:
                continue

        time.sleep(0.5)

    return False


# ============================================================
# 6. 邮箱登录第二阶段
# ============================================================

def click_continue_with_email(sb):
    log("🖱️ 点击 Continue with email...")

    xpath_list = [
        "//button[contains(normalize-space(.), 'Continue with email')]",
        "//*[@role='button' and contains(normalize-space(.), 'Continue with email')]",
        "//a[contains(normalize-space(.), 'Continue with email')]",
    ]

    for xpath in xpath_list:
        try:
            button = WebDriverWait(
                sb.driver,
                5
            ).until(
                EC.element_to_be_clickable((By.XPATH, xpath))
            )

            button.click()

            log("✅ 已点击 Continue with email")
            return True

        except Exception:
            continue

    log("❌ 未找到 Continue with email 按钮")
    return False


# ============================================================
# 7. Turnstile 人工验证检测
# ============================================================

def detect_turnstile(sb):
    try:
        page_text = get_page_text(sb).lower()

        keywords = [
            "verify you are human",
            "checking your browser",
            "security verification",
            "cloudflare",
            "验证您是真人",
            "安全验证",
        ]

        for keyword in keywords:
            if keyword in page_text:
                return True

        elements = sb.driver.find_elements(
            By.CSS_SELECTOR,
            "iframe[src*='challenges.cloudflare.com']"
        )

        if elements:
            return True

    except Exception:
        pass

    return False


def wait_for_manual_verification(sb):
    if not detect_turnstile(sb):
        return True

    log("⚠️ 检测到可能存在 Cloudflare / Turnstile 人工验证")
    log("请在浏览器中完成网站提供的正常验证。")
    log(f"等待最多 {CAPTCHA_WAIT_SECONDS} 秒")

    for i in range(CAPTCHA_WAIT_SECONDS):
        if not detect_turnstile(sb):
            log("✅ 验证页面已消失")
            time.sleep(2)
            return True

        if i % 10 == 0:
            log(f"⏳ 等待人工验证... {i}/{CAPTCHA_WAIT_SECONDS}")

        time.sleep(1)

    log("❌ 人工验证等待超时")
    return False


# ============================================================
# 8. 登录函数
# ============================================================

def login(sb):
    print("\n🚀【APP_LOGIN_V2】当前执行的是新版登录函数", flush=True)

    if not EMAIL or not PASSWORD:
        log("❌ EMAIL 或 PASSWORD 未配置")
        return False

    try:
        log(f"🌐 访问登录页面: {LOGIN_URL}")

        sb.open(LOGIN_URL)
        sb.sleep(4)

        # ----------------------------------------------------
        # 第一步：查找邮箱输入框
        # ----------------------------------------------------

        email_selectors = [
            (By.CSS_SELECTOR, "input[type='email']"),
            (By.CSS_SELECTOR, "input[name='email']"),
            (By.CSS_SELECTOR, "input[placeholder*='Email']"),
            (By.CSS_SELECTOR, "input[placeholder*='email']"),
            (By.ID, "email"),
        ]

        email_input = find_visible_element(
            sb,
            email_selectors,
            timeout=PAGE_TIMEOUT
        )

        if not email_input:
            log("❌ 邮箱输入框未找到")
            print_page_diagnostics(sb)
            return False

        log("✅ 已经显示邮箱输入框")

        email_input.clear()
        email_input.send_keys(EMAIL)

        log("📧 邮箱填写完成")

        # ----------------------------------------------------
        # 第二步：点击 Continue with email
        # ----------------------------------------------------

        if not click_continue_with_email(sb):
            print_page_diagnostics(sb)
            return False

        log("⏳ 等待密码输入框...")

        # ----------------------------------------------------
        # 第三步：等待密码输入框
        # ----------------------------------------------------

        password_selectors = [
            (By.CSS_SELECTOR, "input[type='password']"),
            (By.CSS_SELECTOR, "input[name='password']"),
            (By.ID, "password"),
        ]

        password_input = find_visible_element(
            sb,
            password_selectors,
            timeout=PAGE_TIMEOUT
        )

        if not password_input:
            log("❌ 密码输入框未找到")
            print_page_diagnostics(sb)
            return False

        log("✅ 密码输入框已出现")

        password_input.clear()
        password_input.send_keys(PASSWORD)

        log("🔐 密码填写完成")

        # ----------------------------------------------------
        # 第四步：提交登录
        # ----------------------------------------------------

        submit_selectors = [
            (
                By.XPATH,
                "//button[@type='submit']"
            ),
            (
                By.XPATH,
                "//button[contains(translate(normalize-space(.), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'log in')]"
            ),
            (
                By.XPATH,
                "//button[contains(translate(normalize-space(.), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'sign in')]"
            ),
            (
                By.XPATH,
                "//button[contains(normalize-space(.), 'Continue')]"
            ),
        ]

        log("🖱️ 查找登录提交按钮...")

        if not click_first_available(
            sb,
            submit_selectors,
            timeout=10
        ):
            log("❌ 未找到登录提交按钮")
            print_page_diagnostics(sb)
            return False

        log("✅ 已提交登录")

        # ----------------------------------------------------
        # 第五步：处理人工验证
        # ----------------------------------------------------

        if detect_turnstile(sb):
            if not wait_for_manual_verification(sb):
                print_page_diagnostics(sb)
                return False

        # ----------------------------------------------------
        # 第六步：等待登录状态
        # ----------------------------------------------------

        log("⏳ 等待登录完成...")

        for i in range(30):
            current_url = sb.driver.current_url.lower()
            page_text = get_page_text(sb).lower()

            if (
                "/dash" in current_url
                or "dashboard" in current_url
                or "log out" in page_text
                or "sign out" in page_text
            ):
                log("✅ 检测到登录成功")
                return True

            if "invalid credentials" in page_text:
                log("❌ 网站提示账号或密码错误")
                print_page_diagnostics(sb)
                return False

            if "incorrect password" in page_text:
                log("❌ 网站提示密码错误")
                print_page_diagnostics(sb)
                return False

            if detect_turnstile(sb):
                if not wait_for_manual_verification(sb):
                    return False

            time.sleep(1)

        log("⚠️ 登录状态未能确认")
        print_page_diagnostics(sb)

        return False

    except Exception as e:
        log(f"❌ 登录过程异常: {e}")
        traceback.print_exc()
        print_page_diagnostics(sb)
        return False


# ============================================================
# 9. 账单页面诊断
# ============================================================

def diagnose_billing_page(sb):
    log("========== 账单页面诊断 ==========")

    try:
        log(f"当前 URL: {sb.driver.current_url}")
        log(f"页面标题: {sb.driver.title}")

        page_text = get_page_text(sb)

        log("账单页面文字:")
        print(page_text[:8000], flush=True)

        log("========== 页面链接 ==========")

        links = sb.driver.find_elements(By.TAG_NAME, "a")

        for link in links[:50]:
            try:
                text = link.text.strip()
                href = link.get_attribute("href")

                if text or href:
                    log(f"链接: {text} | {href}")

            except Exception:
                continue

        log("========== 页面按钮 ==========")

        buttons = sb.driver.find_elements(By.TAG_NAME, "button")

        for button in buttons[:50]:
            try:
                text = button.text.strip()

                if text:
                    log(f"按钮: {text}")

            except Exception:
                continue

    except Exception as e:
        log(f"账单页面诊断失败: {e}")

    log("========== 账单诊断结束 ==========")


# ============================================================
# 10. 提取页面日期
# ============================================================

def normalize_date(date_text):
    """
    尝试把常见日期转换为 YYYY-MM-DD。
    """

    date_text = date_text.strip()

    formats = [
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%m/%d/%Y",
        "%d/%m/%Y",
    ]

    for fmt in formats:
        try:
            return datetime.strptime(
                date_text,
                fmt
            ).strftime("%Y-%m-%d")

        except ValueError:
            continue

    return None


def extract_dates(text):
    found = []

    for pattern in DATE_PATTERNS:
        matches = re.findall(pattern, text)

        for match in matches:
            normalized = normalize_date(match)

            if normalized and normalized not in found:
                found.append(normalized)

    return found


def get_expiry_date(sb):
    """
    从账单页面中提取日期。

    这里只返回页面中识别到的日期列表，
    不假定第一个日期一定是到期日期。
    """

    page_text = get_page_text(sb)

    dates = extract_dates(page_text)

    log(f"📅 页面识别到的日期: {dates}")

    return dates


# ============================================================
# 11. 访问账单页面
# ============================================================

def open_billing_page(sb):
    log(f"🌐 访问账单页面: {BILLING_URL}")

    try:
        sb.open(BILLING_URL)
        sb.sleep(5)

        current_url = sb.driver.current_url.lower()

        if "/login" in current_url:
            log("❌ 访问账单页面时被重定向到登录页面")
            print_page_diagnostics(sb)
            return False

        log("✅ 已打开账单页面")

        return True

    except Exception as e:
        log(f"❌ 打开账单页面失败: {e}")
        traceback.print_exc()
        return False


# ============================================================
# 12. 查找续期按钮
# ============================================================

def find_renew_button(sb):
    """
    根据按钮文字寻找续期操作。

    不使用页面坐标点击，避免误点其他按钮。
    """

    keywords = [
        "renew",
        "extend",
        "renew now",
        "续期",
        "延长",
    ]

    try:
        buttons = sb.driver.find_elements(
            By.XPATH,
            "//button | //*[@role='button'] | //a"
        )

        for button in buttons:
            try:
                if not button.is_displayed():
                    continue

                if not button.is_enabled():
                    continue

                text = button.text.strip().lower()

                if not text:
                    continue

                for keyword in keywords:
                    if keyword in text:
                        log(f"✅ 找到续期按钮: {button.text.strip()}")
                        return button

            except Exception:
                continue

    except Exception as e:
        log(f"查找续期按钮异常: {e}")

    return None


# ============================================================
# 13. 确认续期操作
# ============================================================

def handle_confirmation(sb):
    """
    如果续期后出现确认弹窗，查找明确的确认按钮。
    """

    log("⏳ 检查是否存在续期确认弹窗...")

    time.sleep(2)

    try:
        buttons = sb.driver.find_elements(
            By.XPATH,
            "//button | //*[@role='button']"
        )

        confirm_keywords = [
            "confirm",
            "yes",
            "continue",
            "renew",
            "确定",
            "确认",
        ]

        cancel_keywords = [
            "cancel",
            "no",
            "取消",
        ]

        for button in buttons:
            try:
                if not button.is_displayed():
                    continue

                if not button.is_enabled():
                    continue

                text = button.text.strip().lower()

                if not text:
                    continue

                if any(word in text for word in cancel_keywords):
                    continue

                if any(word in text for word in confirm_keywords):
                    log(f"🖱️ 点击确认按钮: {button.text.strip()}")
                    button.click()
                    time.sleep(3)
                    return True

            except Exception:
                continue

    except Exception as e:
        log(f"确认弹窗检查异常: {e}")

    log("ℹ️ 未发现需要单独确认的弹窗")
    return False


# ============================================================
# 14. 执行续期
# ============================================================

def renew_account(sb):
    log("========== 开始续期检查 ==========")

    if not open_billing_page(sb):
        return {
            "status": "failed",
            "message": "无法打开账单页面",
        }

    diagnose_billing_page(sb)

    before_dates = get_expiry_date(sb)

    if not before_dates:
        log("⚠️ 没有识别到日期，暂不执行续期")
        return {
            "status": "unknown",
            "message": "未识别到当前到期日期，无法安全判断续期状态",
        }

    renew_button = find_renew_button(sb)

    if not renew_button:
        log("❌ 未找到续期按钮")

        return {
            "status": "unknown",
            "message": "未找到续期按钮，请检查账单页面",
            "before_dates": before_dates,
        }

    # --------------------------------------------------------
    # 点击续期按钮
    # --------------------------------------------------------

    try:
        log("🖱️ 准备点击续期按钮")

        renew_button.click()

        log("✅ 已点击续期按钮")

        time.sleep(3)

    except Exception as e:
        log(f"❌ 点击续期按钮失败: {e}")

        return {
            "status": "failed",
            "message": f"点击续期按钮失败: {e}",
            "before_dates": before_dates,
        }

    # --------------------------------------------------------
    # 处理确认弹窗
    # --------------------------------------------------------

    handle_confirmation(sb)

    # --------------------------------------------------------
    # 等待页面更新
    # --------------------------------------------------------

    log("⏳ 等待续期结果更新...")

    time.sleep(5)

    try:
        sb.refresh()
        time.sleep(5)
    except Exception:
        pass

    after_dates = get_expiry_date(sb)

    log(f"续期前日期: {before_dates}")
    log(f"续期后日期: {after_dates}")

    # --------------------------------------------------------
    # 判断续期结果
    # --------------------------------------------------------

    if after_dates and after_dates != before_dates:
        log("🎉 页面日期发生变化，续期结果已更新")

        return {
            "status": "success",
            "message": "检测到页面日期发生变化",
            "before_dates": before_dates,
            "after_dates": after_dates,
        }

    log("⚠️ 日期没有发生变化，不能确认续期成功")

    page_text = get_page_text(sb).lower()

    if "cooldown" in page_text:
        message = "页面提示 cooldown，可能处于续期冷却时间，结果待核实"
    else:
        message = "续期操作已尝试，但日期没有变化，结果待核实"

    return {
        "status": "unknown",
        "message": message,
        "before_dates": before_dates,
        "after_dates": after_dates,
    }


# ============================================================
# 15. 运行结果通知
# ============================================================

def build_result_message(ip, result):
    lines = [
        "🤖 Bot-Hosting 自动续期报告",
        "",
        f"📧 账号: {EMAIL}",
        f"🌐 出口 IP: {ip}",
        f"🕒 运行时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
    ]

    status = result.get("status", "unknown")

    if status == "success":
        lines.append("✅ 续期成功")
    elif status == "failed":
        lines.append("❌ 续期失败")
    else:
        lines.append("⚠️ 续期状态待核实")

    lines.append("")
    lines.append(f"说明: {result.get('message', '无')}")

    before_dates = result.get("before_dates")

    if before_dates:
        lines.append(f"续期前日期: {', '.join(before_dates)}")

    after_dates = result.get("after_dates")

    if after_dates:
        lines.append(f"续期后日期: {', '.join(after_dates)}")

    return "\n".join(lines)


# ============================================================
# 16. 主程序
# ============================================================

def main():
    log("========================================")
    log("Bot-Hosting 自动续期程序启动")
    log("版本: APP_LOGIN_V2")
    log("========================================")

    result = {
        "status": "failed",
        "message": "程序未完成",
    }

    ip = "未知"

    # --------------------------------------------------------
    # 环境检查
    # --------------------------------------------------------

    if not EMAIL:
        log("❌ 未配置 EMAIL")
        return

    if not PASSWORD:
        log("❌ 未配置 PASSWORD")
        return

    log(f"📧 登录账号: {EMAIL}")
    log(f"🌐 目标网站: {BASE_URL}")
    log(f"HEADLESS: {HEADLESS}")
    log(f"IS_PROXY: {IS_PROXY}")

    if IS_PROXY:
        log(f"代理地址: {PROXY_SERVER}")

    # --------------------------------------------------------
    # 检查出口 IP
    # --------------------------------------------------------

    ip = get_current_ip()

    # --------------------------------------------------------
    # 浏览器配置
    # --------------------------------------------------------

    log("========== 浏览器配置 ==========")

    sb_kwargs = {
        "headless": HEADLESS,
        "uc": True,
        "page_load_strategy": "normal",
    }

    if IS_PROXY:
        sb_kwargs["proxy"] = PROXY_SERVER

    log(f"浏览器代理: {PROXY_SERVER if IS_PROXY else '未开启'}")

    # --------------------------------------------------------
    # 启动浏览器
    # --------------------------------------------------------

    try:
        log("🚀 启动浏览器")

        with SB(**sb_kwargs) as sb:

            # 页面超时
            try:
                sb.driver.set_page_load_timeout(PAGE_TIMEOUT)
            except Exception:
                pass

            # ------------------------------------------------
            # 登录
            # ------------------------------------------------

            if not login(sb):
                result = {
                    "status": "failed",
                    "message": "自动登录失败，请检查登录日志",
                }

            else:
                # --------------------------------------------
                # 登录成功，执行续期
                # --------------------------------------------

                result = renew_account(sb)

    except Exception as e:
        log(f"❌ 程序运行异常: {e}")
        traceback.print_exc()

        result = {
            "status": "failed",
            "message": f"程序运行异常: {str(e)[:500]}",
        }

    # --------------------------------------------------------
    # Telegram 通知
    # --------------------------------------------------------

    log("========== 运行结果 ==========")
    log(f"状态: {result.get('status')}")
    log(f"说明: {result.get('message')}")

    message = build_result_message(ip, result)

    send_telegram_message(message)

    log("========================================")
    log("Bot-Hosting 自动续期程序结束")
    log("========================================")

    # 让 GitHub Actions 根据结果保留日志
    if result.get("status") == "failed":
        sys.exit(1)


# ============================================================
# 17. 程序入口
# ============================================================

if __name__ == "__main__":
    main()
