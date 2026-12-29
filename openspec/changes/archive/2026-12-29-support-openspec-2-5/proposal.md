# Proposal

## Why

aodev rejects a working OpenSpec 2.5.0 installation because its project compatibility probe accepts only 1.x. The installed 2.5.0 CLI already supplies the version and install scope consumed by the integration.

## What Changes

- Enable project integration with stable OpenSpec 2.5.x releases and advertise the range `>=2.5.0 <2.6.0`.
- **BREAKING** for installations using OpenSpec 1.x. Enabling a project or reading one after a fresh compatibility check requires a supported CLI. Existing project settings and change files stay in place.
- Align displayed task progress with the checkbox syntax documented by the 2.5 CLI, including empty and whitespace-padded markers.
- Exercise the existing project and session views using 2.5.x compatibility data and verify repo-local reads against a change created by the 2.5 CLI.

## Capabilities

### New Capabilities

### Modified Capabilities

- `openspec` — define the CLI versions accepted when enabling a project and rechecking compatibility on reads, and align task counts with 2.5.x.

## Impact

The change affects the Python core range, server probe and fixtures, HTTP conformance profile, WebUI test and screenshot data, and operator documentation. The v1 compatibility fields, problem codes and project-local read boundary already express this behavior. The CLI remains an external installation.
