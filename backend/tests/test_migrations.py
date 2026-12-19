import os
from pathlib import Path
import sqlite3
import subprocess
import sys


def test_alembic_upgrade_and_model_consistency(tmp_path):
    backend_dir = Path(__file__).resolve().parents[1]
    database_path = tmp_path / "migration.db"
    environment = os.environ.copy()
    environment["DATABASE_URL"] = f"sqlite:///{database_path.as_posix()}"

    upgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend_dir,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert upgrade.returncode == 0, upgrade.stdout + upgrade.stderr

    check = subprocess.run(
        [sys.executable, "-m", "alembic", "check"],
        cwd=backend_dir,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert check.returncode == 0, check.stdout + check.stderr


def test_business_edit_log_created_at_has_server_default(tmp_path):
    backend_dir = Path(__file__).resolve().parents[1]
    database_path = tmp_path / "migration-edit-log.db"
    environment = os.environ.copy()
    environment["DATABASE_URL"] = f"sqlite:///{database_path.as_posix()}"

    upgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend_dir,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert upgrade.returncode == 0, upgrade.stdout + upgrade.stderr

    with sqlite3.connect(database_path) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute(
            """
            INSERT INTO users (id, username, full_name, password_hash, role)
            VALUES (1, 'edit-log-admin', '更正管理员', 'not-a-real-password', 'ADMIN')
            """
        )
        connection.execute(
            """
            INSERT INTO materials (id, code, name, material_type)
            VALUES (1, 'MAT-EDIT-LOG', '更正原料', 'BULK')
            """
        )
        # 不显式给 created_at：迁移必须自带服务端默认值，否则更正写入会触发 NOT NULL 失败。
        connection.execute(
            """
            INSERT INTO business_edit_logs (
                request_id, entity_type, entity_id, material_id,
                operator_id, operator_name, reason
            ) VALUES (
                'edit-log-default', 'RETURN', 1, 1, 1, '更正管理员', '迁移默认值检查'
            )
            """
        )
        row = connection.execute(
            """
            SELECT created_at FROM business_edit_logs
            WHERE request_id = 'edit-log-default'
            """
        ).fetchone()
    assert row is not None
    assert row[0] is not None


def test_transaction_material_backfill_from_lot_and_issue(tmp_path):
    backend_dir = Path(__file__).resolve().parents[1]
    database_path = tmp_path / "migration-backfill.db"
    environment = os.environ.copy()
    environment["DATABASE_URL"] = f"sqlite:///{database_path.as_posix()}"

    upgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "0003"],
        cwd=backend_dir,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert upgrade.returncode == 0, upgrade.stdout + upgrade.stderr

    with sqlite3.connect(database_path) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute(
            """
            INSERT INTO users (id, username, full_name, password_hash, role)
            VALUES (1, 'migration-admin', '迁移管理员', 'not-a-real-password', 'ADMIN')
            """
        )
        connection.executemany(
            """
            INSERT INTO materials (id, code, name, material_type)
            VALUES (?, ?, ?, 'BULK')
            """,
            [(1, "MAT-LOT", "批次原料"), (2, "MAT-ISSUE", "领用原料")],
        )
        connection.execute(
            """
            INSERT INTO inbound_orders (
                id, order_no, request_id, status, operator_id, operator_name
            ) VALUES (1, 'IN-MIGRATION', 'inbound-migration', 'COMPLETED', 1, '迁移管理员')
            """
        )
        connection.execute(
            """
            INSERT INTO inventory_lots (
                id, material_id, inbound_order_id, lot_number, package_weight, status
            ) VALUES (1, 1, 1, 'LOT-MIGRATION', 10.000, 'ACTIVE')
            """
        )
        connection.execute(
            """
            INSERT INTO issue_orders (
                id, order_no, request_id, status, material_id, requested_weight,
                applicant_id, applicant_name
            ) VALUES (1, 'ISS-MIGRATION', 'issue-migration', 'ISSUED', 2, 5.000, 1, '迁移管理员')
            """
        )
        connection.executemany(
            """
            INSERT INTO inventory_transactions (
                id, transaction_no, request_id, transaction_type, action_code,
                lot_id, quantity, operator_id, operator_name,
                inbound_order_id, issue_order_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, '迁移管理员', ?, ?)
            """,
            [
                (1, "TXN-LOT", "txn-lot", "INBOUND", "INBOUND", 1, 10.000, 1, None),
                (2, "TXN-ISSUE", "txn-issue", "ISSUE", "ISSUE", None, 5.000, None, 1),
            ],
        )

    upgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend_dir,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert upgrade.returncode == 0, upgrade.stdout + upgrade.stderr

    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT request_id, material_id, request_fingerprint
            FROM inventory_transactions
            ORDER BY id
            """
        ).fetchall()
        version_rows = connection.execute(
            """
            SELECT id, root_transaction_id, version_no, is_current, replay_run_id
            FROM inventory_transactions
            ORDER BY id
            """
        ).fetchall()
    assert version_rows == [
        (1, 1, 1, 1, None),
        (2, 2, 1, 1, None),
    ]
    assert rows == [
        ("txn-lot", 1, None),
        ("txn-issue", 2, None),
    ]


def test_packaging_mode_backfilled_from_material_type(tmp_path):
    backend_dir = Path(__file__).resolve().parents[1]
    database_path = tmp_path / "migration-packaging-mode.db"
    environment = os.environ.copy()
    environment["DATABASE_URL"] = f"sqlite:///{database_path.as_posix()}"

    upgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "0007"],
        cwd=backend_dir,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert upgrade.returncode == 0, upgrade.stdout + upgrade.stderr

    with sqlite3.connect(database_path) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute(
            """
            INSERT INTO users (id, username, full_name, password_hash, role)
            VALUES (1, 'packaging-admin', '形态管理员', 'not-a-real-password', 'ADMIN')
            """
        )
        connection.executemany(
            """
            INSERT INTO materials (id, code, name, material_type)
            VALUES (?, ?, ?, ?)
            """,
            [
                (1, "MAT-PACK-FULL", "整包原料", "FULL_PACKAGE"),
                (2, "MAT-PACK-BULK", "散装原料", "BULK"),
            ],
        )
        connection.executemany(
            """
            INSERT INTO inbound_orders (
                id, order_no, request_id, status, operator_id, operator_name
            ) VALUES (?, ?, ?, 'COMPLETED', 1, '形态管理员')
            """,
            [
                (1, "IN-PACK-FULL", "in-pack-full"),
                (2, "IN-PACK-BULK", "in-pack-bulk"),
            ],
        )
        connection.executemany(
            """
            INSERT INTO inventory_lots (
                id, material_id, inbound_order_id, lot_number, package_weight, status
            ) VALUES (?, ?, ?, ?, 165.000, 'ACTIVE')
            """,
            [
                (1, 1, 1, "LOT-PACK-FULL"),
                (2, 2, 2, "LOT-PACK-BULK"),
            ],
        )

    upgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend_dir,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert upgrade.returncode == 0, upgrade.stdout + upgrade.stderr

    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            "SELECT id, packaging_mode FROM inventory_lots ORDER BY id"
        ).fetchall()
    assert rows == [(1, "FULL_PACKAGE"), (2, "BULK")]
