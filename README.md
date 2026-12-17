# GiftBridge · 礼桥

日本区 **Google Play / Apple 礼品卡（3,000 日元面额）** 代购站。公开下单、无需注册，系统自动生成订单号；提交订单后展示微信个人收款码；工作人员在日本门店采购后上传卡密与卡片实拍，客户凭订单号 + 下单邮箱验证查看。

> 数据库使用 **SQLite 单文件**，无需安装、无需配置数据库服务，适合小规模代购。备份时复制 `Data/` 与 `Uploads/` 两个目录即可。

---

## 多语言

站点支持 **中文 / English** 双语切换，通过导航栏右上角的语言按钮选择，选择结果保存在 cookie（`lang`）中，有效期一年。

- 文案集中存放在 `I18n.py`，缺失时自动回退中文
- 模板中用 `{{ t('key') }}` 调用，支持变量插值：`{{ t('success.lead', total='¥145') }}`
- 新增语言：在 `I18n.py` 的 `SupportedLangs` 和 `LangMeta` 中添加代码，再为每个 key 补上译文
- 服务条款 / 隐私政策正文为中文（法律文本以中文为准），英文界面顶部会提示这一点
- 邮件内容暂为中文

---

## 主题与字体

前台、后台和登录页共用 `Static/Css/Anthropic.css`。浅色变量在 `:root`，深色变量在 `:root[data-theme="dark"]`。修改 `--primary` 调整强调色，修改 `--action`、`--action-hover` 和 `--primary-foreground` 调整按钮。修改后请复核文字对比度。

`Static/Js/Theme.js` 在样式表之前读取 `giftbridge.theme`，默认跟随系统。外观选择器位于 `Templates/_ThemePicker.html`。首页礼品卡支持点击切换，过渡遵循系统的减弱动态效果设置。

运行 `python3 DownloadFonts.py` 可从 npm 下载 Fontsource 的 Lora、Noto Serif SC 和 JetBrains Mono 可变字体。脚本仅使用 Python 标准库，校验 SHA-512 后将 WOFF2、许可证和 Fonts.css 保存到 `Static/Fonts/`。浏览器按字符范围请求站内字体，无需连接外部字体服务。跳过下载时，`--font-body` 和 `--font-mono` 使用设备字体回退。

---

## 响应式适配

| 断点 | 设备 | 主要调整 |
|---|---|---|
| ≥1440px | 大屏桌面 | 容器加宽至 1280px，标题与卡片放大 |
| 1025–1439px | 桌面 | 默认布局 |
| 769–1024px | 小平板 / 横屏 | 导航紧凑，双列商品，流程三列 |
| 721–900px | 平板竖屏 | 卡片缩放，统计二列，页脚二列 |
| ≤720px | 手机 | 单列布局，汉堡菜单，对比表转卡片，语言菜单居中 |
| ≤430px | 小屏手机 | 卡片进一步缩小，金额卡纵向排列 |

---

## 功能一览

**前台（公开，无需登录）**

- 两种固定面额商品：Google Play 礼品卡、Apple Gift Card（3,000 日元 · 日本区）
- 在线下单：选择商品与数量，填写邮箱 + 微信 / 手机号
- 订单号：`GB` + 日期 + 6 位随机码，自动生成且唯一
- 微信收款：下单成功页 / 待付款订单页直接展示个人收款码与应付金额
- 订单查询：凭订单号查看「待付款 → 采购中 → 已发货」进度
- **邮箱验证取卡**：查看卡密与实拍前需输入下单邮箱，订单号被转发也不会泄露卡密
- **「我已付款」通知**：客户付款后点一下按钮，后台立即出现待确认收款提醒
- **使用教程**：Google Play / Apple 兑换步骤，以及如何用余额订阅 ChatGPT / Claude
- **QQ 服务群**展示（页脚、订单页、教程、邮件）；客服即 QQ 群，不使用微信
- **方案对比**：购买成品号 / 发送 Session 代购 / 礼品卡三种方式逐项对比
- 可选邮件通知：下单确认、发货通知（含卡密与附件）
- 服务条款、隐私政策、FAQ、移动端适配

**管理后台（登录后）**

