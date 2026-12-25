# Supplementary hardware evidence

The [register](register.json) preserves the 2026-12-25 research package
independently of runtime profiles. All 1,410 parameter records are retained.
The package covers 66 identifiers. Of these, 55 match catalog devices
(1,268 records). Eleven historical HG1700 identifiers have no match.
A null match keeps their 142 records out of the generated device pages.

Regenerate with `python -m research.evidence.ingest /path/to/imu_research_package.zip`
and rebuild with `python -m scripts.ci catalog`. The importer reads only
imu_research_evidence.json. The CSV files repeat subsets of that data.
The input digest covers the JSON bytes. Each row inherits the device label
from its group and joins to sources by source_id. The importer verifies
the repeated citation fields before removing duplicates and discards
session-specific search tokens. The original classification belongs to the
contributor. It does not constitute independent qualification.

Of 47 sources, 12 carry supplied PDF digests. Six matched local PDF bytes
during review (h1930, h4930m, h1700, s80, trimcross and gs520).
The 25 supplied archive entries are index matches. None arrived with verified
replay. Existing catalog capture checks remain separate.

## Reconciliation

- HG5700 N61-2474-000-001, June 2021, page 1. The CA01 entry is
  0.006 °/√h followed by footnote 2. This corrects the previous 0.0062
  transcription in both profiles. The shared gyro coefficient becomes
  1.745329252 × 10⁻⁶ rad/s/√Hz. Equal axes remain a modeling assumption.
  The historical 30 µg acceleration stability entry does not replace 35 µg.

- HG1930 N61-1637-001-002, December 2018, page 2. Footnotes 4 and 5
  separate roll from pitch and yaw. The standard BA50 and CA50 profiles
  already implement 0.125, 0.09, 0.09 °/√h. Typical profiles remain separate.

- HG4930 AA51, BA51 and CA51 retain separate factory-fresh and ten-year
  profiles. The July 2017 document, page 6, table 5, corroborates the
  0.175, 0.125 and 0.09 °/√h navigation maxima. Its separate CA51 typical
  entry at 25 °C is 0.05 °/√h. Preserve these conditions.

- HG1700 N61-1619-000-001 and -002, page 2, disagree by a factor of ten
  on maximum velocity random walk. The 2018 value is 0.65 ft/s/√h.
  Honeywell-based coefficients follow 0.065 ft/s/√h from February 2022.
  AG58 baseline uses the integrator's 0.020 m/s/√h.

- ADIS16500 Rev. A, page 4. The 10–40 Hz unfiltered accelerometer
  densities and the walk-derived coefficients differ by 35.4% on X/Y
  and 33.1% on Z. Retain both parameterizations. The data do not establish
  that spectral sidedness alone explains this difference. The [figure
  study](../allan/README.md) already covers Figure 15 on page 13.

- Cat 563-0598 already lists PWM. The sensor protocol remains unconfirmed.
  GS520 proxy ranges stay separate from missing native measurements.

No time constants, process distributions, clipping behavior or independent
axis performance are inferred from this import. Dataset leads and proposed
changes remain research items.
