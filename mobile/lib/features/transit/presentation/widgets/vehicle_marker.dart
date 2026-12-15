import 'dart:math' as math;

import 'package:flutter/cupertino.dart';
import 'package:zentryx_mobile/design_system/zentryx_theme.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart' show LatLng;
import '../motion/vehicle_motion.dart';

class AnimatedVehicleLayer extends StatefulWidget {
  const AnimatedVehicleLayer({
    required this.number,
    required this.reverse,
    required this.selected,
    required this.onTap,
    required this.target,
    required this.headingDeg,
    required this.online,
    required this.onVisualPosition,
    this.timestamp,
    this.accuracyM,
    super.key,
  });
  final String number;
  final bool reverse;
  final bool selected;
  final VoidCallback? onTap;
  final LatLng target;
  final double headingDeg;
  final bool online;
  final DateTime? timestamp;
  final double? accuracyM;
  final ValueChanged<LatLng> onVisualPosition;

  @override
  State<AnimatedVehicleLayer> createState() => _AnimatedVehicleLayerState();
}

class _AnimatedVehicleLayerState extends State<AnimatedVehicleLayer>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller;
  late final VehicleMotion _motion;
  final Stopwatch _clock = Stopwatch();

  @override
  void initState() {
    super.initState();
    _motion = VehicleMotion(widget.target, widget.headingDeg, timestamp: widget.timestamp);
    _clock.start();
    _controller = AnimationController(vsync: this, value: 1)..addListener(_publishPosition);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _publishPosition();
    });
  }

  void _publishPosition() => widget.onVisualPosition(_motion.sample(_controller.value).position);

  @override
  void didUpdateWidget(covariant AnimatedVehicleLayer oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.target == widget.target &&
        oldWidget.headingDeg == widget.headingDeg &&
        oldWidget.timestamp == widget.timestamp) {
      return;
    }
    if (_motion.retarget(
      target: widget.target,
      heading: widget.headingDeg,
      timestamp: widget.timestamp,
      accuracyM: widget.accuracyM,
      receivedAt: _clock.elapsed,
      fraction: _controller.value,
    )) {
      _controller.duration = _motion.duration;
      _controller.forward(from: 0);
    }
  }

  @override
  void dispose() {
    _clock.stop();
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
        animation: _controller,
        child: RepaintBoundary(
          child: CustomPaint(
            size: const Size(58, 58),
            painter: ZentryxBusPainter(online: widget.online),
          ),
        ),
        builder: (context, child) {
          final pose = _motion.sample(_controller.value);
          final compact = MapCamera.of(context).zoom < 13.5;
          final color = !widget.online
              ? ZentryxColors.busOffline
              : widget.selected
                  ? ZentryxColors.brandStrong
                  : const Color(0xff203249);
          final badge = Container(
            height: 24,
            constraints: const BoxConstraints(minWidth: 34),
            padding: const EdgeInsets.symmetric(horizontal: 6),
            decoration: BoxDecoration(
              color: color,
              borderRadius: BorderRadius.circular(12),
              border: Border.all(color: ZentryxColors.white, width: 2),
            ),
            child: FittedBox(
                child: Text(widget.number,
                    style: const TextStyle(
                        color: ZentryxColors.white, fontSize: 13, fontWeight: FontWeight.w800))),
          );
          final button = Semantics(
            button: widget.onTap != null,
            selected: widget.selected,
            label: 'Unidad ${widget.number}, ${widget.online ? "en servicio" : "última posición"}',
            child: GestureDetector(
              behavior: HitTestBehavior.opaque,
              onTap: widget.onTap,
              child: compact
                  ? Column(
                      verticalDirection:
                          widget.reverse ? VerticalDirection.up : VerticalDirection.down,
                      children: [badge, Container(color: color, width: 2, height: 20)],
                    )
                  : Column(children: [
                      badge,
                      Transform.rotate(angle: pose.heading * math.pi / 180, child: child),
                    ]),
            ),
          );
          // Keep the geographic anchor free to tap the station during boarding.
          return MarkerLayer(markers: [
            if (compact)
              Marker(
                point: pose.position,
                width: 44,
                height: 44,
                alignment: widget.reverse ? Alignment.bottomCenter : Alignment.topCenter,
                child: button,
              )
            else
              Marker(
                point: pose.position,
                width: 78,
                height: 82,
                alignment: Alignment(widget.reverse ? -1 : 1, -24 / 82),
                child: Row(
                  textDirection: widget.reverse ? TextDirection.rtl : TextDirection.ltr,
                  children: [
                    IgnorePointer(
                        child: Container(
                      width: 20,
                      height: 3,
                      margin: const EdgeInsets.only(top: 24),
                      color: color,
                    )),
                    SizedBox(width: 58, child: button),
                  ],
                ),
              ),
          ]);
        },
      );
}

/// Original north-facing vector bus; crisp at every device pixel ratio.
class ZentryxBusPainter extends CustomPainter {
  const ZentryxBusPainter({required this.online});
  final bool online;

  @override
  void paint(Canvas canvas, Size size) {
    canvas.save();
    canvas.scale(size.width / 58, size.height / 58);
    final body =
        RRect.fromRectAndRadius(const Rect.fromLTWH(14, 5, 30, 48), const Radius.circular(9));
    canvas.drawShadow(Path()..addRRect(body), ZentryxColors.busShadow, 5, true);
    final paint = Paint();
    // White separation, blue body, turquoise roof and unmistakable windshield.
    canvas.drawRRect(body.inflate(2.5), paint..color = ZentryxColors.white);
    canvas.drawRRect(body, paint..color = ZentryxColors.busBody);
    canvas.drawRRect(
        RRect.fromRectAndRadius(const Rect.fromLTWH(18, 8, 22, 40), const Radius.circular(6)),
        paint..color = online ? ZentryxColors.busRoof : ZentryxColors.busOffline);
    canvas.drawRRect(
        RRect.fromRectAndRadius(const Rect.fromLTWH(19, 12, 20, 9), const Radius.circular(3)),
        paint..color = ZentryxColors.busGlass);
    canvas.drawLine(
        const Offset(21, 14),
        const Offset(31, 14),
        paint
          ..color = ZentryxColors.busReflection
          ..strokeWidth = 2);
    canvas.drawRRect(
        RRect.fromRectAndRadius(const Rect.fromLTWH(23, 26, 12, 13), const Radius.circular(3)),
        paint..color = ZentryxColors.busRoofHighlight);
    for (final x in [11.0, 43.0]) {
      canvas.drawRRect(
          RRect.fromRectAndRadius(Rect.fromLTWH(x, 15, 4, 7), const Radius.circular(2)),
          paint..color = ZentryxColors.busBody);
    }
    for (final x in [19.0, 36.0]) {
      canvas.drawCircle(Offset(x, 9), 1.5, paint..color = ZentryxColors.white);
      canvas.drawCircle(Offset(x, 49), 1.5, paint..color = ZentryxColors.busTailLight);
    }
    if (!online) {
      canvas.drawCircle(const Offset(44, 44), 5, paint..color = ZentryxColors.busOfflineBadge);
    }
    canvas.restore();
  }

  @override
  bool shouldRepaint(covariant ZentryxBusPainter oldDelegate) => online != oldDelegate.online;
}