- 概览：订单总数、待处理、已发货、收入；未配置收款码 / 邮件时给出提醒
- 待确认收款：客户标记付款后高亮显示，顶部常驻「待收款」计数并自动轮询提醒
- 订单：按状态 / 待确认收款筛选、搜索、分页
- 收款确认：把订单改为「采购中」
- 发货：填写卡密、上传 JPG/PNG/WEBP/PDF、可选邮件通知
- 邮件：查看发送记录，一键重发
- 商品：修改名称、价格、徽标、排序、上下架
- 安全：CSRF、登录限流、查询 / 验证限流、安全响应头、上传文件头校验

---

## 服务流程

1. **客户付款**：选择礼品卡 → 填写邮箱与 QQ/手机号 → 提交订单 → 页面显示订单号与微信收款码 → 扫码付款，备注订单号后 6 位，并点「我已完成付款」
2. **等待客服确认**：订单进入「待确认收款」，后台顶部计数与概览面板出现该订单
3. **客服确认付款**：管理员核对微信账单 → 点「确认收款，开始采购」，状态变为「采购中」
4. **客服采购**：日本工作人员在门店购买实体礼品卡，保留小票并拍照
5. **上传并发送**：后台录入卡密、上传卡片实拍 → 标记已发货 → 系统发送邮件；客户也可凭订单号 + 下单邮箱验证后查看

> 首页与下单页的流程说明按以上五步展示。

---

## 目录结构

```
.
├── App.py                  # 路由、订单、邮箱、上传、后台逻辑
├── Config.py               # 配置、商品种子数据、订单状态
├── Run.sh                  # 启动脚本
├── requirements.txt
├── .env.example            # 配置模板
├── Templates/              # 前台 + 后台页面（Jinja2）
├── Static/
│   ├── Css/                # 前台 / 后台样式
│   ├── Js/                 # 交互脚本
│   └── Img/                # 图标、微信收款码（自行放置）
├── Data/                   # 自动生成：SQLite 数据库、会话密钥
└── Uploads/                # 自动生成：卡片实拍（按订单号分目录）
```

---

## Docker Compose 部署

项目内的 `docker-compose.yml` 是部署源文件。采用绝对路径，部署副本放在 `/Disk/Local/Docker/DockerCompose/docker-compose-giftbridge.yaml`。如果已有同名部署文件，先检查本地修改。首次使用且没有 `.env` 时，从 `.env.example` 复制并修改管理员密码。保留现有配置和订单数据。

```bash
cd /Disk/Local/Docker/GiftBridge
mkdir -p Data Uploads
# 可选，在构建前运行 python3 DownloadFonts.py
install -m 644 docker-compose.yml ../DockerCompose/docker-compose-giftbridge.yaml

cd /Disk/Local/Docker/DockerCompose
export GB_UID="$(id -u)" GB_GID="$(id -g)"
docker compose -f docker-compose-giftbridge.yaml config -q
docker compose -f docker-compose-giftbridge.yaml build giftbridge
docker network inspect IPV6
docker compose -f docker-compose-giftbridge.yaml up -d
docker compose -f docker-compose-giftbridge.yaml ps
curl -fsS http://127.0.0.1:21130/healthz
```

容器内 Waitress 监听 8000，宿主机所有接口发布 21130。首页为 http://127.0.0.1:21130/ ，后台为 http://127.0.0.1:21130/admin/login 。请按需限制防火墙访问。如果反向代理运行在宿主机，请使用上游 `127.0.0.1:21130`。同一 Docker 网络内可使用 `giftbridge:8000`。

与 MainPage 共用已有的外部网络 `IPV6`。如果目标主机没有这个网络，启动前请换成该主机已有的网络，或移除服务和顶层的两个 `networks` 配置块以使用 Compose 默认网络。

默认容器身份为 1000:1000。请使用拥有项目的普通用户执行上述命令。若需自定义身份，从当前 shell 导出 GB_UID 和 GB_GID，或在 Compose 命令中添加 `--env-file ../GiftBridge/.env` 并在该文件中设置这两个变量。容器直接只读挂载项目的 `.env`，运行用户需要能读取它并能写入 `Data/` 和 `Uploads/`。

