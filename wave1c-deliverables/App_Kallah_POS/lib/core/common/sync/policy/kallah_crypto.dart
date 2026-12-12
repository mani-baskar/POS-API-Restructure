import 'dart:typed_data';

/// Pure-Dart, zero-dependency cryptographic verification primitives for offline
/// signed leases, device commands, and snapshot manifests (SHA-256, SHA-512,
/// and RFC 8032 Ed25519 verify).
abstract final class KallahCrypto {
  static final BigInt _p = (BigInt.one << 255) - BigInt.from(19);
  static final BigInt _l =
      (BigInt.one << 252) +
      BigInt.parse('27742317777372353535851937790883648493');
  static final BigInt _d =
      (BigInt.from(-121665) * BigInt.from(121666).modInverse(_p)) % _p;
  static final BigInt _i = BigInt.two.modPow((_p - BigInt.one) ~/ BigInt.from(4), _p);
  static final BigInt _gy =
      (BigInt.from(4) * BigInt.from(5).modInverse(_p)) % _p;
  static final BigInt _gx = _recoverX(_gy, 0)!;

  static const _sha256K = <int>[
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
  ];

  static const _sha512K = <int>[
    0x428a2f98d728ae22, 0x7137449123ef65cd, 0xb5c0fbcfec4d3b2f, 0xe9b5dba58189dbbc,
    0x3956c25bf348b538, 0x59f111f1b605d019, 0x923f82a4af194f9b, 0xab1c5ed5da6d8118,
    0xd807aa98a3030242, 0x12835b0145706fbe, 0x243185be4ee4b28c, 0x550c7dc3d5ffb4e2,
    0x72be5d74f27b896f, 0x80deb1fe3b1696b1, 0x9bdc06a725c71235, 0xc19bf174cf692694,
    0xe49b69c19ef14ad2, 0xefbe4786384f25e3, 0x0fc19dc68b8cd5b5, 0x240ca1cc77ac9c65,
    0x2de92c6f592b0275, 0x4a7484aa6ea6e483, 0x5cb0a9dcbd41fbd4, 0x76f988da831153b5,
    0x983e5152ee66dfab, 0xa831c66d2db43210, 0xb00327c898fb213f, 0xbf597fc7beef0ee4,
    0xc6e00bf33da88fc2, 0xd5a79147930aa725, 0x06ca6351e003826f, 0x142929670a0e6e70,
    0x27b70a8546d22ffc, 0x2e1b21385c26c926, 0x4d2c6dfc5ac42aed, 0x53380d139d95b3df,
    0x650a73548baf63de, 0x766a0abb3c77b2a8, 0x81c2c92e47edaee6, 0x92722c851482353b,
    0xa2bfe8a14cf10364, 0xa81a664bbc423001, 0xc24b8b70d0f89791, 0xc76c51a30654be30,
    0xd192e819d6ef5218, 0xd69906245565a910, 0xf40e35855771202a, 0x106aa07032bbd1b8,
    0x19a4c116b8d2d0c8, 0x1e376c085141ab53, 0x2748774cdf8eeb99, 0x34b0bcb5e19b48a8,
    0x391c0cb3c5c95a63, 0x4ed8aa4ae3418acb, 0x5b9cca4f7763e373, 0x682e6ff3d6b2b8a3,
    0x748f82ee5defb2fc, 0x78a5636f43172f60, 0x84c87814a1f0ab72, 0x8cc702081a6439ec,
    0x90befffa23631e28, 0xa4506cebde82bde9, 0xbef9a3f7b2c67915, 0xc67178f2e372532b,
    0xca273eceea26619c, 0xd186b8c721c0c207, 0xeada7dd6cde0eb1e, 0xf57d4f7fee6ed178,
    0x06f067aa72176fba, 0x0a637dc5a2c898a6, 0x113f9804bef90dae, 0x1b710b35131c471b,
    0x28db77f523047d84, 0x32caab7b40c72493, 0x3c9ebe0a15c9bebc, 0x431d67c49c100d4c,
    0x4cc5d4becb3e42b6, 0x597f299cfc657e2a, 0x5fcb6fab3ad6faec, 0x6c44198c4a475817,
  ];

  static String sha256Hex(List<int> data) =>
      sha256(data).map((b) => b.toRadixString(16).padLeft(2, '0')).join();

