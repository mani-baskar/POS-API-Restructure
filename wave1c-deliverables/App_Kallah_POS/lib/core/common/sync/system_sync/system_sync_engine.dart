import 'dart:async';
import 'dart:convert';
import 'dart:developer' as developer;
import 'dart:io';

import 'package:cryptography/cryptography.dart' show Sha256;
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;
import 'package:package_info_plus/package_info_plus.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../../../activation/secure_device_store.dart';
import '../../../../activation/activation_service.dart';
import '../../../config/app_environment.dart';
import '../../app_data_provider.dart';
import '../sync_policy.dart';
import '../../../database/app_database.dart';
import 'system_sync_models.dart';

export 'system_sync_models.dart';
export 'system_sync_widgets.dart';

class SystemSyncEngine {
  SystemSyncEngine({
    required this.database,
    required this.initialSession,
    required this.sessionProvider,
    required this.provider,
    required this.onState,
    required this.onCatalogChanged,
    required this.onSessionRejected,
    http.Client? client,
    SharedPreferencesAsync? preferences,
    Future<Directory> Function()? tempDirectoryProvider,
    Future<void> Function(String apkPath, String expectedSha256)? apkInstaller,
    this.windowsInstaller,
    this.installedVersionOverride,
    this.installedBuildNumberOverride,
    this.platformOverride,
    this.writeLeases,
  }) : _client = client ?? http.Client(),
       _ownsClient = client == null,
       _prefs = preferences ?? SharedPreferencesAsync(),
       _tempDirProvider = tempDirectoryProvider ?? getTemporaryDirectory,
       _apkInstaller = apkInstaller ?? _defaultInstallApk;

  final WriteLeaseAuthority? writeLeases;
  final AppDatabase database;
  final ActivationSession initialSession;
  final Future<ActivationSession> Function() sessionProvider;
  final AppDataProvider provider;
  final void Function(bool loading, List<SystemNotice> notices) onState;
  final Future<void> Function() onCatalogChanged;
  final void Function() onSessionRejected;

  static const interval = Duration(hours: 1);
  static const _timeout = Duration(seconds: 8);
  static const _downloadTimeout = Duration(minutes: 4);
  static const _path = '/api/v1/devices/system-sync';
  static const _updatePath = '/api/v1/app-updates/latest';
  static const _updaterChannel = MethodChannel('kallah/app_updater');

  final http.Client _client;
  final bool _ownsClient;
  final SharedPreferencesAsync _prefs;
  final Future<Directory> Function() _tempDirProvider;
  final Future<void> Function(String apkPath, String expectedSha256)
      _apkInstaller;
  final Future<void> Function(String exePath, String expectedSha256)?
      windowsInstaller;
  final String? installedVersionOverride;
  final int? installedBuildNumberOverride;
  final TargetPlatform? platformOverride;
  final Set<String> _dismissed = {};
  final Set<String> _repeatHidden = {};
  List<SystemNotice> _cached = [];
  bool get due => _lastCheckedAt == null ||
      DateTime.now().difference(_lastCheckedAt!) >= interval;
  bool _active = false, _disposed = false, _inFlight = false, _loaded = false;
  int _generation = 0;
  bool _updating = false;
  double? _updateProgress;
  String? _updateStatus;
  String? _updateError;
  DateTime? _lastCheckedAt;
  String? lastFailure;
  String? _catalogRevision, _noticesRevision, _lastExpiry;
  String _installedVersion = '1.0.0';
  int _installedBuildNumber = 0;

  bool get updating => _updating;
  double? get updateProgress => _updateProgress;
  String? get updateStatus => _updateStatus;
  String? get updateError => _updateError;
  DateTime? get lastCheckedAt => _lastCheckedAt;
  String? get catalogRevision => _catalogRevision;
  String? get noticesRevision => _noticesRevision;
  String get installedVersion => _installedVersion;
  int get installedBuildNumber => _installedBuildNumber;
  List<SystemNotice> get cachedNotices => List.unmodifiable(_cached);

  static Future<void> _defaultInstallApk(
    String apkPath,
    String expectedSha256,
  ) async {
    await _updaterChannel.invokeMethod<void>('installApk', {
      'apkPath': apkPath,
      'expectedSha256': expectedSha256,
    });
  }

