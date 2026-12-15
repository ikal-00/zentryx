import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:zentryx_mobile/features/transit/presentation/widgets/transit_hud.dart';
import 'package:zentryx_mobile/main.dart' as app;

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('fleet demo with HTTP telemetry and manual station', (tester) async {
    // The map moves continuously, so wait for specific controls instead of settling.
    Future<void> waitFor(Finder finder) async {
      for (var attempt = 0; attempt < 100; attempt++) {
        await tester.pump(const Duration(milliseconds: 150));
        if (finder.evaluate().isNotEmpty) return;
      }
      fail('Missing control: $finder');
    }

    Future<void> tap(Finder finder) async {
      await waitFor(finder);
      await tester.ensureVisible(finder);
      await tester.pump(const Duration(milliseconds: 500));
      await tester.tap(finder);
      await tester.pump(const Duration(milliseconds: 600));
    }

    app.main();
    await tap(find.text('Ver mapa y unidades'));
    await tap(find.textContaining('8 en servicio'));
    await tap(find.text('Lechería').last);
    await waitFor(find.text('Hacia Las Américas · Simulación'));
    expect(find.text('Hacia La Quebrada · Simulación'), findsOneWidget);
    final options = find.descendant(
      of: find.byType(StationStatusCard),
      matching: find.textContaining('Unidad '),
    );
    expect(options, findsNWidgets(6));
    await tap(options.first);
    await waitFor(find.text('Mi estación · Lechería'));
    expect(tester.widget<MapFollowButton>(find.byType(MapFollowButton)).following, isTrue);
    await tap(find.text('Mi estación · Lechería'));
    expect(find.byType(StationStatusCard), findsOneWidget);
    await tap(find.text('Unidades'));
    await tap(find.text('Ver toda la línea en el mapa'));
    expect(tester.widget<MapFollowButton>(find.byType(MapFollowButton)).following, isFalse);
  });
}
