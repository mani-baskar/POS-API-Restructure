import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';

import 'system_sync_models.dart';

// 3px theme-colored moving line only during an actual System Sync check.
class SystemSyncLoadingLine extends StatefulWidget {
  const SystemSyncLoadingLine({super.key, required this.active});
  final bool active;
  @override
  State<SystemSyncLoadingLine> createState() => _SystemSyncLoadingLineState();
}

class _SystemSyncLoadingLineState extends State<SystemSyncLoadingLine>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller;
  @override
  void initState() {
    super.initState();
    _controller = AnimationController(
      vsync: this, duration: const Duration(milliseconds: 1000),
    );
    if (widget.active) _controller.repeat(reverse: true);
  }
  @override
  void didUpdateWidget(SystemSyncLoadingLine oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.active && !oldWidget.active) {
      _controller.repeat(reverse: true);
    } else if (!widget.active && oldWidget.active) {
      _controller.stop();
    }
  }
  @override
  Widget build(BuildContext context) {
    if (!widget.active) return const SizedBox(height: 3);
    final scheme = Theme.of(context).colorScheme;
    return SizedBox(
      height: 3,
      child: AnimatedBuilder(
        animation: _controller,
        builder: (context, _) => Align(
          alignment: Alignment(-1 + 2 * _controller.value, 0),
          child: FractionallySizedBox(
            widthFactor: 0.42,
            child: DecoratedBox(
              decoration: BoxDecoration(gradient: LinearGradient(colors: [
                scheme.primary.withValues(alpha: 0),
                scheme.primary,
                scheme.secondary,
                scheme.primary.withValues(alpha: 0),
              ])),
            ),
          ),
        ),
      ),
    );
  }
  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }
}

// Visible between the common native header and each page's own content.
class SystemNoticeBar extends StatelessWidget {
  const SystemNoticeBar({
    super.key,
    required this.notices,
    required this.onDismiss,
    this.onUpdate,
    this.updating = false,
    this.updateProgress,
    this.updateStatus,
  });
  final List<SystemNotice> notices;
  final void Function(SystemNotice) onDismiss;
  final void Function(SystemNotice)? onUpdate;
  final bool updating;
  final double? updateProgress;
  final String? updateStatus;
  @override
  Widget build(BuildContext context) {
    if (notices.isEmpty) return const SizedBox.shrink();
    final scheme = Theme.of(context).colorScheme;
    return SizedBox(
      height: 74,
      child: PageView.builder(
        itemCount: notices.length,
        itemBuilder: (context, index) {
          final notice = notices[index];
          final canInstall = notice.isR2Update && onUpdate != null;
          return Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
            child: DecoratedBox(
              decoration: BoxDecoration(
                color: scheme.primaryContainer.withValues(alpha: 0.50),
                borderRadius: BorderRadius.circular(9),
                border: Border.all(
                    color: scheme.primary.withValues(alpha: 0.20)),
              ),
              child: Row(children: [
                const SizedBox(width: 10),
                Icon(
                  notice.kind == 'app_update'
                      ? Icons.system_update_alt_rounded
                      : Icons.notifications_active_outlined,
                  size: 20,
                  color: scheme.primary,
                ),
                const SizedBox(width: 9),
                Expanded(child: Column(
                  mainAxisAlignment: MainAxisAlignment.center,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(notice.title, maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(fontSize: 12,
                            fontWeight: FontWeight.w700,
                            color: scheme.onSurface)),
                    Text(
                        canInstall && updating && updateStatus != null
                            ? updateStatus!
                            : notice.message,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(fontSize: 11,
                            color: scheme.onSurface)),
                    if (notices.length > 1)
                      Text('${index + 1} / ${notices.length} · Swipe',
                          style: TextStyle(
                              fontSize: 9, color: scheme.primary)),
                  ],
                )),
                if (canInstall)
                  Padding(
                    padding: const EdgeInsets.only(left: 6, right: 2),
                    child: updating
                        ? SizedBox(
                            width: 24,
                            height: 24,
                            child: CircularProgressIndicator(
                              value: updateProgress,
                              strokeWidth: 2.4,
                            ),
                          )
                        : FilledButton.tonal(
                            key: ValueKey('system-notice-update-${notice.id}'),
                            style: FilledButton.styleFrom(
                              visualDensity: VisualDensity.compact,
                              padding: const EdgeInsets.symmetric(
                                horizontal: 12,
                                vertical: 6,
                              ),
                            ),
                            onPressed: () => onUpdate!(notice),
                            child: Text(
                              !kIsWeb &&
                                      defaultTargetPlatform ==
                                          TargetPlatform.windows
                                  ? 'Update & Restart'
                                  : 'Update',
                              style: const TextStyle(
                                fontSize: 11,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          ),
                  ),
                if (!notice.isForceUpdate && !(canInstall && updating))
                  IconButton(
                    key: ValueKey('system-notice-dismiss-${notice.id}'),
                    tooltip: 'Close notice',
                    icon: Icon(Icons.close, size: 17, color: scheme.onSurface),
                    onPressed: () => onDismiss(notice),
                  )
                else
                  const SizedBox(width: 8),
              ]),
            ),
          );
        },
      ),
    );
  }
}
