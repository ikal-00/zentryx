import 'package:flutter/cupertino.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:zentryx_mobile/main.dart' as app;

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  const code = String.fromEnvironment('TEST_SHIFT_CODE');
  testWidgets('driver starts a shift, receives assigned bus and signs out', (tester) async {
    Future<void> waitFor(Finder finder) async {
      for (var i = 0; i < 70; i++) {
        await tester.pump(const Duration(milliseconds: 200));
        if (finder.evaluate().isNotEmpty) return;
      }
      fail('Control no disponible: $finder');
    }
    Future<void> tap(Finder finder) async {
      await waitFor(finder);
      await tester.ensureVisible(finder);
      await tester.pump(const Duration(milliseconds: 400));
      await tester.tap(finder);
      await tester.pump(const Duration(milliseconds: 650));
    }

    app.main();
    await tap(find.text('Modo conductor'));
    final fields = find.byType(CupertinoTextField);
    await tester.enterText(fields.first, 'MX2026');
    await tester.enterText(fields.last, code);
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await waitFor(find.text('Finalizar turno'));
    await waitFor(find.byKey(const ValueKey('unit-demo-03')));
    expect(find.byKey(const ValueKey('unit-demo-01')), findsNothing);
    await tester.pump(const Duration(seconds: 5));
    await tap(find.text('Finalizar turno'));
    await tap(find.text('Finalizar'));
    await waitFor(find.text('Ver mapa y unidades'));
  }, skip: code.isEmpty);
}
