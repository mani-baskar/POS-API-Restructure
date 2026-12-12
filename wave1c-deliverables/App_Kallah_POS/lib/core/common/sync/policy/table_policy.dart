import '../../device_data_access/device_data_access_policy.dart';

enum TableClass { control, business, infrastructure, audit }

/// Schema-v8 policy. Business transport stays disabled until a domain adapter
/// and a matching authenticated server capability have both been approved.
class TablePolicy {
  const TablePolicy(
    this.kind,
    this.owner,
    this.hosting,
    this.parents,
    this.sensitivity,
  );
  final TableClass kind;
  final String owner, hosting, sensitivity;
  final List<String> parents;

  String get authority => switch (kind) {
    TableClass.control => 'hosting',
    TableClass.business => 'branch domain',
    _ => 'installation',
  };
  String get scope => kind == TableClass.infrastructure
      ? 'branch and installation'
      : 'verified tenant and active branch';
  String get retention => switch (kind) {
    TableClass.business ||
    TableClass.audit => 'retain business and audit evidence',
    TableClass.infrastructure =>
      'retain unresolved commands and recovery watermarks',
    TableClass.control => 'last verified projection',
  };
  String get conflict => kind == TableClass.business
      ? 'hold original proposal for owner reconciliation'
      : 'authority controlled';
}

abstract final class SyncPolicy {
  static const version = 1;
  static const minimumSchema = 7;

  /// Canonical Business Sync v2 domains owned by the Inventory & Stock module,
  /// ordered topologically from parent masters to dependent ledger projections.
  static const inventoryDomains = <String>[
    'inv_unit',
    'inv_category',
    'inv_product',
    'inv_branch_item',
    'inv_stock_movement',
    'inv_unit_conversion',
    'inv_stock_reservation',
    'inv_stock_cost',
  ];

