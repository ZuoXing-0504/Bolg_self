# 云盼雨 · Folio

使用 Python 3.13、PostgreSQL 16 及对应的 PostgreSQL 客户端工具。运行 pip install -r requirements.txt。用环境变量 FOLIO_DATABASE_URL 设置 postgresql+psycopg 连接，或设置 PGHOST、PGPORT、PGUSER、PGDATABASE 和 libpq 密码配置。用专用空库运行以下命令。

```sh
python blog.py migrate
python blog.py reset
python blog.py local
```

local 仅用于本机免登录编辑。生产模式使用 web。迁移由 Alembic 管理，所有时间按北京时间显示。新库不含演示文章。测试使用 FOLIO_TEST_URL 指定独立的 folio_test 维护库，账号需要创建数据库权限。运行 python -m unittest discover -s tests。


旧站升级在独立环境恢复 V2 PostgreSQL 备份后进行类型转换和逐表核对。一次性工具单独保管，不随应用发布。


## 原生备份与恢复

运行 python snapshots.py daily 生成压缩归档，保留最近七日和此前四个七日区间各一份。程序先检查剩余空间，在临时目录写入并验证目录后原子替换。失败会在后台概览、备份记录及任务日志提示。将已挂载的异地备份目录通过 FOLIO_OFFSITE 指定并在其中放置 .folio-target 标记可开启额外副本。默认关闭。

用独立新库的环境配置执行 python snapshots.py restore /path/to/trusted.dump。仅恢复可信归档，拒绝覆盖非空 public。恢复后运行 python blog.py migrate。管理后台下载包排除管理员、验证码、发信事件，仍含会员信息，应私密保存。使用此包恢复后需重设管理员。会话密钥、QQ 邮箱配置和证书在数据库外，迁移时单独保护。


## Docker Compose

用 .env.example 创建不入库的 .env，POSTGRES_PASSWORD 与 BLOG_PASSWORD 使用两组独立随机值。首次创建数据库卷会初始化普通应用用户。使用 Docker Compose v2.24.4 以上版本。

    docker compose up -d --build --wait
    docker compose exec blog-web python blog.py reset

开发入口仅绑定 127.0.0.1 的 18765 端口。生产环境设置 BLOG_HOST 为公网 IP，使用 certs/fullchain.pem、certs/privkey.pem 并叠加 compose.prod.yaml。生产 Nginx 发布 80 和 443，HTTP 使用 308 跳转至配置的 HTTPS 地址，保留路径和查询参数。

生产容器内存上限为 Web 640 MiB、PostgreSQL 512 MiB、定时任务 192 MiB、Nginx 64 MiB。Web 为上传图片解码与压缩预留余量。调整后可使用 docker stats --no-stream 查看实际占用。

    docker compose -f compose.yaml -f compose.prod.yaml up -d --build --wait

数据库、配置和备份分别位于 database、settings、archives 卷。不要使用 down -v。scheduler 按北京时间每分钟调度，03:15 执行每日备份，停机后当日补跑。使用 docker compose exec blog-scheduler sh deploy/backup.sh 立即备份。数据库服务无宿主机映射。


## 回归测试

测试套件覆盖注册与邮件模拟、管理员权限、社区、编辑发布、定时发布、素材、并发冲突、回滚和数据库还原。运行 python tests/load_local.py 对本机开发端口并发读取五种页面，仅用于测试数据库。使用 docker stats --no-stream 查看资源，使用 pg_stat_activity 统计连接。


## HTTPS 与独立部署

生产目录 /opt/folio。BLOG_HOST 填公网 IP。宿主机和云防火墙放行 TCP 80、443。Nginx 在 443 端口用 TLS-ALPN 将证书验证请求转发到同一网络命名空间内的临时 lego 进程，其他 TLS 请求仍由博客处理。首次启动可使用临时自签证书做引导，待可信证书签发并验证后再切流。确认接受 CA 订户协议后执行以下命令。

    cd /opt/folio
    install -d -m 700 acme certs
    install -m 644 deploy/folio-cert.* /etc/systemd/system/
    systemctl daemon-reload
    systemctl start folio-cert.service
    systemctl enable --now folio-cert.timer

生产环境保留 IP 入口，另用独立的域名证书。yunpanyu.art 和 www.yunpanyu.art 均指向该公网 IP。在已有的 IP 站点运行、域名已解析且容器已加载最新 site.template 后，运行 sudo /bin/sh /opt/folio/deploy/renew.sh domain 完成首次安装。域名证书覆盖两个主机名，HTTP 和 www 统一跳转到 https://yunpanyu.art 并保留路径和查询参数。域名配置保存在 certs/domain-yunpanyu.conf，更新路由和限流规则时请同步检查 deploy/nginx/site.template 与 deploy/nginx/yunpanyu.conf。

定时器每日两次检查有效期。用 journalctl -u folio-cert.service 检查签发记录。数据卷 settings 保存 SMTP 和会话配置，单独保管 .env、acme、certs 和 settings。不要将这些目录打包进镜像或 Git。


## 切换与回退

切换前暂停写入和旧定时发布。保留旧数据库、代码、配置和最后一次原生归档至少七天。使用独立库演练转换，核对每张表的数量与内容、外键、序列及未发布内容的可见性。切换时设置 PGDATABASE 指向验收过的新库并重建应用和任务容器，确认 HTTPS 和健康检查后再将旧入口以临时重定向指向新站。