  String get _key {
    final environment = initialSession.environment;
    final scope = '${initialSession.tenantUid}.${initialSession.branchUid}.${initialSession.deviceUid}';
    return environment == null ? 'kallah.system.v1.$scope' : 'kallah.system.v1.$environment.$scope';
  }

  void activate() {
    if (!_disposed) _active = true;
  }

  void pause() {
    _generation++;
    _active = false;
    _emit(false);
  }

  Future<void> _loadCache() async {
    if (_loaded) return;
    _loaded = true;
    try {
      // Older catalogs retained absent rows as disabled. Fetch a full snapshot
      // once per installation/scope before trusting a cached revision again.
      _catalogRevision = await _prefs.getString('$_key.catalog.exact.v1');
      _noticesRevision = await _prefs.getString('$_key.notices_rev');
      _lastExpiry = await _prefs.getString('$_key.expiry');
      _dismissed.addAll(await _prefs.getStringList('$_key.dismissed') ?? []);
      final raw = await _prefs.getString('$_key.notices');
      if (raw != null) {
        final decoded = jsonDecode(raw);
        if (decoded is List) {
          _cached = decoded.whereType<Map>().map((v) =>
              SystemNotice.fromJson(Map<String, dynamic>.from(v))).toList();
        }
      }
    } catch (error) {
      developer.log('Optional system cache unavailable: $error',
          name: 'Kallah.SystemSyncEngine');
      _catalogRevision = null;
      _noticesRevision = null;
      _cached = [];
    }
  }

  static List<int> _version(String input) {
    final clean = input.split('+').first.split('-').first.trim();
    final parts = clean.split('.');
    if ((parts.length != 2 && parts.length != 3) ||
        parts.any((part) => int.tryParse(part) == null)) {
      return const [0, 0, 0];
    }
    final parsed = parts.map(int.parse).toList();
    if (parsed.length == 2) parsed.add(0);
    return parsed;
  }

  static bool _older(String installed, String target) {
    final a = _version(installed), b = _version(target);
    for (var i = 0; i < 3; i++) {
      if (a[i] != b[i]) return a[i] < b[i];
    }
    return false;
  }

  bool _eligible(SystemNotice notice) {
    if (!notice.isForceUpdate &&
        (_dismissed.contains(notice.id) ||
            _repeatHidden.contains(notice.id))) {
      return false;
    }
    if (notice.kind == 'app_update') {
      final targetCode = notice.condition['until_version_code'];
      if (targetCode is int && targetCode > 0 && _installedBuildNumber > 0) {
        if (_installedBuildNumber != targetCode) {
          return _installedBuildNumber < targetCode;
        }
        return false;
      }
      final target = notice.condition['until_app_version'];
      return target is String && _older(_installedVersion, target);
    }
    if (notice.kind == 'license_renewal') {
      final expiry = DateTime.tryParse(
          notice.condition['license_expires_at']?.toString() ?? '');
      final latest = DateTime.tryParse(_lastExpiry ?? '');
      if (expiry == null ||
          latest == null ||
          expiry.toUtc() != latest.toUtc()) {
        return false;
      }
      final left = expiry.toUtc().difference(DateTime.now().toUtc());
      return left > Duration.zero && left <= const Duration(days: 30);
    }
    return notice.kind == 'license_extended';
  }

  void _emit(bool loading) {
    if (!_disposed) onState(loading, List.unmodifiable(_cached.where(_eligible)));
  }

  Future<void> dismiss(SystemNotice notice) async {
    if (notice.isForceUpdate) return;
    if (notice.dismissPolicy == 'once') {
      _dismissed.add(notice.id);
      try {
        await _prefs.setStringList('$_key.dismissed', _dismissed.toList());
      } catch (_) {
        // Save failure does not prevent closing the current banner.
      }
    } else {
      _repeatHidden.add(notice.id);
    }
    _emit(_inFlight);
  }

  /// Dismiss every currently visible, dismissible notice.
  /// Mandatory updates remain visible until they are installed.
  Future<void> dismissAll() async {
    for (final notice in _cached.where(_eligible)) {
      if (notice.isForceUpdate) continue;
      if (notice.dismissPolicy == 'once') {
        _dismissed.add(notice.id);
      } else {
        _repeatHidden.add(notice.id);
      }
    }
    try {
      await _prefs.setStringList('$_key.dismissed', _dismissed.toList());
    } catch (_) {
      // The current list is still cleared for this session.
    }
    _emit(_inFlight);
  }

