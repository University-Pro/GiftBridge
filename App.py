"""GiftBridge · 礼桥 — 日本区 Google Play / Apple 礼品卡代购站点。

功能：
- 公开商城：无需注册即可下单，自动生成订单号
- 订单查询：凭订单号随时查看采购 / 发货进度与卡密
- 管理后台：订单管理、卡密与卡片照片上传、邮件通知
"""
from __future__ import annotations

import hmac
import html
import json
import mimetypes
import os
import re
import secrets
import smtplib
import sqlite3
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from email.message import EmailMessage
from email.utils import formataddr, formatdate
from functools import wraps
from pathlib import Path
from uuid import uuid4

from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash

from Config import ProductSeed, StatusMeta, Config
from I18n import (
    DefaultLang,
    LangCookieName,
    LangMeta,
    SupportedLangs,
    Translations,
)

App = Flask(__name__, template_folder="Templates", static_folder="Static")
App.secret_key = Config.SecretKey
App.config.update(
    SECRET_KEY=Config.SecretKey,
    MAX_CONTENT_LENGTH=Config.MaxContentLength,
    SESSION_COOKIE_HTTPONLY=Config.SessionCookieHttpOnly,
    SESSION_COOKIE_SAMESITE=Config.SessionCookieSameSite,
    SESSION_COOKIE_SECURE=Config.SessionCookieSecure,
    PERMANENT_SESSION_LIFETIME=Config.PermanentSessionLifetime,
)
if Config.TrustProxy:
    App.wsgi_app = ProxyFix(App.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

TimeZone = timezone(timedelta(hours=8))
EmailPattern = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$")
OrderNoPattern = re.compile(r"^GB\d{6}[A-Z0-9]{6}$")
AllowedExtensions = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}
MaxFilesPerRequest = 6
OrderNoAlphabet = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"

Schema = """
CREATE TABLE IF NOT EXISTS products (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    slug            TEXT UNIQUE NOT NULL,
    name            TEXT NOT NULL,
    subtitle        TEXT DEFAULT '',
    duration        TEXT DEFAULT '',
    description     TEXT DEFAULT '',
    price_cents     INTEGER NOT NULL,
    badge           TEXT DEFAULT '',
    theme           TEXT DEFAULT 'teal',
    features        TEXT DEFAULT '[]',
    active          INTEGER NOT NULL DEFAULT 1,
    sort            INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    order_no        TEXT UNIQUE NOT NULL,
    product_id      INTEGER,
    product_name    TEXT NOT NULL,
    unit_price_cents INTEGER NOT NULL,
    quantity        INTEGER NOT NULL,
    total_cents     INTEGER NOT NULL,
    contact_email   TEXT NOT NULL,
    contact_wechat  TEXT DEFAULT '',
    contact_phone   TEXT DEFAULT '',
    note            TEXT DEFAULT '',
    status          TEXT NOT NULL DEFAULT 'pending',
    card_code       TEXT DEFAULT '',
    admin_note      TEXT DEFAULT '',
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL,
    paid_at         TEXT,
    delivered_at    TEXT,
    payment_claimed_at TEXT,
    FOREIGN KEY (product_id) REFERENCES products (id)
);

CREATE TABLE IF NOT EXISTS order_files (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id        INTEGER NOT NULL,
    stored_name     TEXT NOT NULL,
    original_name   TEXT NOT NULL,
    mime_type       TEXT DEFAULT 'application/octet-stream',
    size_bytes      INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL,
    FOREIGN KEY (order_id) REFERENCES orders (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS email_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id        INTEGER,
    to_email        TEXT NOT NULL,
    subject         TEXT NOT NULL,
    status          TEXT NOT NULL,
    error           TEXT DEFAULT '',
    created_at      TEXT NOT NULL,
    FOREIGN KEY (order_id) REFERENCES orders (id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_orders_status ON orders (status);
CREATE INDEX IF NOT EXISTS idx_orders_created ON orders (created_at);
CREATE INDEX IF NOT EXISTS idx_files_order ON order_files (order_id);
CREATE INDEX IF NOT EXISTS idx_email_order ON email_log (order_id);
"""


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------
def NowIso() -> str:
    return datetime.now(TimeZone).isoformat(timespec="seconds")


def GetDb() -> sqlite3.Connection:
    if "db" not in g:
        g.db = sqlite3.connect(str(Config.DbPath), timeout=15)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@App.teardown_appcontext
def CloseDb(Exc: BaseException | None) -> None:
    Db = g.pop("db", None)
    if Db is not None:
        Db.close()


def InitDb() -> None:
    Config.DbPath.parent.mkdir(parents=True, exist_ok=True)
    Config.UploadDir.mkdir(parents=True, exist_ok=True)
    Conn = sqlite3.connect(str(Config.DbPath))
    try:
        Conn.executescript(Schema)
        Conn.execute("PRAGMA journal_mode = WAL")
        ExistingColumns = {
            Row[1] for Row in Conn.execute("PRAGMA table_info(orders)").fetchall()
        }
        if "payment_claimed_at" not in ExistingColumns:
            Conn.execute("ALTER TABLE orders ADD COLUMN payment_claimed_at TEXT")
        if Conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
            Stamp = NowIso()
            for Item in ProductSeed:
                Conn.execute(
                    """INSERT OR IGNORE INTO products
                       (slug, name, subtitle, duration, description, price_cents,
                        badge, theme, features, active, sort, created_at)
                       VALUES (?,?,?,?,?,?,?,?,?,1,?,?)""",
                    (
                        Item["slug"],
                        Item["name"],
                        Item["subtitle"],
                        Item["duration"],
                        Item["description"],
                        Item["price_cents"],
                        Item["badge"],
                        Item["theme"],
                        json.dumps(Item["features"], ensure_ascii=False),
                        Item["sort"],
                        Stamp,
                    ),
                )
        Conn.commit()
    finally:
        Conn.close()


InitDb()

if not Config.AdminPasswordHash and Config.AdminPassword == "change-me":
    App.logger.warning(
        "安全提醒：仍在使用默认管理员密码 change-me，请在 .env 中修改 ADMIN_PASSWORD。"
    )
if not (Config.SmtpHost and (Config.SmtpFrom or Config.SmtpUser)):
    App.logger.warning("邮件未配置：下单确认与发货通知邮件将不会发送。")


def FormatMoney(Cents: int) -> str:
    Value = Decimal(int(Cents)) / 100
    if Value == Value.to_integral_value():
        return f"¥{int(Value):,}"
    return f"¥{Value:,.2f}"


def FormatDateTime(Value: str | None, Format: str = "%Y-%m-%d %H:%M") -> str:
    if not Value:
        return "—"
    try:
        return datetime.fromisoformat(Value).strftime(Format)
    except (TypeError, ValueError):
        return str(Value)[:16]


def MaskEmail(Email: str) -> str:
    if not Email or "@" not in Email:
        return "***"
    Name, Domain = Email.split("@", 1)
    Keep = Name[:2] if len(Name) > 2 else Name[:1]
    return f"{Keep}***@{Domain}"


def MaskContact(Value: str) -> str:
    Value = (Value or "").strip()
    if not Value:
        return "—"
    if "@" in Value:
        return MaskEmail(Value)
    if len(Value) <= 3:
        return Value[0] + "**"
    return Value[:2] + "***" + Value[-1]


def GenerateOrderNo(Db: sqlite3.Connection) -> str:
    while True:
        Candidate = "GB" + datetime.now(TimeZone).strftime("%y%m%d")
        Candidate += "".join(secrets.choice(OrderNoAlphabet) for _ in range(6))
        Exists = Db.execute(
            "SELECT 1 FROM orders WHERE order_no = ?", (Candidate,)
        ).fetchone()
        if not Exists:
            return Candidate


