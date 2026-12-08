import 'dart:convert';

import 'package:http/http.dart' as http;

/// What the backend hands a native client at launch: the API token and the UI language.
class Session {
  const Session({required this.baseUrl, required this.token, required this.lang});
  final Uri baseUrl;
  final String token;
  final String lang;
  bool get rtl => lang == 'ar';
}

class HandshakeException implements Exception {
  HandshakeException(this.message);
  final String message;
  @override
  String toString() => message;
}

final _tokenRx = RegExp(r'window\.MP\s*=\s*\{\s*token:\s*"([^"]+)"');
final _langRx = RegExp(r'<html[^>]*\slang="(\w+)"');

/// Reads the token out of the page the backend serves for a one-time launch URL
/// (`http://127.0.0.1:PORT/?k=KEY`). The backend already puts the token in that page for its own
/// window, so the native client needs no backend change and no new way in.
Session parseLaunchPage(Uri url, String html) {
  final t = _tokenRx.firstMatch(html);
  if (t == null) {
    throw HandshakeException('The app did not hand over a session. Start meshpool again.');
  }
  final l = _langRx.firstMatch(html);
  return Session(baseUrl: Uri(scheme: url.scheme, host: url.host, port: url.port), token: t.group(1)!, lang: l?.group(1) ?? 'en');
}

Future<Session> handshake(Uri launchUrl, {http.Client? client}) async {
  final c = client ?? http.Client();
  try {
    final r = await c.get(launchUrl);
    if (r.statusCode != 200) {
      throw HandshakeException('The app did not answer (${r.statusCode}).');
    }
    return parseLaunchPage(launchUrl, utf8.decode(r.bodyBytes));
  } on http.ClientException catch (e) {
    throw HandshakeException('Cannot reach the meshpool service: ${e.message}');
  } finally {
    if (client == null) c.close();
  }
}
