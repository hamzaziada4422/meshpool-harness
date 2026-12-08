import 'package:flutter_test/flutter_test.dart';
import 'package:meshpool_ui/main.dart';

void main() {
  testWidgets('without a launch address the window says so', (tester) async {
    await tester.pumpWidget(const MeshpoolApp());
    expect(find.textContaining('No launch address'), findsOneWidget);
  });
}
