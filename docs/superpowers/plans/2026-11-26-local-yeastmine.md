# Local YeastMine Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans inline. Existing
> authorization covers local setup and personal-fork pushes. Steps use checkboxes.

**Goal:** Run a reproducible biological test mine locally for performance experiments.
**Architecture:** Restore a verified biological snapshot into an isolated Docker
database, generate the stored model for Java 21, and serve it with current InterMine.
**Tech Stack:** PostgreSQL 15, Java 21/Tomcat 9, Solr 10, Python and Docker Compose.
**Spec:** `docs/superpowers/specs/2026-11-26-local-yeastmine-design.md`

## Global Constraints

- Production stays read-only; use the existing backup instead of exporting RDS.
- Preserve existing containers, runtime databases, user files and Alliance checkouts.
- Use internal runtime networking and loopback ports; fresh local user accounts.
- Keep backups and credentials out of Git. Label the October snapshot accurately.
- Measure transfer/restore pilots before forecasting longer work.

## Review Focus

- Setup must not reset an existing database or target a production host.
- Missing artifacts, mismatched archive hashes and failed restores must stop setup.
- Runtime packaging must exclude production credentials and mismatched model classes.
- A successful HTTP response must contain the expected biological results.
- Start/stop must preserve test data; reset must be explicit and limited to this stack.

## Task 1: Isolated biological database

**Files:** `config/local-testmine/compose.yaml`, setup helpers and their tests;
ignored `intermine/build/yeastmine-test/` data.
**Interfaces:** verified input archive, local `yeastmine_test` database and metadata.

- [x] Add negative controls for archive/configuration guards; observe failures.
- [x] Implement local setup, measure download/restore, verify integrity and schema.
- [x] Enable local statistics, check model and representative biological rows;
  commit reusable setup code. Expected: isolated populated database, no production writes.

## Task 2: Java 21 biological service

**Files:** model/runtime build helpers under `config/local-testmine/`.
**Interfaces:** stored genomic model, generated classes, fresh profile and local API.

- [x] Cover unsafe/missing runtime inputs with focused negative tests.
- [x] Generate model classes and package current core/bio resources with local settings.
- [x] Start service/Solr, verify ACT1 lookup and annotations, and commit.
  Expected: Java 21 service with the stored model and independent local connections.

## Task 3: Reproducible tests and handoff

**Files:** `docs/local-testmine.md`, workload/run helpers, validation record/worklist.
**Interfaces:** startup, shutdown and benchmark commands; saved local evidence.

- [x] Run bounded API replay with expected results and database counter snapshots.
- [x] Verify restart preserves data, existing fixtures remain intact and isolation holds.
- [x] Perform one fresh review, fix important findings, run Aislop/relevant CI,
  commit/push and leave the working mine running with its local URL documented.