def ProductDict(Row: sqlite3.Row) -> dict:
    FileData = dict(Row)
    try:
        FileData["features"] = json.loads(FileData.get("features") or "[]")
    except (TypeError, ValueError):
        FileData["features"] = []
    return FileData


def GetActiveProducts() -> list[dict]:
    Rows = GetDb().execute(
        "SELECT * FROM products WHERE active = 1 ORDER BY sort ASC, id ASC"
    ).fetchall()
    return [ProductDict(Row) for Row in Rows]


def ParseQuantity(Raw: str | None) -> int:
    try:
        Parsed = int(str(Raw or "1").strip())
    except ValueError:
        return 1
    return max(1, min(Parsed, 10))


def ParsePriceToCents(Raw: str | None) -> int | None:
    try:
        Value = Decimal(str(Raw).strip().replace(",", ""))
    except (InvalidOperation, AttributeError):
        return None
    if Value < 0 or Value > 1_000_000:
        return None
    return int((Value * 100).quantize(Decimal("1")))


# ---------------------------------------------------------------------------
# 限流 & CSRF
# ---------------------------------------------------------------------------
RateLock = threading.Lock()
RateHits: dict[str, deque] = defaultdict(deque)


def IsRateLimited(Key: str, Limit: int, WindowSeconds: int) -> bool:
    Now = time.monotonic()
    with RateLock:
        if len(RateHits) > 5000:  # 简单清理，避免内存无限增长
            for Stale in [HitKey for HitKey, Deque in RateHits.items() if not Deque or Now - Deque[-1] > 3600]:
                RateHits.pop(Stale, None)
        Bucket = RateHits[Key]
        while Bucket and Now - Bucket[0] > WindowSeconds:
            Bucket.popleft()
        if len(Bucket) >= Limit:
            return True
        Bucket.append(Now)
        return False


def GetCsrfToken() -> str:
    Token = session.get("_csrf")
    if not Token:
        Token = secrets.token_urlsafe(32)
        session["_csrf"] = Token
    return Token


@App.before_request
def ProtectCsrf():
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        Sent = request.form.get("_csrf") or request.headers.get("X-CSRF-Token", "")
        Expected = session.get("_csrf", "")
        if (
            not Sent
            or not Expected
            or not hmac.compare_digest(Sent.encode("utf-8"), Expected.encode("utf-8"))
        ):
            abort(400, "页面已过期，请刷新后重试。")


@App.after_request
def AddSecurityHeaders(Response):
    Response.headers["X-Content-Type-Options"] = "nosniff"
    Response.headers["X-Frame-Options"] = "DENY"
    Response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    Response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    Response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; "
        "style-src 'self' 'unsafe-inline'; script-src 'self'; "
        "font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
        "base-uri 'self'; form-action 'self'"
    )
    return Response


def CurrentLang() -> str:
    Lang = (request.args.get("lang") or request.cookies.get(LangCookieName) or "").lower()
    return Lang if Lang in SupportedLangs else DefaultLang


def Translate(Key: str, **Vars) -> str:
    """按当前语言取文案；缺失时回退中文，再缺失则返回 key 本身。"""
    Lang = CurrentLang()
    Entry = Translations.get(Key)
    if not Entry:
        return Key
    Text = Entry.get(Lang) or Entry.get(DefaultLang) or Key
    if Vars:
        try:
            return Text.format(**Vars)
        except (KeyError, IndexError, ValueError):
            return Text
    return Text


@App.get("/lang/<Lang>")
def SetLang(Lang: str):
    Lang = (Lang or "").lower()
    Target = request.args.get("next") or request.referrer or url_for("Index")
    # 只允许站内相对地址，避免开放重定向
    if not Target.startswith("/") or Target.startswith("//"):
        Target = url_for("Index")
    Response = redirect(Target)
    if Lang in SupportedLangs:
        Response.set_cookie(
            LangCookieName, Lang, max_age=60 * 60 * 24 * 365, samesite="Lax",
            httponly=False,
        )
    return Response


@App.context_processor
def InjectGlobals():
    Lang = CurrentLang()
    return {
        "site": Config.Site,
        "lang": Lang,
        "lang_meta": LangMeta,
        "langs": [{"code": C, **LangMeta[C]} for C in SupportedLangs],
        "t": Translate,
        "translations": Translations,
        "status_meta": StatusMeta,
        "csrf_token": GetCsrfToken,
        "current_year": datetime.now(TimeZone).year,
        "smtp_configured": bool(Config.SmtpHost and (Config.SmtpFrom or Config.SmtpUser)),
        "wechat_pay_qr": (
            url_for("static", filename=Config.WechatPayQr)
            if (Config.StaticDir / Config.WechatPayQr).is_file()
            else ""
        ),
    }


GuideImageDir = Config.StaticDir / "Img" / "Guide"
GuideImageExtensions = (".jpg", ".jpeg", ".png", ".webp")


def GuideShot(Key: str) -> str:
    """教程页截图：Static/Img/Guide/ 下存在同名图片时返回 URL，否则空字符串。

    同时接受 kebab-case 与大驼峰两种命名，例如 apple-account / AppleAccount。
    """
    PascalKey = "".join(Part.capitalize() for Part in Key.split("-"))
    for Stem in (PascalKey, Key):
        for Extension in GuideImageExtensions:
            Candidate = GuideImageDir / f"{Stem}{Extension}"
            if Candidate.is_file():
                return url_for("static", filename=f"Img/Guide/{Candidate.name}")
    return ""


App.jinja_env.globals["shot"] = GuideShot
App.jinja_env.filters["money"] = FormatMoney
App.jinja_env.filters["dt"] = FormatDateTime
App.jinja_env.filters["mask_email"] = MaskEmail


# ---------------------------------------------------------------------------
# 邮件
# ---------------------------------------------------------------------------
def AbsoluteUrl(FilePath: str) -> str:
    Base = (Config.Site.get("base_url") or "").strip().rstrip("/")
    if Base:
        return Base + FilePath
    if request:
        return request.url_root.rstrip("/") + FilePath
    return FilePath


def EmailShell(Title: str, Intro: str, Body: str, FooterNote: str = "") -> str:
    Name = html.escape(f"{Config.Site['name']} · {Config.Site['name_cn']}")
    return f"""\
<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(Title)}</title></head>
<body style="margin:0;padding:0;background:#f3f5fa;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','PingFang SC','Microsoft YaHei',sans-serif;color:#1b2233;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f3f5fa;padding:32px 12px;">
<tr><td align="center">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;background:#ffffff;border-radius:18px;overflow:hidden;box-shadow:0 18px 50px rgba(23,32,64,.10);">
    <tr><td style="background:linear-gradient(120deg,#101a33 0%,#25306b 55%,#3b2c74 100%);padding:30px 32px;">
      <div style="font-size:20px;font-weight:700;letter-spacing:.3px;color:#ffffff;">{Name}</div>
      <div style="margin-top:6px;font-size:13px;color:#b9c2e6;">{html.escape(Config.Site['tagline'])}</div>
    </td></tr>
    <tr><td style="padding:34px 32px 8px;">
      <h1 style="margin:0 0 12px;font-size:22px;line-height:1.4;color:#111a2e;">{html.escape(Title)}</h1>
      <p style="margin:0 0 22px;font-size:14px;line-height:1.8;color:#5b6478;">{Intro}</p>
      {Body}
    </td></tr>
    <tr><td style="padding:26px 32px 30px;">
      <div style="border-top:1px solid #e7eaf2;padding-top:18px;font-size:12px;line-height:1.8;color:#8a92a6;">
        {FooterNote}
        <div style="margin-top:10px;">如需帮助，请加入 QQ 服务群 <strong style="color:#3d4a6b;">{html.escape(Config.Site['contact_qq_group'])}</strong>（加群密码：{html.escape(Config.Site['contact_qq_group_password'])}），或直接回复本邮件。</div>
        <div style="margin-top:6px;">{html.escape(Config.Site['service_hours'])}</div>
      </div>
    </td></tr>
  </table>
  <div style="max-width:600px;margin:16px auto 0;font-size:11px;color:#9aa2b5;line-height:1.7;text-align:center;">
    本邮件由 {html.escape(Config.Site['name'])} 系统自动发送，请勿直接回复敏感信息。
  </div>
</td></tr></table>
</body></html>"""


