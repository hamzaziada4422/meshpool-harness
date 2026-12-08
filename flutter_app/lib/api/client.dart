import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import 'handshake.dart';

class ApiException implements Exception {
  ApiException(this.status, this.message);
  final int status;
  final String message;
  @override
  String toString() => message;
}

/// One typed door to the Python backend's local API. Every call carries the per-launch token.
class MeshpoolClient {
  MeshpoolClient(this.session, {http.Client? client}) : _http = client ?? http.Client();
  final Session session;
  final http.Client _http;

  Uri _u(String path, [Map<String, String>? q]) =>
      session.baseUrl.replace(path: path, queryParameters: q);

  Map<String, String> get _headers => {'X-Meshpool-Token': session.token};

  Future<dynamic> getJson(String path, {Map<String, String>? query}) async {
    final r = await _http.get(_u(path, query), headers: _headers);
    return _decode(r);
  }

  Future<dynamic> postJson(String path, [Object? body, Map<String, String>? chat]) async {
    final r = await _http.post(_u(path),
        headers: {..._headers, ...?chat, 'Content-Type': 'application/json'}, body: jsonEncode(body ?? {}));
    return _decode(r);
  }

  dynamic _decode(http.Response r) {
    dynamic data;
    try {
      data = r.body.isEmpty ? null : jsonDecode(utf8.decode(r.bodyBytes));
    } on FormatException {
      data = null;
    }
    if (r.statusCode >= 400) {
      final msg = data is Map && data['error'] is String ? data['error'] as String : 'Request failed (${r.statusCode}).';
      throw ApiException(r.statusCode, msg);
    }
    return data;
  }

  /// Strings the web UI uses, so both front ends share one translation file while they coexist.
  Future<Map<String, String>> strings(String lang) async {
    final r = await _http.get(_u('/strings/$lang.json'));
    final m = jsonDecode(utf8.decode(r.bodyBytes)) as Map<String, dynamic>;
    return {for (final e in m.entries) if (e.value is String) e.key: e.value as String};
  }

  Future<List<ChatRow>> chats({int limit = 100}) async {
    final d = await getJson('/api/agent', query: {'limit': '$limit'}) as Map;
    return [for (final s in (d['sessions'] as List)) ChatRow.fromJson(s as Map<String, dynamic>)];
  }

  Future<String> createChat({String? workdir, String? projectId}) async {
    final d = await postJson('/api/agent', {
      'workdir': ?workdir,
      'project_id': ?projectId,
    }) as Map;
    return d['id'] as String;
  }

  Future<Map<String, dynamic>> chatView(String id, {int since = 0}) async =>
      (await getJson('/api/agent/$id', query: {'since': '$since'})) as Map<String, dynamic>;

  Future<void> send(String id, String text) => postJson('/api/agent/$id/send', {'text': text});
  Future<void> stop(String id) => postJson('/api/agent/$id/stop');

  /// Answers an approval card. `decision` is one of the option kinds the card offers.
  Future<void> answer(String id, Map<String, dynamic> body) => postJson('/api/agent/$id/answer', body);

  /// Server-sent events for one chat: each item is a chat view with the events since [since].
  /// The stream ends when the chat is no longer working.
  Stream<Map<String, dynamic>> events(String id, {int since = 0}) async* {
    final req = http.Request('GET', _u('/api/agent/$id/events', {'t': session.token, 'since': '$since'}));
    final res = await _http.send(req);
    if (res.statusCode != 200) throw ApiException(res.statusCode, 'The live view is not available.');
    yield* parseSse(res.stream.transform(utf8.decoder));
  }
}

class ChatRow {
  const ChatRow({required this.id, required this.title, required this.state, required this.updated, this.projectId});
  final String id;
  final String title;
  final String state;
  final double updated;
  final String? projectId;
  bool get busy => state == 'working' || state == 'starting' || state == 'waiting';

  factory ChatRow.fromJson(Map<String, dynamic> j) => ChatRow(
        id: j['id'] as String,
        title: (j['title'] as String?) ?? 'New chat',
        state: (j['state'] as String?) ?? 'idle',
        updated: (j['updated'] as num?)?.toDouble() ?? 0,
        projectId: j['project_id'] as String?,
      );
}

/// Parses an SSE text stream into the JSON `data:` payloads. `event: end` closes the stream.
Stream<Map<String, dynamic>> parseSse(Stream<String> chunks) async* {
  var buf = '';
  await for (final c in chunks) {
    buf += c;
    int i;
    while ((i = buf.indexOf('\n\n')) >= 0) {
      final block = buf.substring(0, i);
      buf = buf.substring(i + 2);
      var event = 'message';
      final data = StringBuffer();
      for (final line in block.split('\n')) {
        if (line.startsWith('event:')) {
          event = line.substring(6).trim();
        } else if (line.startsWith('data:')) {
          data.write(line.substring(5).trimLeft());
        }
      }
      if (event == 'end') return;
      if (data.isEmpty) continue;
      final v = jsonDecode(data.toString());
      if (v is Map<String, dynamic>) yield v;
    }
  }
}
