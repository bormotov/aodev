# Spec Delta

## MODIFIED Requirements

### Requirement: Compact page header
The page header SHALL contain the page title, breadcrumbs for nested pages and any page actions. The product mark and wide-screen collapse control SHALL appear in the sidebar. At narrow widths the drawer opener SHALL be available in the page header. The product header SHALL use minimal vertical space while keeping the app name visible.

#### Scenario: Desktop header height
- **WHEN** an authenticated page is viewed at 1280 × 800 CSS pixels with default browser text settings
- **THEN** there is one page header of at most 48 CSS pixels and no global top bar above it
- **AND** the app-name header remains compact
