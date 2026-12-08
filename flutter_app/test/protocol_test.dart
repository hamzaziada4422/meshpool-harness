import 'package:flutter_test/flutter_test.dart';
import 'package:meshpool_ui/api/client.dart';
import 'package:meshpool_ui/app_controller.dart';
import 'package:meshpool_ui/api/handshake.dart';
import 'package:meshpool_ui/chat/chat_model.dart';
import 'package:meshpool_ui/strings.dart';

void main() {
  test('handshake reads token and language from the launch page', () {
    const html = '<html lang="ar" dir="rtl"><script nonce="x">window.MP = {token: "abc_123", desktop: true};</script>';
    final s = parseLaunchPage(Uri.parse('http://127.0.0.1:8765/?k=zz'), html);
    expect(s.token, 'abc_123');
    expect(s.lang, 'ar');
    expect(s.rtl, isTrue);
    expect(s.baseUrl.toString(), 'http://127.0.0.1:8765');
  });

  test('handshake fails clearly without a token', () {
    expect(() => parseLaunchPage(Uri.parse('http://127.0.0.1:1/'), '<html></html>'), throwsA(isA<HandshakeException>()));
  });

  test('SSE parser yields data blocks and stops at end', () async {
    final chunks = Stream.fromIterable(['retry: 1500\n\ndata: {"a":1}\n\nda', 'ta: {"a":2}\n\nevent: end\ndata: {}\n\ndata: {"a":3}\n\n']);
    final out = await parseSse(chunks).toList();
    expect(out.map((e) => e['a']), [1, 2]);
  });

  test('chat state folds streamed text, tools and approvals', () {
    final c = ChatState();
    c.applyView({'id': 'c1', 'title': 'T', 'state': 'working', 'total': 6, 'events': [
      {'type': 'user', 'text': 'hi'},
      {'type': 'text_delta', 'text': 'Hel'},
      {'type': 'text_delta', 'text': 'lo'},
      {'type': 'assistant', 'text': 'Hello there'},
      {'type': 'tool_start', 'id': 7, 'name': 'bash', 'args': {'command': 'ls'}},
      {'type': 'approval', 'id': 'a1', 'title': 'Run ls?'},
    ]});
    expect(c.total, 6);
    expect(c.busy, isTrue);
    expect((c.items[1] as AssistantMsg).text, 'Hello there');
    expect((c.items[1] as AssistantMsg).live, isFalse);
    expect((c.items[2] as ToolStep).summary, 'ls');
    expect((c.items[3] as Approval).options.length, 2);
    c.applyEvent({'type': 'tool_end', 'id': 7, 'ok': true, 'output': 'a\nb'});
    c.applyEvent({'type': 'approval_done', 'id': 'a1'});
    expect((c.items[2] as ToolStep).done, isTrue);
    expect((c.items[3] as Approval).open, isFalse);
  });

  test('strings fall back to English then the key and fill variables', () {
    final t = Strings(lang: 'ar', cur: {'a': 'أ {n}'}, en: {'b': 'B'});
    expect(t('a', {'n': 3}), 'أ 3');
    expect(t('b'), 'B');
    expect(t('zzz'), 'zzz');
    expect(t.rtl, isTrue);
  });

  test('reconnect backoff follows the contract', () {
    expect(AppController.sseBackoff(2), const Duration(milliseconds: 1200));
    expect(AppController.pollBackoff(0), const Duration(milliseconds: 500));
    expect(AppController.pollBackoff(3), const Duration(milliseconds: 4000));
    expect(AppController.pollBackoff(30), const Duration(seconds: 15));
  });

  test('status events set the working line and the turn end clears it', () {
    final c = ChatState();
    c.applyEvent({'type': 'status', 'text': 'Connection lost. Waiting for it to come back...'});
    expect(c.status, startsWith('Connection lost'));
    expect(c.items, isEmpty);
    c.applyEvent({'type': 'turn_end'});
    expect(c.status, '');
  });

  test('an error with again offers retry and earlier messages stay; an epoch change rebuilds', () {
    final c = ChatState();
    expect(c.applyView({'epoch': 0, 'total': 2, 'events': [{'type': 'user', 'text': 'a'}, {'type': 'error', 'text': 'Connection lost', 'again': true}]}), isTrue);
    expect((c.items[1] as Notice).again, isTrue);
    expect(c.applyView({'epoch': 0, 'total': 3, 'events': [{'type': 'assistant', 'text': 'resumed'}]}), isTrue);
    expect(c.items.length, 3);
    expect(c.applyView({'epoch': 1, 'events': []}), isFalse);
    c.reset();
    expect(c.items, isEmpty);
  });
}