def OrderRowsHtml(Order: sqlite3.Row) -> str:
    Rows = [
        ("订单号", Order["order_no"]),
        ("商品", Order["product_name"]),
        ("数量", f"{Order['quantity']} 份"),
        ("订单金额", FormatMoney(Order["total_cents"])),
        ("下单时间", FormatDateTime(Order["created_at"])),
    ]
    Cells = "".join(
        f"""<tr>
              <td style="padding:9px 0;font-size:13px;color:#8a92a6;width:88px;">{html.escape(HitKey)}</td>
              <td style="padding:9px 0;font-size:13px;color:#202a42;font-weight:600;">{html.escape(str(v))}</td>
            </tr>"""
        for HitKey, v in Rows
    )
    return f"""<table role="presentation" width="100%" cellpadding="0" cellspacing="0"
      style="background:#f7f8fc;border:1px solid #e9ecf4;border-radius:12px;padding:6px 18px;margin:0 0 22px;">
      {Cells}</table>"""


def Button(Text: str, Url: str) -> str:
    return (
        f'<a href="{html.escape(Url)}" style="display:inline-block;background:linear-gradient(120deg,#4f6bff,#8b5cf6);'
        f'color:#ffffff;text-decoration:none;font-size:14px;font-weight:600;padding:12px 22px;border-radius:10px;">'
        f"{html.escape(Text)}</a>"
    )


def BuildAckEmail(Order: sqlite3.Row) -> tuple[str, str, str]:
    TrackUrl = AbsoluteUrl(url_for("TrackOrder", OrderNo=Order["order_no"]))
    Subject = f"【{Config.Site['name']}】已收到你的订单 {Order['order_no']}"
    Intro = "感谢你的信任，我们已收到以下订单。请按订单页显示的微信收款码完成付款，并在订单页点击「我已完成付款」通知客服；确认收款后会立即安排日本门店采购。"
    Body = OrderRowsHtml(Order) + f"""\
    <p style="margin:0 0 20px;font-size:14px;line-height:1.8;color:#5b6478;">
      你可以随时通过订单号查询进度。订单号是你的专属凭证，请妥善保存：
    </p>
    <div style="background:#101a33;border-radius:12px;padding:18px 20px;margin:0 0 22px;">
      <div style="font-size:11px;letter-spacing:1.6px;color:#8f9bc4;text-transform:uppercase;">你的订单号</div>
      <div style="margin-top:6px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:22px;font-weight:700;letter-spacing:2px;color:#ffffff;">{html.escape(Order['order_no'])}</div>
    </div>
    <p style="margin:0 0 22px;">{Button("查看订单进度", TrackUrl)}</p>
    """
    Text = (
        f"【{Config.Site['name']}】已收到你的订单 {Order['order_no']}\n\n"
        f"商品：{Order['product_name']} × {Order['quantity']}\n"
        f"金额：{FormatMoney(Order['total_cents'])}\n"
        f"订单号：{Order['order_no']}\n\n"
        f"查询进度：{TrackUrl}\n"
        f"QQ 服务群：{Config.Site['contact_qq_group']}（密码 {Config.Site['contact_qq_group_password']}）\n"
    )
    return Subject, Text, EmailShell(Subject, Intro, Body)


def BuildDeliveryEmail(Order: sqlite3.Row) -> tuple[str, str, str]:
    TrackUrl = AbsoluteUrl(url_for("TrackOrder", OrderNo=Order["order_no"]))
    Subject = f"【{Config.Site['name']}】你的 {Order['product_name']} 已送达 🎁"
    Intro = "好消息，你的礼品卡已完成采购并上传。请查收下方卡密，并按邮件附件的卡片照片核对。"
    Code = (Order["card_code"] or "").strip()
    CodeBlock = ""
    if Code:
        CodeBlock = f"""\
    <div style="background:#0f1730;border:1px solid #26325c;border-radius:12px;padding:20px;margin:0 0 18px;">
      <div style="font-size:11px;letter-spacing:1.6px;color:#8f9bc4;text-transform:uppercase;">礼品卡卡密</div>
      <div style="margin-top:8px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:19px;font-weight:700;line-height:1.6;letter-spacing:1px;color:#7ef0d4;word-break:break-all;">{html.escape(Code)}</div>
    </div>"""
    Body = OrderRowsHtml(Order) + CodeBlock + f"""\
    <p style="margin:0 0 16px;font-size:14px;line-height:1.8;color:#5b6478;">
      卡片照片已作为附件发送（如有）。你也可以登录订单页查看完整信息并复制卡密。
    </p>
    <p style="margin:0 0 22px;">{Button("打开订单页查看卡密", TrackUrl)}</p>
    <div style="background:#f0fbf6;border:1px solid #cdeee0;border-radius:12px;padding:14px 18px;font-size:13px;line-height:1.8;color:#2c6b52;">
      <strong>使用提示：</strong>Google Play 礼品卡请在 Google Play 商店「兑换」页面输入卡密（需日本区 Google 账号）；Apple Gift Card 请在 App Store / Apple ID 兑换页面输入卡密（需日本区 Apple ID）。若卡片无法使用，请保留截图并联系客服，我们将免费补发或退款。
    </div>
    """
    Text = (
        f"【{Config.Site['name']}】你的 {Order['product_name']} 已送达\n\n"
        f"订单号：{Order['order_no']}\n商品：{Order['product_name']} × {Order['quantity']}\n"
        f"卡密：{Code or '请查看订单页'}\n\n"
        f"订单页：{TrackUrl}\nQQ 服务群：{Config.Site['contact_qq_group']}（密码 {Config.Site['contact_qq_group_password']}）\n"
    )
    return Subject, Text, EmailShell(Subject, Intro, Body)


