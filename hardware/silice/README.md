# Silice 0.1 · Prototipo de banco

Abrir [Silice.kicad_pro](Silice.kicad_pro) con KiCad 9 y sus bibliotecas estándar. El [esquemático](Silice.kicad_sch) contiene 66 componentes para placa y una placa externa A1. La PCB está vacía. Los valores y las huellas son de prototipo. La lista de materiales exportada no incluye el pack, fuentes, puentes, arneses, SIM ni antenas.

## Un conector USB-C y dos decisiones

Cambiar los puentes con todas las fuentes y la batería desconectadas. En JP2 usar un solo puente. Las tierras son comunes.

| Uso previsto | JP1 · datos | JP2 · alimentación de U2 | Entrada |
| --- | --- | --- | --- |
| Alimentación y detección de cargador | Abierto | 1–2 | J1 USB-C de 5 V |
| Programar desde la computadora | Cerrado | 1–2 | J1 con cable de datos y fuente suficiente |
| Programar con alimentación auxiliar | Cerrado | 2–3 | J1 para datos, J2 para 5 V |
| Operación con fuente externa | Abierto | 2–3 | J2, dejar J1 desconectado |

El [TS3USB221A](https://www.ti.com/lit/ds/symlink/ts3usb221a.pdf#page=13) tiene OE activo en bajo. R3 deja S en bajo y conecta D+/D− al BQ25895. JP1 cerrado selecciona el ESP32 por GPIO20 y GPIO19, respectivamente. DSEL se lee en GPIO7 y no gobierna el multiplexor. La detección D+/D− del cargador solo tiene sentido en el primer modo. El modo de alimentación aísla los datos del ESP, pero lo mantiene encendido.

JP2 separa los positivos USB y AUX. J2 recibe **5 V regulados y protegidos** en el pin 1 y GND en el 2. No hay aislamiento galvánico, protección automotriz integral, negociación USB PD ni regulador solar. Usar conversión externa para el vehículo o el panel. F1 no protege de sobretensión ni de polaridad invertida. Antes de combinar computadora y AUX verificar la referencia de tierra.

Para entrar manualmente al cargador de arranque, mantener BOOT (SW3), pulsar y soltar RESET (SW2) y soltar BOOT. SW1 actúa sobre QON del cargador.

## Alimentación y firmware pendiente

- J3 requiere un pack Li-ion 1S protegido, con positivo en 1, NTC 103AT-2 de 10 kΩ a negativo en 2 y negativo en 3. Verificar polaridad, curva del NTC, tensión máxima y límites del pack. No usar celdas sueltas.
- Q1 y R15 mantienen la carga inhibida al arranque. Mantener GPIO4 bajo hasta validar el pack y programar por I²C la corriente de entrada, corriente y tensión de carga, temporizadores y watchdog del [BQ25895](https://www.ti.com/lit/ds/symlink/bq25895.pdf). Verificar por lectura antes de habilitar y volver a inhibir ante fallo. La selección de JP1 no habilita la carga.
- R8 de 620 Ω fija aproximadamente 0.57 A típicos de entrada con EN_ILIM activo. Este límite es común a USB y AUX. La corriente admisible del puerto puede ser menor. Limitar por registro según la fuente y verificar el arranque y la enumeración USB antes de conectar a una computadora. El circuito no mide la corriente anunciada en CC. Restringir a fuentes de 5 V.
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

## Verificación antes de fabricar

1. Repetir la revisión con `kicad-cli sch erc --exit-code-violations Silice.kicad_sch`. Confirmar direcciones I²C de 7 bits 0x6A y 0x18 en banco.
2. Validar huellas contra los encapsulados, dimensionar fusibles, conectores, pistas y disipación. Al trazar, mantener cortos los lazos de conmutación, respetar la zona de antena del ESP y rutear USB como par diferencial de 90 Ω con D1 junto a J1. Ejecutar DRC.
3. Probar primero con fuente de laboratorio limitada, sin pack ni módem. Comprobar VSYS, 3.3 V, RESET, inhibición de carga y ausencia de retorno entre entradas. Validar después con simulador de batería y NTC, incluyendo NTC abierto y en corto. Medir caídas, temperatura y terminación de carga antes de probar con un pack real.
