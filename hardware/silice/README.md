# Silice 0.2 · Prototipo de banco

Abrir [Silice.kicad_pro](Silice.kicad_pro) con KiCad 9 y sus bibliotecas estándar. El [esquemático](Silice.kicad_sch) contiene 71 componentes para placa y una placa externa A1. La [PCB](Silice.kicad_pcb) tiene el trazado completo de esta revisión. Los valores y las huellas son de prototipo. La lista de materiales exportada no incluye el pack, fuentes, puentes, arneses, SIM ni antenas.

## Un conector USB-C y dos decisiones

Cambiar los puentes con todas las fuentes y la batería desconectadas. En JP2 usar un solo puente. Las tierras son comunes.

| Uso previsto | JP1 · datos | JP2 · alimentación de U2 | Entrada |
| --- | --- | --- | --- |
| Alimentación y detección de cargador | Abierto | 1–2 | J1 USB-C de 5 V |
| Programar desde la computadora | Cerrado | 1–2 | J1 con cable de datos y fuente suficiente |
| Programar con alimentación auxiliar | Cerrado | 2–3 | J1 para datos, J2 de 12/24 V |
| Operación con fuente vehicular | Abierto | 2–3 | J2 de 12/24 V, dejar J1 desconectado |

El [TS3USB221A](https://www.ti.com/lit/ds/symlink/ts3usb221a.pdf#page=13) tiene OE activo en bajo. R3 deja S en bajo y conecta D+/D− al BQ25895. JP1 cerrado selecciona el ESP32 por GPIO20 y GPIO19, respectivamente. DSEL se lee en GPIO7 y no gobierna el multiplexor. La detección D+/D− del cargador solo tiene sentido en el primer modo. El modo de alimentación aísla los datos del ESP, pero lo mantiene encendido.

**Cambio de conector en la revisión 0.2.** J2 es ahora una bornera para 12/24 V nominales. El pin 1 es positivo y el 2 retorno. JP2 elige entre VBUS y los 5 V de U6. No puentear ambas fuentes ni aplicar la tensión del vehículo directamente a JP2. La fuente del vehículo y el USB comparten tierra. No conectar una computadora al vehículo sin verificar antes las referencias de tierra. Para desarrollo se recomienda USB o fuente de banco aislada.

Para entrar manualmente al cargador de arranque, mantener BOOT (SW3), pulsar y soltar RESET (SW2) y soltar BOOT. SW1 actúa sobre QON del cargador.

## Alimentación y firmware pendiente

- J3 requiere un pack Li-ion 1S protegido, con positivo en 1, NTC 103AT-2 de 10 kΩ a negativo en 2 y negativo en 3. Verificar polaridad, curva del NTC, tensión máxima y límites del pack. No usar celdas sueltas.
- Q1 y R15 mantienen la carga inhibida al arranque. Mantener GPIO4 bajo hasta validar el pack y programar por I²C la corriente de entrada, corriente y tensión de carga, temporizadores y watchdog del [BQ25895](https://www.ti.com/lit/ds/symlink/bq25895.pdf). Verificar por lectura antes de habilitar y volver a inhibir ante fallo. La selección de JP1 no habilita la carga.
- R8 de 681 Ω al 1 % fija aproximadamente 0.52 A típicos de entrada con EN_ILIM activo. Este límite es común a USB y AUX. La corriente admisible del puerto puede ser menor. Limitar por registro según la fuente y verificar el arranque y la enumeración USB antes de conectar a una computadora. El circuito no mide la corriente anunciada en CC. En J1 utilizar exclusivamente 5 V.
- U4 es un [TPS63000](https://www.ti.com/lit/ds/symlink/tps63000.pdf). Con R18 de 560 kΩ y R19 de 100 kΩ el objetivo es 3.3 V. Verificar corriente de saturación y DCR de L1/L2 y capacidad efectiva de los cerámicos bajo polarización.

## Telemetría

A1 representa los cuatro terminales utilizados de la [placa Waveshare SIM7600G-H 4G Module](https://www.waveshare.com/product/sim7600g-h-4g-module.htm). Queda fuera de la PCB. Usar su interfaz UART de 3.3 V, con SIM y antenas LTE y GNSS en la propia placa. Confirmar revisión, bandas, cobertura y pinout antes de comprar. El símbolo identifica las señales del arnés, no la posición física del conector Waveshare.

| J4 | Terminal de A1 | Función |
| --- | --- | --- |
| 1 | BAT | Rama del pack conmutada por Q2/Q3 |
| 2 | GND | Retorno común |
| 3 | RXD | Desde GPIO17 del ESP |
| 4 | TXD | Hacia GPIO18 del ESP |

GPIO11 en alto alimenta A1. Exigir batería presente y tensión dentro de rango, apagar el módem por comando antes de cortar la alimentación y dejar la UART en alta impedancia al apagarlo. Evitar alimentar A1 a la vez por USB o VIN. El módem toma energía de BAT, no de VSYS. Su consumo afecta a la detección de fin de carga. Mantenerlo apagado durante las primeras pruebas de carga. Validar el comportamiento con ráfagas LTE y medir el balance energético en ruta antes de asumir operación continua.

| Señal | GPIO del ESP32-S3 |
| --- | --- |
| Permiso de carga, INT, STAT, DSEL | 4, 5, 6, 7 |
| SDA, SCL | 8, 9 |
| INT1 del [LIS3DH](https://www.st.com/resource/en/datasheet/lis3dh.pdf) | 10 |
| Alimentación LTE, TX, RX | 11, 17, 18 |
| USB D−, D+ | 19, 20 |

## Conversión vehicular y límites

J2 alimenta el fusible retardado F1 de 800 mA. D2 (SMCJ33CA bidireccional) limita transitorios entre la salida del fusible y tierra. D3 ([STPS2H100A](https://www.st.com/en/diodes-and-rectifiers/stps2h100.html)) bloquea la polaridad invertida. C21 y C22 desacoplan U6. El [TSR 0.6-4850WI de pines rectos](https://www.tracopower.com/products/tsr0.6wi.pdf) entrega 5 V y hasta 600 mA en condiciones nominales. Los 9–72 V de su ficha corresponden al módulo. El límite de J2 depende también del TVS, el cableado y el resto de la protección.

El consumo del ESP, las pérdidas y la recarga comparten el presupuesto de entrada. Con EN_ILIM activo, 390 A·Ω dividido por 674.19 Ω da 0.579 A como estimación alta según el rango de KILIM de la ficha de U2. No garantiza el consumo real ni sustituye la limitación de corriente por firmware. La batería debe cubrir las ráfagas LTE. La carga puede ser insuficiente para el servicio continuo y el arranque del vehículo puede llevar a U6 por debajo de su tensión mínima.

No se han ensayado transitorios de desconexión del alternador, arranque, EMC, vibraciones ni temperatura. No se declara conformidad con ISO 7637-2 ni ISO 16750-2. Validar con un especialista la protección del ramal en origen, la tensión y capacidad de interrupción de F1 y la energía admisible del TVS antes de instalar. La etapa no incluye controlador solar.

## Placa y comprobaciones digitales

- 78 × 56 mm, espesor nominal 1.6 mm. F.Cu contiene los componentes y el USB nativo. In1.Cu es el plano de tierra, In2.Cu distribuye 3.3 V y B.Cu lleva señales y relleno de tierra. La antena de U1 sobresale 6 mm sobre el borde superior. Reservar ese espacio y mantenerla alejada de metal.
- Cuatro perforaciones mecánicas de 3.2 mm con centros a 3.7 mm de los bordes. Seleccionar tornillería y separadores aislantes compatibles. No usar los modelos 3D como planos de mecanizado. U3, U4 y U6 usan volúmenes aproximados en Components/Models. El lector STEP reportó una referencia sin resolver al generar la vista de conjunto.
- Reglas de proyecto en mm. Separación general 0.15, clase Vehicle 0.50, cobre a taladro 0.17 y cobre a borde 0.40. Hay taladros térmicos de 0.20 en el ESP. La huella J1 usa expansión de máscara de 0.03 por lado. Confirmar estas tolerancias con el fabricante. Dimensionar el par USB con el apilado real para 90 Ω diferenciales antes de liberar fabricación.
- En KiCad 9, desde esta carpeta, ejecutar `kicad-cli sch erc --exit-code-violations Silice.kicad_sch` y `kicad-cli pcb drc --schematic-parity --all-track-errors --exit-code-violations Silice.kicad_pcb`. Rellenar de nuevo las zonas al modificar el diseño.
- El [contrato v1](../../contracts/telemetry_v1.json) y el [validador](../../backend/validation.py) esperan identidad del dispositivo y vehículo, secuencia, hora y posición. El [endpoint](../../backend/routes/telemetry.py) requiere autorización de dispositivo. La batería, temperatura, señal celular y estado del cargador no forman parte de los campos normalizados. Esta revisión no incorpora firmware.

## Pruebas futuras

1. Confirmar direcciones I²C de 7 bits 0x6A y 0x18 en banco.
2. Validar huellas contra los encapsulados, dimensionar fusibles, conectores, pistas y disipación. Revisar retornos de corriente, lazos de conmutación y desacoplo con el apilado definitivo.
3. Probar primero con fuente de laboratorio limitada, sin pack ni módem. Comprobar VSYS, 3.3 V, RESET, inhibición de carga y ausencia de retorno entre entradas. Validar después con simulador de batería y NTC, incluyendo NTC abierto y en corto. Medir caídas, temperatura y terminación de carga antes de probar con un pack real.