  static Uint8List sha256(List<int> input) {
    final len = input.length;
    final bitLen = len * 8;
    final padLen = ((len + 9 + 63) ~/ 64) * 64;
    final buf = Uint8List(padLen);
    buf.setRange(0, len, input);
    buf[len] = 0x80;
    final view = ByteData.sublistView(buf);
    view.setUint32(padLen - 8, (bitLen ~/ 0x100000000) & 0xffffffff);
    view.setUint32(padLen - 4, bitLen & 0xffffffff);
    var h0 = 0x6a09e667, h1 = 0xbb67ae85, h2 = 0x3c6ef372, h3 = 0xa54ff53a;
    var h4 = 0x510e527f, h5 = 0x9b05688c, h6 = 0x1f83d9ab, h7 = 0x5be0cd19;
    final w = Uint32List(64);
    int rotr(int x, int n) => ((x >>> n) | (x << (32 - n))) & 0xffffffff;
    for (var offset = 0; offset < padLen; offset += 64) {
      for (var i = 0; i < 16; i++) {
        w[i] = view.getUint32(offset + i * 4);
      }
      for (var i = 16; i < 64; i++) {
        final s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
        final s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
        w[i] = (w[i - 16] + s0 + w[i - 7] + s1) & 0xffffffff;
      }
      var a = h0, b = h1, c = h2, d = h3, e = h4, f = h5, g = h6, h = h7;
      for (var i = 0; i < 64; i++) {
        final s1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
        final ch = (e & f) ^ ((~e & 0xffffffff) & g);
        final t1 = (h + s1 + ch + _sha256K[i] + w[i]) & 0xffffffff;
        final s0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
        final maj = (a & b) ^ (a & c) ^ (b & c);
        final t2 = (s0 + maj) & 0xffffffff;
        h = g; g = f; f = e; e = (d + t1) & 0xffffffff;
        d = c; c = b; b = a; a = (t1 + t2) & 0xffffffff;
      }
      h0 = (h0 + a) & 0xffffffff; h1 = (h1 + b) & 0xffffffff;
      h2 = (h2 + c) & 0xffffffff; h3 = (h3 + d) & 0xffffffff;
      h4 = (h4 + e) & 0xffffffff; h5 = (h5 + f) & 0xffffffff;
      h6 = (h6 + g) & 0xffffffff; h7 = (h7 + h) & 0xffffffff;
    }
    final out = Uint8List(32);
    final outView = ByteData.sublistView(out);
    for (var i = 0; i < 8; i++) {
      outView.setUint32(i * 4, [h0, h1, h2, h3, h4, h5, h6, h7][i]);
    }
    return out;
  }

  static Uint8List sha512(List<int> input) {
    final len = input.length;
    final bitLen = len * 8;
    final padLen = ((len + 17 + 127) ~/ 128) * 128;
    final buf = Uint8List(padLen);
    buf.setRange(0, len, input);
    buf[len] = 0x80;
    final view = ByteData.sublistView(buf);
    view.setUint64(padLen - 8, bitLen);
    var h0 = 0x6a09e667f3bcc908, h1 = 0xbb67ae8584caa73b;
    var h2 = 0x3c6ef372fe94f82b, h3 = 0xa54ff53a5f1d36f1;
    var h4 = 0x510e527fade682d1, h5 = 0x9b05688c2b3e6c1f;
    var h6 = 0x1f83d9abfb41bd6b, h7 = 0x5be0cd19137e2179;
    final w = Uint64List(80);
    int rotr(int x, int n) => (x >>> n) | (x << (64 - n));
    for (var offset = 0; offset < padLen; offset += 128) {
      for (var i = 0; i < 16; i++) {
        w[i] = view.getUint64(offset + i * 8);
      }
      for (var i = 16; i < 80; i++) {
        final s0 = rotr(w[i - 15], 1) ^ rotr(w[i - 15], 8) ^ (w[i - 15] >>> 7);
        final s1 = rotr(w[i - 2], 19) ^ rotr(w[i - 2], 61) ^ (w[i - 2] >>> 6);
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
      }
      var a = h0, b = h1, c = h2, d = h3, e = h4, f = h5, g = h6, h = h7;
      for (var i = 0; i < 80; i++) {
        final s1 = rotr(e, 14) ^ rotr(e, 18) ^ rotr(e, 41);
        final ch = (e & f) ^ ((~e) & g);
        final t1 = h + s1 + ch + _sha512K[i] + w[i];
        final s0 = rotr(a, 28) ^ rotr(a, 34) ^ rotr(a, 39);
        final maj = (a & b) ^ (a & c) ^ (b & c);
        final t2 = s0 + maj;
        h = g; g = f; f = e; e = d + t1;
        d = c; c = b; b = a; a = t1 + t2;
      }
      h0 += a; h1 += b; h2 += c; h3 += d;
      h4 += e; h5 += f; h6 += g; h7 += h;
    }
    final out = Uint8List(64);
    final outView = ByteData.sublistView(out);
    for (var i = 0; i < 8; i++) {
      outView.setUint64(i * 8, [h0, h1, h2, h3, h4, h5, h6, h7][i]);
    }
    return out;
  }

