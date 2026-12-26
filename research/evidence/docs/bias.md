# Temperature-dependent bias in Analog Devices IMUs

The study asks whether linear or quadratic corrections predict the **change in mean bias**
from 25 °C better than holding the bias constant. These are typical performance
figures. They do not establish the offset of an individual unit, repeatability
across starts, or stochastic drift at a fixed temperature.

## Figure coverage

| Data sheet | Gyroscope | Accelerometer |
| --- | --- | --- |
| ADIS16470 Rev. C | p. 10, Fig. 9 | p. 10, Fig. 12 |
| ADIS16475 Rev. D | p. 11, Figs. 15–17 | — |
| ADIS16477 Rev. E | p. 12, Figs. 15–17 | — |
| ADIS16500 Rev. A | p. 11, Fig. 8 | p. 13, Figs. 16–17 |
| ADIS16501 Rev. B | p. 11, Fig. 8 | p. 13, Fig. 16 |
| ADIS16505 Rev. C | p. 11, Figs. 10–12 | p. 14, Fig. 24 |
| ADIS16507 Rev. A | p. 11, Figs. 10–12 | p. 14, Figs. 24–25 |

A dash indicates no trace in this study. The digitization retains the signed
mean, source units, figure coordinates, archive link and sweep direction where
given. Dispersion envelopes and individual device traces cannot substitute for
a labeled mean. Reused artwork across parts provides no independent replication.

## Screening a linear model

Interpolate the mean at 25 °C and subtract it from the published trace. Sample
every 5 °C from −20 to +60 °C (−5 to +60 °C for ADIS16470 to stay inside the
trace). Fit a least-squares line through zero change at 25 °C. Keep that
reference fixed and exclude its point from training and scoring.

Split the remaining temperatures into three contiguous groups. Hold out
each group in turn, refit on the rest and compute a pooled root mean square
error across the held-out predictions. Repeat with four and five groups.
Export only when the worst of the three scores improves on zero change by
more than half the plotted stroke width in vertical data units. This is a
graphical screening threshold. Adjacent points share a source curve, so the
scores cannot quantify uncertainty across hardware units.

For example, the ADIS16470 gyroscope error falls from 0.0242 to 0.0140 °/s
under this test. The ADIS16500 gyroscope error increases from 0.0229 to
0.0252 °/s. Its nonlinear response remains visible without a profile export.

## Using the results

Run `python -m research.evidence.bias_trace` with PyMuPDF and the source PDFs
to recover the traces. Run `python -m examples.studies.bias_study` from the repository
root to build `artifacts/bias-study.zip` from the stored coordinates.
Inspect `bias-study.json` for all 22 figures, including nine withheld linear fits.
Thirteen figures support 17 experimental linear profiles across 12 devices because
the two ADIS16507 accelerometer sweeps each cover three suffixes.

Six additional files ending in `-quadratic.json` cover the four figures
below. ADIS16507-1 has separate gyroscope and accelerometer experiments.
Each file starts from nominal and changes only one sensor's thermal bias.
Use one file per run. The default catalog profiles remain unchanged.

For each fitted coefficient convert °/s by multiplying by π/180, mg by
0.00980665, or mm/s² by 0.001. The simulator applies the linear coefficient
per °C and the quadratic coefficient per °C² to the temperature difference
from 25 °C. Only the chart restores the original 25 °C offset.

Equal coefficients on X, Y and Z are an assumption. Select warming and
cooling fits separately. The model does not switch automatically, reproduce
thermal history or enforce the study interval. Keep inputs within the
indicated interval. These profiles remain separate from sensitivity fits.

## Does a nonlinear response explain the withheld curves?

Two of the nine withheld figures support further study of curvature.
The ADIS16505-1 and ADIS16507-1 gyro means bend enough for a quadratic
to outperform both a straight line and a constant. The other seven
withheld curves do not clear the graphical threshold consistently.
The quadratic also improves two already screened accelerometer fits
during cooling. The four figures appear in two very similar pairs.
Treat them as two patterns, without assuming four independent tests.

Use ΔT = T − 25 °C and fit the change as a ΔT + b ΔT² with no free
offset. Repeat the blocked test on 5 °C and 10 °C grids, starting at the
lower endpoint and always including the upper endpoint. For ADIS16470
the coarse grid ends with a 5 °C interval. Compare RMS errors on the
same held-out temperatures. The margin below is the smallest reduction
from the better of constant and linear prediction in each of six checks.

| Device and figure | Unit | a per °C | b per °C² | Margin | Half stroke |
| --- | --- | ---: | ---: | ---: | ---: |
| ADIS16505-1 gyro Fig. 10 | °/s | 0.001338 | 0.00001777 | 0.00779 | 0.00435 |
| ADIS16507-1 gyro Fig. 10 | °/s | 0.001339 | 0.00001782 | 0.00782 | 0.00435 |
| ADIS16500 accel Fig. 17 | mm/s² | 0.06125 | −0.0009981 | 0.485 | 0.347 |
| ADIS16507 accel Fig. 25 | mm/s² | 0.06125 | −0.0009981 | 0.485 | 0.347 |

In `bias-study.json`, each `curvature` record contains the full-grid
5 °C coefficients [a, b] in source units and the six scores. A negative
margin means the quadratic lost at least one comparison. These checks
share the same artwork and calibration point. Grid spacing tests sensitivity
to interpolation, without adding observations. Each quadratic export uses the
jointly estimated `thermal_bias_coefficient` and
`thermal_bias_quadratic_coefficient`. Substituting the slope from a separate
linear fit would change the prediction. The study stores both coefficients
in `coefficients_si` and the simulator response in source units in `curve`.

After extracting the study, inspect the isolated deterministic term with
the current package. Older releases cannot read the new quadratic field.

```python
from imu_error_model import LinearThermalModel, load_profile_document

profile = load_profile_document("ADIS16505-1-gyroscope-mean-quadratic.json")
thermal = LinearThermalModel(profile.config.gyroscope)
for temperature in (-20, 25, 60):
    print(temperature, thermal.evaluate(temperature).bias_offset)  # rad/s
```

## What is lost by ignoring sweep direction?

In ADIS16500 Figs. 16–17 and ADIS16507 Figs. 24–25, subtract the warming
accelerometer mean from the cooling mean at each temperature from −20 to
+60 °C in 5 °C steps. Both pairs give the following approximate gaps.

| Temperature | −10 °C | 0 °C | 25 °C | 40 °C | 60 °C |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cooling minus warming (mm/s²) | 2.54 | 2.28 | 2.19 | 1.46 | 0.26 |

The sum of the two half strokes is 0.69 mm/s². The gap at 25 °C exceeds
that graphical scale, while the 60 °C difference falls below it.
For equal weights the best single prediction at each temperature is
the midpoint of the two means. Its RMS error across both branches is
half the RMS gap, **0.97 mm/s²**. Even an unrestricted function of
temperature alone cannot do better on these absolute means. Subtracting
each branch's own 25 °C mean reduces this bound to **0.41 mm/s²**.
That calculation presupposes knowledge of the direction at calibration.
The warming record stores the paired results under `sweep_gap`.

The figures alone cannot separate thermal lag, calibration history and
repeatable hysteresis. Avoid switching profiles at a reversal. To test
for hysteresis, log chamber and sensor temperature alongside stationary
output at fixed orientation. Repeat full and partial cycles at multiple
rates, hold at matched temperatures until equilibrated and compare the
same units after warming and cooling. Preserve power state across each
loop and repeat across starts to isolate startup offsets. Reserve complete
cycles and units for validation before introducing a stateful correction.