静态资源含收款码和本地字体，修改后需要重新构建。请勿公开推送含个人收款码的镜像。数据库、会话密钥和上传文件保留在宿主机。升级前请备份两个目录。更新项目内 Compose 文件后请重新复制部署副本。

```bash
docker compose -f docker-compose-giftbridge.yaml logs -f --tail=100 giftbridge
docker compose -f docker-compose-giftbridge.yaml up -d --force-recreate  # 重新加载 .env
docker compose -f docker-compose-giftbridge.yaml up -d --build           # 更新代码或字体
docker compose -f docker-compose-giftbridge.yaml down                    # 保留宿主机数据
```

## 快速开始

```bash
cd ~/Btrfs/Code/WebPage

# 1. 准备配置（首次）
cp .env.example .env
nano .env        # 至少修改 ADMIN_PASSWORD；收款码、SMTP 可选

# 2. 启动（本机 python 不在 PATH 时用 PYTHON 指定）
PYTHON=/Disk/HDD/Cache/Conda/Envs/torch-env/bin/python ./Run.sh
```

- 前台：<http://127.0.0.1:8000>
- 后台：<http://127.0.0.1:8000/admin>

首次启动会自动建表并写入 2 个商品（售价 ¥145 / 张，可在后台修改）。

> 不要用 `HOST` 环境变量指定监听地址（zsh 会用它保存机器名）。需要改监听地址请用 `BIND_HOST=127.0.0.1`，改端口用 `PORT=9000`。

---

## 微信收款码

把微信个人收款码图片保存为：

```
Static/Img/WechatPayQr.png
```

刷新页面即可在「下单成功页」和「待付款订单页」看到收款码。找不到文件时，页面会显示「收款码待上传，请联系客服获取」，后台概览也会提醒。

> 建议收款码只用于本业务，付款备注要求填写订单号后 6 位，避免与他人流水混淆。

---

## 如何收到付款通知

客户点击「我已完成付款」后，你有三种方式感知：

1. **后台实时提醒（默认，无需配置）**
   - 登录后台后，顶部出现「待收款 N」计数；
   - 概览页列出待确认收款订单；
   - 后台页面每 30 秒自动轮询，有新标记会弹提示并响一声；
   - 点顶部「开启通知」允许浏览器桌面通知后，即使切到其他标签页也能收到系统通知（需保持后台页面打开）。

2. **邮件通知（配置后可用）**
   - 填好 SMTP 后，在 `.env` 设置 `ADMIN_NOTIFY_EMAIL=你的邮箱`（留空则发到 `SMTP_FROM`）；
   - 客户标记付款时，系统会给管理员发一封「待确认收款」邮件。

3. **人工通知（兜底）**
   - 页面要求客户付款后加客服微信 / QQ 群发截图，适合人数少、希望人工确认的情况。

无论哪种方式，最终都需你在后台把订单改为「采购中」，客户才会看到状态更新。

---

## QQ 服务群

默认显示群号 `1097692798`、加群密码「互联网大楼」，可在 `.env` 修改：

```ini
CONTACT_QQ_GROUP=1097692798
CONTACT_QQ_GROUP_PASSWORD=互联网大楼
```

展示位置：页脚、下单成功页、订单查询页、使用教程页、服务条款 / 隐私政策、邮件页脚。

---

## 使用教程页（含截图位）

`/guide` 提供完整步骤，**每个关键步骤都预留了手机截图位置**：

- 开始之前：如何确认 Apple ID / Google Play 账号属于日本区
- Google Play 礼品卡兑换（网页 / App 内兑换、余额查看）
- Apple Gift Card 兑换（App Store 兑换入口、卡密格式）
- **用余额订阅 ChatGPT / Claude**：必须通过官方 App 内购，网页版直接订阅不吃商店余额
- 用余额购买其他应用、游戏、订阅与 Apple 服务
- 兑换失败、区域不符、卡密已使用等常见问题

### 如何补充截图

把截图放进 `Static/Img/Guide/`，命名对应即可，页面自动显示，无需改代码：

