import 'package:material_ui/material_ui.dart';

import '../app_controller.dart';
import '../chat/chat_model.dart';

class ChatView extends StatefulWidget {
  const ChatView({super.key, required this.app});
  final AppController app;
  @override
  State<ChatView> createState() => _ChatViewState();
}

class _ChatViewState extends State<ChatView> {
  final _text = TextEditingController();
  final _scroll = ScrollController();

  @override
  void dispose() {
    _text.dispose();
    _scroll.dispose();
    super.dispose();
  }

  void _submit() {
    final v = _text.text;
    if (v.trim().isEmpty) return;
    _text.clear();
    widget.app.send(v);
  }

  @override
  Widget build(BuildContext context) {
    final app = widget.app;
    final st = app.current;
    final t = app.t;
    if (st == null) {
      return Center(child: Text(t('home.hello', null, 'What are we working on?'), style: Theme.of(context).textTheme.headlineSmall));
    }
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scroll.hasClients) _scroll.jumpTo(_scroll.position.maxScrollExtent);
    });
    return Column(children: [
      Expanded(
        child: ListView.builder(
          controller: _scroll,
          padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 16),
          itemCount: st.items.length,
          itemBuilder: (_, i) => Align(
            alignment: Alignment.topCenter,
            child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 760), child: _ItemView(item: st.items[i], app: app)),
          ),
        ),
      ),
      if (app.reconnecting || st.status.isNotEmpty)
        Padding(
          padding: const EdgeInsets.only(bottom: 8),
          child: Text(app.reconnecting ? t('chat.reconnecting', null, 'Reconnecting') : st.status, style: Theme.of(context).textTheme.bodySmall),
        ),
      Padding(
        padding: const EdgeInsets.fromLTRB(24, 0, 24, 16),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 760),
          child: Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
            Expanded(
              child: TextField(
                controller: _text,
                minLines: 1,
                maxLines: 8,
                textInputAction: TextInputAction.newline,
                decoration: InputDecoration(hintText: t('composer.placeholder', null, 'Message meshpool'), border: const OutlineInputBorder()),
                onSubmitted: (_) => _submit(),
              ),
            ),
            const SizedBox(width: 8),
            if (st.busy) IconButton.filledTonal(onPressed: app.stopTurn, icon: const Icon(Icons.stop), tooltip: t('chat.stop', null, 'Stop')),
            IconButton.filled(onPressed: _submit, icon: const Icon(Icons.arrow_upward), tooltip: t('chat.send', null, 'Send')),
          ]),
        ),
      ),
    ]);
  }
}

class _ItemView extends StatelessWidget {
  const _ItemView({required this.item, required this.app});
  final Item item;
  final AppController app;

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    final tx = Theme.of(context).textTheme;
    switch (item) {
      case UserMsg m:
        return Align(
          alignment: AlignmentDirectional.centerEnd,
          child: Container(
            margin: const EdgeInsets.symmetric(vertical: 6),
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
            decoration: BoxDecoration(color: cs.surfaceContainerHighest, borderRadius: BorderRadius.circular(14)),
            child: SelectableText(m.text),
          ),
        );
      case AssistantMsg m:
        return Padding(padding: const EdgeInsets.symmetric(vertical: 6), child: SelectableText(m.text + (m.live ? ' ▍' : ''), style: tx.bodyLarge));
      case ToolStep s:
        return Padding(
          padding: const EdgeInsets.symmetric(vertical: 2),
          child: ExpansionTile(
            dense: true,
            tilePadding: EdgeInsets.zero,
            leading: Icon(s.done ? (s.ok ? Icons.check_circle_outline : Icons.error_outline) : Icons.autorenew, size: 18, color: s.ok ? cs.primary : cs.error),
            title: Text(s.name, style: tx.bodyMedium),
            subtitle: s.summary.isEmpty ? null : Text(s.summary, maxLines: 1, overflow: TextOverflow.ellipsis),
            children: [if (s.output.isNotEmpty) Align(alignment: AlignmentDirectional.centerStart, child: SelectableText(s.output, style: const TextStyle(fontFamily: 'monospace', fontSize: 12)))],
          ),
        );
      case Approval a:
        return Card(
          margin: const EdgeInsets.symmetric(vertical: 8),
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(a.title, style: tx.titleSmall),
              const SizedBox(height: 10),
              if (a.open)
                Wrap(spacing: 8, runSpacing: 8, children: [
                  for (final o in a.options)
                    o.kind == 'allow_once' || o.id == 'yes'
                        ? FilledButton(onPressed: () => app.answerApproval(a, o), child: Text(o.label))
                        : OutlinedButton(onPressed: () => app.answerApproval(a, o), child: Text(o.label)),
                ])
              else
                Text('Answered', style: tx.bodySmall),
            ]),
          ),
        );
      case Question q:
        return Card(margin: const EdgeInsets.symmetric(vertical: 8), child: Padding(padding: const EdgeInsets.all(14), child: Text(q.text)));
      case Notice n:
        return Padding(
          padding: const EdgeInsets.symmetric(vertical: 6),
          child: Row(children: [
            Expanded(child: Text(n.text, style: TextStyle(color: n.error ? cs.error : null))),
            if (n.again) TextButton(onPressed: app.retry, child: Text(app.t('chat.try_again', null, 'Try again'))),
          ]),
        );
    }
  }
}