  static const tables = <String, TablePolicy>{
    'org_branches': TablePolicy(
      TableClass.control,
      'system',
      'org_tenants',
      [],
      'internal',
    ),
    'org_users': TablePolicy(
      TableClass.control,
      'system',
      'org_users / org_staff_profiles',
      [],
      'restricted',
    ),
    'org_user_branches': TablePolicy(
      TableClass.control,
      'system',
      'org_user_branches',
      ['org_branches', 'org_users'],
      'internal',
    ),
    'org_devices': TablePolicy(TableClass.control, 'system', 'org_devices', [
      'org_branches',
      'org_users',
    ], 'internal'),
    'app_modules': TablePolicy(
      TableClass.control,
      'system',
      'org_features / org_branch_module_overrides',
      [],
      'internal',
    ),
    'app_features': TablePolicy(
      TableClass.control,
      'system',
      'org_features / org_plan_entitlements / org_branch_feature_overrides / org_tenant_role_permissions',
      ['app_modules', 'org_branches'],
      'internal',
    ),
    'app_settings': TablePolicy(
      TableClass.control,
      'system',
      'ops_branch_settings (shared) / device-local settings',
      [],
      'internal',
    ),
    'sys_policy_leases': TablePolicy(
      TableClass.control,
      'system',
      'signed control projection',
      ['org_branches'],
      'restricted',
    ),
    'mst_regional_names': TablePolicy(TableClass.business, 'regional_names',
      'mst_regional_names', ['org_branches'], 'internal'),
    'mst_categories': TablePolicy(
      TableClass.business,
      'inventory',
      'mst_categories',
      ['mst_categories'],
      'internal',
    ),
    'mst_units': TablePolicy(
      TableClass.business,
      'inventory',
      'mst_units',
      [],
      'internal',
    ),
    'mst_items': TablePolicy(TableClass.business, 'inventory', 'mst_products', [
      'mst_categories',
      'mst_units',
    ], 'internal'),
    'mst_branch_items': TablePolicy(
      TableClass.business,
      'inventory',
      'mst_branch_products',
      ['mst_items', 'org_branches'],
      'internal',
    ),
    'mst_parties': TablePolicy(
      TableClass.business,
      'customers/suppliers',
      'mst_customers / mst_suppliers',
      ['org_branches'],
      'personal',
    ),
    'mst_customer_item_prices': TablePolicy(
      TableClass.business,
      'sales',
      'mst_customer_item_prices (schema 10 coordinated API projection required)',
      ['org_branches', 'mst_parties', 'mst_items', 'pos_sales'],
      'financial',
    ),
    'biz_resources': TablePolicy(
      TableClass.business,
      'assets',
      'ops_assets / ops_branch_resources',
      ['org_branches'],
      'internal',
    ),
    'pos_sales': TablePolicy(TableClass.business, 'sales', 'ops_documents', [
      'biz_resources',
      'mst_parties',
      'org_branches',
    ], 'financial'),
    'pos_sale_lines': TablePolicy(
      TableClass.business,
      'sales',
      'ops_document_items',
      ['mst_items', 'pos_sales'],
      'financial',
    ),
    'pos_purchases': TablePolicy(
      TableClass.business,
      'purchase',
      'ops_documents',
      ['mst_parties', 'org_branches'],
      'financial',
    ),
    'pos_purchase_lines': TablePolicy(
      TableClass.business,
      'purchase',
      'ops_document_items',
      ['mst_items', 'pos_purchases'],
      'financial',
    ),
    'pos_returns': TablePolicy(
      TableClass.business,
      'returns',
      'ops_documents',
      ['org_branches', 'pos_purchases', 'pos_sales'],
      'financial',
    ),
    'pos_return_lines': TablePolicy(
      TableClass.business,
      'returns',
      'ops_document_items',
      ['mst_items', 'pos_purchase_lines', 'pos_returns', 'pos_sale_lines'],
      'financial',
    ),
    'fin_expenses': TablePolicy(
      TableClass.business,
      'expenses',
      'fin_expenses',
      ['mst_parties', 'org_branches'],
      'financial',
    ),
    'fin_cash_sessions': TablePolicy(
      TableClass.business,
      'cash',
      'fin_cash_sessions',
      ['org_branches', 'org_users'],
      'financial',
    ),
    'fin_payments': TablePolicy(TableClass.business, 'cash', 'fin_payments', [
      'fin_cash_sessions',
      'fin_expenses',
      'org_branches',
      'pos_purchases',
      'pos_returns',
      'pos_sales',
    ], 'financial'),
    'inv_stock_movements': TablePolicy(
      TableClass.business,
      'inventory',
      'inv_stock_movements / inv_stock_balances (projection)',
      [
        'mst_branch_items',
        'mst_items',
        'org_branches',
        'pos_purchase_lines',
        'pos_return_lines',
        'pos_sale_lines',
      ],
      'internal',
    ),
    'med_assets': TablePolicy(
      TableClass.business,
      'evidence',
      'mst_images / ops_evidence_links + object storage',
      [],
      'restricted',
    ),
    'med_links': TablePolicy(
      TableClass.business,
      'evidence',
      'mst_images / ops_evidence_links',
      [
        'biz_resources',
        'fin_expenses',
        'med_assets',
        'mst_items',
        'mst_parties',
        'org_branches',
        'org_users',
        'pos_purchases',
        'pos_returns',
        'pos_sales',
      ],
      'restricted',
    ),
    'ops_work_items': TablePolicy(
      TableClass.business,
      'workflow',
      'ops_work_items',
      ['ops_work_items', 'org_branches'],
      'internal',
    ),
    'ops_schedules': TablePolicy(
      TableClass.business,
      'workflow',
      'ops_schedules',
      ['org_branches'],
      'internal',
    ),
    'ops_document_steps': TablePolicy(
      TableClass.business,
      'workflow',
      'ops_document_steps',
      ['biz_resources', 'mst_parties', 'ops_document_steps', 'org_branches'],
      'internal',
    ),
    'ops_step_lines': TablePolicy(
      TableClass.business,
      'workflow',
      'ops_step_lines',
      ['mst_items', 'ops_document_steps', 'org_branches'],
      'internal',
    ),
    'ops_bookings': TablePolicy(TableClass.business, 'orders', 'ops_bookings', [
      'biz_resources',
      'mst_parties',
      'org_branches',
      'pos_sales',
    ], 'internal'),
    'sup_catalog_lines': TablePolicy(
      TableClass.business,
      'suppliers',
      'sup_catalog_lines',
      ['mst_items', 'mst_parties', 'org_branches'],
      'internal',
    ),
    'mst_party_terms': TablePolicy(
      TableClass.business,
      'customers/suppliers',
      'mst_party_terms',
      ['mst_parties', 'ops_work_items', 'org_branches'],
      'personal',
    ),
    'mst_party_contacts': TablePolicy(
      TableClass.business,
      'customers/suppliers',
      'mst_party_contacts',
      ['mst_parties', 'org_branches'],
      'personal',
    ),
    'crm_groups': TablePolicy(TableClass.business, 'customers', 'crm_groups', [
      'org_branches',
    ], 'personal'),
    'crm_group_members': TablePolicy(
      TableClass.business,
      'customers',
      'crm_group_members',
      ['crm_groups', 'mst_parties', 'org_branches'],
      'personal',
    ),
    'crm_interactions': TablePolicy(
      TableClass.business,
      'customers',
      'crm_interactions',
      ['mst_parties', 'org_branches'],
      'personal',
    ),
    'crm_reward_entries': TablePolicy(
      TableClass.business,
      'customers',
      'crm_reward_entries',
      ['crm_reward_entries', 'mst_parties', 'org_branches'],
      'personal',
    ),
    'crd_obligations': TablePolicy(
      TableClass.business,
      'credit',
      'crd_obligations',
      ['mst_parties', 'org_branches'],
      'financial',
    ),
    'crd_allocations': TablePolicy(
      TableClass.business,
      'credit',
      'crd_allocations',
      ['crd_allocations', 'crd_obligations', 'ops_work_items', 'org_branches'],
      'financial',
    ),
    'fin_cash_entries': TablePolicy(
      TableClass.business,
      'cash',
      'fin_cash_entries',
      ['fin_cash_sessions', 'org_branches'],
      'financial',
    ),
    'hrm_staff_shifts': TablePolicy(
      TableClass.business,
      'employees',
      'hrm_staff_shifts',
      ['hrm_staff_shifts', 'ops_work_items', 'org_branches', 'org_users'],
      'restricted',
    ),
    'hrm_staff_punches': TablePolicy(
      TableClass.business,
      'employees',
      'org_staff_attendance',
      ['hrm_staff_shifts', 'org_branches', 'org_users'],
      'restricted',
    ),
    'hrm_staff_leave_entries': TablePolicy(
      TableClass.business,
      'employees',
      'hrm_staff_leave_entries',
      ['ops_work_items', 'org_branches', 'org_users'],
      'restricted',
    ),
    'hrm_staff_pay_lines': TablePolicy(
      TableClass.business,
      'employees',
      'hrm_staff_pay_lines',
      ['ops_work_items', 'org_branches', 'org_users'],
      'restricted',
    ),
    'ops_asset_jobs': TablePolicy(
      TableClass.business,
      'assets',
      'ops_asset_maintenance',
      ['biz_resources', 'ops_work_items', 'org_branches', 'org_users'],
      'internal',
    ),
    'ops_asset_agreements': TablePolicy(
      TableClass.business,
      'assets',
      'ops_asset_agreements',
      ['biz_resources', 'mst_parties', 'org_branches'],
      'internal',
    ),
    'ops_asset_events': TablePolicy(
      TableClass.business,
      'assets',
      'ops_asset_events',
      ['biz_resources', 'ops_work_items', 'org_branches', 'org_users'],
      'internal',
    ),
    'fin_budgets': TablePolicy(TableClass.business, 'expenses', 'fin_budgets', [
      'ops_work_items',
      'org_branches',
    ], 'financial'),
    'inv_stock_reservations': TablePolicy(
      TableClass.business,
      'inventory',
      'inv_stock_reservations',
      ['mst_items', 'org_branches'],
      'internal',
    ),
    'mst_unit_conversions': TablePolicy(
      TableClass.business,
      'inventory',
      'mst_unit_conversions',
      ['mst_items', 'mst_units', 'org_branches'],
      'internal',
    ),
    'inv_stock_cost_entries': TablePolicy(
      TableClass.business,
      'inventory',
      'inv_stock_cost_entries',
      ['inv_stock_movements', 'mst_items', 'org_branches'],
      'internal',
    ),
    'rpt_definitions': TablePolicy(
      TableClass.business,
      'reports',
      'rpt_definitions',
      ['ops_schedules', 'org_branches'],
      'internal',
    ),
    'hrm_staff_profiles': TablePolicy(
      TableClass.business,
      'employees',
      'org_staff_profiles',
      ['org_branches', 'org_users'],
      'restricted',
    ),
    'fin_standalone_settlements': TablePolicy(
      TableClass.business,
      'cash',
      'fin_standalone_settlements',
      ['mst_parties', 'org_branches', 'org_users'],
      'financial',
    ),
    'syn_queue': TablePolicy(
      TableClass.infrastructure,
      'replication',
      'device only',
      [],
      'internal',
    ),
    'syn_replica_identity': TablePolicy(
      TableClass.infrastructure,
      'replication',
      'device only',
      ['org_branches'],
      'internal',
    ),
    'syn_replica_checkpoints': TablePolicy(
      TableClass.infrastructure,
      'replication',
      'device only',
      ['org_branches'],
      'internal',
    ),
    'syn_replica_commands': TablePolicy(
      TableClass.infrastructure,
      'replication',
      'device only',
      ['org_branches'],
      'internal',
    ),
    'sys_notifications': TablePolicy(
      TableClass.infrastructure, 'notification', 'device only', [], 'restricted',
    ),
    'sys_notification_receipts': TablePolicy(
      TableClass.infrastructure, 'notification', 'device only', ['sys_notifications'], 'restricted',
    ),
    'sys_audit_events': TablePolicy(
      TableClass.audit,
      'audit',
      'ops_revision_audit (business) / org_audit_logs (control)',
      ['org_branches', 'org_users'],
      'restricted',
    ),
  };

