# 云盼雨 · Folio

使用 Python 3.13、PostgreSQL 16 及对应的 PostgreSQL 客户端工具。运行 pip install -r requirements.txt。用环境变量 FOLIO_DATABASE_URL 设置 postgresql+psycopg 连接，或设置 PGHOST、PGPORT、PGUSER、PGDATABASE 和 libpq 密码配置。用专用空库运行以下命令。

```sh
python blog.py migrate
python blog.py reset
python blog.py local
```

local 仅用于本机免登录编辑。生产模式使用 web。迁移由 Alembic 管理，所有时间按北京时间显示。新库不含演示文章。测试使用 FOLIO_TEST_URL 指定独立的 folio_test 维护库，账号需要创建数据库权限。运行 python -m unittest discover -s tests。


旧站升级在独立环境恢复 V2 PostgreSQL 备份后进行类型转换和逐表核对。一次性工具单独保管，不随应用发布。
