# Resumable Mine Builds Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Resume a disposable mine build from its last validated checkpoint without repeating completed ingestion.

**Architecture:** A Python command-line runner owns its database generations, an SQLite journal, immutable attempts and PostgreSQL logical checkpoints. Recovery creates and validates a fresh generation before publishing its mapping. An explicit Gradle adapter describes side effects and fingerprints; unclassified stages are refused.

**Tech Stack:** Python 3.9+ standard library, PostgreSQL 15+ command-line tools, Gradle/Java 21 for the mine adapter, unittest.

**Spec:** [Approved design](../specs/2026-12-01-resumable-mine-build-design.md).

## Global Constraints

- One runner host, persistent run storage and a dedicated PostgreSQL cluster with disposable build databases.
- No changes to live mines, RDS settings, shared profile databases or active FlyMine jobs.
- Do not replace the already queued runner while it is active.
- Retain the latest two complete checkpoints by default, plus at most one capture in progress; pins count against the same storage budget.
- Stage completion follows process success, validators and durable checkpoint publication.
- Secret references only in plans/journals; attempt IDs and generation names are excluded from semantic fingerprints.
- Changes to code/inputs are rejected in this increment. General dependency-aware replanning and exact-record resume are subsequent increments.
- Use small local fixtures; measure realistic checkpoint overhead on EC2 only after FlyMine is finished.

## Review Focus

1. A killed runner can leave a child writer alive: inherited locks and database connection checks must prevent concurrent recovery (Task 3).
2. A crash can occur after files are published but before SQLite commits: only journaled checkpoints advance progress (Tasks 1–3).
3. Changed or symlinked inputs can defeat compatibility checks: validate complete inventories on start and resume, reject mutable output inputs (Tasks 1, 4).
4. Retention, interrupted restores and low disk can destroy recovery capacity: protect the last usable checkpoint and bound generation cleanup to recorded ownership (Task 2).
5. Live SGD conversion and mixed database/search postprocessors require explicit handling: refresh is opt-in, search stages must have an isolated recovery contract (Task 4).

## Task 1: Durable run contract

**Files:** `config/build-runner/minebuild/{__init__,files,plan,journal,locks}.py`; `config/build-runner/tests/test_contract.py`.

**Interfaces:** `Plan.load(path: Path) -> Plan`; `Plan.fingerprint() -> str`; `Journal(path: Path)`; journal methods `begin(stage, attempt)`, `state(state)`, `complete(stage, checkpoint, manifest_hash)`, `snapshot() -> dict`; `locked(paths: list[Path])` context manager yields inherited lock descriptors.

- [x] Write tests for changed input inventory, duplicate/unsafe stage names, invalid side effects, SQLite reopen after uncommitted progress, and exclusive locks. Assert a reopened journal reports the previous complete stage after a newer attempt begins.
- [x] Run `python3 -m unittest discover -s config/build-runner/tests -p test_contract.py -v`; confirm missing implementation fails.
- [x] Implement validated plans, streaming hashes, atomic/fsynced file publication, durable journal transactions and POSIX locks. Use ordered stages and explicit command arrays, never a shell.
- [x] Run the contract suite; expect all tests passing. Commit this independently usable contract.

## Task 2: PostgreSQL checkpoints and owned generations

**Files:** `config/build-runner/minebuild/{postgres,checkpoints,storage}.py`; `config/build-runner/tests/test_postgres.py`; test container configuration.

**Interfaces:** `Postgres(config: dict)` owns SQL, create/dump/restore/inspect operations; `Checkpoints(root: Path, plan: Plan, journal: Journal, database: Postgres)` provides `capture(stage, mapping) -> (name, hash)`, `restore(name, hash) -> dict`, `verify(name, hash) -> dict`, `prune()`; generation publication atomically selects a directory containing mapping and credentials-referencing properties.

- [x] Write real PostgreSQL tests: committed partial writes restored to an earlier state, sequence/large-object preservation, corrupted archives refused, wrong-owner database untouched, failed capture preserves the previous checkpoint, bounded retention and pins.
- [x] Run the disposable PostgreSQL test suite; confirm absent checkpoint implementation fails before writing product code.
- [x] Implement owned database comments, fresh generations, schema/data/sequence/large-object inventories, checksum verification, durable manifests, bounded cleanup and storage reservations. Never restore over existing databases; never terminate unrelated sessions.
- [x] Run PostgreSQL tests and record capture/restore timings for the small fixture; expect matching restored contents and intact previous checkpoints. Commit.

## Task 3: Runner and operator commands

**Files:** `config/build-runner/minebuild/{process,runner,cli}.py`; `config/build-runner/mine-build.py`; `config/build-runner/tests/test_recovery.py`; fixture commands.

**Interfaces:** `Runner(root: Path, plan: Plan)` exposes `start()`, `resume(checkpoint=None, refresh=False)`, `preview() -> dict`; CLI exposes start, status, preview, resume, pause and pin. Commands consume generation database names and attempt output directories through documented environment variables/placeholders.

- [x] Write subprocess recovery tests for interruption after committed writes, checkpoint publication without journal commit, interruption during restore, validator failure, live-source refresh refusal/explicit retry, pause at boundaries and competing runners.
- [x] Run the recovery suite and observe expected failures.
- [x] Implement command supervision with inherited locks, private attempt logs/output, resource monitoring and explicit state transitions. Capture all write databases, validate fingerprints at boundaries, restore before retry, and retain attempt history. Recovery preview is read-only.
- [x] Run the full runner suite including PostgreSQL restart and compare resumed rows/edges/IDs/sequences with an uninterrupted control. Commit.

## Task 4: Gradle adapter and operational documentation

**Files:** `config/build-runner/minebuild/gradle.py`; `config/build-runner/tests/test_gradle.py`; `config/build-runner/README.md`; example manifest; `docs/development-worklist.md`.

**Interfaces:** `gradle_plan(project: Path, policy: dict) -> dict` expands model, source retrieval/loading and individual postprocessors into the runner plan, with exact artifacts/inputs and explicit side-effect declarations. The existing remote runner remains unchanged.

- [x] Write adapter tests for source ordering, direct/XML loaders, expansion of do-sources, missing declarations, prohibited external outputs, live extraction and search classification.
- [x] Run adapter tests and confirm failures before implementing.
- [x] Implement plan generation and a separate opt-in command for future isolated builds. Document commands, ownership, storage budgeting, credential handling, pins, live refresh and unsupported recovery after code changes.
- [x] Exercise an actual Gradle retrieve/load and postprocess fixture, including more than 500,000 loader objects, on the isolated EC2 environment when prerequisites allow. Record any external blocker explicitly; do not treat Python fixture tests as Gradle proof. The 600,007-object comparison passed after the old builder container exited; immediate resume remains the separate open item below.
- [ ] Resolve the real-pilot Gradle shutdown case: immediate resume after SIGTERM found ten loader client connections still open. Preserve the connection guard; prove that owned writers stop before automatic recovery.
- [x] Run all relevant Python tests, Aislop and diff checks; obtain the fresh final code review required by executing-plans, fix substantive findings, then commit and push to the authorized fork branch. Six substantive review findings fixed in b54a0e8923; f90a710631 adds the autovacuum correction, with 47 passing tests and both Aislop scans at 100/no findings.

## Execution notes

The user approved implementation with “go”. Execute natively in the existing maintenance branch; no second design or execution-method approval is needed. Preserve unrelated untracked files. This plan deliberately does not change the active EC2 queue or claim production readiness from small-fixture results.
