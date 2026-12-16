double _asDouble(Object? value, [double fallback = 0]) {
  if (value is num) return value.toDouble();
  return double.tryParse(value?.toString() ?? '') ?? fallback;
}

int _asInt(Object? value, [int fallback = 0]) {
  if (value is int) return value;
  if (value is num) return value.toInt();
  return int.tryParse(value?.toString() ?? '') ?? fallback;
}

class GeoPoint {
  const GeoPoint(this.lat, this.lon);

  final double lat;
  final double lon;

  factory GeoPoint.fromJson(Map<String, dynamic> json) {
    return GeoPoint(_asDouble(json['lat']), _asDouble(json['lon']));
  }
}

class RouteInfo {
  const RouteInfo({
    required this.routeId,
    required this.serviceId,
    required this.lineLabel,
    required this.networkName,
    required this.originName,
    required this.destinationName,
    required this.forwardLabel,
    required this.reverseLabel,
    required this.path,
  });

  final String routeId;
  final String serviceId;
  final String lineLabel;
  final String networkName;
  final String originName;
  final String destinationName;
  final String forwardLabel;
  final String reverseLabel;
  final List<GeoPoint> path;

  factory RouteInfo.fromJson(Map<String, dynamic> json) {
    final path = (json['path'] as List<dynamic>? ?? const [])
        .whereType<Map<String, dynamic>>()
        .map(GeoPoint.fromJson)
        .toList(growable: false);

    return RouteInfo(
      routeId: json['route_id']?.toString() ?? '',
      serviceId: json['service_id']?.toString() ?? '',
      lineLabel: json['line_label']?.toString() ?? 'L2',
      networkName: json['network_name']?.toString() ?? 'Mexibús',
      originName: json['origin_name']?.toString() ?? 'La Quebrada',
      destinationName: json['destination_name']?.toString() ?? 'Las Américas',
      forwardLabel: json['direction_forward_label']?.toString() ?? '',
      reverseLabel: json['direction_reverse_label']?.toString() ?? '',
      path: path,
    );
  }
}

class StationInfo {
  const StationInfo({
    required this.stationId,
    required this.name,
    required this.position,
    required this.order,
    this.simulatedSegmentSeconds,
  });

  final String stationId;
  final String name;
  final GeoPoint position;
  final int order;
  final int? simulatedSegmentSeconds;

  factory StationInfo.fromJson(Map<String, dynamic> json) {
    return StationInfo(
      stationId: json['station_id']?.toString() ?? '',
      name: json['name']?.toString() ?? 'Estación',
      position: GeoPoint.fromJson(
        (json['position'] as Map?)?.cast<String, dynamic>() ?? const {},
      ),
      order: _asInt(json['order']),
      simulatedSegmentSeconds: (json['simulated_segment_seconds'] as num?)?.round(),
    );
  }
}

class VehicleInfo {
  const VehicleInfo({
    required this.vehicleId,
    required this.routeId,
    required this.status,
    required this.position,
    required this.speedMps,
    required this.accuracyM,
    required this.headingDeg,
    required this.occupancyLevel,
    required this.direction,
    required this.directionSource,
    required this.directionLabel,
    required this.nextStationName,
    required this.progressM,
    required this.routeLengthM,
    required this.distanceRemainingM,
    required this.etaSeconds,
    required this.etaSpeedMps,
    required this.lastUpdate,
    this.nextStationId,
    this.boardingAt,
    this.departureSeconds,
    this.traffic,
    this.arrivals = const {},
  });

  final String vehicleId;
  final String? boardingAt;
  final int? departureSeconds;
  final String? traffic;
  final Map<String, Map<String, num>> arrivals;

  String get number => vehicleId.replaceFirst(RegExp(r'^unit-demo-'), '');
  bool get simulated => directionSource == 'simulation';
  final String routeId;
  final String status;
  final GeoPoint? position;
  final double speedMps;
  final double? accuracyM;
  final double headingDeg;
  final String occupancyLevel;
  final String direction;
  final String? directionSource;
  final String directionLabel;
  final String? nextStationName;
  final String? nextStationId;

