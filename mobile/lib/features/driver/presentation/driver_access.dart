import 'dart:async';
import 'dart:math';

import 'package:dio/dio.dart';
import 'package:flutter/cupertino.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:zentryx_mobile/core/config/app_config.dart';
import 'package:zentryx_mobile/core/network/api_client.dart';
import 'package:zentryx_mobile/design_system/zentryx_layout.dart';
import 'package:zentryx_mobile/design_system/zentryx_theme.dart';
import 'package:zentryx_mobile/features/driver/domain/driver_session.dart';
import 'package:zentryx_mobile/features/transit/application/transit_controller.dart';
import 'package:zentryx_mobile/features/transit/data/transit_repository.dart';
import 'package:zentryx_mobile/features/transit/presentation/home_screen.dart';

String get controlUrl {
  const configured = String.fromEnvironment('ZENTRYX_CONTROL_URL');
  if (configured.isNotEmpty) return configured;
  final api = Uri.parse(AppConfig.apiBaseUrl);
  if (!['localhost', '127.0.0.1', '10.0.2.2'].contains(api.host)) {
    return AppConfig.apiBaseUrl;
  }
  final android = !kIsWeb && defaultTargetPlatform == TargetPlatform.android;
  return android ? 'http://10.0.2.2:5080' : 'http://127.0.0.1:5080';
}

class DriverAccess extends StatefulWidget {
  const DriverAccess({required this.onDemo, super.key});
  final VoidCallback onDemo;

  @override
  State<DriverAccess> createState() => _DriverAccessState();
}

class _DriverAccessState extends State<DriverAccess> {
  final folio = TextEditingController();
  final code = TextEditingController();
  final client = Dio(BaseOptions(
    baseUrl: controlUrl,
    connectTimeout: const Duration(seconds: 5),
    receiveTimeout: const Duration(seconds: 6),
    followRedirects: false,
  ));
  String? token;
  String? error;
  bool busy = false;
  DriverSession? session;
  Timer? timer;
  bool checking = false;

  @override
  void dispose() {
    timer?.cancel();
    client.close(force: true);
    folio.dispose();
    code.dispose();
    super.dispose();
  }

