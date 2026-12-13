"""A small DbXmlInfo.xml with the exact element/attribute shapes seen on the real repeater."""

GUID = "0123456789abcdef0123456789abcdef"

FIXTURE = f"""<?xml version="1.0" encoding="UTF-8" ?>
<!--Copyright 2010 Lutron Electronics Co., Inc. All rights reserved.    -->
<Project>
  <ProjectName ProjectName="Test" UUID="1" />
  <GUID>{GUID}</GUID>
  <XMLVer>1.0</XMLVer><DbExportDate>09/08/2026</DbExportDate>
  <Areas>
    <Area Name="Home" UUID="3" IntegrationID="0" OccupancyGroupAssignedToID="0" SortOrder="0">
      <DeviceGroups>
        <Device Name="Enclosure Device 001" UUID="10" IntegrationID="1" DeviceType="MAIN_REPEATER">
          <Components>
            <Component ComponentNumber="100" ComponentType="BUTTON">
              <Button Name="Int. Full" UUID="11" Engraving="Int. Full" ButtonType="SingleAction" PrimaryActionType="3">
                <Actions><Action Name="Press" ActionType="3"><Presets><Preset Name="Press" UUID="12"><PresetAssignments>
                  <PresetAssignment UUID="8594" AssignmentName="ADJUST_RUNTIME_HIGH_END_TRIM_WITH_GOTO_LEVEL" AssignmentType="43">
                    <TrimValue>0.00</TrimValue><Level>100.00</Level><Fade>00:00:02.00</Fade><IntegrationID>84</IntegrationID>
                  </PresetAssignment>
                </PresetAssignments></Preset></Presets></Action></Actions><Notes />
              </Button>
            </Component>
          </Components>
        </Device>
      </DeviceGroups>
      <Scenes /><ShadeGroups /><Outputs />
      <Areas>
        <Area Name="Store" UUID="5734" IntegrationID="96" OccupancyGroupAssignedToID="5736" SortOrder="11">
          <DeviceGroups>
            <DeviceGroup Name="Store Bottom" SortOrder="1">
              <Devices>
                <Device Name="KP_STORE_PHANTOM" UUID="7668" SerialNumber="0" IntegrationID="101" DeviceType="SEETOUCH_KEYPAD" GangPosition="3" SortOrder="3">
                  <Components>
                    <Component ComponentNumber="1" ComponentType="BUTTON">
                      <Button Name="Button 1" UUID="7679" Engraving="Bright" ButtonType="SingleAction" PrimaryActionType="3" ProgrammingModelID="7680" LedLogic="2">
                        <Actions><Action Name="Press" ActionType="3"><Presets><Preset Name="Press" UUID="7681"><PresetAssignments>
                          <PresetAssignment UUID="8231" AssignmentName="GOTO_LEVEL" AssignmentType="2"><Delay>00:00:00.00</Delay><Fade>00:00:02.00</Fade><Level>60.00</Level><IntegrationID>53</IntegrationID></PresetAssignment>
                          <PresetAssignment UUID="7769" AssignmentName="GOTO_LEVEL" AssignmentType="2"><Delay>00:00:00.00</Delay><Fade>00:00:02.00</Fade><Level>50.00</Level><IntegrationID>58</IntegrationID></PresetAssignment>
                          <PresetAssignment UUID="7770" AssignmentName="GOTO_LEVEL" AssignmentType="2"><Delay>00:00:00.00</Delay><Fade>00:00:02.00</Fade><Level>100.00</Level><IntegrationID>84</IntegrationID></PresetAssignment>
                        </PresetAssignments></Preset></Presets></Action></Actions><Notes />
                      </Button>
                    </Component>
                    <Component ComponentNumber="18" ComponentType="BUTTON">
                      <Button Name="Lower" UUID="7700" Engraving="" ButtonType="MasterRaiseLower" Direction="Lower" PrimaryActionType="3">
                        <Actions /><Notes />
                      </Button>
                    </Component>
                    <Component ComponentNumber="81" ComponentType="LED"><LED UUID="7701" /></Component>
                  </Components>
                </Device>
                <Device Name="Store Pico" UUID="7800" IntegrationID="110" DeviceType="PICO_KEYPAD">
                  <Components>
                    <Component ComponentNumber="2" ComponentType="BUTTON">
                      <Button Name="Button 1" UUID="7801" Engraving="On" ButtonType="DualAction">
                        <Actions>
                          <Action Name="Press" ActionType="3"><Presets><Preset Name="Press" UUID="7802"><PresetAssignments>
                            <PresetAssignment UUID="7803" AssignmentName="GOTO_LEVEL" AssignmentType="2"><Delay>00:00:00.00</Delay><Fade>00:00:00.00</Fade><Level>100.00</Level><IntegrationID>58</IntegrationID></PresetAssignment>
                          </PresetAssignments></Preset></Presets></Action>
                          <Action Name="Release" ActionType="4"><Presets><Preset Name="Release" UUID="7804"><PresetAssignments>
                            <PresetAssignment UUID="7805" AssignmentName="GOTO_LEVEL" AssignmentType="2"><Delay>00:00:00.00</Delay><Fade>00:00:02.00</Fade><Level>0.00</Level><IntegrationID>58</IntegrationID></PresetAssignment>
                          </PresetAssignments></Preset></Presets></Action>
                        </Actions>
                      </Button>
                    </Component>
                  </Components>
                </Device>
              </Devices>
            </DeviceGroup>
          </DeviceGroups>
          <Scenes /><ShadeGroups />
          <Outputs>
            <Output Name="Sconces" UUID="1903" IntegrationID="53" OutputType="ELV" Wattage="0" SortOrder="3" />
            <Output Name="Cans" UUID="1904" IntegrationID="58" OutputType="ELV" Wattage="0" SortOrder="4" />
            <Output Name="Sign" UUID="1905" IntegrationID="84" OutputType="NON_DIM" Wattage="0" SortOrder="5" />
          </Outputs>
          <Areas />
        </Area>
      </Areas>
    </Area>
  </Areas>
  <Timeclocks><Timeclock Name="TC" UUID="900"><TimeclockModes /><TimeClockEvents>
    <TimeClockEvent Name="Dusk" UUID="901"><Presets><Preset UUID="902"><PresetAssignments>
      <PresetAssignment UUID="903" AssignmentName="GOTO_LEVEL" AssignmentType="2"><Delay>00:00:00.00</Delay><Fade>00:00:02.00</Fade><Level>10.00</Level><IntegrationID>53</IntegrationID></PresetAssignment>
    </PresetAssignments></Preset></Presets></TimeClockEvent>
  </TimeClockEvents></Timeclock></Timeclocks>
</Project>
"""
