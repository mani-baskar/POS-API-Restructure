import '../../notification/notification_models.dart';

// System-only: activation, effective modules/features, app update & license.
// Announcements, promotional alerts, orders and financial PUSH/PULL stay separate.
class SystemNotice {
  const SystemNotice({
    required this.id, required this.kind, required this.title,
    required this.message, required this.dismissPolicy,
    required this.condition,
  });
  final String id, kind, title, message, dismissPolicy;
  final Map<String, dynamic> condition;

  bool get isR2Update => kind == 'app_update' && condition['r2_update'] == true;
  bool get isForceUpdate =>
      kind == 'app_update' && condition['force_update'] == true;

  factory SystemNotice.fromJson(Map<String, dynamic> json) {
    final id = json['id'], kind = json['kind'];
    final title = json['title'], message = json['message'];
    final policy = json['dismiss_policy'], condition = json['condition'];
    if (id is! String || id.isEmpty || id.length > 160 ||
        kind is! String ||
        !const {'app_update', 'license_renewal', 'license_extended'}.contains(kind) ||
        title is! String || title.isEmpty || title.length > 120 ||
        message is! String || message.length > 400 ||
        (policy != 'once' && policy != 'repeat') || condition is! Map) {
      throw const FormatException('Invalid system notice');
    }
    return SystemNotice(
      id: id, kind: kind, title: title, message: message,
      dismissPolicy: policy as String,
      condition: Map<String, dynamic>.from(condition),
    );
  }

  NotificationSystemProjection toNotificationProjection() => NotificationSystemProjection(
    id: id, title: title, message: message,
    priority: isForceUpdate ? NotificationPriority.critical :
        kind == 'license_renewal' ? NotificationPriority.warning : NotificationPriority.info,
    dismissible: !isForceUpdate,
  );

  Map<String, dynamic> toJson() => {
    'id': id, 'kind': kind, 'title': title, 'message': message,
    'dismiss_policy': dismissPolicy, 'condition': condition,
  };
}
