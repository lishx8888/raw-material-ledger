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
