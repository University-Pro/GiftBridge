"""GiftBridge 站点配置。

所有敏感配置均可通过项目根目录下的 .env 文件或环境变量覆盖。
"""
from __future__ import annotations

import os
import secrets
from datetime import timedelta
from pathlib import Path

BaseDir = Path(__file__).resolve().parent
DataDir = BaseDir / "Data"
UploadDir = BaseDir / "Uploads"
StaticDir = BaseDir / "Static"


def LoadEnvFile(FilePath: Path) -> None:
    """极简 .env 读取器，避免额外依赖。已存在的环境变量优先。"""
    if not FilePath.is_file():
        return
    try:
        Lines = FilePath.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for Raw in Lines:
        Line = Raw.strip()
        if not Line or Line.startswith("#") or "=" not in Line:
            continue
        Key, Value = Line.split("=", 1)
        Key = Key.strip()
        Value = Value.strip()
        if Value[:1] == Value[-1:] and Value[:1] in {"'", '"'}:
            Value = Value[1:-1]
        if Key and Key not in os.environ:
            os.environ[Key] = Value


LoadEnvFile(BaseDir / ".env")


def Env(Name: str, Default: str = "") -> str:
    Value = os.environ.get(Name)
    return Default if Value is None else Value.strip()


def Bool(Name: str, Default: bool = False) -> bool:
    return Env(Name, "1" if Default else "0").lower() in {"1", "true", "yes", "on"}