  Future<void> start() async {
    if (busy) return;
    final id = folio.text.trim().toUpperCase();
    final access = code.text.trim().toUpperCase();
    if (id.isEmpty || access.length != 10) {
      setState(
          () => error = 'Ingresa tu folio y los 10 caracteres del código.');
      return;
    }
    setState(() {
      busy = true;
      error = null;
    });
    final random = Random.secure();
    token ??= List.generate(
            32, (_) => random.nextInt(256).toRadixString(16).padLeft(2, '0'))
        .join();
    client.options.headers['Authorization'] = 'Bearer $token';
    try {
      final response = await client.post<Map<String, dynamic>>(
          '/v1/driver/shifts',
          data: {'folio': id, 'code': access});
      if (!mounted) return;
      final data = response.data!;
      session = DriverSession(
        folio: data['folio'],
        unitPlate: data['plate'],
        economicNumber: data['vehicle_id'],
        operatorName: data['operator'],
        authMethod: 'control',
        ineVerified: false,
      );
      code.clear();
      timer = Timer.periodic(const Duration(seconds: 10), (_) => checkShift());
    } on DioException catch (e) {
      if (!mounted) return;
      if (e.response?.statusCode == 401) token = null;
      error = switch (e.response?.statusCode) {
        401 =>
          'Revisa el folio y el código. Puede haber vencido o haberse utilizado.',
        409 => 'La unidad o el conductor ya tienen un turno activo.',
        _ => 'No se pudo confirmar el ingreso. Reintenta con el mismo código.',
      };
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> checkShift() async {
    if (busy || checking || session == null) return;
    checking = true;
    try {
      await client.get('/v1/driver/shift');
    } on DioException catch (e) {
      if (mounted && !busy && e.response?.statusCode == 401) {
        timer?.cancel();
        Navigator.of(context).popUntil((route) => route.isFirst);
      }
    } finally {
      checking = false;
    }
  }

  Future<bool> sendSos(
    double lat,
    double lon,
    String station,
    String triggerMethod,
  ) async {
    if (session == null || token == null) return false;
    try {
      await client.post<Map<String, dynamic>>(
        '/v1/driver/sos',
        data: <String, dynamic>{
          'lat': lat,
          'lon': lon,
          'station': station,
          'trigger_method': triggerMethod,
        },
      );
      return true;
    } on DioException {
      return false;
    }
  }

  Future<void> end() async {
    if (busy) return;
    busy = true;
    try {
      final confirmed = await showCupertinoDialog<bool>(
        context: context,
        builder: (ctx) => CupertinoAlertDialog(
          title: const Text('¿Finalizar turno?'),
          content: Text(
              'Se registrará tu salida de la unidad ${session!.unitPlate}.'),
          actions: [
            CupertinoDialogAction(
                onPressed: () => Navigator.pop(ctx, false),
                child: const Text('Volver')),
            CupertinoDialogAction(
                isDestructiveAction: true,
                onPressed: () => Navigator.pop(ctx, true),
                child: const Text('Finalizar')),
          ],
        ),
      );
      if (!mounted || confirmed != true) return;
      await client.post('/v1/driver/shift/end', data: <String, dynamic>{});
      if (mounted) Navigator.of(context).pop();
    } on DioException {
      if (!mounted) return;
      await showCupertinoDialog<void>(
        context: context,
        builder: (ctx) => CupertinoAlertDialog(
          title: const Text('Salida pendiente'),
          content: const Text(
              'Vuelve a intentar el cierre o solicita que lo registren en Control.'),
          actions: [
            CupertinoDialogAction(
                onPressed: () => Navigator.pop(ctx),
                child: const Text('Entendido'))
          ],
        ),
      );
    } finally {
      busy = false;
    }
  }

  @override
  Widget build(BuildContext context) {
    final current = session;
    if (current != null) {
      return PopScope(
        canPop: false,
        onPopInvokedWithResult: (popped, _) {
          if (!popped) end();
        },
        child: ProviderScope(
          overrides: [
            transitControllerProvider.overrideWith((ref) {
              final api = ApiClient(controlUrl, driverToken: token);
              final controller = TransitController(TransitRepository(api));
              unawaited(controller.start());
              return controller;
            }),
          ],
          child: HomeScreen(
            driverSession: current,
            onEndShift: end,
            onSendSos: sendSos,
          ),
        ),
      );
    }
    return PopScope(
      canPop: !busy,
      child: CupertinoPageScaffold(
        navigationBar:
            const CupertinoNavigationBar(middle: Text('Modo conductor')),
        child: SafeArea(
            child: Center(
                child: SingleChildScrollView(
          padding: ZentryxLayout.pagePadding,
          child: ConstrainedBox(
            constraints:
                const BoxConstraints(maxWidth: ZentryxLayout.maxContentWidth),
            child: ZentryxCard(
                child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                  const Icon(CupertinoIcons.bus,
                      size: 38, color: ZentryxColors.brandStrong),
                  const SizedBox(height: 18),
                  const Text('Iniciar turno',
                      style:
                          TextStyle(fontSize: 26, fontWeight: FontWeight.bold)),
                  const SizedBox(height: 8),
                  const Text(
                      'Usa el código de un solo uso que generó tu central en Zentryx Control.'),
                  const SizedBox(height: 24),
                  const Text('Folio de operador'),
                  const SizedBox(height: 6),
                  CupertinoTextField(
                      controller: folio,
                      enabled: !busy,
                      placeholder: 'Ej. 84021',
                      autocorrect: false,
                      textCapitalization: TextCapitalization.characters,
                      padding: const EdgeInsets.all(14)),
                  const SizedBox(height: 16),
                  const Text('Código de turno'),
                  const SizedBox(height: 6),
                  CupertinoTextField(
                      controller: code,
                      enabled: !busy,
                      placeholder: '10 caracteres',
                      autocorrect: false,
                      enableSuggestions: false,
                      textCapitalization: TextCapitalization.characters,
                      onSubmitted: (_) => start(),
                      padding: const EdgeInsets.all(14)),
                  if (error != null)
                    Padding(
                        padding: const EdgeInsets.only(top: 12),
                        child: Text(error!,
                            style: const TextStyle(
                                color: CupertinoColors.systemRed))),
                  const SizedBox(height: 20),
                  CupertinoButton(
                      color: ZentryxColors.brandStrong,
                      onPressed: busy ? null : start,
                      child: Text(busy ? 'Conectando…' : 'Iniciar turno',
                          style:
                              const TextStyle(color: CupertinoColors.white))),
                  CupertinoButton(
                      onPressed: busy ? null : widget.onDemo,
                      child: const Text('Demo local de INE y QR',
                          style: TextStyle(fontSize: 14))),
                ])),
          ),
        ))),
      ),
    );
  }
}
