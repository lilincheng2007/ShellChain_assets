# CODEBUDDY.md

This file provides guidance to CodeBuddy Code when working with code in this repository.

## Repository status

This is currently a **design-only repository**, not an executable codebase. Its only project document is `弹链_制造配方与设施设计_v0.3_精简版.md`, the specification for the first web demo or Godot vertical slice of the game 《弹链》.

There are currently no source files, dependency manifests, project files, CI workflows, or test configurations. Do not assume that either a web or Godot implementation has been chosen or created.

## Commands

Asset builds are Blender Python pipelines (this machine: `C:\Program Files\Blender Foundation\Blender 5.2\blender.exe`). Each script procedurally builds the model, validates sockets/footprint/triangle budget, saves the `.blend`, exports `.glb`, and round-trip verifies the export.

```powershell
# 战地回收站 (2x2 facility, 2 in / 2 out sockets)
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/facilities/recycling_station/source/build_recycling_station.py

# 熔炉 (2x2 facility, 1 in / 1 out sockets)
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/facilities/furnace/source/build_furnace.py

# 机械加工台 (2x2 facility, 2 in / 2 out sockets)
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/facilities/mechanical_fabricator/source/build_mechanical_fabricator.py

# 传送带套件 (straight + 90° corner)
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/conveyors/source/build_conveyor_kit.py

# 回收站预览渲染 -> assets/facilities/recycling_station/export/preview.png
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/facilities/recycling_station/source/render_preview.py

# 熔炉预览渲染 -> assets/facilities/furnace/export/preview*.png
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/facilities/furnace/source/render_preview.py

# 机械加工台预览渲染 -> assets/facilities/mechanical_fabricator/export/preview*.png
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/facilities/mechanical_fabricator/source/render_preview.py

# 钢锭 (conveyor cargo item, base pivot at local Z=0)
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/cargo/steel_ingot/source/build_steel_ingot.py

# 钢锭预览渲染 -> assets/cargo/steel_ingot/export/preview.png
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/cargo/steel_ingot/source/render_preview.py

# 弹壳 (conveyor cargo item, single casing, base pivot at local Z=0)
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/cargo/shell_casing/source/build_shell_casing.py

# 弹壳预览渲染 -> assets/cargo/shell_casing/export/preview.png
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/cargo/shell_casing/source/render_preview.py

# 机械件 (conveyor cargo item, gear + hub + shaft assembly, base pivot at local Z=0)
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/cargo/mechanical_part/source/build_mechanical_part.py

# 机械件预览渲染 -> assets/cargo/mechanical_part/export/preview.png
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/cargo/mechanical_part/source/render_preview.py

# 导线 (conveyor cargo item, wire spool, base pivot at local Z=0)
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/cargo/wire/source/build_wire.py

# 导线预览渲染 -> assets/cargo/wire/export/preview.png
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/cargo/wire/source/render_preview.py

# 铁质残骸 (conveyor cargo item, scrap pile, base pivot at local Z=0)
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/cargo/iron_scrap/source/build_iron_scrap.py

# 铁质残骸预览渲染 -> assets/cargo/iron_scrap/export/preview.png
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/cargo/iron_scrap/source/render_preview.py

# 导能线束 (enemy-drop cargo item, connector + cable bundle, base pivot at local Z=0)
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/cargo/power_harness/source/build_power_harness.py

# 导能线束预览渲染 -> assets/cargo/power_harness/export/preview.png
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/cargo/power_harness/source/render_preview.py

# 碳化甲片 (enemy-drop cargo item, laminated armor plate + ember cracks, base pivot at local Z=0)
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/cargo/carbon_plate/source/build_carbon_plate.py

# 碳化甲片预览渲染 -> assets/cargo/carbon_plate/export/preview.png
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/cargo/carbon_plate/source/render_preview.py

# 碳粉 (conveyor cargo item, open bin + carbon heap, base pivot at local Z=0)
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/cargo/carbon_powder/source/build_carbon_powder.py

# 碳粉预览渲染 -> assets/cargo/carbon_powder/export/preview.png
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python assets/cargo/carbon_powder/source/render_preview.py
```

