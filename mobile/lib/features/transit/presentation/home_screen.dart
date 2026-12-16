import 'package:flutter/cupertino.dart';
import 'package:flutter/scheduler.dart';
import 'package:zentryx_mobile/design_system/zentryx_theme.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:latlong2/latlong.dart';
import 'package:zentryx_mobile/features/driver/domain/driver_session.dart';
import 'package:zentryx_mobile/features/driver/presentation/driver_emergency_panel.dart';
import 'package:zentryx_mobile/features/transit/application/transit_controller.dart';
import 'package:zentryx_mobile/features/transit/domain/models.dart';
import 'motion/follow_camera.dart';
import 'motion/vehicle_motion.dart';
import 'widgets/route_sheet.dart';
import 'widgets/glass_surface.dart';
import 'widgets/fleet_sheet.dart';
import 'widgets/station_marker.dart';
import 'widgets/transit_hud.dart';
import 'widgets/vehicle_marker.dart';

class HomeScreen extends ConsumerStatefulWidget {
  const HomeScreen({
    this.tileProvider,
    this.driverSession,
    this.onEndShift,
    this.onSendSos,
    super.key,
  });
  final TileProvider? tileProvider;
  final DriverSession? driverSession;
  final VoidCallback? onEndShift;
  final SosDispatchCallback? onSendSos;
  @override
  ConsumerState<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends ConsumerState<HomeScreen>
    with SingleTickerProviderStateMixin {
  static const _fallbackCenter = LatLng(19.62211, -99.16299);
  final MapController _mapController = MapController();
  final FollowCamera _follow = FollowCamera();
  final FollowCamera _focusMotion = FollowCamera();
  late final Ticker _cameraTicker;
  bool _mapReady = false;
  LatLng? _visualPosition;
  LatLng? _cameraTarget;
  Duration _lastFrame = Duration.zero;
  StationInfo? _selectedStation;
  StationInfo? _passengerStation;
  String? _selectedId;
  RouteInfo? _cachedRoute;
  List<LatLng> _routePoints = const [];
  String? _activeEmergencyAlert;

  @override
  void initState() {
    super.initState();
    _cameraTicker = createTicker(_stepCamera);
  }

  void _stepCamera(Duration elapsed) {
    final dt = (elapsed - _lastFrame).inMicroseconds / 1000000;
    _lastFrame = elapsed;
    final target = _cameraTarget;
    if (!_mapReady || target == null) {
      _cameraTicker.stop();
      return;
    }
    final camera = _mapController.camera;
    final position = _focusMotion.step(camera.center, target, camera.zoom, dt);
    if (position == null) {
      _cameraTicker.stop();
    } else {
      _mapController.move(position, camera.zoom);
    }
  }

  void _animateCameraTo(LatLng target) {
    _cameraTarget = target;
    if (_mapReady && !_cameraTicker.isActive) {
      _lastFrame = Duration.zero;
      _cameraTicker.start();
    }
  }

  void _onVisualPosition(LatLng position) {
    _visualPosition = position;
    if (_follow.following) _animateCameraTo(position);
  }

  void _explore() {
    _cameraTicker.stop();
    _cameraTarget = null;
    if (_follow.following) setState(_follow.explore);
  }

  @override
  void dispose() {
    _cameraTicker.dispose();
    _mapController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final transit = ref.watch(transitControllerProvider);
    final linkedId = widget.onEndShift == null ? null : widget.driverSession?.economicNumber;
    final snapshot = transit.copyWith(
      selectedVehicleId: linkedId ?? _selectedId,
      vehicles: linkedId == null ? null : transit.vehicles.where((bus) => bus.vehicleId == linkedId).toList(),
    );
    final currentId = snapshot.vehicle?.vehicleId;
    final state = snapshot.copyWith(alerts: snapshot.alerts
        .where((alert) => alert.vehicleId == null || alert.vehicleId == currentId).toList());
    if (!identical(_cachedRoute, state.route)) {
      _cachedRoute = state.route;
      _routePoints = state.route?.path
              .map((point) => LatLng(point.lat, point.lon))
              .where(validPosition)
              .toList(growable: false) ?? const [];
    }
    final vehicle = state.vehicle;
    final position = vehicle?.position;
    final target = position == null ? null : LatLng(position.lat, position.lon);
    final selected = _selectedStation;
    final driverSession = widget.driverSession;
    return CupertinoPageScaffold(
      navigationBar: Navigator.of(context).canPop()
          ? CupertinoNavigationBar(
              transitionBetweenRoutes: false,
              automaticallyImplyLeading: widget.onEndShift == null,
              trailing: widget.onEndShift == null ? null : CupertinoButton(
                padding: EdgeInsets.zero,
                onPressed: widget.onEndShift,
                child: const Text('Finalizar turno', style: TextStyle(fontSize: 14)),
              ),
              middle: Text(
                widget.onEndShift != null ? driverSession!.unitPlate :
                driverSession != null
                    ? 'Modo conductor · ${driverSession.unitPlate}'
                    : 'Modo pasajero',
              ),
              previousPageTitle: 'Inicio',
            )
          : null,
      child: Stack(
        fit: StackFit.expand,
        children: [
          FlutterMap(
            mapController: _mapController,
            options: MapOptions(
              initialCenter: target != null && validPosition(target) ? target : _fallbackCenter,
              initialZoom: 15.2,
              minZoom: 11,
              maxZoom: 19,
              onMapReady: () {
                _mapReady = true;
                WidgetsBinding.instance.addPostFrameCallback((_) {
                  if (mounted && _cameraTarget != null) _animateCameraTo(_cameraTarget!);
                });
              },
              interactionOptions: const InteractionOptions(
                flags: InteractiveFlag.all & ~InteractiveFlag.rotate,
              ),
              onPositionChanged: (camera, hasGesture) {
                if (hasGesture) _explore();
              },
            ),
            children: [
              TileLayer(
                urlTemplate: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
                tileProvider: widget.tileProvider,
                userAgentPackageName: 'com.zentryx.mobile',
                maxNativeZoom: 19,
              ),
              if (_routePoints.length > 1)
                PolylineLayer(polylines: [
                  // OSM tiles remain light even when the surrounding UI is dark.
                  Polyline(points: _routePoints, strokeWidth: 12,
                      color: ZentryxColors.routeHalo),
                  Polyline(points: _routePoints, strokeWidth: 8,
                      color: ZentryxColors.routeBorder),
                  Polyline(points: _routePoints, strokeWidth: 3,
                      color: ZentryxColors.route),
                ]),
              MarkerLayer(markers: [
                for (final station in state.stations)
                  Marker(
                    point: LatLng(station.position.lat, station.position.lon),
                    width: 48,
                    height: 48,
                    child: StationMarker(
                      name: station.name,
                      isNext: vehicle?.isNextStation(station) == true,
                      selected: station.stationId == (selected ?? _passengerStation)?.stationId,
                      onTap: () => _showStation(station),
                    ),
                  ),
              ]),
              for (final bus in [
                ...state.vehicles.where((bus) => bus.vehicleId != vehicle?.vehicleId),
                if (vehicle != null) vehicle,
              ])
                if (bus.position != null && validPosition(LatLng(bus.position!.lat, bus.position!.lon)))
                  AnimatedVehicleLayer(
                    key: ValueKey(bus.vehicleId),
                    number: bus.number,
                    reverse: bus.direction == 'reverse',
                    selected: bus == vehicle,
                    onTap: driverSession == null ? () => _selectBus(bus) : null,
                    target: LatLng(bus.position!.lat, bus.position!.lon),
                    headingDeg: bus.headingDeg,
                    timestamp: bus.lastUpdate,
                    accuracyM: bus.accuracyM,
                    online: bus.isOnline && !state.stale,
                    onVisualPosition: bus == vehicle ? _onVisualPosition : (_) {},
                  ),
            ],
          ),
          SafeArea(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(14, 10, 14, 0),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Expanded(
                        child: Semantics(
                          button: true,
                          label: 'Ver ruta y estaciones',
                          child: GestureDetector(
                            behavior: HitTestBehavior.opaque,
                            onTap: _showRoute,
                            child: TransitHeaderCard(state: state),
                          ),
                        ),
                      ),
                      const SizedBox(width: 10),
                      MapFollowButton(following: _follow.following, onPressed: _recenter),
                    ],
                  ),
                  if (driverSession == null) ...[
                    const SizedBox(height: 8),
                    Row(children: [
                      GlassSurface(
                        borderRadius: 18,
                        padding: EdgeInsets.zero,
                        child: CupertinoButton(
                          padding: const EdgeInsets.symmetric(horizontal: 12),
                          onPressed: () => _showFleet(vehicle?.vehicleId),
                          child: const Row(mainAxisSize: MainAxisSize.min, children: [
                            Icon(CupertinoIcons.bus, size: 17),
                            SizedBox(width: 6),
                            Text('Unidades', style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600)),
                          ]),
                        ),
                      ),
                      if (_passengerStation != null && selected == null) ...[
                        const SizedBox(width: 8),
                        Flexible(child: GlassSurface(
                          borderRadius: 18,
                          padding: EdgeInsets.zero,
                          child: CupertinoButton(
                            padding: const EdgeInsets.symmetric(horizontal: 12),
                            onPressed: () => _showStation(_passengerStation!),
                            child: Text('Mi estación · ${_passengerStation!.name}', maxLines: 1,
                                overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 13)),
                          ),
                        )),
                      ],
                    ]),
                  ],
                  if (_activeEmergencyAlert != null) ...[
                    const SizedBox(height: 8),
                    DriverEmergencyBanner(
                      alertMessage: _activeEmergencyAlert!,
                      onDismiss: () => setState(() => _activeEmergencyAlert = null),
                    ),
                  ],
                ],
              ),
            ),
          ),
          Positioned(
            left: 14,
            right: 14,
            bottom: 8 + MediaQuery.paddingOf(context).bottom,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                ConstrainedBox(
                  constraints: BoxConstraints(
                    maxHeight: MediaQuery.sizeOf(context).height *
                        (driverSession != null ? 0.56 : 0.42),
                  ),
                  child: SingleChildScrollView(
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        if (driverSession != null) ...[
                          DriverEmergencyPanel(
                            session: driverSession,
                            vehicle: vehicle,
                            onSendSos: widget.onSendSos,
                            onEmergencyDispatched: (msg) =>
                                setState(() => _activeEmergencyAlert = msg),
                          ),
                          const SizedBox(height: 8),
                        ],
                        selected == null
                            ? TransitStatusCard(
                                state: state,
                                onRefresh: () => ref.read(transitControllerProvider.notifier).refresh(),
                              )
                            : StationStatusCard(
                                station: selected,
                                onFollow: driverSession == null ? _selectBus : null,
                                state: state,
                                onCenter: () => _animateCameraTo(LatLng(selected.position.lat, selected.position.lon)),
                                onClose: () => setState(() => _selectedStation = null),
                              ),
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: 6),
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                  decoration: BoxDecoration(
                    color: ZentryxColors.attributionSurface,
                    borderRadius: BorderRadius.circular(6),
                  ),
                  child: Text(
                    '© OpenStreetMap contributors',
                    style: TextStyle(
                      fontSize: 9,
                      fontWeight: FontWeight.w500,
                      color: CupertinoDynamicColor.resolve(ZentryxColors.muted, context),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  void _selectBus(VehicleInfo bus) {
    final point = bus.position;
    if (point == null || !mounted) return;
    final target = LatLng(point.lat, point.lon);
    if (!validPosition(target)) return;
    setState(() {
      _selectedId = bus.vehicleId;
      _selectedStation = null;
      _visualPosition = target;
      _follow.resume();
    });
    _cameraTicker.stop();
    _cameraTarget = null;
    _mapController.move(target, 15.2);
  }

  Future<void> _showFleet(String? currentId) async {
    final choice = await showCupertinoModalPopup<String>(
      context: context,
      builder: (_) => FleetSheet(currentId: currentId),
    );
    if (!mounted || choice == null) return;
    final fleet = ref.read(transitControllerProvider).vehicles;
    if (choice.isEmpty) {
      _explore();
      setState(() => _selectedStation = null);
      final points = [
        ..._routePoints,
        for (final bus in fleet)
          if (bus.position != null) LatLng(bus.position!.lat, bus.position!.lon),
      ].where(validPosition).toList();
      if (points.isNotEmpty) {
        final height = MediaQuery.sizeOf(context).height;
        _mapController.fitCamera(CameraFit.coordinates(
          coordinates: points,
          padding: EdgeInsets.fromLTRB(34, height * .24, 34, height * .42),
          maxZoom: 15.2,
        ));
      }
      return;
    }
    final bus = fleet.where((item) => item.vehicleId == choice).firstOrNull;
    if (bus != null) _selectBus(bus);
  }

  void _recenter() {
    setState(() {
      _follow.resume();
      _selectedStation = null;
    });
    final target = _visualPosition;
    if (target != null) _animateCameraTo(target);
  }

  void _showRoute() {
    final state = ref.read(transitControllerProvider);
    showTransitRouteSheet(
      context: context,
      route: state.route,
      stations: state.stations,
      onStationSelected: _showStation,
    );
  }

  void _showStation(StationInfo station) {
    if (!mounted) return;
    _cameraTicker.stop();
    _cameraTarget = null;
    setState(() {
      _follow.explore();
      _selectedStation = station;
      if (widget.driverSession == null) _passengerStation = station;
    });
    final target = LatLng(station.position.lat, station.position.lon);
    if (_mapReady && _mapController.camera.zoom < 13.5) {
      _mapController.move(target, 15.2);
    } else {
      _animateCameraTo(target);
    }
  }
}
