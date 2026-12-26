from alembic import context
from storage import engine
from schema import metadata

pool = engine(context.config.attributes.get("url"))
try:
    with pool.connect() as db:
        context.configure(connection=db, target_metadata=metadata, compare_type=True)
        with context.begin_transaction():
            db.exec_driver_sql("SELECT pg_advisory_xact_lock(761903)")
            context.run_migrations()
finally:
    pool.dispose()
