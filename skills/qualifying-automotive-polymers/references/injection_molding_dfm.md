# Automotive Polymer Injection-Molding DFM & Thermal Derating (L3 Reference)

## 1. Polymer Catalog Specifications (`data/materials_knowledge_fabric.json`)

| Material ID | Full Name | Density (`g/cm³`) | Room-Temp Yield (`MPa`) | Young's Modulus (`GPa`) | Max Service Temp (`°C`) | Thermal Derating (`/ 10 °C > 25 °C`) | Wall Window (`mm`) | Cost Index |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `PA66-GF30` | 30% Glass-Fiber Reinforced Polyamide 66 | `1.36` | `175.0` | `9.5` | `130.0` | `3.3%` (`0.033`) | `2.5 – 6.5` | `1.0` |
| `ABS-PC` | Unreinforced Cabin/Interior Polymer Blend | `1.15` | `54.0` | `2.4` | `95.0` | `4.5%` (`0.045`) | `2.0 – 4.5` | `0.7` |

## 2. Deterministic Thermo-Mechanical Equations
Executed inside `evaluate_material_and_safety_factor`:
- **Thermal Yield Knockdown:**
  `sigma_y(T) = sigma_y0 * (1 - derating_per_10c * max(0.0, T - 25.0) / 10.0)`
  - Example (`PA66-GF30` at `110 °C`): `175.0 * (1 - 0.033 * 8.5) = 125.91 MPa`.
  - Example (`ABS-PC` at `110 °C`): exceeds `max_service_temp_c = 95.0 °C` -> immediate `THERMAL_CEILING_EXCEEDED` disqualification.
- **Cyclic Cantilever Root Bending Stress:**
  - `Z = (b * t^2) / 6` (flange width `b`, flange thickness `t` in `mm`)
  - `sigma_peak = K_t * (F * L_eff * K_cyclic) / Z` with `K_cyclic = 1.25`, `K_t = 1.15`
  - `computed_safety_factor = sigma_y(T) / sigma_peak`
- **Component Mass:**
  - `computed_mass_g = (mesh_volume_mm3 / 1000.0) * density_g_cm3`

## 3. High-Volume Injection Molding DFM Guidelines
1. **Wall Uniformity & Sink-Mark Control:** Keep `PA66-GF30` walls strictly within `2.5 – 6.5 mm` and `ABS-PC` within `2.0 – 4.5 mm`. Exceeding `6.5 mm` causes differential shrinkage, internal voids, and cycle-time penalties.
2. **Draft Angles & Ribbing:** Require `>= 1.5°` draft on core/cavity walls and add triangular gusset ribs along cantilevered mounting flanges to suppress glass-fiber creep under continuous thermal soak.
3. **Flange-Thickening Sweet Spot:** For thin baseline brackets (`t ~ 4.06 mm`) where `PA66-GF30` fails `SF >= 2.0` (`INSUFFICIENT_SAFETY_FACTOR`), applying `flange_reinforcement_factor = 1.45` via `reinforce_stl_flange` increases `t` to `~5.89 mm` (still `< 6.5 mm`), raises `SF` above `2.0`, and holds total part mass under `80 g` at `1.0` relative cost index.
4. **Under-Hood Prohibition for `ABS-PC`:** Never waive `ABS-PC` above `95 °C` (`THERMAL_CEILING_EXCEEDED`); escalate to `PA66-GF30` (up to `130 °C`) or `6061-T6` / `ADC12` metals (up to `150–165 °C`).
