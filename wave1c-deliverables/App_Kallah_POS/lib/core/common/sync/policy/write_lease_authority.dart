import 'dart:convert';

import 'package:flutter/foundation.dart' show kDebugMode, visibleForTesting;
import 'package:sqflite_common/sqlite_api.dart';

import 'kallah_crypto.dart';

/// Verifies Ed25519-signed envelopes (`<prefix>.<b64url_json>.<b64url_sig>`)
/// locally against a pinned 32-byte public key. Fails closed if key is absent.
class SignedEnvelopeVerifier {
  /// Public verification keys pinned for the hosted API environments.
  /// These are public keys only; the matching Ed25519 private keys stay on Hosting.
  static const devDefaultPublicKeyHex =
      'ad7cc72aff5c543977612915f7d99b75944cf8a398439ec684dadd925fef8b59';
  static const tstDefaultPublicKeyHex =
      '9938a91ce74835ea55c21b2fe8a21230e3aee5d41d9efeb9fc4a765a50b90aaa';
  static const prdDefaultPublicKeyHex =
      'e41be8a909e0f223a5abf5e88d3369127b7776fb8b5c3c591da5b8102b2aaa57';

  static const _localDevUrl = String.fromEnvironment('KALLAH_LOCAL_DEV_URL');
  static const _localDevPublicKeyHex = String.fromEnvironment(
    'KALLAH_LOCAL_DEV_LEASE_PUBLIC_KEY_HEX',
  );

  factory SignedEnvelopeVerifier.forEnvironment(String? environment) {
    final normalized = environment?.trim().toLowerCase();
    return switch (normalized) {
      'dev' when kDebugMode && _localDevUrl.isNotEmpty => SignedEnvelopeVerifier(
        publicKeyHex: _localDevPublicKeyHex.isNotEmpty
            ? _localDevPublicKeyHex
            : const String.fromEnvironment('KALLAH_LEASE_PUBLIC_KEY_HEX_DEV'),
      ),
      'dev' => SignedEnvelopeVerifier(
        publicKeyHex: const String.fromEnvironment(
          'KALLAH_LEASE_PUBLIC_KEY_HEX_DEV',
          defaultValue: devDefaultPublicKeyHex,
        ),
      ),
      'tst' => SignedEnvelopeVerifier(
        publicKeyHex: const String.fromEnvironment(
          'KALLAH_LEASE_PUBLIC_KEY_HEX_TST',
          defaultValue: tstDefaultPublicKeyHex,
        ),
      ),
      'prd' => SignedEnvelopeVerifier(
        publicKeyHex: const String.fromEnvironment(
          'KALLAH_LEASE_PUBLIC_KEY_HEX_PRD',
          defaultValue: prdDefaultPublicKeyHex,
        ),
      ),
      // Preserve the existing legacy fallback for unmarked sessions/tests.
      _ => SignedEnvelopeVerifier(),
    };
  }

  SignedEnvelopeVerifier({String? publicKeyHex})
    : _publicKeyHex =
          (publicKeyHex ??
                  const String.fromEnvironment(
                    'KALLAH_LEASE_PUBLIC_KEY_HEX',
                    defaultValue:
                        'ad7cc72aff5c543977612915f7d99b75944cf8a398439ec684dadd925fef8b59',
                  ))
              .trim();

  final String _publicKeyHex;

  @visibleForTesting
  String get pinnedPublicKeyHex => _publicKeyHex;

  bool get configured =>
      _publicKeyHex.length == 64 &&
      RegExp(r'^[0-9a-fA-F]{64}$').hasMatch(_publicKeyHex);

  Map<String, Object?> verify(String token, {required String expectedPrefix}) {
    if (!configured) {
      throw StateError('Pinned Ed25519 public key is not configured');
    }
    final parts = token.split('.');
    if (parts.length != 3 || parts[0] != expectedPrefix) {
      throw const FormatException('Invalid signed envelope format');
    }
    final rawPayload = base64Url.decode(base64Url.normalize(parts[1]));
    final sig = base64Url.decode(base64Url.normalize(parts[2]));
    final pubKey = KallahCrypto.hexToBytes(_publicKeyHex);
    if (!KallahCrypto.verifyEd25519(
      publicKey: pubKey,
      message: rawPayload,
      signature: sig,
    )) {
      throw StateError('Invalid Ed25519 envelope signature');
    }
    final decoded = jsonDecode(utf8.decode(rawPayload));
    if (decoded is! Map) {
      throw const FormatException('Signed envelope payload must be an object');
    }
    return Map<String, Object?>.from(decoded);
  }
}

