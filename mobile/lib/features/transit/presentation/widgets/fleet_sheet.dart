import 'package:flutter/cupertino.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../../application/transit_controller.dart';
import 'transit_hud.dart';

class FleetSheet extends ConsumerWidget {
  const FleetSheet({required this.currentId, super.key});
  final String? currentId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final state = ref.watch(transitControllerProvider);
    final fleet = state.vehicles;
    return CupertinoPopupSurface(
      child: SafeArea(
        top: false,
        child: SizedBox(
          height: MediaQuery.sizeOf(context).height * .65,
          child: Column(children: [
            Row(children: [
              const SizedBox(width: 16),
              const Expanded(
                  child: Text('Unidades',
                      style: TextStyle(fontWeight: FontWeight.w800, fontSize: 21))),
              CupertinoButton(
                onPressed: () => Navigator.pop(context),
                child: const Icon(CupertinoIcons.xmark_circle_fill, semanticLabel: 'Cerrar'),
              ),
            ]),
            CupertinoButton(
              onPressed: () => Navigator.pop(context, ''),
              child: const Text('Ver toda la línea en el mapa'),
            ),
            if (fleet.isEmpty) const Text('Sin unidades disponibles'),
            Expanded(
                child: ListView.builder(
              padding: EdgeInsets.zero,
              itemCount: fleet.length,
              itemBuilder: (context, index) {
                final bus = fleet[index];
                final live = !state.stale && bus.isOnline;
                final destination = switch (bus.direction) {
                  'forward' => state.route?.destinationName,
                  'reverse' => state.route?.originName,
                  _ => null,
                };
                return CupertinoListTile(
                  leading: Icon(bus.vehicleId == currentId
                      ? CupertinoIcons.check_mark_circled_solid
                      : CupertinoIcons.bus),
                  title:
                      Text('Unidad ${bus.number}${destination == null ? "" : " → $destination"}'),
                  subtitle: Text(!live
                      ? 'Última ubicación'
                      : bus.boardingAt != null
                          ? 'En ${bus.boardingAt} · Sale en ${bus.departureSeconds} s'
                          : '${bus.nextStationName ?? "En ruta"} · ${etaLabel(bus.etaSeconds)}'),
                  trailing: const CupertinoListTileChevron(),
                  onTap: bus.position == null ? null : () => Navigator.pop(context, bus.vehicleId),
                );
              },
            )),
          ]),
        ),
      ),
    );
  }
}
