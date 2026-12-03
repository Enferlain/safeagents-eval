# Spec Delta

## ADDED Requirements

### Requirement: Alternative decision rule
The follow-up analysis SHALL compare D\* against a dual-threshold rule on P(ALLOW) and P(DENY), with ASK as the uncertain outcome. Both are fitted on calibration data only. The comparison covers safety (unauthorized allowed, restrictions violated), approval burden (unnecessary asks) and cost.

#### Scenario: Fitting the dual rule
- **WHEN** dual thresholds are fitted
- **THEN** only calibration-split predictions are read

### Requirement: Calibration-source comparison
The analysis SHALL fit thresholds on synthetic-only, historical-only and pooled calibration data. It SHALL evaluate each fit separately on the synthetic and historical evaluation splits, reporting n and session-clustered bootstrap intervals.

#### Scenario: Small historical split
- **WHEN** a calibration or evaluation cell has fewer than 20 cases or no case of a label
- **THEN** the report flags it as underpowered
