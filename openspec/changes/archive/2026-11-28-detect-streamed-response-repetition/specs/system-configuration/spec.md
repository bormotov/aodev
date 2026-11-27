# Spec Delta

## ADDED Requirements

### Requirement: Stream repetition thresholds are configurable startup options

Regular Python servers SHALL expose `repetition_detection.min_fragment_length` and `repetition_detection.repeat_count` with their winning sources. Defaults SHALL be 128 Unicode code points and 8 consecutive copies. Valid integer ranges SHALL be 1 through 4096 and 2 through 32, respectively. The detector SHALL support repeating units up to 4096 code points.

#### Scenario: File and environment values use normal precedence
- **WHEN** the same threshold is set in a managed or explicit TOML file and by its corresponding `AODEV_REPETITION_DETECTION_MIN_FRAGMENT_LENGTH` or `AODEV_REPETITION_DETECTION_REPEAT_COUNT` environment variable
- **THEN** the effective startup value and its source reflect the environment override
- **AND** the shared CLI harness resolves those options through the same configuration layers

#### Scenario: Managed changes take effect at restart
- **WHEN** an authenticated client stages a valid threshold or uses null to remove the managed override with the current revision
- **THEN** system configuration reports the pending change under the existing rules and the running process keeps its startup value
- **AND** after restart the harness uses the new effective value under normal precedence

#### Scenario: Invalid thresholds are rejected
- **WHEN** a supplied threshold is a boolean, non-integer, or outside its allowed range
- **THEN** startup rejects the invalid configuration or managed PATCH rejects the write atomically, as applicable
