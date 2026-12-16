# Design

## Context

The shell currently renders Agents, Roles, Skills, Projects in that order. The existing shell specification lists three links and omits Roles.

## Goals / Non-Goals

Align the visible link order and the shell requirement. Routing, capability checks, sidebar and account controls stay unchanged.

## Decisions

Reorder the existing conditional links in `Shell.tsx` to Projects, Agents, Roles, Skills. Retain each link's existing visibility and active-route logic. CSS ordering would leave keyboard and reading order inconsistent with visual order.

Update the navigation assertion in `App.test.tsx` to check the rendered link order and cover a subset of available destinations.

## Risks / Trade-offs

A missing capability can affect which links appear. Verify that the visible subset retains the specified relative order.
