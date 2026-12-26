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
