# Structural Automotive Metals: Alloys, HPDC & Stamping Trade-Offs (L3 Reference)

## 1. Structural Metal Catalog Specifications (`data/materials_knowledge_fabric.json`)

| Material ID | Full Name | Density (`g/cm³`) | Yield (`MPa`) | UTS (`MPa`) | Modulus (`GPa`) | Specific Yield (`MPa/(g/cm³)`) | Max Temp (`°C`) | Derating (`/ 10 °C > 25 °C`) | Wall Window (`mm`) | Process | Cost Index |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `6061-T6` | Wrought / Extruded Aluminum | `2.70` | `276.0` | `310.0` | `68.9` | `102.2` | `150.0` | `0.6%` (`0.006`) | `2.0 – 25.0` | CNC Extrusion / Stamping & Machining | `2.2` |
| `ADC12` | High-Pressure Die-Cast Aluminum | `2.74` | `165.0` | `310.0` | `71.0` | `60.2` | `165.0` | `0.8%` (`0.008`) | `2.5 – 12.0` | High-Pressure Die Casting (HPDC) | `1.6` |
| `DP600` | Dual-Phase Structural Steel | `7.85` | `380.0` | `600.0` | `207.0` | `48.4` | `300.0` | `0.2%` (`0.002`) | `1.2 – 10.0` | Progressive Die Sheet Stamping + E-Coat | `1.4` |

## 2. Deterministic Cantilever Bending Mechanics
Executed inside `evaluate_material_and_safety_factor`:
- **Section Modulus:** `Z = (b * t^2) / 6` (critical mounting flange width `b` and wall thickness `t` in `mm`).
- **Peak Cyclic Fillet Bending Stress:** `sigma_peak = K_t * (F * L_eff * K_cyclic) / Z` where `K_cyclic = 1.25` (cyclic powertrain vibration) and `K_t = 1.15` (root fillet stress concentration).
- **Thermal Yield Derating:** `sigma_y(T) = sigma_y0 * (1 - rate * max(0.0, T - 25.0) / 10.0)`.
- **Dynamic Yield Safety Factor:** `computed_safety_factor = sigma_y(T) / sigma_peak` (`>= 2.0` required by default).
- **Mass Budget Gate:** `computed_mass_g = (mesh_volume_mm3 / 1000.0) * density_g_cm3 <= max_mass_budget_g`.

## 3. Process DFM & EV Lightweighting Guidance
1. **Why `6061-T6` Wins EV Powertrain Brackets (`450 N`, `110 °C`, `160 g`):** Offers `> 2.1x` the specific yield strength of `DP600` and `1.7x` that of `ADC12`, qualifying comfortably above `SF = 2.0` while cutting steel mass by `~65%`.
2. **HPDC (`ADC12`) Risk Controls:** Enforce `>= 2.5 mm` minimum cast wall thickness and `>= 2°` draft angles; inspect root fillets for gas-porosity knockdown under high-cycle tensile vibration.
3. **Steel (`DP600`) Down-Gauging vs. Rejection:** Because `7.85 g/cm³` exceeds tight EV mass budgets (`MASS_BUDGET_EXCEEDED`), qualify `DP600` only when thermal duty exceeds `165 °C`, crash energy absorption dominates, or sheet gauge is down-gauged toward `1.2 – 2.0 mm` with E-Coat corrosion protection.
4. **Recoverable Error Handling:** On `INSUFFICIENT_SAFETY_FACTOR`, use `suggested_parameters` to apply `reinforce_stl_flange` (or switch from `ADC12` to `6061-T6`). On `MASS_BUDGET_EXCEEDED`, evaluate lighter alloys (`6061-T6`) or flange-reinforced `PA66-GF30`, or request an engineer mass-budget review.