def SendMail(
    ToEmail: str,
    Subject: str,
    Text: str,
    HtmlBody: str,
    OrderId: int | None = None,
    Attachments: list[tuple[Path, str, str]] | None = None,
) -> tuple[str, str]:
    """发送邮件并写入日志。返回 (status, error)。"""
    Status = "skipped"
    Error = ""
    Sender = Config.SmtpFrom or Config.SmtpUser
    if not Config.SmtpHost or not Sender:
        Error = "SMTP 未配置，邮件未发送"
    else:
        try:
            MailMessage = EmailMessage()
            MailMessage["Subject"] = Subject
            MailMessage["From"] = formataddr((Config.SmtpFromName, Sender))
            MailMessage["To"] = ToEmail
            MailMessage["Date"] = formatdate(localtime=True)
            MailMessage.set_content(Text)
            MailMessage.add_alternative(HtmlBody, subtype="html")
            for FilePath, Name, Mime in Attachments or []:
                MainType, _, SubType = (Mime or "application/octet-stream").partition("/")
                FileData = Path(FilePath).read_bytes()
                MailMessage.add_attachment(
                    FileData,
                    maintype=MainType or "application",
                    subtype=SubType or "octet-stream",
                    filename=Name,
                )
            if Config.SmtpSecurity == "ssl":
                Server: smtplib.SMTP = smtplib.SMTP_SSL(
                    Config.SmtpHost, Config.SmtpPort, timeout=Config.SmtpTimeout
                )
            else:
                Server = smtplib.SMTP(
                    Config.SmtpHost, Config.SmtpPort, timeout=Config.SmtpTimeout
                )
                Server.ehlo()
                if Config.SmtpSecurity == "starttls":
                    Server.starttls()
                    Server.ehlo()
            try:
                if Config.SmtpUser:
                    Server.login(Config.SmtpUser, Config.SmtpPassword)
                Server.send_message(MailMessage)
            finally:
                try:
                    Server.quit()
                except Exception:
                    pass
            Status = "sent"
        except Exception as Exc:  # SMTP 失败不应中断业务
            Status = "failed"
            Error = str(Exc)[:500]

    try:
        GetDb().execute(
            """INSERT INTO email_log (order_id, to_email, subject, status, error, created_at)
               VALUES (?,?,?,?,?,?)""",
            (OrderId, ToEmail, Subject, Status, Error, NowIso()),
        )
        GetDb().commit()
    except sqlite3.Error:
        pass

    if Status == "sent":
        App.logger.info("邮件已发送 %s -> %s", Subject, ToEmail)
    else:
        App.logger.warning("邮件发送未成功 (%s) %s -> %s: %s", Status, Subject, ToEmail, Error)
    return Status, Error


def NotifyAdminPayment(Order: sqlite3.Row) -> None:
    """客户点「我已付款」时，给管理员发通知邮件。失败不影响下单流程。"""
    ToEmail = (Config.AdminNotifyEmail or Config.SmtpFrom).strip()
    if not ToEmail or not Config.SmtpHost:
        return
    OrderUrl = AbsoluteUrl(url_for("AdminOrderDetail", OrderId=Order["id"]))
    Subject = f"【待确认收款】{Order['order_no']} · {FormatMoney(Order['total_cents'])}"
    Intro = "客户已在订单页点击「我已付款」，请核对微信收款记录后确认收款。"
    Body = OrderRowsHtml(Order) + f'<p style="margin:0 0 8px;">{Button("打开后台处理订单", OrderUrl)}</p>'
    Text = (
        f"【待确认收款】{Order['order_no']}\n\n"
        f"商品：{Order['product_name']} × {Order['quantity']}\n"
        f"金额：{FormatMoney(Order['total_cents'])}\n"
        f"邮箱：{Order['contact_email']}\n"
        f"微信/QQ：{Order['contact_wechat'] or '—'}\n"
        f"手机：{Order['contact_phone'] or '—'}\n\n"
        f"后台处理：{OrderUrl}\n"
    )
    try:
        SendMail(
            ToEmail,
            Subject,
            Text,
            EmailShell(Subject, Intro, Body),
            OrderId=Order["id"],
        )
    except Exception:
        App.logger.exception("发送收款通知失败")


# ---------------------------------------------------------------------------
# 上传文件
# ---------------------------------------------------------------------------
class UploadError(Exception):
    pass


def SignatureOk(Head: bytes, Extension: str) -> bool:
    if Extension == ".png":
        return Head.startswith(b"\x89PNG\r\n\x1a\n")
    if Extension in {".jpg", ".jpeg"}:
        return Head.startswith(b"\xff\xd8\xff")
    if Extension == ".webp":
        return Head[:4] == b"RIFF" and Head[8:12] == b"WEBP"
    if Extension == ".pdf":
        return Head.startswith(b"%PDF")
    return False


def DisplayName(FileName: str) -> str:
    Base = Path(FileName or "").name
    Base = re.sub(r"[\x00-\x1f\x7f]", "", Base).strip()
    return (Base or "attachment")[:120]


def StoreUploads(Files, OrderNo: str) -> list[tuple[str, str, str, int]]:
    """校验并保存上传文件，返回 (相对路径, 原始名, MIME, 大小)。"""
    Pending: list[tuple[str, str, str, int, bytes]] = []
    for Storage in Files:
        if Storage is None or not Storage.filename:
            continue
        Original = DisplayName(Storage.filename)
        Extension = Path(Original).suffix.lower()
        if Extension == ".jpeg":
            Extension = ".jpg"
        if Extension not in AllowedExtensions:
            raise UploadError(f"「{Original}」格式不支持，仅可上传 JPG / PNG / WEBP / PDF。")
        FileData = Storage.read(Config.MaxFileBytes + 1)
        if not FileData:
            continue
        if len(FileData) > Config.MaxFileBytes:
            raise UploadError(f"「{Original}」超过 8MB 限制。")
        if not SignatureOk(FileData[:16], Extension):
            raise UploadError(f"「{Original}」文件内容与格式不符，已拒绝。")
        RelativePath = f"{OrderNo}/{uuid4().hex}{Extension}"
        Mime = mimetypes.guess_type(Original)[0] or "application/octet-stream"
        Pending.append((RelativePath, Original, Mime, len(FileData), FileData))

    if len(Pending) > MaxFilesPerRequest:
        raise UploadError(f"单次最多上传 {MaxFilesPerRequest} 个文件。")

    Saved: list[tuple[str, str, str, int]] = []
    for RelativePath, Original, Mime, Size, FileData in Pending:
        Destination = Config.UploadDir / RelativePath
        Destination.parent.mkdir(parents=True, exist_ok=True)
        Destination.write_bytes(FileData)
        Saved.append((RelativePath, Original, Mime, Size))
    return Saved


def UploadAbsolutePath(RelativePath: str) -> Path:
    Base = Config.UploadDir.resolve()
    FilePath = (Base / RelativePath).resolve()
    if FilePath != Base and Base not in FilePath.parents:
        abort(404)
    return FilePath


def AddFileRecords(Db: sqlite3.Connection, OrderId: int, Saved) -> None:
    Stamp = NowIso()
    for RelativePath, Original, Mime, Size in Saved:
        Db.execute(
            """INSERT INTO order_files
               (order_id, stored_name, original_name, mime_type, size_bytes, created_at)
               VALUES (?,?,?,?,?,?)""",
            (OrderId, RelativePath, Original, Mime, Size, Stamp),
        )


# ---------------------------------------------------------------------------
# 权限
# ---------------------------------------------------------------------------
def AdminRequired(View):
    @wraps(View)
    def Wrapped(*Args, **Kwargs):
        if not session.get("admin"):
            return redirect(url_for("AdminLogin", next=request.path))
        return View(*Args, **Kwargs)

    return Wrapped


def GrantOrderAccess(OrderNo: str) -> None:
    TrackedOrders = session.get("tracked_orders", [])
    if OrderNo not in TrackedOrders:
        TrackedOrders.append(OrderNo)
        session["tracked_orders"] = TrackedOrders[-25:]
    session.permanent = True


def GrantVerifiedOrder(OrderNo: str) -> None:
    """验证邮箱（或本机下单）后，才允许查看卡密与附件。"""
    VerifiedOrders = session.get("verified_orders", [])
    if OrderNo not in VerifiedOrders:
        VerifiedOrders.append(OrderNo)
        session["verified_orders"] = VerifiedOrders[-25:]
    session.permanent = True


def IsOrderVerified(OrderNo: str) -> bool:
    return bool(session.get("admin")) or OrderNo in session.get("verified_orders", [])


# ---------------------------------------------------------------------------
# 公共页面
# ---------------------------------------------------------------------------
@App.get("/")
def Index():
    Products = GetActiveProducts()
    return render_template("Index.html", products=Products)


