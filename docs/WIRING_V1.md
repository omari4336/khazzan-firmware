# Current operator-reported assembly — no wiring changes in this release

| Component | Connection |
|---|---|
| ESP32-WROOM-32 | Arduino/PlatformIO,115200 baud; latest approved device portCOM6 |
| JSN-SR20-Y3.0 | 5V/commonGND; TRIG GPIO5; ECHO GPIO18 through divider |
| ECHO divider | 10kΩ upper,15.1kΩ lower (10k+5.1k), nominal3.008V at5V ECHO |
| DS3231 | 3.3V/commonGND; SDA21,SCL22; CR2032; charging diode reported removed |
| MicroSD | 5V/commonGND; SCK14,MISO19,MOSI23,CS27; SPI1MHz;8GB FAT32 |

Do not replace this with older historical20kΩ-divider documentation. GPIO5 is a boot-strapping pin; physical reset behavior must remain supervised. Verify supply/ground/shorts/polarity/divider resistances with power off and supply voltages appropriately. Basic multimeter averages do not establish ECHO pulse peak safety. Do not combine USB and external power without the reviewed board power path. No electrical, battery, solar or soldering safety certification is inferred from software tests. Device Profiles describe installed capabilities; unsupported voltage/charge/current/solar readings remain null, not estimated.