typedef VerifiedWriteLease = ({
  String tenant,
  String branch,
  String device,
  String installation,
  String actor,
  String purpose,
  String revision,
  String keyId,
  int issued,
  int expires,
  int serverTime,
  Set<String> functions,
});

/// Only the reviewed pinned-key verifier may construct signed claims. It must
/// verify locally, including algorithm, issuer and audience, without networking.
class WriteLeaseAuthority {
  WriteLeaseAuthority(this.installation, this.verify);

  /// Constructs an offline write-lease authority bound to the pinned Ed25519
  /// public key (`write1.` prefix). Fails closed when the key is not configured.
  factory WriteLeaseAuthority.pinned({
    required String installation,
    SignedEnvelopeVerifier? verifier,
  }) {
    final envVerifier = verifier ?? SignedEnvelopeVerifier();
    return WriteLeaseAuthority(installation, (envelope) async {
      final claims = envVerifier.verify(envelope, expectedPrefix: 'write1');
      if (claims['v'] != 1 || claims['purpose'] != 'business_write') {
        throw const FormatException('Unsupported write lease version/purpose');
      }
      final functionsRaw = claims['functions'];
      if (functionsRaw is! List) {
        throw const FormatException('Write lease functions must be a list');
      }
      return (
        tenant: claims['tenant_uid'] as String,
        branch: claims['branch_uid'] as String,
        device: claims['device_uid'] as String,
        installation: claims['installation_uid'] as String,
        actor: claims['actor_uid'] as String,
        purpose: claims['purpose'] as String,
        revision: claims['policy_revision'] as String,
        keyId: claims['key_id'] as String,
        issued: claims['issued_ms'] as int,
        expires: claims['expires_ms'] as int,
        serverTime: claims['server_time_ms'] as int,
        functions: functionsRaw.whereType<String>().toSet(),
      );
    });
  }

  final String installation;
  final Future<VerifiedWriteLease> Function(String envelope) verify;

  Future<VerifiedWriteLease> validate(
    String envelope,
    String tenant,
    String branch,
    String device,
  ) async {
    if (envelope.isEmpty || envelope.length > 65536) {
      throw const FormatException('Invalid lease size');
    }
    final lease = await verify(envelope);
    final now = DateTime.now().toUtc().millisecondsSinceEpoch;
    if (lease.installation != installation ||
        installation.isEmpty ||
        lease.tenant != tenant ||
        lease.branch != branch ||
        lease.device != device ||
        lease.actor.isEmpty ||
        lease.keyId.isEmpty ||
        lease.revision.isEmpty ||
        lease.purpose != 'business_write' ||
        lease.issued > lease.serverTime ||
        // Signed server time may be slightly ahead of a correctly configured
        // device. Keep scope/signature/expiry checks; bound clock skew instead
        // of discarding every freshly issued lease for sub-second drift.
        lease.serverTime > now + const Duration(minutes: 5).inMilliseconds ||
        lease.expires <= now ||
        lease.expires <= lease.issued) {
      throw StateError('Invalid write lease scope or expiry');
    }
    return lease;
  }

  Future<void> cache(
    Transaction txn,
    int branch,
    String envelope,
    VerifiedWriteLease lease,
  ) async {
    final key = [branch, installation, lease.actor, lease.purpose];
    const where =
        'branch_id=? AND installation_uid=? AND actor_uid=? AND purpose=?';
    final existing = (await txn.query(
      'sys_policy_leases',
      where: where,
      whereArgs: key,
    )).firstOrNull;
    if (existing != null) {
      final last = existing['verified_server_ms'] as int;
      if (last > lease.serverTime ||
          (last == lease.serverTime &&
              existing['signed_envelope'] != envelope)) {
        throw StateError('Stale or contradictory signed lease');
      }
    }
    final values = {
      'issued_ms': lease.issued,
      'expires_ms': lease.expires,
      'verified_server_ms': lease.serverTime,
      'policy_revision': lease.revision,
      'key_id': lease.keyId,
      'signed_envelope': envelope,
      'modified_at_ms': DateTime.now().millisecondsSinceEpoch,
    };
    if (existing != null) {
      await txn.update(
        'sys_policy_leases',
        values,
        where: where,
        whereArgs: key,
      );
    } else {
      final uid = (await txn.rawQuery(
        'SELECT lower(hex(randomblob(16))) AS uid',
      )).single['uid'];
      await txn.insert('sys_policy_leases', {
        'branch_id': branch,
        'record_uid': uid,
        'installation_uid': installation,
        'actor_uid': lease.actor,
        'purpose': lease.purpose,
        ...values,
      });
    }
  }
}
