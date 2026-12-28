"""Read local Windows connection status without sending traffic to third parties."""

from __future__ import annotations

import ctypes

from domain.interfaces import NetworkProbe


class WindowsNetworkProbe(NetworkProbe):
    def is_online(self) -> bool:
        flags = ctypes.c_uint32()
        try:
            return bool(ctypes.windll.wininet.InternetGetConnectedState(ctypes.byref(flags), 0))
        except (OSError, AttributeError):
            # Unknown status should not block a request to the actual provider.
            return True