| 文件名 | 位置 |
|---|---|
| `AppleAccount.jpg` | 确认 Apple ID 地区 |
| `GoogleAccount.jpg` | 确认 Google Play 地区 |
| `GoogleRedeem1.jpg` / `GoogleRedeem2.jpg` / `GoogleBalance.jpg` | Google Play 兑换与余额 |
| `AppleRedeem1.jpg` / `AppleRedeem2.jpg` / `AppleBalance.jpg` | Apple 兑换与余额 |
| `AiSubscribe.jpg` / `AiPayBalance.jpg` / `AiSuccess.jpg` | App 内订阅与支付 |

支持 `.jpg` / `.png` / `.webp`；大驼峰或小写连字符命名都能识别。未放置的图片会自动显示为「截图位置」占位框，后台概览会提示还缺几张。详见 `Static/Img/Guide/README.md`。

首页导航、页脚、下单成功页、订单查询页都已加入教程入口。

---

## 卡密查看与验证

- 只凭订单号：可以查看商品、金额、订单状态、付款码
- 查看卡密 / 卡片实拍：需要输入**下单时填写的邮箱**
- 同一浏览器下单后会自动验证；换设备、换浏览器或清理 Cookie 后需重新验证
- 附件接口同样校验验证状态，未验证一律 403
- 管理员登录后不受限制

这样即使订单号被转发，别人也拿不到卡密；同时避免了注册登录的麻烦。

---

## 邮件（可选，未部署也能正常营业）

**不配置 SMTP 时**：下单、付款、查询、取卡全部正常，只是不会自动发邮件。客户凭订单号 + 邮箱验证取卡，客服可用微信通知。后台会显示「邮件未配置」提醒。

**想启用自动邮件**（推荐 QQ / 163 邮箱，10 分钟即可）：

1. 登录邮箱网页版 → 设置 → 账户 → 开启 SMTP 服务 → 获取**授权码**
2. 在 `.env` 中填写：

```ini
SMTP_HOST=smtp.qq.com
SMTP_PORT=465
SMTP_SECURITY=ssl
SMTP_USER=你的QQ邮箱@qq.com
SMTP_PASSWORD=授权码（不是登录密码）
SMTP_FROM=你的QQ邮箱@qq.com
SMTP_FROM_NAME=GiftBridge 礼桥
```

3. 重启服务，后台打开任一订单点「重新发送邮件」验证

其他服务商：

| 邮箱 | SMTP_HOST | 端口 | 加密 |
|---|---|---|---|
| QQ 邮箱 | `smtp.qq.com` | 465 | `ssl` |
| 163 邮箱 | `smtp.163.com` | 465 | `ssl` |
| Gmail | `smtp.gmail.com` | 587 | `starttls` |
| 腾讯企业邮 | `smtp.exmail.qq.com` | 465 | `ssl` |

> 即使邮件发送失败，订单与取卡流程也不受影响；后台邮件记录会显示失败原因。

---

## 发货设计建议

当前实现已经按「少人数、人工确认」优化：

1. **状态即进度**：待付款 → 采购中 → 已发货，客户一眼看懂
2. **卡密 + 实拍一起上传**：客户核对卡片照片，降低「卡密错误」纠纷
3. **多张卡**：卡密框支持多行，按「第 1 张 / 第 2 张」分行填写；实拍可传多张
4. **内部备注**：记录采购门店、小票编号，仅管理员可见
5. **发货前核对**：确认已收款、数量、区域（日本区）后再点「标记已发货」

如果后续单量增加，可以再加「扫码枪录入」「按张发货」等自动化，目前无需过度设计。

---

## 正式部署

```bash
# 生产启动（4 线程，监听 8000）
waitress-serve --listen=0.0.0.0:8000 --threads=4 App:App
```

Nginx 反向代理示例：

```nginx
server {
    listen 443 ssl http2;
    server_name your-domain.com;

    ssl_certificate     /etc/letsencrypt/live/your-domain.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/your-domain.com/privkey.pem;

    client_max_body_size 70m;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

部署后 `.env` 建议：

```ini
SITE_BASE_URL=https://your-domain.com
COOKIE_SECURE=1
TRUST_PROXY=1
```

并修改 `ADMIN_PASSWORD`（或使用 `ADMIN_PASSWORD_HASH`）。

### systemd 示例

```ini
[Unit]
Description=GiftBridge
After=network.target

