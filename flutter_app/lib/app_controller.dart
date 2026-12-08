import 'dart:async';

import 'package:flutter/foundation.dart';

import 'api/client.dart';
import 'api/handshake.dart';
import 'chat/chat_model.dart';
import 'strings.dart';

/// App-wide state: the session, the chat list and the open chat. One ChangeNotifier keeps the first screens simple;
/// it splits per screen as the migration grows.
class AppController extends ChangeNotifier {
  AppController(this.client, this.t);
  final MeshpoolClient client;
  Strings t;

  List<ChatRow> chats = [];
  ChatState? current;
  String? error;
  StreamSubscription<Map<String, dynamic>>? _sub;
  Timer? _poll;

  static Future<AppController> connect(Uri launch) async {
    final s = await handshake(launch);
    final c = MeshpoolClient(s);
    final en = await c.strings('en');
    final cur = s.lang == 'en' ? en : await c.strings(s.lang);
    return AppController(c, Strings(lang: s.lang, cur: cur, en: en));
  }

  Future<void> refreshChats() async {
    try {
      chats = await client.chats();
      error = null;
    } on Object catch (e) {
      error = '$e';
    }
    notifyListeners();
  }

  Future<void> open(String id) async {
    await _stop();
    final st = ChatState(id: id);
    current = st;
    notifyListeners();
    try {
      await _apply(st, await client.chatView(id));
    } on Object catch (e) {
      st.items.add(Notice('$e', error: true));
    }
    notifyListeners();
    if (st.busy) _follow(st);
  }

  Future<void> newChat() async {
    final id = await client.createChat();
    await refreshChats();
    await open(id);
  }

  Future<void> send(String text) async {
    final st = current;
    if (st == null || text.trim().isEmpty) return;
    try {
      await client.send(st.id, text);
    } on Object catch (e) {
      st.items.add(Notice('$e', error: true));
      notifyListeners();
      return;
    }
    st.state = 'working';
    _follow(st);
    notifyListeners();
  }

  Future<void> stopTurn() async {
    final st = current;
    if (st != null) await client.stop(st.id);
  }

  Future<void> answerApproval(Approval a, ApprovalOption o) async {
    final st = current;
    if (st == null) return;
    await client.answer(st.id, {'id': a.id, 'decision': o.id, 'note': ''});
  }

  /// Folds a view in. If the epoch changed (Undo or Rewind) the list is rebuilt from the start; otherwise earlier
  /// messages are never dropped, whatever errors or resumes happened.
  Future<void> _apply(ChatState st, Map<String, dynamic> v) async {
    if (st.applyView(v)) return;
    st.reset();
    st.applyView(await client.chatView(st.id));
  }

  bool reconnecting = false;
  int _sseFails = 0;
  int _pollFails = 0;

  /// Delay before the next try after [fails] failures: SSE retries wait 0.6 s x n, polls min(15 s, 0.5 s x 2^n).
  static Duration sseBackoff(int fails) => Duration(milliseconds: 600 * fails);
  static Duration pollBackoff(int fails) {
    final ms = 500 * (1 << (fails > 5 ? 5 : fails));
    return Duration(milliseconds: ms > 15000 ? 15000 : ms);
  }

  /// Follows a chat: SSE first. On an error it polls once at once, retries SSE with backoff, and after 4 failed
  /// SSE tries polls only. It never re-sends a prompt; it asks for events after `total` and nothing else.
  void _follow(ChatState st) {
    _sub?.cancel();
    _poll?.cancel();
    _sseFails = 0;
    _openSse(st);
  }

  void _openSse(ChatState st) {
    _sub = client.events(st.id, since: st.total).listen((v) {
      if (current != st) return;
      _sseFails = 0;
      _setReconnecting(false);
      _apply(st, v);
      notifyListeners();
    }, onError: (_) async {
      if (current != st) return;
      _sseFails++;
      await _pollOnce(st);
      if (current != st || !st.busy) return _finish(st);
      if (_sseFails >= 4) {
        _pollLoop(st);
      } else {
        _poll = Timer(sseBackoff(_sseFails), () {
          if (current == st) _openSse(st);
        });
      }
    }, onDone: () {
      if (current == st) _finish(st);
    });
  }

  Future<bool> _pollOnce(ChatState st) async {
    try {
      await _apply(st, await client.chatView(st.id, since: st.total));
      _pollFails = 0;
      _setReconnecting(false);
      notifyListeners();
      return true;
    } on Object {
      _pollFails++;
      _setReconnecting(true);
      return false;
    }
  }

  void _pollLoop(ChatState st) {
    _poll?.cancel();
    _poll = Timer(pollBackoff(_pollFails), () async {
      if (current != st) return;
      await _pollOnce(st);
      if (current != st) return;
      if (_pollFails == 0 && !st.busy) {
        _finish(st);
      } else {
        _pollLoop(st);
      }
    });
  }

  void _setReconnecting(bool v) {
    if (reconnecting != v) {
      reconnecting = v;
      notifyListeners();
    }
  }

  /// "Try again": the server continues the same turn. The client never resends the message or rewinds.
  Future<void> retry() async {
    final st = current;
    if (st == null) return;
    await client.postJson('/api/agent/${st.id}/retry');
    st.state = 'working';
    _follow(st);
    notifyListeners();
  }

  Future<void> _finish(ChatState st) async {
    try {
      await _apply(st, await client.chatView(st.id, since: st.total));
    } on Object {
      // the next refresh shows it
    }
    await refreshChats();
  }

  Future<void> _stop() async {
    await _sub?.cancel();
    _poll?.cancel();
    _sub = null;
  }

  @override
  void dispose() {
    _stop();
    super.dispose();
  }
}