原生备份在独立空库恢复后，可执行 python verify_restore.py 恢复库名 对比同一集群两库的业务表。校验期间应暂停业务写入和访问统计。若需回退，先冻结新站并备份，核对切换后的新增写入，完成数据回迁后再恢复旧入口。请勿直接开放两个可写站点。


### 上线核对

全量 PostgreSQL 恢复需要先创建空库并将所有者设为 folio，再用任务容器执行恢复脚本。例如在生产 Compose 环境下执行以下命令，恢复文件名按需替换。

    docker compose exec -T blog-db createdb -U postgres -O folio restore_check
    docker compose exec -T -e PGDATABASE=restore_check blog-scheduler sh deploy/restore.sh /app/backups/your-backup.dump
    docker compose exec -T blog-scheduler python verify_restore.py restore_check

生产服务器的 .env 用 COMPOSE_FILE=compose.yaml:compose.prod.yaml 固定生产配置。开发环境保留单独的 compose.yaml。

## V4.0 使用说明

- 管理员从 /admin 登录，页脚保留 RSS 订阅入口。写作台按 Ctrl + S 保存独立自动稿，发布和更新需要手动提交。
- 首页个人链接读取“关于”正文开头带有“首页”标题的 Markdown 链接，例如 [主页](https://example.org "首页")。
- 阅读进度保存在当前浏览器，未发出的评论按账号和页面在当前标签页暂存。成功发送后清除暂存。
- 会员在个人中心管理收藏分类和公开主页背景。把分类名清空再保存可以移回未分类。背景图公开展示，居中裁剪。
- 在广场发布文字动态时可添加一张 JPG、PNG 或 WebP 图片，单张最多 4 MiB、1200 万像素。图片动态先在 /admin/entries 审核，每个账号最多同时有 10 条待审图片动态。
- 从 V3.5 升级需要构建包含新版依赖的镜像。启动 Web 服务时 Alembic 会依次应用 390 和 400。更新任务容器后通过 docker compose exec -T blog-scheduler python blog.py backup 生成完整备份。

## V4.1 昵称管理

管理员可以在「用户管理」中选择注册账号，或打开「游客昵称」。评论管理页也提供昵称管理入口。隐藏后分别显示「匿名用户」和「匿名游客」，违规标记显示固定编号，如「违规昵称-001」。原昵称保留供后台核对和恢复，处理期间会员不能自行修改昵称。

注册用户按账号处理，游客按昵称处理。游客同名时会一起生效，不区分英文字母大小写。更换昵称的游客需要另行处理。昵称管理只影响系统署名，不会改动发言正文。

## V4.2 至 V4.5 内容安全

在后台「内容安全」查看近 7 或 30 天统计。新规则默认只观察，既有审核关键词、投稿和图片审核照常执行。在「敏感词库 → 过滤设置与分类」切换执行模式。初始 15 类、18 条示例规则，未配置规则的分类不会自动识别相关内容。启用前建议先测试、检查白名单与误判。英文大小写、零宽字符和繁体字会做标准化，拼音基于单字读音，命中最多送审。域名白名单只匹配指定主机，旧版链接审核仍独立运行。

- 「词库工具」支持预览 UTF-8 TXT 或五列 CSV，导入单次最多 750 KB、1 万行。TXT 使用全站包含匹配、审核等级。CSV 列为 term、kind、scope、level、category，分类使用本库 ID，导入的新规则默认启用。保留最近 12 次规则操作前的快照，回退只替换规则。
- 「历史扫描」每页只读检查 50 项，不批量处罚。统一审核页展示待审原文和当前规则，只有管理员能查看。批量操作在事务中进行，内容有变动时要求刷新核对。
- 「拦截与违规」仅对管理员明确确认的事件计次。观察模式不自动禁言。执行模式下，24 小时内第 1 次警告会员，第 3、5、8 次分别禁言 10、60、1440 分钟，第 10 次提醒管理员。同一次提交最多记录每个场景前 10 条命中，复核计次按提交合并。标记误判会撤销该次处罚。
- 游客按临时会话标识限制，换浏览器或清除 Cookie 后无法稳定关联。执行模式下，一分钟内最多尝试 6 次游客发言，同内容最多 2 次，原有 Nginx 和重复评论限制仍然有效。
- 日志仅对选定公开输入保留部分脱敏摘要。自动脱敏不能保证识别所有个人信息。任务容器清理 1 天前的限流记录、90 天前的规则事件和 180 天前的违规与禁言记录。完整备份包含这些表，应限制访问。

## V4.6 全量预审

「评论管理 → 发言与审核设置」中的全量预审与词库观察模式独立。开启后，非博主评论、回复、留言、动态及其修改均须人工审核，未命中关键词也不会直接公开。游客昵称与留言一并审核。新会员暂用会员编号，申请改名或修改简介时保留上一次已公开的资料，批准后替换。头像及主页背景图仍使用原来的图片上传流程，不在文字审核范围内。

打开「内容安全 → 统一审核」查看原文、署名、上下文和规则提示。命中不代表违规，拒绝内容不自动处罚。审核期间内容被修改时，请刷新后重新核对。开启全量预审同时启用游客会话限流。生产开关保存在 PostgreSQL，恢复旧备份或初始化新环境后需重新确认开关。
