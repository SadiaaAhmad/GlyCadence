import 'package:flutter_test/flutter_test.dart';
import 'package:glycadence_mobile/main.dart';

void main() {
  testWidgets('GlyCadenceApp renders splash screen', (WidgetTester tester) async {
    await tester.pumpWidget(const GlyCadenceApp());
    expect(find.text('Your daily diabetes companion'), findsOneWidget);
    await tester.pump(const Duration(seconds: 2));
  });
}
