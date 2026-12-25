# Temperature-dependent bias in Analog Devices IMUs

The study asks whether a single linear correction predicts the **change in mean bias**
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
to recover the traces. Run `python -m examples.bias_study` from the repository
root to build `artifacts/bias-study.zip` from the stored coordinates.
Inspect `bias-study.json` for all 22 figures, including nine withheld fits.
Thirteen figures support 17 experimental profiles across 12 devices because
the two ADIS16507 accelerometer sweeps each cover three suffixes.

Each profile starts from nominal and changes only one sensor's
`thermal_bias_coefficient`. Convert the fitted slope per °C from °/s by
multiplying by π/180, from mg by 0.00980665, or from mm/s² by 0.001.
The simulator adds this SI coefficient times the temperature difference
from 25 °C. Only the chart restores the original 25 °C offset.

Equal coefficients on X, Y and Z are an assumption. Select warming and
cooling fits separately. The model does not switch automatically, reproduce
thermal history or enforce the study interval. Keep inputs within the
indicated interval. These profiles remain separate from sensitivity fits.