@App.get("/order")
def OrderPage():
    Products = GetActiveProducts()
    if not Products:
        flash("暂无可购买的商品，请稍后再来。", "info")
        return redirect(url_for("Index"))
    Selected = None
    Wanted = request.args.get("product", "").strip()
    for Item in Products:
        if Wanted and (Wanted == Item["slug"] or Wanted == str(Item["id"])):
            Selected = Item
            break
    if Selected is None:
        Selected = Products[0]
    return render_template("Order.html", products=Products, selected=Selected, form={})


@App.post("/order")
def CreateOrder():
    Ip = request.remote_addr or ""
    if IsRateLimited(f"order:{Ip}", 8, 600):
        flash("提交过于频繁，请稍后再试。", "error")
        return redirect(url_for("OrderPage"))

    if (request.form.get("website") or "").strip():
        flash("提交失败，请稍后重试。", "error")
        return redirect(url_for("OrderPage"))

    Db = GetDb()
    Products = GetActiveProducts()
    if not Products:
        flash("暂无可购买的商品，请稍后再来。", "info")
        return redirect(url_for("Index"))
    ById = {str(Product["id"]): Product for Product in Products}
    Product = ById.get((request.form.get("product_id") or "").strip())

    Email = (request.form.get("email") or "").strip().lower()
    Wechat = (request.form.get("wechat") or "").strip()
    Phone = (request.form.get("phone") or "").strip()
    Note = (request.form.get("note") or "").strip()
    Quantity = ParseQuantity(request.form.get("quantity"))
    Agreed = request.form.get("agree") == "on"

    Errors: list[str] = []
    if Product is None:
        Errors.append("请选择有效的商品。")
    if not Email or not EmailPattern.match(Email) or len(Email) > 190:
        Errors.append("请填写有效的邮箱地址，用于验证查看卡密和接收通知。")
    if not Wechat and not Phone:
        Errors.append("请至少填写微信 / QQ 或手机号，方便客服与你确认支付。")
    if len(Wechat) > 80 or len(Phone) > 40:
        Errors.append("联系方式过长，请检查后重试。")
    if len(Note) > 500:
        Errors.append("备注请控制在 500 字以内。")
    if not Agreed:
        Errors.append("请先阅读并同意服务条款与隐私政策。")

    if Errors:
        for Message in Errors:
            flash(Message, "error")
        Selected = Product or Products[0]
        return render_template(
            "Order.html", products=Products, selected=Selected, form=request.form
        ), 400

    assert Product is not None
    Total = Product["price_cents"] * Quantity
    OrderNo = GenerateOrderNo(Db)
    Stamp = NowIso()
    Cursor = Db.execute(
        """INSERT INTO orders
           (order_no, product_id, product_name, unit_price_cents, quantity, total_cents,
            contact_email, contact_wechat, contact_phone, note, status,
            created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?, 'pending', ?, ?)""",
        (
            OrderNo,
            Product["id"],
            Product["name"],
            Product["price_cents"],
            Quantity,
            Total,
            Email,
            Wechat,
            Phone,
            Note,
            Stamp,
            Stamp,
        ),
    )
    Db.commit()
    OrderId = int(Cursor.lastrowid)
    Order = Db.execute("SELECT * FROM orders WHERE id = ?", (OrderId,)).fetchone()

    session.setdefault("created_orders", []).append(OrderNo)
    GrantVerifiedOrder(OrderNo)
    session.permanent = True

    try:
        Subject, Text, HtmlBody = BuildAckEmail(Order)
        Status, Error = SendMail(Email, Subject, Text, HtmlBody, OrderId=OrderId)
        if Status == "sent":
            flash(f"订单已提交，请按页面上的收款码付款；确认邮件已发送至 {Email}。", "success")
        elif Status == "skipped":
            flash("订单已提交，请按页面上的收款码付款并联系客服确认。", "success")
        else:
            flash("订单已提交，请按页面上的收款码付款；确认邮件发送失败，可在订单页查看进度。", "info")
    except Exception:
        App.logger.exception("发送下单确认邮件失败")
        flash("订单已提交，请按页面上的收款码付款并联系客服确认。", "success")

    return redirect(url_for("OrderSuccess", OrderNo=OrderNo))


@App.get("/order/success/<OrderNo>")
def OrderSuccess(OrderNo: str):
    OrderNo = OrderNo.strip().upper()
    if OrderNo not in session.get("created_orders", []):
        return redirect(url_for("TrackOrder", OrderNo=OrderNo))
    Db = GetDb()
    Order = Db.execute(
        "SELECT * FROM orders WHERE order_no = ?", (OrderNo,)
    ).fetchone()
    if not Order:
        abort(404)
    GrantOrderAccess(OrderNo)
    GrantVerifiedOrder(OrderNo)
    AckMail = Db.execute(
        """SELECT * FROM email_log WHERE order_id = ? AND subject LIKE ?
           ORDER BY id DESC LIMIT 1""",
        (Order["id"], "%已收到你的订单%"),
    ).fetchone()
    return render_template("Success.html", order=Order, ack_mail=AckMail)


@App.route("/track", methods=["GET", "POST"])
def Track():
    OrderNo = ""
    if request.method == "POST":
        OrderNo = (request.form.get("order_no") or "").strip().upper()
        if not OrderNoPattern.match(OrderNo):
            flash("订单号格式不正确，请检查后重试。", "error")
            return render_template("Track.html", order=None, search_value=OrderNo), 400
        Ip = request.remote_addr or ""
        if IsRateLimited(f"track:{Ip}", 30, 600):
            flash("查询过于频繁，请稍后再试。", "error")
            return render_template("Track.html", order=None, search_value=OrderNo), 429
        Exists = GetDb().execute(
            "SELECT 1 FROM orders WHERE order_no = ?", (OrderNo,)
        ).fetchone()
        if not Exists:
            flash("未找到该订单，请核对订单号是否正确。", "error")
            return render_template("Track.html", order=None, search_value=OrderNo), 404
        GrantOrderAccess(OrderNo)
        return redirect(url_for("TrackOrder", OrderNo=OrderNo))
    return render_template("Track.html", order=None, search_value=OrderNo)


@App.get("/track/<OrderNo>")
def TrackOrder(OrderNo: str):
    OrderNo = OrderNo.strip().upper()
    Order = GetDb().execute(
        "SELECT * FROM orders WHERE order_no = ?", (OrderNo,)
    ).fetchone()
    if not Order:
        flash("未找到该订单，请核对订单号是否正确。", "error")
        return render_template("Track.html", order=None, search_value=OrderNo), 404
    GrantOrderAccess(OrderNo)
    Verified = IsOrderVerified(OrderNo)
    Files: list = []
    Emails: list = []
    DeliveryMail = None
    if Verified:
        Files = GetDb().execute(
            "SELECT * FROM order_files WHERE order_id = ? ORDER BY id ASC", (Order["id"],)
        ).fetchall()
        Emails = GetDb().execute(
            "SELECT * FROM email_log WHERE order_id = ? ORDER BY id DESC LIMIT 5",
            (Order["id"],),
        ).fetchall()
        DeliveryMail = GetDb().execute(
            """SELECT * FROM email_log WHERE order_id = ? AND subject LIKE ?
               ORDER BY id DESC LIMIT 1""",
            (Order["id"], "%已送达%"),
        ).fetchone()
    return render_template(
        "Track.html",
        order=Order,
        files=Files,
        emails=Emails,
        delivery_mail=DeliveryMail,
        verified=Verified,
        search_value=OrderNo,
        masked_email=MaskEmail(Order["contact_email"]),
        masked_wechat=MaskContact(Order["contact_wechat"]),
        masked_phone=MaskContact(Order["contact_phone"]),
    )


