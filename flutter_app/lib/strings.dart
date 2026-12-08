/// Looks a key up in the chosen language, then English, then returns the key. `{name}` is filled from [vars].
/// Same contract as the web UI's T(), and the same JSON files, fetched from the backend.
class Strings {
  Strings({required this.lang, Map<String, String>? cur, Map<String, String>? en})
      : _cur = cur ?? const {},
        _en = en ?? const {};
  final String lang;
  final Map<String, String> _cur;
  final Map<String, String> _en;
  bool get rtl => lang == 'ar';

  String call(String key, [Map<String, Object>? vars, String? fallback]) {
    var s = _cur[key] ?? _en[key] ?? fallback ?? key;
    if (vars != null) {
      s = s.replaceAllMapped(RegExp(r'\{(\w+)\}'), (m) => vars.containsKey(m[1]) ? '${vars[m[1]]}' : m[0]!);
    }
    return s;
  }
}
