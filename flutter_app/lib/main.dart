import 'dart:io';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_localizations/flutter_localizations.dart' hide GlobalMaterialLocalizations;

import 'app_controller.dart';
import 'theme.dart';
import 'ui/shell.dart';

/// The backend starts this app with the one-time launch address: `--launch-url=http://127.0.0.1:PORT/?k=KEY`
/// (or MESHPOOL_LAUNCH_URL). Without one, the app says so instead of showing a blank window.
void main(List<String> args) {
  var url = Platform.environment['MESHPOOL_LAUNCH_URL'];
  for (final a in args) {
    if (a.startsWith('--launch-url=')) url = a.substring('--launch-url='.length);
  }
  runApp(MeshpoolApp(launchUrl: url == null ? null : Uri.parse(url)));
}

class MeshpoolApp extends StatefulWidget {
  const MeshpoolApp({super.key, this.launchUrl, this.controller});
  final Uri? launchUrl;
  final Future<AppController>? controller; // tests inject one
  @override
  State<MeshpoolApp> createState() => _MeshpoolAppState();
}

class _MeshpoolAppState extends State<MeshpoolApp> {
  late final Future<AppController>? _ctl =
      widget.controller ?? (widget.launchUrl == null ? null : AppController.connect(widget.launchUrl!));

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<AppController>(
      future: _ctl,
      builder: (context, snap) {
        final ar = snap.data?.t.rtl ?? false;
        return MaterialApp(
          title: 'meshpool',
          debugShowCheckedModeBanner: false,
          theme: meshpoolTheme(Brightness.light),
          darkTheme: meshpoolTheme(Brightness.dark),
          locale: Locale(ar ? 'ar' : 'en'),
          supportedLocales: const [Locale('en'), Locale('ar')],
          localizationsDelegates: const [
            GlobalMaterialLocalizations.delegate,
            GlobalWidgetsLocalizations.delegate,
          ],
          home: _home(snap),
        );
      },
    );
  }

  Widget _home(AsyncSnapshot<AppController> snap) {
    if (_ctl == null) {
      return const Scaffold(body: Center(child: Text('Start meshpool to open this window. No launch address was given.')));
    }
    if (snap.hasError) return Scaffold(body: Center(child: Text('${snap.error}')));
    if (!snap.hasData) return const Scaffold(body: Center(child: CircularProgressIndicator()));
    return Shell(app: snap.data!);
  }
}