  bool isNextStation(StationInfo station) => nextStationId != null
      ? nextStationId == station.stationId
      : nextStationName == station.name;
  final double? progressM;
  final double? routeLengthM;
  final double? distanceRemainingM;
  final double? etaSeconds;
  final double? etaSpeedMps;
  final DateTime? lastUpdate;

  bool get isOnline => status == 'online';

  double? get routeProgress {
    final progress = progressM;
    final length = routeLengthM;
    if (progress == null || length == null || length <= 0) return null;
    return (progress / length).clamp(0.0, 1.0).toDouble();
  }

  factory VehicleInfo.fromJson(Map<String, dynamic> json) {
    final positionJson = (json['position'] as Map?)?.cast<String, dynamic>();
    final navigation =
        (json['navigation'] as Map?)?.cast<String, dynamic>() ?? const {};
    final nextStation =
        (navigation['next_station'] as Map?)?.cast<String, dynamic>();
    final lastUpdateRaw = json['last_update']?.toString();

    final arrivals = <String, Map<String, num>>{};
    final forecast = navigation['arrivals'];
    if (forecast is Map) {
      for (final direction in ['forward', 'reverse']) {
        final times = forecast[direction];
        if (times is Map) arrivals[direction] = times.cast<String, num>();
      }
    }
    return VehicleInfo(
      arrivals: arrivals,
      boardingAt: navigation['boarding_at']?.toString(),
      departureSeconds: (navigation['departure_seconds'] as num?)?.toInt(),
      traffic: navigation['traffic']?.toString(),
      vehicleId: json['vehicle_id']?.toString() ?? '',
      routeId: json['route_id']?.toString() ?? '',
      status: json['status']?.toString() ?? 'unknown',
      position: positionJson == null ? null : GeoPoint.fromJson(positionJson),
      speedMps: _asDouble(json['speed_mps']),
      accuracyM:
          json['accuracy_m'] == null ? null : _asDouble(json['accuracy_m']),
      headingDeg: _asDouble(json['heading_deg'], double.nan),
      occupancyLevel: json['occupancy_level']?.toString() ?? 'unknown',
      direction: navigation['direction']?.toString() ?? 'unknown',
      directionSource: navigation['direction_source']?.toString(),
      directionLabel: navigation['direction_label']?.toString() ?? '',
      nextStationName: nextStation?['name']?.toString(),
      nextStationId: nextStation?['station_id']?.toString(),
      progressM: navigation['progress_m'] == null
          ? null
          : _asDouble(navigation['progress_m']),
      routeLengthM: navigation['route_length_m'] == null
          ? null
          : _asDouble(navigation['route_length_m']),
      distanceRemainingM: navigation['distance_remaining_m'] == null
          ? null
          : _asDouble(navigation['distance_remaining_m']),
      etaSeconds: navigation['eta_seconds'] == null
          ? null
          : _asDouble(navigation['eta_seconds']),
      etaSpeedMps: navigation['eta_speed_mps'] == null
          ? null
          : _asDouble(navigation['eta_speed_mps']),
      lastUpdate:
          lastUpdateRaw == null ? null : DateTime.tryParse(lastUpdateRaw),
    );
  }
}

class AlertInfo {
  const AlertInfo({
    required this.alertId,
    this.vehicleId,
    required this.message,
    required this.severity,
    required this.type,
  });

  final String alertId;
  final String? vehicleId;
  final String message;
  final String severity;
  final String type;

  factory AlertInfo.fromJson(Map<String, dynamic> json) {
    return AlertInfo(
      vehicleId: json['vehicle_id']?.toString(),
      alertId: json['alert_id']?.toString() ?? '',
      message: json['message']?.toString() ?? '',
      severity: json['severity']?.toString() ?? 'info',
      type: json['type']?.toString() ?? 'service',
    );
  }
}
