/// A chat's transcript, built from the backend's event stream. Pure Dart: no Flutter, easy to test.
sealed class Item {
  const Item();
}

class UserMsg extends Item {
  const UserMsg(this.text, {this.steer = false});
  final String text;
  final bool steer;
}

class AssistantMsg extends Item {
  const AssistantMsg(this.text, {this.live = false});
  final String text;
  final bool live; // still streaming
}

class ToolStep extends Item {
  const ToolStep({required this.id, required this.name, this.summary = '', this.output = '', this.done = false, this.ok = true});
  final String id;
  final String name;
  final String summary;
  final String output;
  final bool done;
  final bool ok;

  ToolStep copyWith({String? output, bool? done, bool? ok}) =>
      ToolStep(id: id, name: name, summary: summary, output: output ?? this.output, done: done ?? this.done, ok: ok ?? this.ok);
}

class ApprovalOption {
  const ApprovalOption(this.id, this.kind, this.label);
  final String id;
  final String kind;
  final String label;
}

class Approval extends Item {
  const Approval({required this.id, required this.title, required this.options, this.open = true});
  final String id;
  final String title;
  final List<ApprovalOption> options;
  final bool open;
  Approval closed() => Approval(id: id, title: title, options: options, open: false);
}

class Question extends Item {
  const Question({required this.id, required this.text, this.open = true});
  final String id;
  final String text;
  final bool open;
}

class Notice extends Item {
  const Notice(this.text, {this.error = false, this.again = false});
  final String text;
  final bool error;
  /// The server says Try again / Resume can continue this turn (POST /retry).
  final bool again;
}

class ChatState {
  ChatState({this.id = '', this.title = 'New chat', this.state = 'idle'});
  String id;
  String title;
  String state;
  int? epoch; // changes only on Undo or Rewind: then the list is rebuilt
  int total = 0; // events seen: the `since` for the next read
  final List<Item> items = [];
  /// The working line: what the agent is doing now, or the server's connection status. Not an error.
  String status = '';

  bool get busy => state == 'working' || state == 'starting' || state == 'waiting';

  /// Folds a chat view (`/api/agent/<id>?since=` or one SSE message) into the transcript.
  /// Returns false when the server's epoch changed (Undo or Rewind): the caller must [reset] and read from 0.
  bool applyView(Map<String, dynamic> v) {
    final ep = v['epoch'];
    if (ep is int) {
      if (epoch != null && epoch != ep) return false;
      epoch = ep;
    }
    id = (v['id'] as String?) ?? id;
    title = (v['title'] as String?) ?? title;
    state = (v['state'] as String?) ?? state;
    for (final e in (v['events'] as List? ?? const [])) {
      if (e is Map<String, dynamic>) applyEvent(e);
    }
    final t = v['total'];
    if (t is int) total = t;
    return true;
  }

  void reset() {
    items.clear();
    total = 0;
    epoch = null;
    status = '';
  }

  void _endLive() {
    if (items.isNotEmpty && items.last is AssistantMsg && (items.last as AssistantMsg).live) {
      final a = items.last as AssistantMsg;
      items[items.length - 1] = AssistantMsg(a.text);
    }
  }

  void applyEvent(Map<String, dynamic> e) {
    switch (e['type']) {
      case 'user':
        _endLive();
        items.add(UserMsg((e['text'] ?? '').toString(), steer: e['steer'] == true));
      case 'text_delta':
        final d = (e['text'] ?? '').toString();
        if (items.isNotEmpty && items.last is AssistantMsg && (items.last as AssistantMsg).live) {
          items[items.length - 1] = AssistantMsg((items.last as AssistantMsg).text + d, live: true);
        } else {
          items.add(AssistantMsg(d, live: true));
        }
      case 'stream_reset':
        if (items.isNotEmpty && items.last is AssistantMsg && (items.last as AssistantMsg).live) items.removeLast();
      case 'assistant':
        final text = (e['text'] ?? '').toString();
        if (items.isNotEmpty && items.last is AssistantMsg && (items.last as AssistantMsg).live) {
          if (text.trim().isEmpty) {
            items.removeLast();
          } else {
            items[items.length - 1] = AssistantMsg(text);
          }
        } else if (text.trim().isNotEmpty) {
          items.add(AssistantMsg(text));
        }
      case 'tool_start':
        _endLive();
        items.add(ToolStep(id: '${e['id']}', name: (e['name'] ?? '').toString(), summary: _summary(e)));
      case 'tool_output':
        _tool('${e['id']}', (t) => t.copyWith(output: _tail(t.output + (e['text'] ?? '').toString())));
      case 'tool_end':
        _tool('${e['id']}', (t) => t.copyWith(done: true, ok: e['ok'] == true, output: (e['output'] ?? t.output).toString()));
      case 'approval':
        _endLive();
        final opts = [
          for (final o in (e['options'] as List? ?? const []))
            if (o is Map) ApprovalOption('${o['id']}', '${o['kind']}', '${o['label'] ?? ''}'),
        ];
        items.add(Approval(
          id: '${e['id']}',
          title: (e['title'] ?? 'Allow this?').toString(),
          options: opts.isNotEmpty
              ? opts
              : const [ApprovalOption('yes', 'allow_once', 'Allow just this'), ApprovalOption('no', 'reject_once', 'Deny')],
        ));
      case 'approval_done':
        for (var i = 0; i < items.length; i++) {
          final it = items[i];
          if (it is Approval && it.id == '${e['id']}') items[i] = it.closed();
        }
      case 'question':
        _endLive();
        items.add(Question(id: '${e['id']}', text: (e['text'] ?? e['question'] ?? '').toString()));
      case 'question_done':
        for (var i = 0; i < items.length; i++) {
          final it = items[i];
          if (it is Question && it.id == '${e['id']}') items[i] = Question(id: it.id, text: it.text, open: false);
        }
      case 'error':
        _endLive();
        items.add(Notice((e['text'] ?? 'Something went wrong.').toString(), error: true, again: e['again'] == true));
      case 'interrupted':
        _endLive();
        items.add(const Notice('Stopped.'));
      case 'status':
        status = (e['text'] ?? '').toString();
      case 'turn_end':
        status = '';
        _endLive();
    }
  }

  void _tool(String id, ToolStep Function(ToolStep) f) {
    for (var i = items.length - 1; i >= 0; i--) {
      final it = items[i];
      if (it is ToolStep && it.id == id) {
        items[i] = f(it);
        return;
      }
    }
  }

  static String _tail(String s) {
    final lines = s.split('\n');
    return lines.length > 30 ? lines.sublist(lines.length - 30).join('\n') : s;
  }

  static String _summary(Map<String, dynamic> e) {
    final a = e['args'] ?? e['input'];
    if (a is Map) {
      for (final k in ['command', 'path', 'file_path', 'url', 'query']) {
        if (a[k] is String && (a[k] as String).isNotEmpty) return a[k] as String;
      }
    }
    return '';
  }
}