  Future<ActivationSession> _checkedSession() async {
    final session = await sessionProvider();
    if (session.accessToken?.isNotEmpty != true ||
        !AppEnvironment.sameRoute(session, initialSession) ||
        session.deviceUid != initialSession.deviceUid ||
        session.branchUid != initialSession.branchUid ||
        session.tenantUid != initialSession.tenantUid ||
        session.databaseKey != initialSession.databaseKey) {
      throw StateError('System Sync identity mismatch');
    }
    return session;
  }

  Future<http.Response> _apiGet(
    ActivationSession session,
    String path,
    Map<String, String> query,
  ) => AppEnvironment.send(
    _client,
    'GET',
    AppEnvironment.endpoint(AppEnvironment.sessionBase(session), path, query: query),
    headers: {
      'Accept': 'application/json',
      'Authorization': 'Bearer ${session.accessToken}',
      ...AppEnvironment.sessionHeaders(session),
    },
  ).timeout(_timeout);

  bool _matchesRelease(
    ActivationSession session,
    String platform,
    Map<String, dynamic> data,
  ) => session.environment == null ||
      (data['environment'] == session.environment &&
       data['api_base_url'] == session.apiBaseUrl &&
       data['platform'] == platform);

  String? _r2PlatformName() {
    final targetPlatform = platformOverride ?? defaultTargetPlatform;
    return switch (targetPlatform) {
      TargetPlatform.android => 'android',
      TargetPlatform.windows => 'windows',
      _ => null,
    };
  }

  Future<void> _defaultInstallWindowsExe(String exePath) async {
    await database.close();
    await Process.start(
      exePath,
      const [
        '/VERYSILENT',
        '/SUPPRESSMSGBOXES',
        '/NORESTART',
        '/CLOSEAPPLICATIONS',
      ],
      mode: ProcessStartMode.detached,
    );
    exit(0);
  }

  Future<void> _syncR2AppUpdate(ActivationSession session) async {
    final platformName = _r2PlatformName();
    if (platformName == null) return;
    try {
      final reply = await _apiGet(session, _updatePath, {
        'app': 'kallah-pos',
        'platform': platformName,
      });
      if (reply.statusCode == 404) {
        _cached.removeWhere((n) => n.id.startsWith('r2-app-update:'));
        return;
      }
      if (reply.statusCode < 200 || reply.statusCode >= 300) return;
      final body = jsonDecode(reply.body);
      if (body is! Map || body['success'] != true || body['data'] is! Map) {
        return;
      }
      final data = Map<String, dynamic>.from(body['data'] as Map);
      _cached.removeWhere((n) => n.id.startsWith('r2-app-update:'));
      if (!_matchesRelease(session, platformName, data) ||
          data['release_available'] != true) {
        return;
      }
      final version = data['version']?.toString().trim() ?? '';
      final versionCode = data['version_code'];
      final sha256 = data['sha256']?.toString().trim().toLowerCase() ?? '';
      final forceUpdate = data['force_update'] == true;
      final rawNotes = data['release_notes']?.toString().trim() ?? '';
      final fileSizeBytes = data['file_size_bytes'];
      if (version.isEmpty ||
          versionCode is! int ||
          versionCode <= 0 ||
          sha256.length != 64) {
        return;
      }
      final summary = rawNotes.isNotEmpty
          ? (rawNotes.length > 360 ? rawNotes.substring(0, 360) : rawNotes)
          : 'KALLAH POS v$version (build $versionCode) is ready to install.';
      _cached.insert(
        0,
        SystemNotice(
          id: 'r2-app-update:$version:$versionCode',
          kind: 'app_update',
          title: 'App Update Available · v$version',
          message: summary,
          dismissPolicy: 'repeat',
          condition: {
            'until_app_version': version,
            'until_version_code': versionCode,
            'sha256': sha256,
            'force_update': forceUpdate,
            'r2_update': true,
            if (fileSizeBytes is int && fileSizeBytes > 0)
              'file_size_bytes': fileSizeBytes,
          },
        ),
      );
    } catch (error) {
      developer.log('R2 app update check skipped: $error',
          name: 'Kallah.SystemSyncEngine');
    }
  }

