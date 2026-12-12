"""Compatibility facade for the modularized sync service package.

Zero business SQL lives here. All callers and unit tests importing from
``app.modules.sync.service`` (including monkeypatching ``get_engine`` or
``_branch``) continue working unchanged while implementations live cleanly in:
- ``app.modules.sync.shared.{primitives,identity}``
- ``app.modules.sync.v1.phase0_service``
- ``app.modules.sync.v2.{constants,context,commands,changes,record_check,snapshot}``
- ``app.modules.sync.business.{customers,inventory,suppliers_crm,regional_names,settings_work_items,financial_graph,module_graphs}``
"""
from __future__ import annotations

import hashlib
import json
import re
from uuid import UUID

from flask import current_app, has_request_context, request
from sqlalchemy import text

from app.core import pilot
from app.core.database import begin_transaction, get_engine
from app.core.errors import ApiError
from app.core.tracing import emit_trace, operation_trace_scope, update_operation_trace
from app.modules.sync.business.customers import (
    apply_customer as _v2_apply_customer,
    normalize_customer_fields as _normalize_v2_customer_fields,
)
from app.modules.sync.business.financial_graph import (
    _V2_FINANCIAL_DOMAINS,
    _V2_GRAPH_METADATA,
    _V2_GRAPH_NATIVE,
    _V2_GRAPH_ORDER,
    _V2_GRAPH_UIDS,
    _v2_actor_matches,
    _v2_apply_financial_graph,
    _v2_cash_balance,
    _v2_financial_apply_row,
    _v2_financial_graph,
    _v2_financial_key,
    _v2_financial_native_validate,
    _v2_financial_permission,
    _v2_financial_projection,
    _v2_financial_ready,
    _v2_financial_stamp_ms,
    _v2_graph_actor,
    _v2_graph_host,
    _v2_graph_int,
    _v2_graph_mapped_values,
    _v2_graph_stamp,
    _v2_graph_uid,
    _v2_validate_financial_authority,
    _v2_validate_financial_ledgers,
    _v2_validate_sale_graph,
)
from app.modules.sync.business.inventory import (
    _v2_apply_inv_branch_item,
    _v2_apply_inv_category,
    _v2_apply_inv_product,
    _v2_apply_inv_stock_cost,
    _v2_apply_inv_stock_movement,
    _v2_apply_inv_stock_reservation,
    _v2_apply_inv_unit,
    _v2_apply_inv_unit_conversion,
    _v2_authorize_inventory_command,
    _v2_ensure_uncategorized_id,
    _v2_resolve_category_id,
    _v2_resolve_product_id,
    _v2_resolve_unit_id,
)
from app.modules.sync.business.regional_names import (
    _REGIONAL_ENTITIES,
    _v2_apply_regional_name,
    _v2_regional_aggregate,
    _v2_regional_authorized,
    _v2_regional_source,
)
from app.modules.sync.business.settings_work_items import (
    _v2_apply_branch_settings,
    _v2_apply_work_items,
    record_direct_branch_setting_change,
)
from app.modules.sync.business.suppliers_crm import (
    _v2_apply_crm_group,
    _v2_apply_module_domain,
    _v2_apply_supplier,
    _v2_authorize_module_command,
    _v2_crm_group_image,
    _v2_crm_group_snapshot_items,
    _v2_supplier_projection,
    _v2_supplier_snapshot_items,
)
from app.modules.sync.shared.identity import (
    _REGIONAL_LANGUAGES,
    _v2_get_identity,
    _v2_inventory_revision,
    _v2_projection_required,
    _v2_table_cols,
    _v2_table_has_columns,
    _v2_upsert_identity,
    _v2_validate_regional_snapshot,
)
from app.modules.sync.shared.primitives import (
    BRANCH_SQL,
    CATALOG_SQL,
    CHANGE_SQL,
    DEFAULT_LIMIT,
    INSERT_CHANGE_SQL,
    INSERT_RECEIPT_SQL,
    MAX_LIMIT,
    MAX_PROBE_LENGTH,
    MAX_SNAPSHOT_PRODUCTS,
    OPERATION_SQL,
    SCOPE_SQL,
    SEQUENCE_SQL,
    _active,
    _actor,
    _branch,
    _enabled,
    _lock_clause,
    _positive,
    _row,
    _uuid,
    _v2_decimal_to_milli,
    _v2_decimal_to_paise,
    _v2_milli_to_decimal_str,
    _v2_paise_to_decimal_str,
    resolve_branch,
    resolve_engine,
)
from app.modules.sync.v1.phase0_service import (
    _receipt,
    _validate_op,
    bootstrap,
    capabilities,
    pull,
    push,
)
from app.modules.sync.v2.changes import (
    v2_changes,
    v2_checkpoints,
)
from app.modules.sync.v2.commands import (
    v2_commands,
)
from app.modules.sync.v2.constants import (
    V2_CONTRACT_VERSION,
    V2_ENABLED_DOMAINS,
    V2_FILTER_VERSION,
    V2_HEX64_RE,
    V2_IDENTIFIER_RE,
    V2_INVENTORY_DOMAINS,
    V2_MAX_CHANGES,
    V2_MAX_COMMANDS,
    V2_MAX_SNAPSHOT_ITEMS,
    V2_MODULE_DOMAINS,
    V2_PAGE_DOMAINS,
    V2_REGIONAL_NAME_DOMAINS,
    V2_REGIONAL_NAME_PARENTS,
    V2_SCHEMA_MAX,
    V2_SCHEMA_MIN,
)
from app.modules.sync.v2.context import (
    _v2_enabled_domains_for_policy,
    _v2_ensure_epoch,
    _v2_has_device_commands_table,
    _v2_has_schema,
    _v2_load_context,
    _v2_now_ms,
    _v2_scope_envelope,
    _v2_stream_domains,
    _v2_verify_scope,
    v2_capabilities,
)
from app.modules.sync.v2.record_check import (
    _v2_check_sale_rows,
    _v2_sale_row_diff,
    v2_record_check,
    v2_report_issue,
)
from app.modules.sync.v2.snapshot import (
    v2_snapshot,
)
