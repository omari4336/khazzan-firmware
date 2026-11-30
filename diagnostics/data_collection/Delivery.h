#pragma once
#include <Arduino.h>
namespace delivery {
void begin(bool sdAvailable);
uint32_t intervalMs();
// Bind a new collection CSV to current endpoint/device, never to a diagnostic CSV.
bool bindCsv(const char* path);
// Main task only; never called while a capture window is pending.
void poll();
bool reserveTimestamp(uint32_t rtcLocalEpoch);
void setTlsClock(uint32_t rtcLocalEpoch);
}