  Future<void> checkAppUpdateNow() async {
    if (!_active || _disposed || _inFlight || _updating) return;
    try {
      await _loadCache();
      try {
        if (installedVersionOverride != null) {
          _installedVersion = installedVersionOverride!;
        }
        if (installedBuildNumberOverride != null) {
          _installedBuildNumber = installedBuildNumberOverride!;
        }
        if (installedVersionOverride == null ||
            installedBuildNumberOverride == null) {
          final info = await PackageInfo.fromPlatform();
          _installedVersion = installedVersionOverride ?? info.version;
          _installedBuildNumber =
              installedBuildNumberOverride ??
              (int.tryParse(info.buildNumber) ?? 0);
        }
      } catch (_) {}
      if (!_active || _disposed || _inFlight || _updating) return;
      final session = await _checkedSession();
      final before = _cached
          .where((n) => n.id.startsWith('r2-app-update:'))
          .map((n) => n.id)
          .join(',');
      await _syncR2AppUpdate(session);
      final after = _cached
          .where((n) => n.id.startsWith('r2-app-update:'))
          .map((n) => n.id)
          .join(',');
      if (before != after && !_disposed) {
        await _prefs.setString(
          '$_key.notices',
          jsonEncode(_cached.map((n) => n.toJson()).toList()),
        );
        _emit(_inFlight);
      }
    } catch (_) {}
  }

  Future<bool> installUpdate(SystemNotice notice) async {
    final platformName = _r2PlatformName();
    if (_updating || _disposed || !notice.isR2Update || platformName == null) {
      return false;
    }
    _updating = true;
    _updateError = null;
    _updateProgress = null;
    _updateStatus = 'Checking release...';
    _emit(_inFlight);
    try {
      final session = await _checkedSession();
      final metaReply = await _apiGet(session, _updatePath, {
        'app': 'kallah-pos',
        'platform': platformName,
      });
      if (metaReply.statusCode < 200 || metaReply.statusCode >= 300) {
        throw StateError('Update metadata HTTP ${metaReply.statusCode}');
      }
      final metaBody = jsonDecode(metaReply.body);
      if (metaBody is! Map ||
          metaBody['success'] != true ||
          metaBody['data'] is! Map) {
        throw const FormatException('Invalid update metadata response');
      }
      final data = Map<String, dynamic>.from(metaBody['data'] as Map);
      final downloadUrl = data['download_url']?.toString() ?? '';
      final sha256 = data['sha256']?.toString().trim().toLowerCase() ?? '';
      final versionCode = data['version_code'];
      final expectedSize = data['file_size_bytes'];
      if (!_matchesRelease(session, platformName, data) ||
          data['release_available'] != true ||
          !downloadUrl.startsWith('https://') ||
          sha256.length != 64 ||
          versionCode is! int ||
          versionCode <= 0) {
        throw const FormatException('Release installer is unavailable');
      }

      _updateStatus = 'Downloading 0%';
      _updateProgress = 0;
      _emit(_inFlight);

      final tempRoot = await _tempDirProvider();
      final isWindows = platformName == 'windows';
      final stageDir = Directory(
        p.join(tempRoot.path, isWindows ? 'kallah_update' : 'share_plus'),
      );
      if (!await stageDir.exists()) {
        await stageDir.create(recursive: true);
      }
      final installerFile = File(
        p.join(
          stageDir.path,
          isWindows
              ? 'kallah-pos-setup-b$versionCode.exe'
              : 'kallah-pos-update-b$versionCode.apk',
        ),
      );
      if (await installerFile.exists()) {
        await installerFile.delete();
      }

      final request = http.Request('GET', Uri.parse(downloadUrl));
      final streamed =
          await _client.send(request).timeout(_downloadTimeout);
      if (streamed.statusCode < 200 || streamed.statusCode >= 300) {
        throw StateError('Installer download HTTP ${streamed.statusCode}');
      }
      final totalBytes = (expectedSize is int && expectedSize > 0)
          ? expectedSize
          : (streamed.contentLength ?? 0);
      var receivedBytes = 0;
      var lastPercent = -1;
      final hashSink = Sha256().newHashSink();
      final sink = installerFile.openWrite();
      try {
        await for (final chunk in streamed.stream.timeout(_downloadTimeout)) {
          sink.add(chunk);
          hashSink.add(chunk);
          receivedBytes += chunk.length;
          if (totalBytes > 0) {
            final ratio = (receivedBytes / totalBytes).clamp(0.0, 1.0);
            final percent = (ratio * 100).floor();
            if (percent != lastPercent) {
              lastPercent = percent;
              _updateProgress = ratio;
              _updateStatus = 'Downloading $percent%';
              _emit(_inFlight);
            }
          }
        }
        await sink.flush();
      } finally {
        hashSink.close();
        await sink.close();
      }

      if (receivedBytes <= 0 ||
          (expectedSize is int &&
              expectedSize > 0 &&
              receivedBytes != expectedSize)) {
        if (await installerFile.exists()) await installerFile.delete();
        throw const FormatException('Incomplete installer download');
      }

      if (isWindows) {
        final digest = await hashSink.hash();
        final actualSha256 = digest.bytes
            .map((b) => b.toRadixString(16).padLeft(2, '0'))
            .join()
            .toLowerCase();
        if (actualSha256 != sha256) {
          if (await installerFile.exists()) await installerFile.delete();
          throw const FormatException('Installer SHA-256 mismatch');
        }
      }

      _updateProgress = 1.0;
      _updateStatus = isWindows
          ? 'Applying update & restarting...'
          : 'Verifying & opening installer...';
      _emit(_inFlight);

      if (isWindows) {
        final winInstaller = windowsInstaller;
        if (winInstaller != null) {
          await winInstaller(installerFile.path, sha256);
        } else {
          await _defaultInstallWindowsExe(installerFile.path);
        }
      } else {
        await _apkInstaller(installerFile.path, sha256);
      }
      return true;
    } catch (error) {
      developer.log('App update failed: $error', name: 'Kallah.SystemSyncEngine');
      _updateError = error is PlatformException
          ? (error.message ?? 'Could not open Android package installer')
          : (error is FormatException && error.message.contains('SHA-256'))
              ? 'Installer checksum mismatch. Update aborted for security.'
              : 'Update download failed. Please check internet and try again.';
      return false;
    } finally {
      _updating = false;
      _updateProgress = null;
      _updateStatus = null;
      _emit(_inFlight);
    }
  }

