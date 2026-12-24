# Bolg_self

基于 Python 和 Flask 的个人博客与轻量社区。支持 SQLite 和 PostgreSQL，提供 Markdown 写作、两级评论、投稿审核、动态广场和关注功能。

## 本地快速上手

使用 Python 3.12 或 3.13，在项目根目录执行以下命令。

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe blog.py local
```

打开 http://127.0.0.1:8765/studio 。本地模式直接作为博主进入，只适用于本机开发。正式环境使用 web 模式并由 HTTPS 反向代理接入。

## 管理登录

部署后访问站点的 /admin，也可从首页底部进入管理登录。账号为 admin。通过下文的 reset 命令设置初始密码。第一次登录时再次填写初始密码，设置至少 12 位的新密码。请使用独立密码并保存在密码管理器中。

手机和电脑都可以登录。登录后可编辑站点名称、简介、关于页，写 Markdown、上传小于 5 MB 的图片、保存草稿、发布和删除文章。手动保存后再离开页面。退出和改密会让其他设备上的旧登录状态失效。服务重启后会继续使用原会话密钥。

## 用户管理

管理登录页需手动填写用户名和密码。浏览器保存过登录信息时可能自动填入。登录后在写作台打开“用户管理”，可按昵称、邮箱或用户 ID 搜索注册用户，筛选账号状态，查看发言记录。旧账号若无注册时间则显示“未记录”。

停用账号后，其登录状态失效，发言保留。恢复后需重新登录。管理员独立于注册用户，游客权限仍在评论管理中设置。

## 两级评论和留言板

打开 /guestbook 或文章底部可发言。游客填写昵称，新会员在 /register 使用邮箱、6 位验证码、公开昵称和 10 至 128 位密码注册。/signin 用于会员登录，旧用户保留原用户名，新用户用邮箱登录。绑定邮箱的会员可在 /recover 用邮箱验证码重设密码。/admin 用于博主登录。/me 显示近期发言和回复通知。会员可在个人中心修改密码。游客的点赞记录依赖浏览器会话。

## 邮箱注册

在 QQ 邮箱网页版中开启 SMTP，生成独立授权码。登录写作台后打开 /admin/mail，填写发件地址和授权码。点击“发送测试邮件并启用”，系统将向发件地址自己发送测试邮件。QQ 邮箱接受后开启注册。收件人会看到发件地址。验证码需在同一浏览器中使用，10 分钟内有效，最多尝试 5 次。同一地址每分钟最多发送一次，每 24 小时 6 次，全站每 24 小时最多 100 次注册邮件申请。

发件信息以明文单独保存在服务器 /opt/folio/data/qq-smtp.json，仅服务账号和系统管理员可以读取。不要分享此文件。写作台备份含会员邮箱，不含发件设置和验证码。迁移到新服务器后重新配置发件邮箱，在旧服务器释放前撤销原授权码。移除配置将暂停注册，不影响已有会员登录。

回复统一排在所属一级评论下，点击“回复 @用户名”定位原话。每页显示 12 条一级评论，每组默认展开前 4 条回复。隐藏一级评论时，其下所有回复也随之隐藏。已隐藏的内容仍在数据库中，可由博主恢复。

在写作台打开“评论管理”或进入 /admin/comments。默认游客可发言，普通内容直接显示。命中关键词、常见链接、手机号等规则的内容先进入待审核列表。可以调整关键词、关闭游客发言或切换为全部先审核。规则可能误判或漏判，需要定期检查。请根据所在地和服务性质确认身份核验和内容管理要求。

## 备份

在写作台点击「下载备份」。下载的 SQLite 文件包含文章、草稿、图片、站点设置、会员及密码哈希、评论和审核数据、点赞和通知，不包含管理员登录信息。请加密保管，勿公开分享。定期保存到另一台设备，并在临时服务器到期前再下载一次。

网站实际数据库在 /opt/folio/data/blog.sqlite3 。本地 data 目录仅供开发，和线上数据相互独立。迁移需要同时保存源码和最新数据库。

## 服务器维护

Ubuntu 上使用 Nginx 处理 HTTPS，Waitress 只监听 127.0.0.1 的 8080 端口。系统服务 folio 运行网站。folio-renew.timer 每 6 小时检查一次证书，续期成功会重新加载 Nginx。保留 80 和 443 端口供公网访问，80 负责验证和跳转。

忘记密码时，使用服务器控制台进入 /opt/folio，运行下方命令重设临时密码。维护时请勿把密码作为命令行参数。

```bash
cd /opt/folio
runuser -u folio -- venv/bin/python -B blog.py reset
```

## 迁移到新 IP

以下步骤用于全新 Ubuntu 24.04 主机。新 IP 需要重新申请证书。使用服务器管理控制台或文件传输工具上传程序压缩包和最新备份。确认目标目录尚未使用，保留旧网站直到新站验证完成。

1. 将程序放在 /opt/folio，迁移时把备份放在 /opt/folio/data/blog.sqlite3。全新部署可跳过备份导入。用 root 在该目录执行以下操作。

```bash
apt-get update
apt-get install -y python3-pip python3-venv nginx
cd /opt/folio
bash deploy/install.sh
runuser -u folio -- venv/bin/python -B blog.py reset
python3 -m venv /opt/folio-certbot
/opt/folio-certbot/bin/pip install "certbot>=5.4"
```

2. 在新机上将下方 NEW_IP 替换为新公网 IPv4。保留默认 Nginx 网站的 /var/www/html 作为首次验证目录，检查两个公网端口。阅读并同意证书协议后按提示完成签发。

```bash
IP=NEW_IP
/opt/folio-certbot/bin/certbot certonly --webroot -w /var/www/html --ip-address "$IP" --required-profile shortlived --cert-name folio
sed -e "s/192[.]0[.]2[.]1/$IP/g" -e 's|/var/www/folio|/var/www/html|g' deploy/folio.nginx > /etc/nginx/sites-enabled/folio
nginx -t && systemctl reload nginx
systemctl enable --now folio-renew.timer
/opt/folio-certbot/bin/certbot renew --cert-name folio --dry-run
```

3. 浏览器打开新 IP 的 HTTPS 首页和 /admin。核对图片、最新文章和草稿，修改初始密码。

## 本地开发

在项目目录执行 .venv\Scripts\python.exe blog.py local 后访问 http://127.0.0.1:8765 。本地模式免登录，仅供本机开发，不要将其转发至公网。运行 .venv\Scripts\python.exe -m unittest -v 可验证登录、草稿隔离、发布和备份恢复流程。

## V1.1 稳定性

安装脚本启用每天 03:15 的 folio-backup.timer。手动执行 python rotate_backup.py 可验证快照。自动快照保留最近七天及之前四周的每周一份，手动快照不轮换。配置 /etc/folio.env 的 FOLIO_BACKUP_MOUNT 指向已挂载、可写的专用异地文件系统可额外复制一份，远端保留策略由存储端设置。快照包括管理员信息，须限制读取。会话密钥保存在数据库旁，请勿公开。首次发布时间单独保存，旧文章沿用现有日期。

## V1.2 写作

编辑停顿后自动在服务端保存一份临时稿，按文章区分。每个新建窗口有独立的临时稿位置。重新进入编辑器可载入临时稿或历史版本，手动保存才会覆盖文章。回收站恢复后为草稿。

## V1.3 管理后台

写作台汇总文章、会员、公开评论和近十四天页面浏览次数。浏览量统计非博主打开首页、文章、归档、留言板和关于页的次数，包含重复访问。文件管理只允许清理未引用图片。操作日志记录管理动作、路径和时间。

## V1.4 会员

个人中心可改昵称、头像、简介并查看收藏。公开主页只列公开发言，邮箱和收藏不公开。旧版未绑定邮箱的账号仍用旧用户名登录，修改昵称后请用新昵称登录。

## V1.5 阅读

导航栏切换深浅色。文章自动生成目录、阅读时长和语法高亮。RSS 路径 /feed.xml，站点地图 /sitemap.xml。只收录已发布文章。

## V2.0 PostgreSQL 迁移

默认使用 SQLite。数据库访问和旧库升级位于 storage.py，PostgreSQL 使用 SQLAlchemy Core 和 Psycopg 3，连接池最多保留 2 个连接，允许 1 个额外连接。

1. 推荐 Python 3.12 或 3.13，SQLite 3.39 及以上。安装 requirements.txt。暂停写入，用 python blog.py backup 取得最新完整 SQLite 快照，保留独立副本。
2. 准备独立空库。通过环境变量 FOLIO_DATABASE_URL 设置连接，例如 postgresql+psycopg://folio@127.0.0.1/folio，使用 PostgreSQL 的密码文件或受保护的环境配置。数据库用户需要创建表、视图、索引和函数的权限。
3. 执行 python postgres_store.py 备份文件路径。迁移器在副本上升级结构，在单个事务中建表、复制数据、校准序列并逐表核对数量。目标非空时拒绝执行。仅使用来自可信环境的博客快照。
4. 在同一环境启动 python blog.py web。systemd 读取 /etc/folio.env，手动维护命令也要使用相同环境。后台下载的快照排除了管理员，需要执行 python blog.py reset。检查文章、图片、账号、评论、写入及重新导出。现有自动备份和手动备份继续生成可移植 SQLite 文件。原生 PostgreSQL 备份可另用 pg_dump。
5. 在开放写入前可撤销 FOLIO_DATABASE_URL 回到原库。若切换后已写入新数据，请先用新库生成最新完整快照并验证，切勿直接切回旧文件。

测试使用 python -m unittest -v。设置 FOLIO_TEST_URL 后会额外导入一个测试库，须提供全新的专用空库。

## V2.1 社区

会员从 /submit 提交 Markdown 稿件。博主在 /admin/entries 审核，通过后创建署名文章。/square 展示短动态和已发布投稿，短动态复用评论送审规则。访问会员主页可关注或取消关注，切换广场“关注”查看更新。/me 消息中心汇总回复、新关注和审核结果。已有 V2.0 PostgreSQL 数据库首次启动自动补建社区表，升级前请保存快照。

## V2.2 数据与消息

编辑时自动保留独立草稿，保存时检查版本冲突。个人中心可按类型逐页查看消息，标记单条或当前页已读。生产维护命令从 /etc/folio.env 获取数据库配置，需授予服务用户读取权限。每日备份同时保留可移植快照和 PostgreSQL 原生 dump，写作台可查备份记录及失败提醒。

## V2.3 社区管理

在个人中心管理自己的发言，在投稿页修改或撤回待审核的文章。删除有回复的主评论会保留匿名占位。动态详情支持成员点赞、发布和管理评论。动态评论共用发言审核规则。管理端在 /admin/reports 审核动态评论并处理举报。成员公开主页提供关注与粉丝列表。

## V2.4 阅读体验

首页每页 7 篇，按发布时间排序。阅读数从本版起统计成功的非管理员文章页请求，包含重复浏览。文章页提供阅读进度、悬浮目录、图片放大、上一篇与下一篇及同类推荐。字号、字体和主题偏好保存在当前浏览器。

## V2.5 文章管理

写作台支持批量修改分类，编辑器可以创建分类、设置最多 10 个标签、置顶以及按北京时间安排发布。保存为草稿、立即发布或移入回收站都会取消原排期。首页只列已公开文章的分类和标签。

服务器在 /opt/folio 部署后安装并启用定时器。每分钟执行一次，宕机期间到期的文章会在恢复后补发。其他环境可以用系统定时任务每分钟在项目目录执行 python publish_due.py，数据库配置需与 Web 服务一致。

```bash
install -m 644 deploy/folio-publish.* /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now folio-publish.timer
systemctl list-timers folio-publish.timer
```

编辑页可导出最近一次手动保存的 Markdown，首行注释保留标题、分类、摘要、封面、标签。写作台可导入单篇 UTF-8 Markdown（最大 1 MB），始终创建未置顶、无排期的草稿。图片只保留链接，迁移图片、账号或评论请使用完整数据库备份。

## 封面素材库

管理员在 /studio/files 上传、搜索图片，或在写作页直接上传封面、从素材库选择旧图。新上传图片支持小于 5 MB、最多 2400 万像素的静态 JPG、PNG、WebP。素材库与封面上传会校正方向，最长边缩至 2048 像素以内并保存为 WebP。正文插图保留原文件。首页使用居中裁切的 1.9∶1 横图，分享预览使用同一张图片。

素材随数据库备份。只有被公开内容引用的图片对访客可见，草稿、回收站及历史版本使用的文件不可清理。早期图片未记录文件名，以图片编号显示。导入 Markdown 时找不到原站封面会改用内置松林并提示。