  // Existing legacy business edits still have durable local evidence. Capture
  // does not enable network replication or v2 aggregate posting.
  static bool capturesLegacyTable(String name) =>
      tables[name]?.kind == TableClass.business;

  static const planKeys = {'plan.current', 'plan.import_limits'};
  static bool acceptsSetting(
    String scope,
    String scopeUid,
    String key,
    String activeBranch,
  ) => scope == 'BRANCH' && scopeUid == activeBranch && planKeys.contains(key);

  // Unknown rows, signed leases without a verifier, and device preferences
  // have no transport. Aggregate domains need a negotiated v2 adapter.
  static bool receivesControl(
    String table, {
    String scope = '',
    String scopeUid = '',
    String key = '',
    String activeBranch = '',
  }) {
    if (table == 'app_settings') {
      return activeBranch.isNotEmpty &&
          acceptsSetting(scope, scopeUid, key, activeBranch);
    }
    return tables[table]?.kind == TableClass.control &&
        table != 'sys_policy_leases';
  }

  static String direction(String table) => receivesControl(table)
      ? 'hosting-to-device'
      : table == 'app_settings'
      ? 'per setting key'
      : 'none';
  static String transport(String table) => switch (table) {
    'org_branches' => 'activation',
    'app_settings' => 'scoped control projection',
    _ => receivesControl(table) ? 'system snapshot' : 'none',
  };
  static Set<String> remoteQueries(String table) =>
      DeviceDataAccessPolicy.queriesForTable(table);
}