No lint/test commands exist yet. Add verified commands here as implementation files appear.

## Product architecture

The specification defines one closed gameplay and production loop:

`enemy drops -> collection -> material processing -> ammunition assembly -> logistics -> turret buffering/sorting/loading -> firing -> more enemy drops`

The field recycling station anchors the loop. It is free, cannot be removed, collects nearby drops, and can turn common scrap directly into low-grade ammunition. This fallback, together with guaranteed scrap drops and initial ammunition, prevents production deadlocks.

### Production layers

1. **Enemy drops** — Four raw material types carry distinct progression roles: common iron scrap sustains production; wiring enables automation; carbonized armor unlocks armor piercing; unstable fuel cores unlock area damage.
2. **Shared intermediates** — Seven common intermediates deliberately collapse detailed parts such as plates, rods, gears, springs, motors, and servos into `机械件` (mechanical parts). Do not reintroduce those subdivisions unless they create a concrete gameplay decision.
3. **Facilities** — Six facilities cover collection/smelting, mechanical fabrication, material processing, ammunition assembly, and turret/logistics assembly. Several former specialized machines are intentionally merged to keep the vertical slice small.
4. **Ammunition** — Five ammunition types form a progression from always-available scrap rounds to standard, incendiary, armor-piercing, and multi-stage cluster rounds. Cluster rounds are the sole advanced multi-step product in the first slice.
5. **Logistics and turret consumption** — Conveyors and splitters route finished ammunition to frontline caches and turrets. A turret consumes ammunition through `receive -> buffer -> sort -> load -> fire`.

### Turret model

The first slice has one turret model, `轻型制造塔` (light manufacturing turret). Its behavior is specialized by exactly one internal module:

- `化学灌装模块` unlocks incendiary and cluster ammunition for crowd control.
- `硬芯加工模块` unlocks armor-piercing ammunition for armored enemies.

The one-module limit creates the intended tactical split without requiring multiple turret types. The turret interior and the visible journey of ammunition from factory to impact are central presentation goals, not incidental detail.

### Demo progression

The three waves introduce systems in dependency order:

1. **Wave 1:** common scrap, recycling, smelting, mechanical fabrication, standard rounds, and the basic turret establish the core loop.
2. **Wave 2:** fuel cores and wiring introduce material processing, automation inputs, the chemical module, and incendiary crowd control.
3. **Wave 3:** carbonized armor introduces armor-piercing production, the cluster-round multi-line workflow, and specialization across turrets.

Enemy drops are therefore progression gates: each new enemy type supplies materials used to counter later threats. Wave composition must be disclosed in advance so production changes are deliberate rather than reactive guessing.

## Scope constraints from the specification

Keep the initial implementation within the documented content budget: 4 drop materials, 7 common intermediates, 6 facilities, 5 ammunition types, 1 turret model, 2 internal modules, 5 logistics/maintenance objects, 4–5 enemy types, and 3 waves.

The following systems are explicitly deferred until the core loop, visible turret production, and ammunition/logistics switching are validated:

- power, heat, cooling, failure rates, shields, and automatic repair;
- drones and additional turret families;
- crystal, nano, phase, magnetic-rail, and other advanced material/ammunition chains;
- specialized advanced processing facilities.

Preserve the anti-deadlock rules in section 9 of the specification, especially guaranteed common scrap, direct fallback-ammunition production, a free initial turret with ammunition, guaranteed first-time special drops, low-efficiency universal damage from basic rounds, 75% iron recovery from dismantling mistaken ammunition, and non-destructive conveyor failures.

## Source of truth

Use `弹链_制造配方与设施设计_v0.3_精简版.md` as the authority for exact recipes, quantities, facility responsibilities, wave composition, scope, and validation goals. This file summarizes relationships; it does not replace the specification tables and rules.