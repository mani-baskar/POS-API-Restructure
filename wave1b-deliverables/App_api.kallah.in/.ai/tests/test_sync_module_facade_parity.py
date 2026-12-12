"""Wave 1B verification suite for the modularized sync service package and facade parity."""
from __future__ import annotations

import inspect
import os
import pathlib
import re
import subprocess
import sys
import unittest
from unittest.mock import patch

from sqlalchemy import create_engine, text

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import create_app
from app.modules.sync import service as sync_service
from app.modules.sync.business import (
    financial_graph,
    inventory,
    module_graphs,
    regional_names,
    settings_work_items,
    suppliers_crm,
)
from app.modules.sync.shared import identity, primitives
from app.modules.sync.v1 import phase0_service
from app.modules.sync.v2 import changes, commands, constants, context, record_check, snapshot


class SyncModuleFacadeParityTests(unittest.TestCase):
    """Guarantees Wave 1B modularization preserves 100% symbol, route, DAG, and monkeypatch parity."""

    def test_facade_reexports_all_public_internal_sql_and_constant_symbols(self):
        required_symbols = [
            # Shared primitives & SQL constants
            "DEFAULT_LIMIT", "MAX_LIMIT", "MAX_PROBE_LENGTH", "MAX_SNAPSHOT_PRODUCTS",
            "BRANCH_SQL", "SCOPE_SQL", "CATALOG_SQL", "CHANGE_SQL", "OPERATION_SQL",
            "INSERT_RECEIPT_SQL", "SEQUENCE_SQL", "INSERT_CHANGE_SQL",
            "_active", "_enabled", "_actor", "_positive", "_uuid", "_row", "_lock_clause", "_branch",
            "_v2_paise_to_decimal_str", "_v2_decimal_to_paise",
            "_v2_milli_to_decimal_str", "_v2_decimal_to_milli",
            "get_engine", "begin_transaction", "resolve_engine", "resolve_branch",
            # Shared identity
            "_v2_get_identity", "_v2_inventory_revision", "_v2_upsert_identity",
            "_v2_table_cols", "_v2_table_has_columns", "_v2_projection_required",
            "_REGIONAL_LANGUAGES", "_v2_validate_regional_snapshot",
            # v1 legacy phase0
            "capabilities", "bootstrap", "_validate_op", "_receipt", "push", "pull",
            # v2 constants & context
            "V2_CONTRACT_VERSION", "V2_SCHEMA_MIN", "V2_SCHEMA_MAX", "V2_FILTER_VERSION",
            "V2_MAX_COMMANDS", "V2_MAX_CHANGES", "V2_MAX_SNAPSHOT_ITEMS",
            "V2_INVENTORY_DOMAINS", "V2_MODULE_DOMAINS", "V2_ENABLED_DOMAINS",
            "V2_PAGE_DOMAINS", "V2_REGIONAL_NAME_PARENTS", "V2_REGIONAL_NAME_DOMAINS",
            "V2_IDENTIFIER_RE", "V2_HEX64_RE",
            "_v2_now_ms", "_v2_has_schema", "_v2_has_device_commands_table",
            "_v2_load_context", "_v2_ensure_epoch", "_v2_enabled_domains_for_policy",
            "_v2_verify_scope", "_v2_scope_envelope", "_v2_stream_domains", "v2_capabilities",
            # v2 transport endpoints (including 707f5a6 report-issue & sale diff)
            "v2_commands", "v2_changes", "v2_checkpoints",
            "_v2_sale_row_diff", "_v2_check_sale_rows", "v2_record_check", "v2_report_issue",
            "v2_snapshot",
            # Business domain adapters
            "_v2_apply_customer", "_normalize_v2_customer_fields",
            "_REGIONAL_ENTITIES", "_v2_regional_authorized", "_v2_regional_source",
            "_v2_regional_aggregate", "_v2_apply_regional_name",
            "_v2_apply_branch_settings", "_v2_apply_work_items", "record_direct_branch_setting_change",
            "_v2_authorize_inventory_command", "_v2_apply_inv_unit", "_v2_resolve_category_id",
            "_v2_apply_inv_category", "_v2_ensure_uncategorized_id", "_v2_resolve_unit_id",
            "_v2_resolve_product_id", "_v2_apply_inv_product", "_v2_apply_inv_branch_item",
            "_v2_apply_inv_stock_movement", "_v2_apply_inv_unit_conversion",
            "_v2_apply_inv_stock_reservation", "_v2_apply_inv_stock_cost",
            "_v2_authorize_module_command", "_v2_supplier_projection", "_v2_supplier_snapshot_items",
            "_v2_apply_supplier", "_v2_crm_group_image", "_v2_apply_crm_group",
            "_v2_crm_group_snapshot_items", "_v2_apply_module_domain",
            "_V2_FINANCIAL_DOMAINS", "_V2_GRAPH_UIDS", "_V2_GRAPH_NATIVE",
            "_V2_GRAPH_ORDER", "_V2_GRAPH_METADATA",
            "_v2_graph_uid", "_v2_graph_int", "_v2_graph_stamp", "_v2_graph_host",
            "_v2_actor_matches", "_v2_graph_actor", "_v2_financial_ready", "_v2_financial_graph",
            "_v2_validate_sale_graph", "_v2_graph_mapped_values", "_v2_financial_key",
            "_v2_financial_permission", "_v2_validate_financial_authority",
            "_v2_financial_native_validate", "_v2_cash_balance", "_v2_validate_financial_ledgers",
            "_v2_financial_apply_row", "_v2_financial_stamp_ms", "_v2_financial_projection",
            "_v2_apply_financial_graph",
        ]
        for sym in required_symbols:
            self.assertTrue(hasattr(sync_service, sym), f"Facade missing symbol: {sym}")

        # Verify facade points to the canonical extracted implementations
        self.assertIs(sync_service.push, phase0_service.push)
        self.assertIs(sync_service.v2_commands, commands.v2_commands)
        self.assertIs(sync_service.v2_changes, changes.v2_changes)
        self.assertIs(sync_service.v2_checkpoints, changes.v2_checkpoints)
        self.assertIs(sync_service.v2_record_check, record_check.v2_record_check)
        self.assertIs(sync_service.v2_report_issue, record_check.v2_report_issue)
        self.assertIs(sync_service.v2_snapshot, snapshot.v2_snapshot)
        self.assertIs(sync_service.v2_capabilities, context.v2_capabilities)
        self.assertIs(sync_service._v2_apply_financial_graph, financial_graph._v2_apply_financial_graph)
        self.assertIs(sync_service._v2_apply_inv_product, inventory._v2_apply_inv_product)
        self.assertIs(sync_service._v2_apply_module_domain, suppliers_crm._v2_apply_module_domain)
        self.assertIs(sync_service._v2_apply_regional_name, regional_names._v2_apply_regional_name)
        self.assertIs(sync_service.record_direct_branch_setting_change, settings_work_items.record_direct_branch_setting_change)
        self.assertIs(sync_service._v2_validate_regional_snapshot, identity._v2_validate_regional_snapshot)
        self.assertIs(sync_service._positive, primitives._positive)
        self.assertEqual(sync_service.V2_CONTRACT_VERSION, constants.V2_CONTRACT_VERSION)

    def test_facade_file_contains_zero_business_sql_and_no_def_statements(self):
        facade_src = (ROOT / "app/modules/sync/service.py").read_text(encoding="utf-8")
        self.assertNotRegex(facade_src, r"(?m)^def\s+")
        self.assertNotRegex(facade_src, r"\b(SELECT|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM)\b")
        self.assertLess(len(facade_src.splitlines()), 250)

    def test_all_sync_submodules_import_cleanly_in_isolated_subprocesses_without_cycles(self):
        modules = [
            "app.modules.sync.shared.primitives",
            "app.modules.sync.shared.identity",
            "app.modules.sync.v1.phase0_service",
            "app.modules.sync.v2.constants",
            "app.modules.sync.v2.context",
            "app.modules.sync.v2.commands",
            "app.modules.sync.v2.changes",
            "app.modules.sync.v2.record_check",
            "app.modules.sync.v2.snapshot",
            "app.modules.sync.business.customers",
            "app.modules.sync.business.inventory",
            "app.modules.sync.business.financial_graph",
            "app.modules.sync.business.module_graphs",
            "app.modules.sync.business.suppliers_crm",
            "app.modules.sync.business.regional_names",
            "app.modules.sync.business.settings_work_items",
            "app.modules.sync.service",
            "app.modules.sync.routes",
        ]
        env = dict(os.environ)
        env["APP_ENV"] = "dev"
        for mod in modules:
            proc = subprocess.run(
                [sys.executable, "-B", "-c", f"import {mod}"],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"Isolated import failed for {mod}: {proc.stderr}",
            )

    def test_zero_back_imports_to_service_facade_inside_extracted_submodules(self):
        sync_root = ROOT / "app/modules/sync"
        checked = 0
        for sub in ("shared", "v1", "v2", "business"):
            for py_file in (sync_root / sub).glob("*.py"):
                checked += 1
                src = py_file.read_text(encoding="utf-8")
                self.assertNotRegex(
                    src,
                    r"from\s+app\.modules\.sync\.service\s+import|import\s+app\.modules\.sync\.service",
                    f"Back-import to service facade detected in {py_file.relative_to(ROOT)}",
                )
        self.assertGreaterEqual(checked, 19)

    def test_dynamic_get_engine_and_branch_monkeypatch_indirection(self):
        sentinel_engine = create_engine("sqlite:///:memory:")
        with patch.object(sync_service, "get_engine", return_value=sentinel_engine):
            self.assertIs(primitives.resolve_engine(), sentinel_engine)
            self.assertIs(phase0_service.resolve_engine(), sentinel_engine)
            self.assertIs(context.resolve_engine(), sentinel_engine)
            self.assertIs(commands.resolve_engine(), sentinel_engine)
            self.assertIs(changes.resolve_engine(), sentinel_engine)
            self.assertIs(record_check.resolve_engine(), sentinel_engine)
            self.assertIs(snapshot.resolve_engine(), sentinel_engine)

        called = []

        def fake_branch(conn, scope, *, lock=False, engine=None):
            called.append((scope, lock))
            return {"tenant_id": 1, "branch_id": 2, "sync_revision": 7}

        with patch.object(sync_service, "_branch", side_effect=fake_branch):
            row = primitives.resolve_branch(None, {"tid": 1, "bid": 2}, lock=True, engine=sentinel_engine)
            self.assertEqual(row["sync_revision"], 7)
            self.assertEqual(called, [({"tid": 1, "bid": 2}, True)])

    def test_v2_report_issue_persists_with_facade_get_engine_patch(self):
        eng = create_engine("sqlite:///:memory:")
        with eng.begin() as db:
            db.execute(text("""
                CREATE TABLE org_tenants (
                    tenant_id INT, branch_id INT, tenant_name TEXT, branch_name TEXT,
                    tenant_status TEXT, branch_status TEXT, sync_revision INT,
                    replica_epoch INT, replica_head_seq INT, replica_floor_seq INT
                )
            """))
            db.execute(text("""
                CREATE TABLE ops_revision_audit (
                    tenant_id INT, branch_id INT, record_uid TEXT, aggregate_kind TEXT,
                    aggregate_uid TEXT, rev_no INT, actor_uid TEXT, device_ref TEXT,
                    operation_uid TEXT, event_ms INT, before_patch TEXT, after_patch TEXT,
                    record_version INT, modified_at_ms INT
                )
            """))
            db.execute(text("""
                INSERT INTO org_tenants VALUES (1, 10, 'T', 'B', 'active', 'active', 1, 1, 0, 0)
            """))

        fake_ctx = (
            {"tid": 1, "bid": 10, "did": 5, "uid": 7},
            {},
            {},
            {},
            "inst-test-01",
            {"tenant_id": 1, "branch_id": 10, "replica_epoch": 1, "replica_head_seq": 0, "replica_floor_seq": 0},
        )
        with (
            patch.object(sync_service, "get_engine", return_value=eng),
            patch.object(record_check, "_v2_load_context", return_value=fake_ctx),
        ):
            res = sync_service.v2_report_issue(
                {"tenant_id": 1, "branch_id": 10, "device_id": 5, "user_id": 7},
                {
                    "aggregate_kind": "sale",
                    "aggregate_uid": "sale-uid-001",
                    "status": "mismatch",
                    "reason": "row_diff",
                    "message": "Record check detected mismatch",
                    "diff": {"total_paise": {"local": 100, "cloud": 200}},
                },
            )
        self.assertTrue(res["reported"])
        self.assertEqual(res["stored_in"], "ops_revision_audit")
        with eng.connect() as db:
            cnt = db.execute(text("SELECT count(*) FROM ops_revision_audit WHERE aggregate_kind='sync_issue_report'")).scalar()
        self.assertEqual(cnt, 1)

    def test_flask_url_map_preserves_all_169_routes_and_sync_endpoints(self):
        app = create_app()
        routes = {
            (r.rule, tuple(sorted(m for m in r.methods if m not in ("HEAD", "OPTIONS"))), r.endpoint)
            for r in app.url_map.iter_rules()
            if r.endpoint != "static"
        }
        self.assertEqual(len(routes), 169)
        expected_sync = {
            ("/api/v1/sync/capabilities", ("GET",), "sync.capabilities"),
            ("/api/v1/sync/bootstrap", ("GET",), "sync.bootstrap"),
            ("/api/v1/sync/push", ("POST",), "sync.push"),
            ("/api/v1/sync/pull", ("GET",), "sync.pull"),
            ("/api/v1/sync/v2/capabilities", ("GET",), "sync.v2_capabilities"),
            ("/api/v1/sync/v2/commands", ("POST",), "sync.v2_commands"),
            ("/api/v1/sync/v2/changes", ("GET",), "sync.v2_changes"),
            ("/api/v1/sync/v2/checkpoints", ("POST",), "sync.v2_checkpoints"),
            ("/api/v1/sync/v2/record-check", ("POST",), "sync.v2_record_check"),
            ("/api/v1/sync/v2/report-issue", ("POST",), "sync.v2_report_issue"),
            ("/api/v1/sync/v2/snapshot", ("GET",), "sync.v2_snapshot"),
        }
        for item in expected_sync:
            self.assertIn(item, routes, f"Missing sync route: {item}")


if __name__ == "__main__":
    unittest.main()
