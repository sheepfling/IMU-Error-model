"""Cat assembly facts for the explorer. Unknown measurements stay null."""

from math import radians

from pydantic import BaseModel, computed_field


class Assembly(BaseModel, frozen=True, extra="forbid"):
    part: str
    application: str
    voltage_v: tuple[float, float] | None = None
    connector: str | None = None
    interface: str | None = None
    operating_c: tuple[int, int] | None = None
    length_width_height_in: tuple[float, float, float] | None = None
    mass_lb: float | None = None
    note: str = ""

    @computed_field
    @property
    def source(self) -> str:
        return f"https://parts.cat.com/en/catcorp/product/{self.part}"
    ####

    @computed_field
    @property
    def dimensions_mm(self) -> tuple[float, ...] | None:
        if self.length_width_height_in is None:
            return None
        ####
        return tuple(round(x * 25.4, 3) for x in self.length_width_height_in)
    ####

    @computed_field
    @property
    def mass_kg(self) -> float | None:
        return None if self.mass_lb is None else round(self.mass_lb * 0.45359237, 4)
    ####
####


ASSEMBLIES = (
    Assembly(part="333-8538", application="Inertial measurement", voltage_v=(7.2, 17),
             connector="6 pin", interface="CAN", operating_c=(-40, 85),
             length_width_height_in=(4.5, 3.7, 2.5), note="Higher-layer protocol unknown."),
    Assembly(part="433-6936", application="Six degrees of freedom", voltage_v=(9, 32),
             connector="6 socket CA", length_width_height_in=(4.21, 3.63, 2.72),
             note="GS420 identification comes from a secondary parts list."),
    Assembly(part="563-0598", application="Boom and stick position", voltage_v=(7, 32),
             connector="6 pin AMPSEAL 16", interface="PWM", length_width_height_in=(4.33, 1.81, 4.33),
             note="Cat lists PWM. No device-specific CAN evidence or signal scaling established."),
    Assembly(part="596-7347", application="Inertial measurement", voltage_v=(9, 32),
             operating_c=(-40, 85), length_width_height_in=(4.33, 2.95, 1.31), mass_lb=0.44,
             note="Aluminum alloy. Magnetic outputs and axis count unconfirmed. Listed in kit 642-3881."),
    Assembly(part="670-0535", application="Grade control and guidance",
             note="No electrical specification or replacement part established."),
    Assembly(part="552-6116", application="GS510", voltage_v=(9, 32), connector="4 pin DT",
             interface="CAN", length_width_height_in=(5.45, 2.78, 1.3), note="Polyamide housing. A4050."),
    Assembly(part="470-4959", application="GS520", voltage_v=(9, 32), connector="5 pin",
             interface="CAN", length_width_height_in=(5.41, 2.65, 1.74), note="Aluminum housing. A4050."),
)


class GS520Sheet(BaseModel, frozen=True, extra="forbid"):
    """Model-level evidence kept separate from Cat assembly specifications."""

    sheet: str = "https://www.sitechnorcal.com/sites/default/files/2022-08/SpecSheet-GS520_Sensor.pdf"
    rate_source: str = "https://sitech.dk/produkter/maskinstyring/trimble-maskinstyring-dozer"
    range_g: float = 20
    range_deg_s: float = 250
    resolution_deg_s: float = 0.23
    resolution_as_printed: str = "2922 micro-g/sec^2"
    output_hz: float = 100

    @computed_field
    @property
    def range_m_s2(self) -> float:
        return round(self.range_g * 9.80665, 6)
    ####

    @computed_field
    @property
    def range_rad_s(self) -> float:
        return radians(self.range_deg_s)
    ####

    @computed_field
    @property
    def resolution_rad_s(self) -> float:
        return radians(self.resolution_deg_s)
    ####

    @computed_field
    @property
    def output_period_s(self) -> float:
        return 1 / self.output_hz
    ####
####
