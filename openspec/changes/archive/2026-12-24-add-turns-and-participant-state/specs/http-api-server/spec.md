# Spec Delta

## ADDED Requirements

### Requirement: Execution-specific finalization
Cancellation, error handling and recovery SHALL finalize only the matching active turn and preserve its snapshot. Late callbacks MUST NOT release a newer turn's reservation or publish a second terminal outcome.

#### Scenario: Cancel a previous turn
- **WHEN** a client repeats cancellation for a terminal turn after a new turn starts
- **THEN** the earlier outcome is returned unchanged and the newer turn remains active

#### Scenario: Recover interrupted generation
- **WHEN** startup finds an interrupted running turn without recoverable work
- **THEN** it records failure with server_restarted and a finish time against that ID and clears its reservation

#### Scenario: Recover durable input
- **WHEN** startup finds a pending input request or accepted answer awaiting resumption
- **THEN** the original turn retains its reservation and identity through recovery
