// ============================================================================
//  comms.h  —  USB serial task (core 0): commands in, telemetry/events out
//  Protocol: docs/PROTOCOL.md  (FW-15, FW-16, FW-17)
// ============================================================================
#pragma once

// Starts Serial at SERIAL_BAUD on core 0, prints the banner and the
// configuration block (FW-16), then serves commands and streams telemetry.
void commsStartTask();
