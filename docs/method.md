# Method: geometry, names and results

STEP axes: $x$ towards the nose, $y$ to the left, $z$ up, ground at $z = 0$. The flow goes
towards $-x$. Half car: symmetry at $y = 0$, $y \ge 0$ is kept.

## Domain and BOIs

Everything is measured on the global bounding box of all the parts, with
$L = x_{max} - x_{min}$ (values from `config/case.yaml`):

![Side view of the domain and the refinement boxes](images/domain.svg)

(The drawing has the nose on the left, so $x$ points to the left.)

- Side from $y_{max}$ (outer face of the wheel), top from $z_{max}$.
- Ground $z_{min}$ = bottom face of RAD.
- The BOIs extend 5 mm below the ground and beyond the symmetry plane (`boi.overshoot`):
  Ansys states that a BOI must not share topology with the model. Inside the domain the size
  field is the same.

E_V1: $L = 2975.3$ mm, $A_{ref} = 1.015\ \mathrm{m^2}$, wheels $R = 260.35$ mm, axles at
$x = 0$ and $x = -1540$ mm.

## Names -> zones -> forces

The family comes from the component prefix (`FW_`, `RW_`, `FL_`, `CH_`, `FSW_`, `RSW_`; a
leading `Simetría`, the Spanish SolidWorks mirror prefix, is removed). Within the family,
the solid name decides the zone (`W`/`S_W` -> `fsw_w` rotating, `RAD` -> `fsw_rad` moving in
translation like the ground, `ROD_n` -> `fsw_rods`, ...). Rules in `config/naming.yaml`.
The CAD names (`MORRO` = nose, `PERCY` = side pods...) are the team's SolidWorks names and
are kept as they are.

Every solid is loaded and the cut by the symmetry plane is geometric (that is why `S_*` is
not discarded by name). Before meshing, every zone is checked to fall into exactly one force
group, so that $\sum$ groups = total. Separate bars: `individual_rods: true`.

## Boundary conditions

- Inlet: $U$ (15 m/s), intensity 1 %, turbulent viscosity ratio 10. Outlet: 0 Pa.
- Ground and RAD: wall moving in translation at $U$ in $-x$. Top and side: zero shear.
- Wheels: rotating wall, axis $+y$ through the center of each wheel, $\omega = U/R$
  (57.6 rad/s in E_V1). With $\omega > 0$ the contact velocity is
  $\omega\hat{j}\times(-R\hat{k}) = -\omega R\,\hat{i}$, same as the ground.
- k-omega SST, pseudo-transient Coupled, second order, single precision.

## Results

Fluent integrates half the car and $A_{ref}$ is the frontal area of the full car, hence the
factor 2:

$$
q = \tfrac12 \rho U^2,\qquad C_D = \frac{2D}{q A_{ref}},\qquad C_L = \frac{2L}{q A_{ref}},\qquad
\%_{front} = 1 - \frac{M_y}{w_b F_z}
$$

$D$ = force in $-x$, $L = F_z$ ($C_L < 0$ is downforce), $M_y$ about the STEP origin (front
axle at ground level, it includes the $z F_x$ term), $w_b = 1540$ mm. Final value = mean of
the last 100 iterations (`results.average_last`). The forces in N in `results.json` are of
the half car.

y+ per group (columns `yplus_avg`, `yplus_max`): area-weighted average of the zones of the
group, $\bar{y}^+_G = \sum_i A_i \bar{y}^+_i / \sum_i A_i$, and facet maximum. For old runs,
`tunnelless stages <run> --only results` computes it from the `.cas/.dat`.

Outputs in `results/`: `results.json`, `forces_by_group.csv` and `monitors.png`.

## Model limits

Choices to keep in mind when reading the results:

- **Wall functions**: in E_V1, $y^+$ was 15-90 on almost the whole car (~100 on the wheels), with a
  first height of 1.65 mm. The default is now 1.4 mm.
- **Fixed iterations**: the solve runs exactly `solver.iterations`, with no convergence criterion. In
  E_V1 the forces settled around iteration 50, with ±2 N of oscillation in the total lift.
- **Contact patch (RAD)** moves with the ground. The team's earlier simulations had it at rest, so floor
  and wheel forces are not directly comparable with them.
- **Chosen without a specification**: 1 % inlet intensity, viscosity ratio 10, and 8-16 mm curvature sizing
  on the `PERCY` parts. The Q-criterion value (500, normalized) is only for display.
- **Front balance** assumes the front axle at the STEP origin. It is not checked.
- E_V1, the first reference, used `wall_omega_treatment: correlation`; the default is now `tabulated`.