@App.post("/track/<OrderNo>/verify")
def VerifyOrderEmail(OrderNo: str):
    OrderNo = OrderNo.strip().upper()
    Db = GetDb()
    Order = Db.execute(
        "SELECT * FROM orders WHERE order_no = ?", (OrderNo,)
    ).fetchone()
    if not Order:
        flash("未找到该订单，请核对订单号是否正确。", "error")
        return redirect(url_for("Track"))
    Ip = request.remote_addr or ""
    if IsRateLimited(f"verify:{Ip}", 10, 600):
        flash("尝试次数过多，请稍后再试。", "error")
        return redirect(url_for("TrackOrder", OrderNo=OrderNo))
    Email = (request.form.get("email") or "").strip().lower()
    if Email and Email == Order["contact_email"].lower():
        GrantOrderAccess(OrderNo)
        GrantVerifiedOrder(OrderNo)
        flash("验证成功，已解锁卡密与订单详情。", "success")
    else:
        flash("邮箱与下单邮箱不一致，请检查后重试。", "error")
    return redirect(url_for("TrackOrder", OrderNo=OrderNo))


@App.post("/track/<OrderNo>/paid")
def ClaimPayment(OrderNo: str):
    OrderNo = OrderNo.strip().upper()
    Db = GetDb()
    Order = Db.execute(
        "SELECT * FROM orders WHERE order_no = ?", (OrderNo,)
    ).fetchone()
    if not Order:
        flash("未找到该订单，请核对订单号是否正确。", "error")
        return redirect(url_for("Track"))
    Ip = request.remote_addr or ""
    if IsRateLimited(f"claim:{Ip}", 8, 600):
        flash("操作过于频繁，请稍后再试。", "error")
        return redirect(url_for("TrackOrder", OrderNo=OrderNo))

    if Order["status"] == "pending":
        if Order["payment_claimed_at"]:
            flash("已收到你的付款标记，客服正在核对，请勿重复提交。", "info")
        else:
            Stamp = NowIso()
            Db.execute(
                """UPDATE orders SET payment_claimed_at = ?, updated_at = ?
                   WHERE id = ?""",
                (Stamp, Stamp, Order["id"]),
            )
            Db.commit()
            NotifyAdminPayment(Order)
            flash("已通知客服核对收款，确认后订单会变为「采购中」，请稍候。", "success")
    elif Order["status"] in ("paid", "delivered"):
        flash("该订单已确认收款，无需重复提交。", "info")
    else:
        flash("该订单已取消，如有疑问请联系客服。", "error")
    return redirect(url_for("TrackOrder", OrderNo=OrderNo))


@App.get("/guide")
def Guide():
    return render_template("Guide.html")


@App.get("/files/<int:FileId>")
def OrderFile(FileId: int):
    Db = GetDb()
    Row = Db.execute(
        """SELECT f.*, o.order_no, o.status FROM order_files f
           JOIN orders o ON o.id = f.order_id WHERE f.id = ?""",
        (FileId,),
    ).fetchone()
    if not Row:
        abort(404)
    IsAdmin = bool(session.get("admin"))
    Allowed = IsAdmin or (
        Row["status"] == "delivered"
        and Row["order_no"] in session.get("verified_orders", [])
    )
    if not Allowed:
        abort(403)
    FilePath = UploadAbsolutePath(Row["stored_name"])
    if not FilePath.is_file():
        abort(404)
    Download = request.args.get("download") == "1"
    return send_file(
        FilePath,
        mimetype=Row["mime_type"],
        as_attachment=Download,
        download_name=Row["original_name"],
        conditional=True,
        max_age=0,
    )


@App.get("/terms")
def Terms():
    return render_template("Legal.html", kind="terms")


@App.get("/privacy")
def Privacy():
    return render_template("Legal.html", kind="privacy")


@App.get("/healthz")
def Healthz():
    return {"status": "ok", "time": NowIso()}


@App.get("/robots.txt")
def Robots():
    Body = "User-agent: *\nAllow: /\nDisallow: /admin\nDisallow: /files\n"
    return App.response_class(Body, mimetype="text/plain")


# ---------------------------------------------------------------------------
# 管理后台
# ---------------------------------------------------------------------------
@App.route("/admin/login", methods=["GET", "POST"])
def AdminLogin():
    if session.get("admin"):
        return redirect(url_for("AdminDashboard"))
    if request.method == "POST":
        Ip = request.remote_addr or ""
        if IsRateLimited(f"login:{Ip}", 6, 600):
            flash("尝试次数过多，请 10 分钟后再试。", "error")
            return render_template("AdminLogin.html"), 429
        Username = (request.form.get("username") or "").strip()
        Password = request.form.get("password") or ""
        OkUser = hmac.compare_digest(
            Username.encode("utf-8"), Config.AdminUsername.encode("utf-8")
        )
        if Config.AdminPasswordHash:
            OkPass = check_password_hash(Config.AdminPasswordHash, Password)
        else:
            OkPass = hmac.compare_digest(
                Password.encode("utf-8"), Config.AdminPassword.encode("utf-8")
            )
        if OkUser and OkPass:
            session.clear()
            session["admin"] = True
            session["_csrf"] = secrets.token_urlsafe(32)
            session.permanent = True
            flash("登录成功，欢迎回来。", "success")
            Target = request.form.get("next") or request.args.get("next") or ""
            if Target.startswith("/admin"):
                return redirect(Target)
            return redirect(url_for("AdminDashboard"))
        flash("用户名或密码不正确。", "error")
    return render_template("AdminLogin.html")


@App.post("/admin/logout")
@AdminRequired
def AdminLogout():
    session.pop("admin", None)
    flash("已退出登录。", "info")
    return redirect(url_for("AdminLogin"))


@App.get("/admin")
@AdminRequired
def AdminDashboard():
    Db = GetDb()
    Total = Db.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    Pending = Db.execute(
        "SELECT COUNT(*) FROM orders WHERE status IN ('pending','paid')"
    ).fetchone()[0]
    Delivered = Db.execute(
        "SELECT COUNT(*) FROM orders WHERE status = 'delivered'"
    ).fetchone()[0]
    Revenue = Db.execute(
        "SELECT COALESCE(SUM(total_cents),0) FROM orders WHERE status IN ('paid','delivered')"
    ).fetchone()[0]
    Recent = Db.execute(
        "SELECT * FROM orders ORDER BY id DESC LIMIT 8"
    ).fetchall()
    Claims = Db.execute(
        "SELECT COUNT(*) FROM orders WHERE status = 'pending' AND payment_claimed_at IS NOT NULL"
    ).fetchone()[0]
    ClaimedOrders = Db.execute(
        """SELECT * FROM orders WHERE status = 'pending' AND payment_claimed_at IS NOT NULL
           ORDER BY payment_claimed_at DESC LIMIT 5"""
    ).fetchall()
    SmtpWarning = not (Config.SmtpHost and (Config.SmtpFrom or Config.SmtpUser))
    QrWarning = not (Config.StaticDir / Config.WechatPayQr).is_file()
    GuideShotKeys = [
        "apple-account", "google-account",
        "google-redeem-entry", "google-redeem-input", "google-balance",
        "apple-redeem-entry", "apple-redeem-input", "apple-balance",
        "ai-subscribe", "ai-pay-balance", "ai-success",
    ]
    GuideMissing = sum(1 for Key in GuideShotKeys if not GuideShot(Key))
    DefaultPassword = (not Config.AdminPasswordHash) and Config.AdminPassword == "change-me"
    return render_template(
        "AdminDashboard.html",
        total=Total,
        pending=Pending,
        delivered=Delivered,
        revenue=Revenue,
        recent=Recent,
        claims=Claims,
        claimed_orders=ClaimedOrders,
        smtp_warning=SmtpWarning,
        qr_warning=QrWarning,
        guide_missing=GuideMissing,
        default_password=DefaultPassword,
    )


