# Spec Delta

## ADDED Requirements

### Requirement: Bounded result and output previews on board reads

With task-result-history, preview providers SHALL include recent_results on board and individual card GETs with the first min(3, result_count) entries in history order. Each carries ID, creation time, outcome, available author and worker attribution and the first 120 Unicode code points of any summary (or all if shorter). Legacy results without summaries retain their slot. Older providers may omit previews.

#### Scenario: History agreement

- **WHEN** a client reads a board, card and history at the same revision with four results sharing a timestamp
- **THEN** both previews identify the first three committed entries in newest-first history order, including failed and cancelled outcomes
- **AND** a supported empty history has an empty array and zero count

### Requirement: Output previews span the entire authorized history

With task-artifact-references, preview providers SHALL include output_artifact_count and recent_output_artifacts on both reads. Count authorized output link IDs across all results, excluding inputs. Return the first three or fewer in history then output order, each with owning result ID and current resolved reference. Apply existing access rules and omit document bodies, snapshots and transcripts.

#### Scenario: Outputs outside recent results

- **WHEN** the latest three entries have no outputs and an older entry published four links
- **THEN** the output count is four and both reads return its first three links with that older result ID
- **AND** the preview order agrees with paging through history

#### Scenario: Repeated publication and archival

- **WHEN** two different results publish the same document and it moves into an archive
- **THEN** both links retain their identities and respective owners and resolve as in current history
- **AND** ambiguous or unavailable references keep their status without guessed destinations

#### Scenario: No published outputs

- **WHEN** only input artifacts exist
- **THEN** supporting reads report zero outputs and an empty output array
- **AND** servers without artifact support omit both output fields