  Future<bool> syncNow() async {
    if (!_active || _disposed || _inFlight) return false;
    lastFailure = null;
    final generation = _generation;
    bool active() => _active && !_disposed && generation == _generation;
    _inFlight = true;
    _emit(true);
    try {
      await _loadCache();
      try {
        if (installedVersionOverride != null) {
          _installedVersion = installedVersionOverride!;
        }
        if (installedBuildNumberOverride != null) {
          _installedBuildNumber = installedBuildNumberOverride!;
        }
        if (installedVersionOverride == null ||
            installedBuildNumberOverride == null) {
          final info = await PackageInfo.fromPlatform();
          _installedVersion = installedVersionOverride ?? info.version;
          _installedBuildNumber =
              installedBuildNumberOverride ??
              (int.tryParse(info.buildNumber) ?? 0);
        }
      } catch (_) {
        // Version plugin failure must not block license/module checks.
      }
      _emit(true);
      if (!active()) return false;
      final session = await _checkedSession();
      await _syncR2AppUpdate(session);
      if (!active()) return false;
      final args = <String, String>{'app_version': _installedVersion};
      // The server catalog digest also covers this branch's device/user
      // roster. A missing local roster forces a complete re-fetch even when
      // the older catalog revision was previously cached.
      if (_catalogRevision != null &&
          await database.hasSystemCatalog() &&
          await database.hasSystemRoster()) {
        args['catalog_revision'] = _catalogRevision!;
      }
      if (_noticesRevision != null) {
        args['notices_revision'] = _noticesRevision!;
      }
      final reply = await _apiGet(session, _path, args);
      if (reply.statusCode == 401 || reply.statusCode == 403) {
        lastFailure = 'http_${reply.statusCode}';
        if (active()) onSessionRejected();
        return false;
      }
      if (reply.statusCode < 200 || reply.statusCode >= 300) {
        throw StateError('System Sync HTTP ${reply.statusCode}');
      }
      final body = jsonDecode(reply.body);
      if (body is! Map || body['success'] != true || body['data'] is! Map) {
        throw const FormatException('Invalid system sync response');
      }
      final data = Map<String, dynamic>.from(body['data'] as Map);
      if (data['contract'] != 1 ||
          data['activated'] != true ||
          data['tenant_id'].toString() != session.tenantUid ||
          data['branch_id'].toString() != session.branchUid ||
          data['device_id'].toString() != session.deviceUid) {
        throw StateError('System Sync scope mismatch');
      }
      final currentUserPayload = data['current_user'];
      if (currentUserPayload is! Map) {
        throw const FormatException('System Sync current user is missing');
      }
      final currentUser = Map<String, dynamic>.from(currentUserPayload);
      final rawCurrentUserId = currentUser['user_id'];
      final currentUserId = rawCurrentUserId is int
          ? rawCurrentUserId
          : int.tryParse(rawCurrentUserId?.toString() ?? '');
      final currentRole = currentUser['role_code'];
      if (currentUserId == null || currentUserId <= 0 ||
          currentRole is! String ||
          !const {'owner', 'manager', 'senior_employee', 'employee'}
              .contains(currentRole.trim().toLowerCase())) {
        throw const FormatException('System Sync current user is invalid');
      }
      if ((session.userId != null && session.userId != currentUserId) ||
          (database.userId != null && database.userId != currentUserId)) {
        throw StateError('System Sync authenticated user mismatch');
      }
      final normalizedCurrentRole = currentRole.trim().toUpperCase();
      if (!active()) return false;
      final current = DateTime.tryParse(
        data['license_expires_at']?.toString() ?? '',
      )?.toUtc();
      if (current == null ||
          data['catalog_changed'] is! bool ||
          data['notices_changed'] is! bool) {
        throw const FormatException('Incomplete system snapshot');
      }
      if (!current.isAfter(DateTime.now().toUtc())) {
        onSessionRejected();
        return false;
      }
      final catalogChanged = data['catalog_changed'] == true;
      final noticesChanged = data['notices_changed'] == true;
      String revision(String key) {
        final value = data[key];
        if (value is! String || value.isEmpty || value.length > 128) {
          throw FormatException('Invalid $key');
        }
        return value;
      }

      List<Map<String, dynamic>> rows(String key, int limit) {
        final raw = data[key];
        if (raw is! List || raw.length > limit) {
          throw FormatException('Invalid $key');
        }
        return raw
            .map((item) => Map<String, dynamic>.from(item as Map))
            .toList();
      }

      final catalogRevision = revision('catalog_revision');
      final noticesRevision = revision('notices_revision');
      final notices = noticesChanged
          ? rows('notices', 60).map(SystemNotice.fromJson).toList()
          : null;
      final modules = catalogChanged ? rows('modules', 1000) : null;
      final features = catalogChanged ? rows('features', 10000) : null;
      final business = catalogChanged && data['business'] is Map
          ? Map<String, dynamic>.from(data['business'] as Map)
          : null;
      final devices = catalogChanged ? rows('branch_devices', 100) : null;
      final users = catalogChanged ? rows('branch_users', 300) : null;
      final assets = catalogChanged
          ? await provider.readModuleSeedMetadata()
          : null;
      final plan = data['plan'] as Map<String, dynamic>?;
      final limits = data['plan_limits'] as Map<String, dynamic>?;
      final rawOwnerDev = data['owner_device_id'];
      final ownerDeviceId = rawOwnerDev is int
          ? rawOwnerDev
          : int.tryParse(rawOwnerDev?.toString() ?? '');
      final rawOwnerPolicy = data['owner_device_policy'];
      final ownerDevicePolicy = rawOwnerPolicy is Map
          ? Map<String, dynamic>.from(rawOwnerPolicy)
          : null;
      Map<String, Map<String, dynamic>>? branchSettings;
      final rawBranchSettings = data['branch_settings'];
      if (catalogChanged && rawBranchSettings is Map) {
        branchSettings = <String, Map<String, dynamic>>{};
        for (final entry in rawBranchSettings.entries) {
          if (entry.key is String && entry.value is Map) {
            branchSettings[entry.key as String] = Map<String, dynamic>.from(
              entry.value as Map,
            );
          }
        }
      }
      if (!active()) return false;
      final envelope = data['signed_write_lease'];
      final lease = await () async {
        if (envelope == null || writeLeases == null) return null;
        try {
          return await writeLeases!.validate(
            envelope as String,
            session.tenantUid!,
            session.branchUid!,
            session.deviceUid!,
          );
        } catch (error) {
          // A mismatched or expired offline write lease must fail closed for
          // offline writes without blocking System Sync catalog/roster updates.
          developer.log(
            'System Sync write lease ignored: $error',
            name: 'Kallah.SystemSyncEngine',
          );
          return null;
        }
      }();
      if (catalogChanged ||
          plan != null ||
          limits != null ||
          lease != null ||
          ownerDeviceId != null ||
          ownerDevicePolicy != null) {
        final db = await database.open();
        await db.transaction((txn) async {
          if (lease != null) {
            final localBranch =
                (await txn.query(
                      'org_branches',
                      columns: ['branch_id'],
                      where: 'tenant_uid=? AND branch_uid=? AND is_active=1',
                      whereArgs: [session.tenantUid, session.branchUid],
                    )).single['branch_id']
                    as int;
            await writeLeases!.cache(
              txn,
              localBranch,
              envelope as String,
              lease,
            );
          }
          if (catalogChanged) {
            await database.applySystemRoster(
              devices: devices!,
              users: users!,
              transaction: txn,
            );
            await database.applySystemCatalog(
              modules: modules!,
              features: features!,
              assetModules: assets!,
              transaction: txn,
            );
            await database.applySystemBusiness(
              business: business,
              transaction: txn,
            );
          }
          await database.applySystemAdminSync(
            ownerDeviceId: ownerDeviceId,
            ownerDevicePolicy: ownerDevicePolicy,
            branchSettings: branchSettings,
            transaction: txn,
          );
          await database.applySystemPlan(
            plan: plan,
            limits: limits,
            transaction: txn,
          );
          if (!active()) throw StateError('Control sync paused');
        });
      }
      if (!active()) return false;
      if (database.userId != null) {
        final localUser = await database.readCurrentUser();
        if (localUser == null ||
            localUser['user_id'] != currentUserId ||
            localUser['role_code'] != normalizedCurrentRole) {
          throw StateError('System Sync current user role does not match local branch roster');
        }
      }
      if (catalogChanged) {
        _catalogRevision = catalogRevision;
        await _prefs.setString('$_key.catalog.exact.v1', catalogRevision);
        await onCatalogChanged();
      }
      if (notices != null) {
        _cached = [
          ..._cached.where(
            (n) =>
                n.kind == 'license_extended' ||
                n.id.startsWith('r2-app-update:'),
          ),
          ...notices,
        ];
        _noticesRevision = noticesRevision;
      }
      final previous = DateTime.tryParse(_lastExpiry ?? '')?.toUtc();
      if (previous != null && current.isAfter(previous)) {
        _cached.removeWhere((n) => n.kind == 'license_extended');
        _cached.insert(
          0,
          SystemNotice(
            id: 'license-extended:${current.millisecondsSinceEpoch}',
            kind: 'license_extended',
            title: 'License Extended',
            message:
                'Your KALLAH license has been renewed until '
                '${current.day}/${current.month}/${current.year}.',
            dismissPolicy: 'once',
            condition: {'license_expires_at': current.toIso8601String()},
          ),
        );
      }
      // A repeat notice may return at the next successful hourly refresh,
      // even when its server revision remains unchanged.
      _repeatHidden.clear();
      _lastExpiry = current.toIso8601String();
      await _prefs.setString('$_key.expiry', _lastExpiry!);
      await _prefs.setString(
        '$_key.notices',
        jsonEncode(_cached.map((n) => n.toJson()).toList()),
      );
      if (noticesChanged) {
        await _prefs.setString('$_key.notices_rev', noticesRevision);
      }
      _lastCheckedAt = DateTime.now();
      _emit(true);
      return true;
    } catch (error) {
      lastFailure = error is ActivationException && error.requiresActivation
          ? 'authentication_required'
          : error is TlsException
          ? 'tls_certificate_or_handshake_failed'
          : error is SocketException || error is http.ClientException
          ? 'network_unavailable'
          : error is TimeoutException
          ? 'network_timeout'
          : 'system_sync_unavailable';
      developer.log(
        'System Sync skipped: $error',
        name: 'Kallah.SystemSyncEngine',
      );
      if (error is ActivationException && error.requiresActivation && active()) {
        onSessionRejected();
      }
      // Offline, missing endpoint and optional notices never block billing.
      try {
        await _prefs.setString(
          '$_key.notices',
          jsonEncode(_cached.map((n) => n.toJson()).toList()),
        );
      } catch (_) {}
      return false;
    } finally {
      _inFlight = false;
      _emit(false);
    }
  }

  void dispose() {
    _disposed = true;
    _active = false;
    if (_ownsClient) _client.close();
  }
}