@App.get("/admin/api/alerts")
@AdminRequired
def AdminAlerts():
    Db = GetDb()
    Row = Db.execute(
        """SELECT COUNT(*) AS Total, MAX(payment_claimed_at) AS Latest
           FROM orders WHERE status = 'pending' AND payment_claimed_at IS NOT NULL"""
    ).fetchone()
    LatestOrder = Db.execute(
        """SELECT order_no, total_cents FROM orders
           WHERE status = 'pending' AND payment_claimed_at IS NOT NULL
           ORDER BY payment_claimed_at DESC, id DESC LIMIT 1"""
    ).fetchone()
    return {
        "count": Row["Total"],
        "latest": Row["Latest"] or "",
        "order_no": LatestOrder["order_no"] if LatestOrder else "",
        "total": FormatMoney(LatestOrder["total_cents"]) if LatestOrder else "",
    }


@App.get("/admin/orders")
@AdminRequired
def AdminOrders():
    Db = GetDb()
    Status = (request.args.get("status") or "").strip()
    Claimed = request.args.get("claimed") == "1"
    Keyword = (request.args.get("q") or "").strip()
    try:
        Page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        Page = 1
    PerPage = 20

    WhereClauses = []
    Params: list = []
    if Claimed:
        WhereClauses.append("status = 'pending' AND payment_claimed_at IS NOT NULL")
    elif Status in StatusMeta:
        WhereClauses.append("status = ?")
        Params.append(Status)
    if Keyword:
        WhereClauses.append(
            "(order_no LIKE ? OR contact_email LIKE ? OR contact_wechat LIKE ? "
            "OR contact_phone LIKE ? OR product_name LIKE ?)"
        )
        LikePattern = f"%{Keyword}%"
        Params.extend([LikePattern] * 5)
    Clause = ("WHERE " + " AND ".join(WhereClauses)) if WhereClauses else ""

    Total = Db.execute(f"SELECT COUNT(*) FROM orders {Clause}", Params).fetchone()[0]
    Pages = max(1, (Total + PerPage - 1) // PerPage)
    Page = min(Page, Pages)
    Rows = Db.execute(
        f"SELECT * FROM orders {Clause} ORDER BY id DESC LIMIT ? OFFSET ?",
        [*Params, PerPage, (Page - 1) * PerPage],
    ).fetchall()

    Counts = {
        "all": Db.execute("SELECT COUNT(*) FROM orders").fetchone()[0],
        "pending": Db.execute(
            "SELECT COUNT(*) FROM orders WHERE status = 'pending'"
        ).fetchone()[0],
        "paid": Db.execute(
            "SELECT COUNT(*) FROM orders WHERE status = 'paid'"
        ).fetchone()[0],
        "delivered": Db.execute(
            "SELECT COUNT(*) FROM orders WHERE status = 'delivered'"
        ).fetchone()[0],
        "cancelled": Db.execute(
            "SELECT COUNT(*) FROM orders WHERE status = 'cancelled'"
        ).fetchone()[0],
        "claimed": Db.execute(
            "SELECT COUNT(*) FROM orders WHERE status = 'pending' AND payment_claimed_at IS NOT NULL"
        ).fetchone()[0],
    }
    return render_template(
        "AdminOrders.html",
        orders=Rows,
        total=Total,
        pages=Pages,
        page=Page,
        status=Status,
        claimed=Claimed,
        q=Keyword,
        counts=Counts,
    )


def LoadAdminOrder(OrderId: int):
    Db = GetDb()
    Order = Db.execute("SELECT * FROM orders WHERE id = ?", (OrderId,)).fetchone()
    if not Order:
        abort(404)
    Files = Db.execute(
        "SELECT * FROM order_files WHERE order_id = ? ORDER BY id ASC", (OrderId,)
    ).fetchall()
    Emails = Db.execute(
        "SELECT * FROM email_log WHERE order_id = ? ORDER BY id DESC LIMIT 15", (OrderId,)
    ).fetchall()
    return Order, Files, Emails


@App.get("/admin/orders/<int:OrderId>")
@AdminRequired
def AdminOrderDetail(OrderId: int):
    Order, Files, Emails = LoadAdminOrder(OrderId)
    return render_template(
        "AdminOrder.html",
        order=Order,
        files=Files,
        emails=Emails,
        smtp_configured=bool(
            Config.SmtpHost and (Config.SmtpFrom or Config.SmtpUser)
        ),
    )


@App.post("/admin/orders/<int:OrderId>/status")
@AdminRequired
def AdminOrderStatus(OrderId: int):
    Order, _, _ = LoadAdminOrder(OrderId)
    NewStatus = (request.form.get("status") or "").strip()
    Allowed = {"pending", "paid", "cancelled"}
    if NewStatus not in Allowed:
        flash("无效的订单状态。", "error")
        return redirect(url_for("AdminOrderDetail", OrderId=OrderId))

    Db = GetDb()
    Stamp = NowIso()
    PaidAt = Order["paid_at"]
    if NewStatus == "paid" and not PaidAt:
        PaidAt = Stamp
    Db.execute(
        "UPDATE orders SET status = ?, paid_at = ?, updated_at = ? WHERE id = ?",
        (NewStatus, PaidAt, Stamp, OrderId),
    )
    Db.commit()
    flash(f"订单状态已更新为「{StatusMeta[NewStatus]['label']}」。", "success")
    return redirect(url_for("AdminOrderDetail", OrderId=OrderId))


@App.post("/admin/orders/<int:OrderId>/deliver")
@AdminRequired
def AdminOrderDeliver(OrderId: int):
    Order, ExistingFiles, _ = LoadAdminOrder(OrderId)
    if Order["status"] == "cancelled":
        flash("已取消的订单无法发货，请先将状态改为待确认或采购中。", "error")
        return redirect(url_for("AdminOrderDetail", OrderId=OrderId))

    CardCode = (request.form.get("card_code") or "").strip()
    Notify = request.form.get("notify") == "on"
    if len(CardCode) > 4000:
        flash("卡密内容过长（最多 4000 字符）。", "error")
        return redirect(url_for("AdminOrderDetail", OrderId=OrderId))

    NewFiles = request.files.getlist("files")
    HasNewFiles = any(FileStorage and FileStorage.filename for FileStorage in NewFiles)
    if not CardCode and not ExistingFiles and not HasNewFiles:
        flash("请至少填写卡密或上传一张礼品卡照片后再发货。", "error")
        return redirect(url_for("AdminOrderDetail", OrderId=OrderId))

    Db = GetDb()
    try:
        Saved = StoreUploads(NewFiles, Order["order_no"]) if HasNewFiles else []
    except UploadError as Exc:
        flash(str(Exc), "error")
        return redirect(url_for("AdminOrderDetail", OrderId=OrderId))

    Stamp = NowIso()
    if Saved:
        AddFileRecords(Db, OrderId, Saved)
    Db.execute(
        """UPDATE orders SET status = 'delivered', card_code = ?, delivered_at = ?,
           updated_at = ? WHERE id = ?""",
        (
            CardCode if CardCode else Order["card_code"],
            Order["delivered_at"] or Stamp,
            Stamp,
            OrderId,
        ),
    )
    Db.commit()

    if not Notify:
        flash("已标记为已发货（未发送邮件）。", "success")
        return redirect(url_for("AdminOrderDetail", OrderId=OrderId))

    Refreshed, Files, _ = LoadAdminOrder(OrderId)
    Attachments = []
    TotalBytes = 0
    for Item in Files:
        FilePath = UploadAbsolutePath(Item["stored_name"])
        if not FilePath.is_file():
            continue
        Size = FilePath.stat().st_size
        if TotalBytes + Size > 15 * 1024 * 1024:
            continue
        Attachments.append((FilePath, Item["original_name"], Item["mime_type"]))
        TotalBytes += Size

    try:
        Subject, Text, HtmlBody = BuildDeliveryEmail(Refreshed)
        Status, Error = SendMail(
            Refreshed["contact_email"],
            Subject,
            Text,
            HtmlBody,
            OrderId=OrderId,
            Attachments=Attachments,
        )
    except Exception as Exc:
        App.logger.exception("发送发货邮件失败")
        Status, Error = "failed", str(Exc)[:300]

    if Status == "sent":
        flash(f"已发货，通知邮件已发送至 {Refreshed['contact_email']}。", "success")
    elif Status == "skipped":
        flash("已发货，但 SMTP 未配置，邮件未发送。请配置后使用「重新发送邮件」。", "info")
    else:
        flash(f"已发货，但邮件发送失败：{Error}", "error")
    return redirect(url_for("AdminOrderDetail", OrderId=OrderId))


@App.post("/admin/orders/<int:OrderId>/upload")
@AdminRequired
def AdminOrderUpload(OrderId: int):
    Order, _, _ = LoadAdminOrder(OrderId)
    Files = request.files.getlist("files")
    if not any(FileStorage and FileStorage.filename for FileStorage in Files):
        flash("请选择要上传的文件。", "error")
        return redirect(url_for("AdminOrderDetail", OrderId=OrderId))
    Db = GetDb()
    try:
        Saved = StoreUploads(Files, Order["order_no"])
    except UploadError as Exc:
        flash(str(Exc), "error")
        return redirect(url_for("AdminOrderDetail", OrderId=OrderId))
    if Saved:
        AddFileRecords(Db, OrderId, Saved)
        Db.execute(
            "UPDATE orders SET updated_at = ? WHERE id = ?", (NowIso(), OrderId)
        )
        Db.commit()
        flash(f"已上传 {len(Saved)} 个文件。", "success")
    return redirect(url_for("AdminOrderDetail", OrderId=OrderId))


@App.post("/admin/orders/<int:OrderId>/files/<int:FileId>/delete")
@AdminRequired
def AdminDeleteFile(OrderId: int, FileId: int):
    Db = GetDb()
    Row = Db.execute(
        "SELECT * FROM order_files WHERE id = ? AND order_id = ?", (FileId, OrderId)
    ).fetchone()
    if not Row:
        abort(404)
    FilePath = UploadAbsolutePath(Row["stored_name"])
    Db.execute("DELETE FROM order_files WHERE id = ?", (FileId,))
    Db.commit()
    try:
        FilePath.unlink(missing_ok=True)
    except OSError:
        pass
    flash("文件已删除。", "info")
    return redirect(url_for("AdminOrderDetail", OrderId=OrderId))


@App.post("/admin/orders/<int:OrderId>/resend")
@AdminRequired
def AdminResendEmail(OrderId: int):
    Order, Files, _ = LoadAdminOrder(OrderId)
    Attachments = []
    if Order["status"] == "delivered":
        Total = 0
        for Item in Files:
            FilePath = UploadAbsolutePath(Item["stored_name"])
            if not FilePath.is_file():
                continue
            Size = FilePath.stat().st_size
            if Total + Size > 15 * 1024 * 1024:
                continue
            Attachments.append((FilePath, Item["original_name"], Item["mime_type"]))
            Total += Size
        Subject, Text, HtmlBody = BuildDeliveryEmail(Order)
    else:
        Subject, Text, HtmlBody = BuildAckEmail(Order)

    Status, Error = SendMail(
        Order["contact_email"],
        Subject,
        Text,
        HtmlBody,
        OrderId=OrderId,
        Attachments=Attachments,
    )
    if Status == "sent":
        flash(f"邮件已重新发送至 {Order['contact_email']}。", "success")
    elif Status == "skipped":
        flash("SMTP 未配置，无法发送邮件。请在 .env 中填写 SMTP 配置。", "error")
    else:
        flash(f"发送失败：{Error}", "error")
    return redirect(url_for("AdminOrderDetail", OrderId=OrderId))


@App.post("/admin/orders/<int:OrderId>/note")
@AdminRequired
def AdminOrderNote(OrderId: int):
    LoadAdminOrder(OrderId)
    Note = (request.form.get("admin_note") or "").strip()[:2000]
    Db = GetDb()
    Db.execute(
        "UPDATE orders SET admin_note = ?, updated_at = ? WHERE id = ?",
        (Note, NowIso(), OrderId),
    )
    Db.commit()
    flash("内部备注已保存。", "success")
    return redirect(url_for("AdminOrderDetail", OrderId=OrderId))


@App.get("/admin/products")
@AdminRequired
def AdminProducts():
    Rows = GetDb().execute(
        "SELECT * FROM products ORDER BY sort ASC, id ASC"
    ).fetchall()
    return render_template("AdminProducts.html", products=Rows)


@App.post("/admin/products/<int:ProductId>")
@AdminRequired
def AdminProductUpdate(ProductId: int):
    Db = GetDb()
    Product = Db.execute("SELECT * FROM products WHERE id = ?", (ProductId,)).fetchone()
    if not Product:
        abort(404)
    Name = (request.form.get("name") or "").strip()
    Subtitle = (request.form.get("subtitle") or "").strip()
    Badge = (request.form.get("badge") or "").strip()[:12]
    PriceCents = ParsePriceToCents(request.form.get("price"))
    try:
        Sort = int(request.form.get("sort") or 0)
    except ValueError:
        Sort = 0
    Active = 1 if request.form.get("active") == "on" else 0
    if not Name:
        flash("商品名称不能为空。", "error")
        return redirect(url_for("AdminProducts"))
    if PriceCents is None:
        flash("价格格式不正确。", "error")
        return redirect(url_for("AdminProducts"))
    Db.execute(
        """UPDATE products SET name = ?, subtitle = ?, badge = ?, price_cents = ?,
           sort = ?, active = ? WHERE id = ?""",
        (Name[:80], Subtitle[:120], Badge, PriceCents, Sort, Active, ProductId),
    )
    Db.commit()
    flash(f"商品「{Name}」已保存。", "success")
    return redirect(url_for("AdminProducts"))


# ---------------------------------------------------------------------------
# 错误页
# ---------------------------------------------------------------------------
def RenderErrorPage(Code: int, Message: str):
    return (
        render_template("Error.html", code=Code, message=Message),
        Code,
    )


@App.errorhandler(400)
def BadRequest(Error):
    Message = getattr(Error, "description", "") or "请求参数有误。"
    return RenderErrorPage(400, Message)


@App.errorhandler(403)
def Forbidden(Error):
    return RenderErrorPage(403, "你没有权限查看该内容。")


@App.errorhandler(404)
def NotFound(Error):
    return RenderErrorPage(404, "页面不存在，或链接已失效。")


@App.errorhandler(413)
def TooLarge(Error):
    LimitMb = App.config["MAX_CONTENT_LENGTH"] // (1024 * 1024)
    return RenderErrorPage(413, f"上传内容过大，单次请求请控制在 {LimitMb}MB 以内。")


@App.errorhandler(429)
def TooMany(Error):
    return RenderErrorPage(429, "操作过于频繁，请稍后再试。")


@App.errorhandler(500)
def ServerError(Error):
    return RenderErrorPage(500, "服务器开小差了，请稍后重试。")


if __name__ == "__main__":
    # 用 BIND_HOST 而非 HOST：zsh 等 shell 的 HOST 是机器名，会被误当监听地址
    BindHost = os.environ.get("BIND_HOST", "0.0.0.0")
    BindPort = int(os.environ.get("PORT", "8000"))
    App.run(host=BindHost, port=BindPort, debug=False)
