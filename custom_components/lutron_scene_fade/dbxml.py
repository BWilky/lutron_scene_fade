"""Parse RadioRA 2 keypad scene levels from the main repeater's DbXmlInfo.xml.

Structure observed on a RadioRA 2 main repeater:

    Project/GUID                         -> prefix of every HA lutron unique_id
    Project/Areas/Area[/Areas/Area...]
      Outputs/Output        Name, UUID, IntegrationID, OutputType (ELV/MLV/NON_DIM)
      DeviceGroups/DeviceGroup/Devices/Device   (or DeviceGroups/Device)
        Device              Name, IntegrationID, DeviceType
          Components/Component  ComponentNumber, ComponentType="BUTTON"
            Button          UUID, Name, Engraving, ButtonType
              Actions/Action      Name="Press" | "Release"
                Presets/Preset/PresetAssignments/PresetAssignment
                  AssignmentName="GOTO_LEVEL" (AssignmentType 2):
                      <Delay>00:00:00.00</Delay><Fade>00:00:02.00</Fade>
                      <Level>60.00</Level><IntegrationID>53</IntegrationID>
                  AssignmentName="ADJUST_RUNTIME_HIGH_END_TRIM_WITH_GOTO_LEVEL" (43):
                      <TrimValue/><Level/><Fade/><IntegrationID/>  (no Delay)

Assignments point at outputs by IntegrationID. Home Assistant's lutron
integration keys entities as "<GUID>_<UUID>": lights/switches use the Output
UUID, scene and event entities use the Button UUID.

Parsing only reads data; nothing here talks to the repeater.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import xml.etree.ElementTree as ET

GOTO_LEVEL = "GOTO_LEVEL"


@dataclass(frozen=True)
class Output:
    integration_id: int
    uuid: str
    name: str
    area: str
    output_type: str  # ELV, MLV, NON_DIM, ...

    @property
    def dimmable(self) -> bool:
        return not self.output_type.startswith("NON_DIM")


@dataclass(frozen=True)
class Assignment:
    output_id: int
    level: float
    fade_s: float
    delay_s: float
    kind: str  # AssignmentName, e.g. GOTO_LEVEL
    trim: float | None = None


@dataclass
class ButtonScene:
    area: str
    device_name: str
    device_id: int  # keypad IntegrationID, for #DEVICE / ~DEVICE
    device_type: str
    component: int  # button ComponentNumber
    button_uuid: str
    engraving: str
    button_type: str
    action: str  # "Press" or "Release"
    assignments: list[Assignment] = field(default_factory=list)

    @property
    def key(self) -> str:
        suffix = "" if self.action == "Press" else f":{self.action.lower()}"
        return f"{self.device_id}:{self.component}{suffix}"

    @property
    def label(self) -> str:
        return f"{self.area} / {self.device_name} / {self.engraving}"

    def levels(self, include_trim: bool = False) -> dict[int, float]:
        """Target level per output IntegrationID."""
        return {
            a.output_id: a.level
            for a in self.assignments
            if a.kind == GOTO_LEVEL or include_trim
        }


@dataclass
class Ra2Database:
    guid: str
    outputs: dict[int, Output]
    scenes: list[ButtonScene]

    def scene(self, device_id: int, component: int, action: str = "Press") -> ButtonScene | None:
        for s in self.scenes:
            if (s.device_id, s.component, s.action) == (device_id, component, action):
                return s
        return None

    def scene_by_button_uuid(self, uuid: str, action: str = "Press") -> ButtonScene | None:
        for s in self.scenes:
            if s.button_uuid == uuid and s.action == action:
                return s
        return None


def lutron_time_to_seconds(value: str | None) -> float:
    """'00:00:02.00' -> 2.0. Also accepts 'MM:SS' or plain seconds."""
    if not value:
        return 0.0
    total = 0.0
    for part in value.strip().split(":"):
        total = total * 60 + float(part)
    return total


def _int(value: str | None, default: int = 0) -> int:
    try:
        return int(value) if value is not None else default
    except ValueError:
        return default


def _float(value: str | None) -> float | None:
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


def _parse_assignment(pa: ET.Element) -> Assignment | None:
    output_id = _int(pa.findtext("IntegrationID"), -1)
    level = _float(pa.findtext("Level"))
    if output_id < 0 or level is None:
        return None
    return Assignment(
        output_id=output_id,
        level=level,
        fade_s=lutron_time_to_seconds(pa.findtext("Fade")),
        delay_s=lutron_time_to_seconds(pa.findtext("Delay")),
        kind=pa.get("AssignmentName") or f"TYPE_{pa.get('AssignmentType')}",
        trim=_float(pa.findtext("TrimValue")),
    )


def _iter_devices(area: ET.Element):
    """Devices that belong directly to this area (not to nested areas)."""
    groups = area.find("DeviceGroups")
    if groups is None:
        return
    yield from groups.iter("Device")


def parse_dbxml(xml: bytes | str) -> Ra2Database:
    root = ET.fromstring(xml)
    outputs: dict[int, Output] = {}
    scenes: list[ButtonScene] = []

    for area in root.iter("Area"):
        area_name = area.get("Name") or ""

        out_parent = area.find("Outputs")
        if out_parent is not None:
            for o in out_parent.findall("Output"):
                oid = _int(o.get("IntegrationID"))
                outputs[oid] = Output(
                    integration_id=oid,
                    uuid=o.get("UUID") or "",
                    name=o.get("Name") or "",
                    area=area_name,
                    output_type=o.get("OutputType") or "",
                )

        for device in _iter_devices(area):
            components = device.find("Components")
            if components is None:
                continue
            for comp in components.findall("Component"):
                if comp.get("ComponentType") != "BUTTON":
                    continue
                button = comp.find("Button")
                if button is None:
                    continue
                for action in button.findall("./Actions/Action"):
                    assignments = [
                        a
                        for pa in action.iter("PresetAssignment")
                        if (a := _parse_assignment(pa)) is not None
                    ]
                    if not assignments:
                        continue
                    scenes.append(
                        ButtonScene(
                            area=area_name,
                            device_name=device.get("Name") or "",
                            device_id=_int(device.get("IntegrationID")),
                            device_type=device.get("DeviceType") or "",
                            component=_int(comp.get("ComponentNumber")),
                            button_uuid=button.get("UUID") or "",
                            engraving=button.get("Engraving") or button.get("Name") or "",
                            button_type=button.get("ButtonType") or "",
                            action=action.get("Name") or "",
                            assignments=assignments,
                        )
                    )

    guid = (root.findtext("GUID") or "").strip()
    return Ra2Database(guid=guid, outputs=outputs, scenes=scenes)


if __name__ == "__main__":  # python dbxml.py DbXmlInfo.xml
    import sys

    with open(sys.argv[1], "rb") as fh:
        db = parse_dbxml(fh.read())
    print(f"GUID {db.guid}: {len(db.outputs)} outputs, {len(db.scenes)} button actions")
    for s in db.scenes:
        extra = {a.kind for a in s.assignments} - {GOTO_LEVEL}
        print(
            f"[{s.key} uuid={s.button_uuid}] {s.label} ({s.button_type}, {s.action}): "
            f"{len(s.assignments)} loads" + (f"  other: {sorted(extra)}" if extra else "")
        )
        for oid, lvl in sorted(s.levels().items()):
            out = db.outputs.get(oid)
            print(f"    {oid:>4} {out.name if out else '?':<28} {lvl:6.2f}%")