def BuildSecretKey() -> str:
    """优先使用环境变量；否则在 Data/ 下持久化一份随机密钥。"""
    Configured = Env("SECRET_KEY")
    if Configured:
        return Configured
    DataDir.mkdir(parents=True, exist_ok=True)
    KeyFile = DataDir / ".secret_key"
    if KeyFile.is_file():
        Stored = KeyFile.read_text(encoding="utf-8").strip()
        if Stored:
            return Stored
    Generated = secrets.token_hex(32)
    try:
        # O_EXCL 保证多进程同时启动时只有一个进程能创建密钥文件
        Fd = os.open(KeyFile, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        Stored = KeyFile.read_text(encoding="utf-8").strip()
        return Stored or Generated
    with os.fdopen(Fd, "w", encoding="utf-8") as Handle:
        Handle.write(Generated)
    return Generated


class Config:
    # ---- 基础 ----
    SecretKey = BuildSecretKey()
    DbPath = DataDir / "giftbridge.sqlite3"
    UploadDir = UploadDir
    StaticDir = StaticDir
    MaxContentLength = int(Env("MAX_UPLOAD_MB", "64") or 64) * 1024 * 1024
    MaxFileBytes = 8 * 1024 * 1024
    SessionCookieHttpOnly = True
    SessionCookieSameSite = "Lax"
    SessionCookieSecure = Bool("COOKIE_SECURE", False)
    PermanentSessionLifetime = timedelta(days=14)
    TrustProxy = Bool("TRUST_PROXY", False)

    # ---- 管理后台 ----
    AdminUsername = Env("ADMIN_USERNAME", "admin")
    AdminPassword = Env("ADMIN_PASSWORD", "change-me")
    AdminPasswordHash = Env("ADMIN_PASSWORD_HASH", "")

    # ---- 站点信息 ----
    Site = {
        "name": Env("SITE_NAME", "GiftBridge"),
        "name_cn": Env("SITE_NAME_CN", "礼桥"),
        "tagline": "日本区 Google Play / Apple 礼品卡代购",
        "base_url": Env("SITE_BASE_URL", ""),
        "contact_wechat": Env("CONTACT_WECHAT", ""),
        "contact_email": Env("CONTACT_EMAIL", "support@giftbridge.example"),
        "contact_telegram": Env("CONTACT_TELEGRAM", ""),
        "contact_qq_group": Env("CONTACT_QQ_GROUP", "1097692798"),
        "contact_qq_group_password": Env("CONTACT_QQ_GROUP_PASSWORD", "互联网大楼"),
        "service_hours": Env("SERVICE_HOURS", "每日 09:00 – 24:00（北京时间）"),
        "icp": Env("SITE_ICP", ""),
    }

    # 微信个人收款码：把图片放到 Static/Img/WechatPayQr.png 即可自动展示
    WechatPayQr = Env("WECHAT_PAY_QR", "Img/WechatPayQr.png")

    # ---- 邮件 ----
    SmtpHost = Env("SMTP_HOST", "")
    SmtpPort = int(Env("SMTP_PORT", "465") or 465)
    SmtpUser = Env("SMTP_USER", "")
    SmtpPassword = Env("SMTP_PASSWORD", "")
    SmtpFrom = Env("SMTP_FROM", "")
    SmtpFromName = Env("SMTP_FROM_NAME", "GiftBridge 礼桥")
    # ssl / starttls / none
    SmtpSecurity = (Env("SMTP_SECURITY", "ssl") or "ssl").lower()
    SmtpTimeout = int(Env("SMTP_TIMEOUT", "20") or 20)
    # 收款确认通知：客户点「我已付款」时发到这个邮箱（留空则用 SMTP_FROM）
    AdminNotifyEmail = Env("ADMIN_NOTIFY_EMAIL", "")


# 订单状态机：pending -> paid -> delivered；任意未发货状态可取消
StatusMeta = {
    "pending": {
        "label": "待付款",
        "short": "待付款",
        "desc": "订单已创建，请扫码付款并联系客服确认收款。",
        "tone": "amber",
        "step": 1,
    },
    "paid": {
        "label": "采购中",
        "short": "采购中",
        "desc": "已确认收款，正在日本门店采购礼品卡。",
        "tone": "blue",
        "step": 2,
    },
    "delivered": {
        "label": "已发货",
        "short": "已发货",
        "desc": "礼品卡已上传，请查看卡密并查收邮件。",
        "tone": "green",
        "step": 3,
    },
    "cancelled": {
        "label": "已取消",
        "short": "已取消",
        "desc": "订单已取消。如有疑问请联系客服。",
        "tone": "red",
        "step": 0,
    },
}


# 首次启动时写入数据库的商品（cents 为单位）
ProductSeed = [
    {
        "slug": "google-play-3000",
        "name": "Google Play 礼品卡",
        "subtitle": "3,000 日元 · 日本区",
        "duration": "3,000 日元",
        "price_cents": 14500,
        "badge": "热门",
        "theme": "teal",
        "description": "日本区 Google Play 礼品卡，可充值到自己的日本区 Google 账号，用于内购订阅 ChatGPT / Claude，或购买其他应用、游戏与内容。",
        "features": [
            "3,000 日元面额，限日本区 Google 账号使用",
            "可内购订阅 ChatGPT / Claude（以应用支持为准）",
            "日本便利店 / 门店实采，保留采购小票",
            "卡密 + 实体卡实拍照片",
            "无法兑换免费补发或退款",
        ],
        "sort": 10,
    },
    {
        "slug": "apple-gift-card-3000",
        "name": "Apple Gift Card",
        "subtitle": "3,000 日元 · 日本区",
        "duration": "3,000 日元",
        "price_cents": 14500,
        "badge": "热门",
        "theme": "coral",
        "description": "日本区 Apple Gift Card，可充值到自己的日本区 Apple ID，用于内购订阅 ChatGPT / Claude，或购买其他应用、游戏与 Apple 服务。",
        "features": [
            "3,000 日元面额，限日本区 Apple ID 使用",
            "可内购订阅 ChatGPT / Claude（以应用支持为准）",
            "日本便利店 / 门店实采，保留采购小票",
            "卡密 + 实体卡实拍照片",
            "无法兑换免费补发或退款",
        ],
        "sort": 20,
    },
]
