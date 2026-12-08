// Runs against a real backend when MESHPOOL_LAUNCH_URL is set (testkit/dev_app.sh prints one). Skipped otherwise by
// returning early, so the plain `flutter test` stays offline.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:meshpool_ui/app_controller.dart';

void main() {
  final url = Platform.environment['MESHPOOL_LAUNCH_URL'];
  test('handshake, list, new chat, send and stream against the real backend', () async {
    if (url == null) return;
    final app = await AppController.connect(Uri.parse(url));
    expect(app.t('onb.choose_what_meshpool_runs_on'), isNot('onb.choose_what_meshpool_runs_on'));
    await app.refreshChats();
    expect(app.error, isNull);
    await app.newChat();
    expect(app.current, isNotNull);
    await app.send('Say hello in one short line.');
    final st = app.current!;
    for (var i = 0; i < 100 && !(st.items.any((x) => x.runtimeType.toString() == 'AssistantMsg' && !st.busy)); i++) {
      await Future<void>.delayed(const Duration(milliseconds: 200));
    }
    // ignore: avoid_print
    print('items: ${st.items.map((e) => e.runtimeType).toList()} state=${st.state}');
    expect(st.items.whereType<Object>().length, greaterThan(1));
    app.dispose();
  }, timeout: const Timeout(Duration(seconds: 60)));
}
