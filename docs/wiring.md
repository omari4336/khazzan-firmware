# Khazzan V1.0 wiring reference — December 1, 2026

Documented test assembly, not electrical safety certification. ESP32-WROOM-32; JSN-SR20-Y3.0. Do not infer Y3.0 protocol solely from other JSN variants. No wiring change is performed by this milestone.

| Component | Connection |
|---|---|
| Ultrasonic VCC/GND | 5V / common GND |
| TRIG | GPIO5; 25us pulse |
| ECHO | GPIO18 through divider;70ms interrupt observation |
| Divider upper/lower | 10k ohm /15.1k ohm (10k+5.1k) |
| DS3231 VCC/GND | 3.3V / common GND |
| DS3231 SDA/SCL | GPIO21/GPIO22 |
| MicroSD VCC/GND | 5V / common GND |
| MicroSD SCK/MISO/MOSI/CS | GPIO14/GPIO19/GPIO23/GPIO27 |
| SD SPI frequency | 1MHz |
| Serial | 115200 baud; select actual local port explicitly |

The divider ideal output at5V is approximately3.008V; actual tolerances/supply/transients and input-HIGH margin require physical verification. Never connect5V ECHO directly. A basic multimeter does not reliably capture fast pulse peaks. GPIO5 is a strapping pin: review boot behavior with the actual circuit, not by changing pins randomly.

DS3231 CR2032 is non-rechargeable; charging diode was reported removed. Do not enable charging or automatically overwrite RTC time. Verify battery retention independently when required.

The recorded upload used USB-only after explicit operator confirmation, with external power disconnected. Do not connect USB and external supplies simultaneously without a reviewed power-path design. Team battery/solar configurations differ; no universal battery wiring, charge profile or battery-percentage conversion is defined. Solar reliability and water-surface accuracy remain pending.

Power off before wiring or SD removal. Check shorts, common ground, polarity and supply rails with appropriate instruments. Firmware build/upload and SD row readback do not prove soldering safety or electrical compliance.
