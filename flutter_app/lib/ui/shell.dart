import 'package:material_ui/material_ui.dart';

import '../app_controller.dart';
import 'chat_view.dart';

/// Sidebar of chats and the open chat beside it. Home, projects, settings and the rest follow, screen by screen.
class Shell extends StatefulWidget {
  const Shell({super.key, required this.app});
  final AppController app;
  @override
  State<Shell> createState() => _ShellState();
}

class _ShellState extends State<Shell> {
  @override
  void initState() {
    super.initState();
    widget.app.refreshChats();
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: widget.app,
      builder: (context, _) {
        final app = widget.app;
        final t = app.t;
        return Scaffold(
          body: Row(children: [
            Container(
              width: 280,
              color: Theme.of(context).colorScheme.surfaceContainerLow,
              child: Column(children: [
                Padding(
                  padding: const EdgeInsets.all(12),
                  child: SizedBox(
                    width: double.infinity,
                    child: FilledButton.icon(onPressed: app.newChat, icon: const Icon(Icons.add), label: Text(t('nav.new', null, 'New chat'))),
                  ),
                ),
                if (app.error != null) Padding(padding: const EdgeInsets.all(12), child: Text(app.error!, style: TextStyle(color: Theme.of(context).colorScheme.error))),
                Expanded(
                  child: ListView(children: [
                    for (final c in app.chats)
                      ListTile(
                        dense: true,
                        selected: app.current?.id == c.id,
                        title: Text(c.title, maxLines: 1, overflow: TextOverflow.ellipsis),
                        trailing: c.busy ? const SizedBox(width: 12, height: 12, child: CircularProgressIndicator(strokeWidth: 2)) : null,
                        onTap: () => app.open(c.id),
                      ),
                  ]),
                ),
              ]),
            ),
            const VerticalDivider(width: 1),
            Expanded(child: ChatView(app: app)),
          ]),
        );
      },
    );
  }
}
