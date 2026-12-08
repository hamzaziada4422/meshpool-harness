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
      st.applyView(await client.chatView(id));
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

  /// Streams the chat's events; falls back to polling when the stream cannot be opened.
  void _follow(ChatState st) {
    _sub?.cancel();
    _poll?.cancel();
    _sub = client.events(st.id, since: st.total).listen((v) {
      if (current != st) return;
      st.applyView(v);
      notifyListeners();
    }, onError: (_) => _startPolling(st), onDone: () {
      if (current == st) _finish(st);
    });
  }

  void _startPolling(ChatState st) {
    _poll?.cancel();
    _poll = Timer.periodic(const Duration(seconds: 1), (tm) async {
      if (current != st) return tm.cancel();
      try {
        st.applyView(await client.chatView(st.id, since: st.total));
        notifyListeners();
        if (!st.busy) {
          tm.cancel();
          _finish(st);
        }
      } on Object {
        // keep trying: the service may be restarting
      }
    });
  }

  Future<void> _finish(ChatState st) async {
    try {
      st.applyView(await client.chatView(st.id, since: st.total));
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