  static BigInt _fromLe(List<int> bytes) {
    var result = BigInt.zero;
    for (var i = bytes.length - 1; i >= 0; i--) {
      result = (result << 8) | BigInt.from(bytes[i]);
    }
    return result;
  }

  static BigInt? _recoverX(BigInt y, int sign) {
    if (y >= _p) return null;
    final y2 = (y * y) % _p;
    final u = (y2 - BigInt.one) % _p;
    final v = (_d * y2 + BigInt.one) % _p;
    final x2 = (u * v.modInverse(_p)) % _p;
    if (x2 == BigInt.zero) return sign != 0 ? null : BigInt.zero;
    var x = x2.modPow((_p + BigInt.from(3)) ~/ BigInt.from(8), _p);
    if ((x * x - x2) % _p != BigInt.zero) {
      x = (x * _i) % _p;
    }
    if ((x * x - x2) % _p != BigInt.zero) return null;
    if ((x.isOdd ? 1 : 0) != sign) x = _p - x;
    return x;
  }

  static List<BigInt>? _decodePoint(List<int> bytes) {
    if (bytes.length != 32) return null;
    final sign = (bytes[31] >> 7) & 1;
    final copy = List<int>.of(bytes);
    copy[31] &= 0x7f;
    final y = _fromLe(copy);
    final x = _recoverX(y, sign);
    if (x == null) return null;
    return [x, y, BigInt.one, (x * y) % _p];
  }

  static List<BigInt> _pointAdd(List<BigInt> p1, List<BigInt> p2) {
    final a = ((p1[1] - p1[0]) * (p2[1] - p2[0])) % _p;
    final b = ((p1[1] + p1[0]) * (p2[1] + p2[0])) % _p;
    final c = (BigInt.two * p1[3] * p2[3] * _d) % _p;
    final d = (BigInt.two * p1[2] * p2[2]) % _p;
    final e = (b - a) % _p;
    final f = (d - c) % _p;
    final g = (d + c) % _p;
    final h = (b + a) % _p;
    return [(e * f) % _p, (g * h) % _p, (f * g) % _p, (e * h) % _p];
  }

  static List<BigInt> _scalarMult(BigInt k, List<BigInt> point) {
    var result = [BigInt.zero, BigInt.one, BigInt.one, BigInt.zero];
    var addend = point;
    var s = k;
    while (s > BigInt.zero) {
      if (s.isOdd) result = _pointAdd(result, addend);
      addend = _pointAdd(addend, addend);
      s >>= 1;
    }
    return result;
  }

  static bool _pointEqual(List<BigInt> a, List<BigInt> b) {
    final x1 = (a[0] * b[2] - b[0] * a[2]) % _p;
    final y1 = (a[1] * b[2] - b[1] * a[2]) % _p;
    return x1 == BigInt.zero && y1 == BigInt.zero;
  }

  static Uint8List hexToBytes(String hex) {
    if (hex.length.isOdd || !RegExp(r'^[0-9a-fA-F]+$').hasMatch(hex)) {
      throw const FormatException('Invalid hex string');
    }
    final out = Uint8List(hex.length ~/ 2);
    for (var i = 0; i < out.length; i++) {
      out[i] = int.parse(hex.substring(i * 2, i * 2 + 2), radix: 16);
    }
    return out;
  }

  static bool verifyEd25519({
    required List<int> publicKey,
    required List<int> message,
    required List<int> signature,
  }) {
    if (publicKey.length != 32 || signature.length != 64) return false;
    final aPoint = _decodePoint(publicKey);
    final rBytes = signature.sublist(0, 32);
    final rPoint = _decodePoint(rBytes);
    final s = _fromLe(signature.sublist(32, 64));
    if (aPoint == null || rPoint == null || s >= _l) return false;
    final hashInput = Uint8List(64 + message.length);
    hashInput.setRange(0, 32, rBytes);
    hashInput.setRange(32, 64, publicKey);
    hashInput.setRange(64, hashInput.length, message);
    final k = _fromLe(sha512(hashInput)) % _l;
    final base = [_gx, _gy, BigInt.one, (_gx * _gy) % _p];
    final lhs = _scalarMult(s, base);
    final rhs = _pointAdd(rPoint, _scalarMult(k, aPoint));
    return _pointEqual(lhs, rhs);
  }
}
