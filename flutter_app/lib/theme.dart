import 'package:material_ui/material_ui.dart';

/// Colours from app/meshpool_harness/ui/brand/tokens.css (light and dark), so the two front ends match.
class Tok {
  const Tok({required this.bg, required this.side, required this.surface, required this.ink, required this.ink2, required this.ink3, required this.line});
  final Color bg, side, surface, ink, ink2, ink3, line;
  static const light = Tok(
      bg: Color(0xFFFBFBFB), side: Color(0xFFF3F3F3), surface: Color(0xFFFFFFFF), ink: Color(0xFF171717),
      ink2: Color(0xFF454545), ink3: Color(0xFF686868), line: Color(0xFFE0E0E0));
  static const dark = Tok(
      bg: Color(0xFF141415), side: Color(0xFF0F0F10), surface: Color(0xFF19191B), ink: Color(0xFFEDEDED),
      ink2: Color(0xFFA1A1A6), ink3: Color(0xFF8E8E94), line: Color(0x14EDEDED));
}

const poolBlue = Color(0xFF2B6FE0);

ThemeData meshpoolTheme(Brightness b) {
  final t = b == Brightness.dark ? Tok.dark : Tok.light;
  return ThemeData(
    brightness: b,
    useMaterial3: true,
    colorScheme: ColorScheme.fromSeed(seedColor: poolBlue, brightness: b).copyWith(surface: t.surface),
    scaffoldBackgroundColor: t.bg,
    dividerColor: t.line,
    textTheme: (b == Brightness.dark ? Typography.material2021().white : Typography.material2021().black)
        .apply(bodyColor: t.ink, displayColor: t.ink),
  );
}
