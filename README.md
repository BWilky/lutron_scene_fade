# Lutron Scene Fade

Fades a RadioRA 2 keypad scene over minutes or hours. It reads each button's programmed
levels from the main repeater's `DbXmlInfo.xml`, then moves every light in the scene
toward its level through Home Assistant's own `lutron` light and switch entities.

## Requirements

A Lutron RadioRA 2 system already set up in Home Assistant with the built-in **Lutron** integration.

## Install

With [HACS](https://hacs.xyz): **HACS → ⋮ → Custom repositories**, add
`https://github.com/BWilky/lutron_scene_fade` as an **Integration**, then install **Lutron Scene Fade**.

By hand: copy `custom_components/lutron_scene_fade` into `/config/custom_components/`.

Then:

1. Restart Home Assistant.
2. Go to **Settings → Devices & services → Add integration → Lutron Scene Fade** and confirm.
   It picks up the repeater's address from your existing Lutron integration, so there is
   nothing to type.

On startup it downloads `DbXmlInfo.xml` in the background. The repeater takes about
30 seconds to build the file. After you reprogram the system, call `lutron_scene_fade.reload`.

## Use

```yaml
action: lutron_scene_fade.fade_to_scene
data:
  scene: scene.kp_store_phantom_bright   # any Lutron keypad scene entity
  duration: "00:30:00"
```

| Field | Default | Meaning |
|---|---|---|
| `scene` | required | A `scene.*` entity from the Lutron integration |
| `duration` | required | Total time for the transition |
| `curve` | `linear` | `linear` or `ease_in_out` |
| `min_step` | `1.0` % | Target change per command |
| `min_interval` | `15` s | Never command one light more often than this |
| `max_interval` | `120` s | Longest single glide asked of a dimmer |
| `include_trim` | `false` | Also use high-end-trim assignments (used by some whole-house buttons) |

Other services:

- `lutron_scene_fade.get_scene`: returns a scene's levels, with entity IDs, plus any active fades.
- `lutron_scene_fade.stop`: stops the given lights, or every fade if none are given.
  Each light finishes its current short glide, then holds.
- `lutron_scene_fade.reload`: downloads `DbXmlInfo.xml` again.

`fade_to_scene` can return a plan summary (`response_variable:`), listing each light's start
and end percent, its number of steps and the interval between them.

## How the steps are worked out

For each light, the time per step is the time the ramp takes to move `min_step` percent.
That time is clamped between `min_interval` and `max_interval`. Every step tells the dimmer
to glide to the next point over exactly that interval, so the light keeps moving, with no
visible jumps and no pause between steps.

Points are rounded to Home Assistant's 0–255 brightness scale. A step that wouldn't change
the rounded level is skipped and the light holds. Examples over 30 minutes:

- 0 → 60 %: 60 glides of 30 s each
- 100 → 50 %: 50 glides of 36 s each
- 60 → 50 %: 15 glides of 120 s each (capped by `max_interval`)

Across all lights, commands are spaced at least 0.2 s apart, so the repeater gets no more
than 5 per second. A delayed command gets a shorter glide, so the light still arrives on time.

## Behavior

- **Manual changes win.** If a light changes to a level the fade didn't send (keypad,
  Pico, app or another automation), that light is dropped from the fade and the rest carry on.
  The integration fires `lutron_scene_fade_released` with `reason: override`.
- **New fades take over.** Starting a fade that includes a light already fading moves that
  light to the new fade.
- **Switched (non-dim) loads** turn on at the start of a fade, or off at the end.
- **When a fade finishes**, the integration fires `lutron_scene_fade_finished` with the scene
  and entities. You can use it to chain the next scene.
- **Restarts:** a fade in progress is lost when Home Assistant restarts.
- Only lights in the scene are touched, just like pressing the keypad button.

## Before relying on it

Try it first on one small room, with a short fade such as 5 minutes. The repeater's command
throughput hasn't been measured. If you fade large scenes quickly, raise `min_step` or
`min_interval` to send fewer commands.

## Tests

```bash
pip install pytest-homeassistant-custom-component
pytest            # from this folder
```

The tests use a cut-down `DbXmlInfo.xml` with the same structure as a real repeater's,
and mocked light services. They never touch real hardware.

To list every scene and level from your real file:

```bash
curl -o DbXmlInfo.xml http://<repeater address>/DbXmlInfo.xml
python custom_components/lutron_scene_fade/dbxml.py DbXmlInfo.xml
```