[Service]
User=www-data
WorkingDirectory=/path/to/WebPage
ExecStart=/path/to/python -m waitress --listen=127.0.0.1:8000 --threads=4 App:App
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

---

## 数据与备份（SQLite）

- 数据库：`Data/giftbridge.sqlite3`（单文件）
- 上传文件：`Uploads/<订单号>/...`
- 会话密钥：`Data/.secret_key`

```bash
tar czf giftbridge-backup-$(date +%F).tar.gz Data Uploads
```

恢复时解压回项目根目录并重启即可。SQLite 已开启 WAL 模式，单机小流量足够；不要在服务运行时直接用其他工具强行写库。

---

## 安全清单（上线前）

- [ ] 修改 `ADMIN_PASSWORD`，或改用 `ADMIN_PASSWORD_HASH`
- [ ] 放置真实的微信收款码 `Static/Img/WechatPayQr.png`
- [ ] 配置 HTTPS，设置 `COOKIE_SECURE=1`
- [ ] 反向代理后设置 `TRUST_PROXY=1`
- [ ] `.env` 不要提交到公开仓库
- [ ] 定期备份 `Data/` 与 `Uploads/`
- [ ] 邮件服务使用授权码，不要使用邮箱登录密码
- [ ] 提醒客户不要转发订单号（页面已有提示，且卡密需邮箱验证）
- [ ] 补齐 `Static/Img/Guide/` 下的教程截图

---

## 自定义

| 内容 | 位置 |
|---|---|
| 品牌名、客服微信、邮箱、服务时间 | `.env` |
| 商品价格、名称、徽标、上下架 | 后台「商品」页 |
| 商品描述与卖点列表 | `Config.py` → `ProductSeed`（仅首次建库时写入） |
| 首页文案、FAQ | `Templates/Index.html` |
| 配色与视觉 | `Static/Css/Style.css` 顶部 `:root` 变量 |
| 订单状态文案 | `Config.py` → `StatusMeta` |
| 收款码 | `Static/Img/WechatPayQr.png` |

> 修改 `ProductSeed` 不会覆盖已有商品；如要重置演示数据，停止服务后删除 `Data/giftbridge.sqlite3` 再启动（会丢失全部订单）。

---

## 常见问题

**Q：真的不用注册登录吗？**
下单无需登录；查看卡密用「订单号 + 下单邮箱」验证，安全性与转化率之间更平衡。人数少时也便于客服人工核对。

**Q：客户换手机 / 清理浏览器后打不开卡密？**
用订单号查询，输入下单邮箱验证即可。若邮箱也忘了，凭付款截图联系客服人工核对。

**Q：邮件没配置，会影响客户取卡吗？**
不会。订单页 + 邮箱验证是主通道；邮件只是附加通知。

**Q：客户说付款了，我怎么知道？**
客户在订单页点「我已完成付款」后，后台顶部的「待收款」计数和概览页会立刻出现记录；保持后台打开可收到声音 + 桌面通知。配置 `ADMIN_NOTIFY_EMAIL` 后还会收到邮件。

**Q：能直接用来给自己的 ChatGPT / Claude 充值吗？**
礼品卡是商店余额：兑换到日本区 Apple ID / Google Play 后，在官方 App 内订阅时用余额支付；网页版直接订阅无法使用余额。详见 `/guide`。

**Q：订单号会重复吗？**
`GB` + `YYMMDD` + 6 位随机字符（排除易混淆的 0/O/1/I），例如 `GB261210AB3K9X`，查询不区分大小写。

**Q：支持多少订单量？**
SQLite 单机足以支撑小规模代购。若订单量明显增长或多实例部署，再考虑迁移到 PostgreSQL。

---

## 免责声明

本项目为独立第三方代购服务的技术实现，与 Google、Apple 无隶属或代理关系。Google Play、Apple、App Store 等商标归其各自所有。礼品卡存在区域限制（日本区），请在下单前确认账号区域，并确保经营行为符合所在地法律法规及各平台服务条款。
