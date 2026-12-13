# Read-only Klipper status adapter for Thermal Assist M0.
#
# This file may be distributed under the terms of the GNU GPLv3 license.
from .thermal_assist_core import Supervisor


class ThermalAssist:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.enabled = config.getboolean('enabled', False)
        primary = config.get('primary_heater', None)
        auxiliary = config.get('auxiliary_heater', None)
        try:
            self.supervisor = Supervisor(
                primary, auxiliary, enabled=self.enabled, eventtime=self._now())
        except ValueError as exc:
            raise config.error(str(exc))
        if self.enabled:
            self.printer.register_event_handler('klippy:connect', self._connect)
            self.printer.register_event_handler('klippy:shutdown', self._shutdown)
            self.printer.register_event_handler('gcode:request_restart', self._restart)
            self.printer.register_event_handler('klippy:disconnect', self._disconnect)

    def _now(self):
        return self.printer.get_reactor().monotonic()

    def _connect(self):
        heaters = self.printer.lookup_object('heaters')
        primary = heaters.lookup_heater(self.supervisor.primary)
        auxiliary = heaters.lookup_heater(self.supervisor.auxiliary)
        if primary is auxiliary:
            raise self.printer.config_error('Thermal Assist heaters resolve to one object')

    def _shutdown(self):
        self.supervisor.fault('klipper_shutdown', self._now())
        self.supervisor.stop('klipper_shutdown', self._now())

    def _restart(self, print_time):
        self.supervisor.stop('host_restart', self._now())

    def _disconnect(self):
        self.supervisor.stop('host_disconnect', self._now())

    def get_status(self, eventtime):
        return self.supervisor.get_status()


def load_config(config):
    return ThermalAssist(config)
