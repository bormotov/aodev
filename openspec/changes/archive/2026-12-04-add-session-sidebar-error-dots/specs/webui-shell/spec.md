# Spec Delta

## ADDED Requirements

### Requirement: Session sidebar marks failed reads

The session sidebar SHALL show a small dot matching the System error indicator before each visible error notice for loading project choices, loading sessions, and checking for plans awaiting review. Each notice SHALL retain its readable error text and operable Retry button. Each dot SHALL appear only with its corresponding error notice.

#### Scenario: The API connection drops

- **WHEN** enabled reads for project choices, sessions, and plans awaiting review all fail and their error notices appear
- **THEN** each of the three sidebar notices begins with one error dot
- **AND** already-loaded sessions remain available for navigation

#### Scenario: One read fails and then recovers

- **WHEN** only one of the three sidebar reads shows an error notice
- **THEN** only that notice has a dot
- **WHEN** a retry or later refresh successfully completes that read
- **THEN** its error notice and dot disappear without reloading the page

#### Scenario: No sidebar read has a visible error

- **WHEN** the applicable sidebar reads are loading or have succeeded and no corresponding error notice is displayed
- **THEN** the sidebar shows no dot for those reads
- **AND** project choices and plan checks that are unavailable for the current connection show no dot

#### Scenario: The notice wraps in the navigation drawer

- **WHEN** an error notice wraps in the narrow-screen navigation drawer
- **THEN** its dot stays aligned with the first line
- **AND** its text remains readable and its Retry button remains keyboard operable
